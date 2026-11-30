"""
Tests de l'interface web : durcissement (en-tête Host, en-têtes de sécurité),
bouton de pause, routes de réglage de la synthèse vocale et changement de
moteur STT. Aucun son n'est joué et aucune préférence n'est écrite.
"""

import importlib.util
import time
from unittest.mock import MagicMock, patch

import pytest

import web_interface
from web_interface import app, set_command_processor


@pytest.fixture
def client():
    app.config["TESTING"] = True

    class FauxProcesseur:
        def process_command(self, texte, source="voice"):
            return f"Réponse factice: {texte}"

    set_command_processor(FauxProcesseur())
    with app.test_client() as c:
        yield c
    web_interface._hote_liaison = None
    web_interface._redemarrer_ecoute = None
    from config import set_paused, set_running
    set_paused(False)
    set_running(True)


class TestDurcissement:
    def test_en_tetes_de_securite(self, client):
        reponse = client.get("/status")
        assert reponse.headers["X-Frame-Options"] == "DENY"
        assert reponse.headers["X-Content-Type-Options"] == "nosniff"

    @pytest.mark.parametrize("hote", ["127.0.0.1:5000", "localhost:5000", "[::1]:5000"])
    def test_hote_local_accepte(self, client, hote):
        with patch.object(web_interface, "_hote_liaison", "127.0.0.1"):
            assert client.get("/status", headers={"Host": hote}).status_code == 200

    @pytest.mark.parametrize("hote", ["evil.com:5000", "evil.com", "192.168.1.20:5000", "attacker.localhost.evil.com:5000"])
    def test_hote_distant_refuse(self, client, hote):
        """DNS rebinding : une page web qui fait pointer son domaine vers 127.0.0.1
        doit se voir refuser l'API, qui exécute des commandes système."""
        with patch.object(web_interface, "_hote_liaison", "127.0.0.1"):
            reponse = client.post("/process_command", json={"command": "quelle heure est-il"},
                                  headers={"Host": hote})
        assert reponse.status_code == 403

    def test_serveur_expose_ne_verifie_pas_l_hote(self, client):
        """WEB_HOST=0.0.0.0 : choix explicite d'exposer l'interface, pas de vérification possible."""
        with patch.object(web_interface, "_hote_liaison", "0.0.0.0"):  # nosec B104
            assert client.get("/status", headers={"Host": "192.168.1.20:5000"}).status_code == 200

    @pytest.mark.parametrize("hote, attendu", [
        ("127.0.0.1", True), ("localhost", True), ("::1", True), ("127.5.4.3", True),
        ("monposte.localhost", True), ("evil.com", False), ("192.168.1.20", False), ("", False),
    ])
    def test_reconnaissance_hote_local(self, hote, attendu):
        assert web_interface._hote_est_local(hote) is attendu


class TestPause:
    def test_le_bouton_ne_ferme_pas_l_application(self, client):
        from config import get_running, get_paused
        reponse = client.post("/toggle")
        assert reponse.get_json() == {"success": True, "running": False, "paused": True}
        # Avant : « désactiver » l'assistant mettait running à False, ce qui
        # terminait la boucle principale et fermait l'application.
        assert get_running() is True
        assert get_paused() is True

    def test_reprise(self, client):
        from config import get_paused
        client.post("/toggle")
        reponse = client.post("/toggle")
        assert reponse.get_json()["paused"] is False
        assert get_paused() is False

    def test_status_signale_la_pause(self, client):
        client.post("/toggle")
        corps = client.get("/status").get_json()
        assert corps["paused"] is True and corps["running"] is False

    def test_get_all_config_rapide_et_sans_torch(self, client):
        """La détection GPU (qui importe torch, plusieurs secondes) n'est plus dans la requête."""
        debut = time.time()
        reponse = client.get("/get_all_config")
        assert reponse.status_code == 200
        assert time.time() - debut < 3.0
        assert "gpu" in reponse.get_json()["system_info"]


class TestReglagesTts:
    def test_tous_les_moteurs_sont_acceptes(self, client):
        with patch("tts_module.definir_moteur_tts", return_value=True), \
             patch("tts_module.obtenir_moteur_tts", return_value="pyttsx3"), \
             patch("tts_module.ajouter_texte_a_lire"), \
             patch("tts_module.INFOS_MOTEURS", {"piper": {"nom": "Piper"}, "edge_tts": {"nom": "Edge-TTS"}}), \
             patch("tts_module.MOTEURS_TTS", ("piper", "edge_tts", "pyttsx3")):
            # Avant : seuls pyttsx3, gtts et coqui étaient acceptés par cette route
            assert client.post("/set_tts_engine", json={"engine": "piper"}).get_json()["success"] is True
            assert client.post("/change_tts_engine", json={"engine": "edge_tts"}).get_json()["success"] is True

    def test_moteur_indisponible_est_refuse_avec_sa_raison(self, client):
        with patch("tts_module.definir_moteur_tts", return_value=False), \
             patch("tts_module.obtenir_moteur_tts", return_value="pyttsx3"), \
             patch("tts_module.moteur_tts_disponible", return_value=(False, "piper-tts n'est pas installé")), \
             patch("tts_module.MOTEURS_TTS", ("piper", "pyttsx3")):
            corps = client.post("/change_tts_engine", json={"engine": "piper"}).get_json()
        assert corps["success"] is False and "piper-tts" in corps["error"]

    def test_get_tts_engines(self, client):
        with patch("tts_module.obtenir_moteur_tts", return_value="piper"), \
             patch("tts_module.lister_moteurs_tts", return_value=[{"id": "piper", "actif": True}]), \
             patch("tts_module.obtenir_voix_tts", return_value="fr_FR-siwis-medium"), \
             patch("tts_module.obtenir_vitesse_tts", return_value=1.0), \
             patch("tts_module.obtenir_volume_tts", return_value=1.0):
            corps = client.get("/get_tts_engines").get_json()
        assert corps["current_engine"] == "piper" and corps["voice"] == "fr_FR-siwis-medium"

    @pytest.mark.parametrize("route, charge", [
        ("/set_tts_rate", {"rate": 1.3}), ("/set_tts_volume", {"volume": 0.6}),
        ("/set_tts_voice", {"engine": "piper", "voice": "fr_FR-tom-medium"}),
    ])
    def test_reglages_invalides_refuses(self, client, route, charge):
        with patch("tts_module.obtenir_moteur_tts", return_value="pyttsx3"), \
             patch("tts_module.definir_vitesse_tts", return_value=False), \
             patch("tts_module.definir_volume_tts", return_value=False), \
             patch("tts_module.definir_voix_tts", return_value=False):
            assert client.post(route, json=charge).get_json()["success"] is False

    def test_test_tts_passe_par_la_file(self, client):
        with patch("tts_module.obtenir_moteur_tts", return_value="piper"), \
             patch("tts_module.ajouter_texte_a_lire") as ajouter:
            assert client.post("/test_tts", json={"text": "Essai"}).get_json()["success"] is True
            assert client.post("/test_tts", json={"text": "x" * 501}).get_json()["success"] is False
        ajouter.assert_called_once_with("Essai")

    def test_clear_tts_cache(self, client):
        with patch("tts_module.vider_cache_tts", return_value=3) as vider:
            assert client.post("/clear_tts_cache").get_json() == {"success": True, "removed": 3}
        vider.assert_called_once()


class TestMoteurStt:
    def test_moteur_sans_pyaudio_refuse_sans_toucher_a_l_ecoute(self, client):
        from config import get_stt_engine
        moteur_avant = get_stt_engine()
        redemarrage = MagicMock()
        web_interface.set_redemarrage_ecoute(redemarrage)
        with patch.object(importlib.util, "find_spec", return_value=None):
            corps = client.post("/change_stt_engine", json={"engine": "whisper_ct2"}).get_json()
        assert corps["success"] is False and "PyAudio" in corps["error"]
        redemarrage.assert_not_called()
        assert get_stt_engine() == moteur_avant

    def test_moteur_invalide(self, client):
        corps = client.post("/change_stt_engine", json={"engine": "nemo"}).get_json()
        assert corps["success"] is False and "vosk" in corps["moteurs"]

    def test_get_stt_engines(self, client):
        with patch.object(web_interface, "_verifier_moteur_stt", return_value=None):
            moteurs = client.get("/get_stt_engines").get_json()["moteurs"]
        assert [m["id"] for m in moteurs] == list(web_interface.MOTEURS_STT)
        assert sum(m["actif"] for m in moteurs) == 1


class TestPoolDeThreadsSepare:
    def test_lectures_interne_hors_pool_de_commandes(self):
        from web.state import executor, executor_interne, run_async
        assert executor is not executor_interne
        assert run_async(lambda: 1).result(timeout=5) == 1


class TestMotDeclencheur:
    """Réglage du mot déclencheur depuis l'interface ; aucune préférence n'est écrite."""

    def test_lecture(self, client):
        with patch("mot_declencheur.reglages", return_value=(True, "whisp")):
            corps = client.get("/get_wake_word").get_json()
        assert corps["success"] and corps["enabled"] is True and corps["word"] == "whisp"
        assert corps["window"] > 0

    def testModification(self, client):
        with patch("mot_declencheur.definir", return_value=(False, "jarvis")) as definir:
            corps = client.post("/set_wake_word", json={"enabled": False, "word": "jarvis"}).get_json()
        assert corps == {"success": True, "enabled": False, "word": "jarvis"}
        definir.assert_called_once_with(actif=False, mot="jarvis")

    def testMotVideRefuse(self, client):
        with patch("mot_declencheur.definir", side_effect=ValueError("Le mot déclencheur ne peut pas être vide")):
            corps = client.post("/set_wake_word", json={"word": "   "}).get_json()
        assert corps["success"] is False and "vide" in corps["error"]
