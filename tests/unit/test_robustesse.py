"""Robustesse : arrêt propre, instance unique, journal sans perte, sauvegarde cohérente,
rappels mis à jour un à un, chemins de données indépendants du dossier courant."""

import os
import sqlite3
from unittest.mock import patch

import pytest

import command_processor as cp_module
import main
import web.state
import web_interface
from core import chemins
from exit_commands import confirmation_en_cours


class TestArretPropre:
    def test_quitter_passe_par_les_arrets_enregistres(self):
        appels = []
        main.enregistrer_arret(lambda: appels.append("journal"))
        main.enregistrer_arret(lambda: (_ for _ in ()).throw(RuntimeError("déjà arrêté")))
        main.enregistrer_arret(lambda: appels.append("serveurs"))
        try:
            with patch("os._exit") as sortir:
                main._quitter()
        finally:
            del main._ARRETS_AVANT_SORTIE[:]
        assert appels == ["journal", "serveurs"]      # un arrêt en échec n'empêche pas les suivants
        sortir.assert_called_once_with(0)

    def test_la_sortie_vocale_passe_par_l_arret_propre(self):
        """La confirmation « oui » sautait atexit : les dernières lignes du journal étaient perdues."""
        import exit_commands
        exit_commands.confirmation_en_cours = True
        exit_commands.definir_arret(main._quitter)
        arrets = []
        main.enregistrer_arret(lambda: arrets.append("journal"))
        try:
            with patch.object(exit_commands, "ajouter_texte_a_lire"), patch.object(exit_commands, "attendre_fin_lecture"), \
                    patch.object(exit_commands, "set_running"), patch("os._exit") as sortir:
                assert exit_commands.traiter_reponse_confirmation("oui") is True
        finally:
            exit_commands.definir_arret(None)
            del main._ARRETS_AVANT_SORTIE[:]
        assert arrets == ["journal"]          # le journal est écrit avant de quitter
        sortir.assert_called_once_with(0)


class TestInstanceUnique:
    def test_une_seconde_instance_est_refusee(self, tmp_path, monkeypatch):
        monkeypatch.setenv("WHISP_DATA_DIR", str(tmp_path))
        premier = main._verrou_instance_unique()
        assert premier is not None
        try:
            assert main._verrou_instance_unique() is None
        finally:
            premier.close()        # le verrou vit avec l'instance : il tombe à sa fermeture
        second = main._verrou_instance_unique()
        assert second is not None
        second.close()


class TestJournal:
    def test_un_lot_non_ecrit_est_remis_en_attente(self):
        web.state._journal_entrees.clear()
        web.state._journal_entrees.append(("10:00:00", "Commande: test", "command"))
        with patch("database_manager.save_web_logs", side_effect=sqlite3.OperationalError("locked")):
            assert web.state.vider_journal_web() == 0
        assert web.state._journal_entrees == [("10:00:00", "Commande: test", "command")]
        with patch("database_manager.save_web_logs") as ecrire:
            assert web.state.vider_journal_web() == 1
        ecrire.assert_called_once_with([("10:00:00", "Commande: test", "command")])
        assert web.state._journal_entrees == []


class TestSauvegarde:
    def test_la_sauvegarde_est_une_copie_coherente(self, tmp_path, monkeypatch):
        from database_manager import DB_PATH, save_config
        sauvegardes = tmp_path / "backups"
        monkeypatch.setenv("WHISP_DATA_DIR", str(sauvegardes.parent / "donnees"))
        # Le dossier des sauvegardes suit le dossier des données
        with patch.object(web_interface, "chemin_donnees", create=True, side_effect=chemins.chemin_donnees):
            save_config({"stt_engine": "vosk"})
            reponse = web_interface.app.test_client().post("/backup_database")
        assert reponse.get_json()["success"] is True
        copie = reponse.get_json()["backup_path"]
        assert os.path.exists(copie)
        contenu = sqlite3.connect(copie).execute("SELECT value FROM config WHERE key = 'stt_engine'").fetchone()
        assert contenu[0] == "vosk"
        assert DB_PATH  # la base d'origine est celle des essais

    def test_les_anciennes_sauvegardes_sont_purgees(self, tmp_path):
        dossier = tmp_path / "backups"
        dossier.mkdir()
        anciennes = []
        for i in range(12):
            ancienne = dossier / f"whisp_data_backup_202601{i:02d}_000000.db"
            ancienne.write_bytes(b"ancienne")
            os.utime(ancienne, (1600000000 + i, 1600000000 + i))
            anciennes.append(ancienne)
        recente = dossier / "whisp_data_backup_20261201_120000.db"
        recente.write_bytes(b"recente")
        (dossier / "autre_chose.db").write_bytes(b"a garder")

        assert web_interface._purger_anciennes_sauvegardes(dossier) == 3

        restants = {p.name for p in dossier.iterdir()}
        assert restants == {a.name for a in anciennes[-9:]} | {recente.name, "autre_chose.db"}


class TestRappels:
    def test_seuls_les_rappels_annonces_sont_marques(self, tmp_path, monkeypatch):
        """La réécriture complète effaçait un rappel ajouté pendant l'annonce."""
        import reminder_commands as rappels
        base = tmp_path / "rappels.db"
        monkeypatch.setattr("database_manager.DB_PATH", str(base))
        monkeypatch.setattr("core.database_manager.DB_PATH", str(base))
        rappels.load_reminders()
        rappels.save_reminders({"reminders": [
            {"id": 1, "description": "premier", "time": "2026-12-01T10:00:00", "created_at": "2026-12-01T09:00:00", "completed": False},
            {"id": 2, "description": "deuxième", "time": "2026-12-01T11:00:00", "created_at": "2026-12-01T10:00:00", "completed": False},
        ]})
        rappels.marquer_rappels_termines([1])
        lignes = {r["id"]: r["completed"] for r in rappels.load_reminders()["reminders"]}
        assert lignes == {1: True, 2: False}


class TestServeursDeDevelopment:
    def test_arreter_les_serveurs_sans_projet_courant(self):
        """« arrête les serveurs » ne ressemble pas à une commande de développement au sens
        du routeur : sans projet courant, il tombait en « commande non reconnue »."""
        import web_dev_commands
        with patch.object(cp_module, "web_interface_available", False), \
                patch.object(web_dev_commands, "arreter_serveurs", return_value=2) as arreter:
            reponse = cp_module.CommandProcessor.__new__(cp_module.CommandProcessor)._executer(
                "arrête les serveurs", "web")
        arreter.assert_called_once_with()
        assert "2 serveurs de développement arrêtés" in reponse


class TestCheminsAbsolus:
    def test_les_donnees_ne_dependent_pas_du_dossier_courant(self, tmp_path, monkeypatch):
        monkeypatch.setenv("WHISP_DATA_DIR", str(tmp_path / "donnees"))
        autre = tmp_path / "ailleurs"
        autre.mkdir()
        monkeypatch.chdir(autre)
        assert chemins.dossier_enregistrements() == str(tmp_path / "donnees" / "records")
        assert chemins.dossier_notes() == str(tmp_path / "donnees" / "notes")
        assert chemins.chemin_donnees("whisp_data.db") == str(tmp_path / "donnees" / "whisp_data.db")

    def test_modeles_a_la_racine_de_l_application(self):
        assert os.path.basename(chemins.dossier_modeles()) == "models"
        assert os.path.dirname(chemins.dossier_modeles()) == os.path.dirname(os.path.dirname(os.path.abspath(chemins.__file__)))
