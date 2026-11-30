"""
Écritures en base par lot : journal de l'interface web et métriques STT. La base est un
fichier temporaire ; le fil d'écriture du journal n'est lancé que par le test qui le
vérifie.
"""

import threading
import time
from unittest.mock import patch

import pytest

import core.database_manager as base
import database_manager
import speech_recognition_module as stt
import web.state as etat

# La vraie fonction : la fixture ci-dessous remplace le nom par un simulacre
DEMARRER_JOURNAL = etat._demarrer_journal


@pytest.fixture(autouse=True)
def journal_maitrise():
    with patch.object(database_manager, "save_web_logs"):
        etat.arreter_journal_web()           # arrête un fil laissé par un autre test
        with patch.object(etat, "_demarrer_journal"):
            yield
        etat.arreter_journal_web()


@pytest.fixture
def base_temporaire(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "DB_PATH", str(tmp_path / "test.db"))
    base.initialize_database()
    return base


def compter(table):
    connexion = base.sqlite3.connect(base.DB_PATH)
    try:
        return connexion.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        connexion.close()


class TestJournalWeb:
    def test_lot(self, base_temporaire):
        base.save_web_logs([(f"10:00:{i:02d}", f"ligne {i}", "info") for i in range(5)])
        assert [ligne["message"] for ligne in base.get_web_logs(limit=10)] == [f"ligne {i}" for i in range(4, -1, -1)]

    def test_vide(self, base_temporaire):
        base.save_web_logs([])
        assert compter("web_logs") == 0

    def test_garde_les_mille_plus_recentes(self, base_temporaire):
        """Le nettoyage porte sur l'identifiant, plus sur une sous-requête de toute la table."""
        base.save_web_logs([(f"10:00:{i % 60:02d}", f"ligne {i}", "info") for i in range(1200)])
        assert compter("web_logs") == 1000
        messages = [ligne["message"] for ligne in base.get_web_logs(limit=2000)]
        assert (messages[0], messages[-1]) == ("ligne 1199", "ligne 200")

    def test_une_ligne(self, base_temporaire):
        base.save_web_log("10:00:00", "seule", "error")
        assert compter("web_logs") == 1


class TestJournalEnMemoire:
    def test_les_lignes_sont_ecrites_par_lot(self):
        """Chaque ligne faisait une transaction sur le fil de la commande en cours."""
        with patch.object(database_manager, "save_web_logs") as ecrire:
            etat.add_log("première")
            etat.add_log("deuxième", "error")
            ecrire.assert_not_called()
            assert etat.vider_journal_web() == 2
            assert etat.vider_journal_web() == 0
        ecrire.assert_called_once()
        horodatages, messages, types = zip(*ecrire.call_args.args[0])
        assert (messages, types) == (("première", "deuxième"), ("info", "error"))
        assert all(len(horodatage) == 8 for horodatage in horodatages)

    def test_une_erreur_de_base_ne_bloque_pas(self):
        with patch.object(database_manager, "save_web_logs", side_effect=RuntimeError("verrouillée")):
            etat.add_log("une ligne")
            assert etat.vider_journal_web() == 0

    def test_un_seul_fil_et_arret_propre(self):
        with patch.object(database_manager, "save_web_logs") as ecrire:
            DEMARRER_JOURNAL()
            DEMARRER_JOURNAL()
            fil = etat._journal_thread
            assert fil is not None and fil.daemon and fil.is_alive()
            etat.add_log("ligne")               # _demarrer_journal est simulé : pas de second fil
            assert etat._journal_thread is fil
            etat.arreter_journal_web()
        assert not fil.is_alive() and etat._journal_thread is None
        assert ecrire.call_count == 1

    def test_le_fil_ecrit_regulierement(self):
        """Sans attendre un lot plein, le fil écrit au plus tard deux secondes après."""
        with patch.object(database_manager, "save_web_logs") as ecrire:
            DEMARRER_JOURNAL()
            fil = etat._journal_thread
            etat.add_log("ligne")
            for _ in range(300):
                if ecrire.called:
                    break
                time.sleep(0.01)
            etat.arreter_journal_web()
        assert not fil.is_alive()
        assert ecrire.call_count == 1


class TestMetriquesSTT:
    def test_une_seule_transaction(self, base_temporaire):
        base.save_stt_metrics("vosk", {"requests": 12, "avg_latency": 0.5}, (12, 11, 1, 0.5, 2.0, 40, 200))
        base.save_stt_metrics("vosk", {"requests": 13, "avg_latency": 0.4})
        sauvees = base.get_stt_metrics(engine="vosk")["vosk"]
        assert sauvees["requests"] == 13
        assert sauvees["avg_latency"] == pytest.approx(0.4)
        assert compter("stt_metrics_history") == 1

    def test_valeurs_composees(self, base_temporaire):
        base.save_stt_metrics("vosk", {"detail": [1, 2]})
        assert base.get_stt_metrics(engine="vosk")["vosk"]["detail"] == "[1, 2]"

    def test_listes_bornees(self):
        """Les listes de latences et de durées croissaient sans borne ; seules les 100
        dernières valeurs servent aux moyennes."""
        avant = stt.stt_metrics["vosk"]["requests"]
        with patch.object(database_manager, "save_stt_metrics"):
            for i in range(250):
                stt.update_stt_metrics("vosk", success=True, latency=0.1 + i / 1000, audio_duration=1.5)
        metriques = stt.stt_metrics["vosk"]
        assert metriques["requests"] == avant + 250
        assert len(metriques["latencies"]) == 100 and len(metriques["audio_durations"]) == 100
        assert metriques["last_latency"] == pytest.approx(0.1 + 249 / 1000)
        assert metriques["avg_latency"] == pytest.approx(0.1 + sum(range(150, 250)) / 1000 / 100)

    def test_la_sauvegarde_ne_bloque_pas_le_fil_de_la_parole(self):
        """Une écriture par métrique (13 par phrase), chacune avec sa connexion et sa
        synchronisation disque, se faisait dans le fil de la reconnaissance."""
        entre, relache, appels = threading.Event(), threading.Event(), []

        def sauvegarde_lente(*args):
            appels.append(args)
            entre.set()
            relache.wait(5)

        with patch.object(database_manager, "save_stt_metrics", side_effect=sauvegarde_lente):
            debut = time.monotonic()
            stt.update_stt_metrics("vosk", success=True, latency=0.2)
            assert time.monotonic() - debut < 0.5     # rend la main sans attendre la base
            assert entre.wait(2)
        relache.set()
        (moteur, valeurs, historique) = appels[0]
        assert moteur == "vosk" and len(valeurs) >= 10 and historique is None
