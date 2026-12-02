"""Interface web : le journal ne garde pas le texte dicté, « Effacer le journal » efface aussi
la copie en base, et une requête venue d'un autre site web est refusée."""

from unittest.mock import patch

import pytest

import command_processor as cp
import web_interface
from config import set_dictation_mode, set_translation_mode
from web.state import assistant_state

client = web_interface.app.test_client()


def executer(phrase, journal):
    """Chaîne réelle, journal capturé, aucune lecture en cours."""
    with patch.object(cp, "web_interface_available", True), \
         patch.object(cp, "command_to_web", side_effect=lambda t: journal.append(("commande", t))), \
         patch.object(cp, "response_to_web", side_effect=lambda t: journal.append(("reponse", t))), \
         patch.object(cp, "lecture_en_cours", return_value=False):
        processeur = cp.CommandProcessor.__new__(cp.CommandProcessor)
        processeur._executer(phrase, "voice")


class TestJournal:
    def test_clear_logs_vide_aussi_la_base(self):
        from database_manager import get_web_logs, save_web_logs
        save_web_logs([("10:00:00", "Commande: ancienne commande", "command")])
        assistant_state["logs"].append({"timestamp": "10:00:00", "message": "resté", "type": "info"})
        assert client.post("/clear_logs").get_json()["success"] is True
        assert assistant_state["logs"] == []
        assert get_web_logs() == []

    def test_une_commande_ordinaire_est_journaliee(self):
        import analysis_commands
        journal = []
        with patch.object(analysis_commands, "traduire_texte", return_value="hello"):
            executer("quelle heure est-il", journal)
        assert ("commande", "quelle heure est-il") in journal

    def test_la_dictee_n_entre_pas_dans_le_journal(self):
        import dictation_mode
        journal = []
        set_dictation_mode(True, "")
        try:
            with patch.object(dictation_mode, "ecrire_texte_avec_accents"):
                executer("mon mot de passe est 1234", journal)
                executer("fin de dictée", journal)
        finally:
            set_dictation_mode(False)
        assert [texte for _, texte in journal if "1234" in texte] == []

    def test_la_traduction_n_entre_pas_dans_le_journal(self):
        import analysis_commands
        journal = []
        set_translation_mode(True, "en", "")
        try:
            with patch.object(analysis_commands, "traduire_texte", return_value="hello"), \
                 patch.object(analysis_commands, "ecrire_texte_avec_accents"):
                executer("bonjour", journal)
                executer("ok", journal)
        finally:
            set_translation_mode(False)
        assert [texte for _, texte in journal if "bonjour" in texte] == []
        assert ("reponse", "Texte ajouté à la traduction.") in journal


class TestAutreSite:
    @pytest.mark.parametrize("en_tetes", [
        {"Origin": "https://exemple.org"},
        {"Origin": "http://127.0.0.1:3000"},       # autre port : autre origine
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ])
    def test_une_requete_d_un_autre_site_est_refusee(self, en_tetes):
        assert client.post("/toggle", headers=en_tetes).status_code == 403

    def test_une_requete_de_l_interface_est_acceptee(self):
        reponse = client.post("/toggle", headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"})
        assert reponse.status_code == 200

    def test_une_lecture_n_est_pas_concernee(self):
        assert client.get("/status", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


class TestPolitiqueDeContenu:
    @pytest.mark.parametrize("page", ["/", "/config", "/aliases", "/status"])
    def test_les_pages_ne_chargent_rien_hors_de_ce_serveur(self, page):
        """Les scripts injectés dans une page ne peuvent plus rien récupérer ailleurs."""
        politique = client.get(page).headers.get("Content-Security-Policy", "")
        assert "default-src 'self'" in politique
        assert "object-src 'none'" in politique
        assert "frame-ancestors 'none'" in politique
        assert "connect-src 'self'" in politique


class TestJeton:
    @pytest.fixture
    def avec_jeton(self, monkeypatch):
        monkeypatch.setenv("WEB_TOKEN", "secret-partagé")
        yield

    def test_sans_jeton_la_requete_est_refusee(self, avec_jeton):
        assert client.post("/toggle").status_code == 401

    def test_avec_le_jeton_en_tete(self, avec_jeton):
        assert client.post("/toggle", headers={"X-Whisp-Token": "secret-partagé"}).status_code == 200

    def test_le_jeton_dans_l_adresse_pose_un_cookie(self, avec_jeton):
        reponse = client.get("/status?token=secret-partagé")
        assert reponse.status_code == 200
        assert "whisp_token" in reponse.headers.get("Set-Cookie", "")
        # Les requêtes suivantes le présentent d'elles-mêmes
        assert client.post("/toggle").status_code == 200

    def test_un_mauvais_jeton_est_refuse(self, avec_jeton):
        assert client.post("/toggle", headers={"X-Whisp-Token": "faux"}).status_code == 401


class TestFluxSSE:
    def test_en_tetes_et_intervalle_de_ping(self):
        """Le flux SSE désactive le cache et n'émet plus un ping chaque seconde."""
        assert web_interface.DELAI_PING_SSE_S >= 10.0
        with patch("speech_recognition_module.get_stt_metrics", return_value={}):
            reponse = client.get("/events")
            try:
                assert reponse.status_code == 200
                assert "no-cache" in reponse.headers.get("Cache-Control", "")
                assert reponse.mimetype == "text/event-stream"
            finally:
                reponse.close()

    def test_sans_jeton_configure_rien_n_est_exige(self):
        assert client.post("/toggle").status_code == 200
