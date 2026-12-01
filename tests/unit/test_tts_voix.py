"""Voix Piper et volume Edge-TTS : un changement de voix relance le préchargement (le drapeau
« déjà lancé » ne revenait jamais à faux), une voix chargée n'écrase pas un choix plus
récent, et le volume n'est plus demandé deux fois à Edge-TTS."""

from unittest.mock import MagicMock, patch

import pytest

import tts_module


@pytest.fixture(autouse=True)
def sans_preferences():
    with patch.object(tts_module, "_lire_preference", return_value=None), \
            patch.object(tts_module, "_sauver_preference"), patch.object(tts_module, "initialiser_tts"), \
            patch.object(tts_module, "interrompre_lecture"):
        yield
    tts_module.piper_voice = None
    tts_module.piper_model_name = tts_module.PIPER_VOIX_PAR_DEFAUT
    tts_module._piper_voice_chargee = None
    tts_module._piper_prechargement_lance = False
    tts_module._piper_prechargee_pour = None
    tts_module._volume = 1.0


class TestPrechargementPiper:
    def test_un_changement_de_voix_relance_le_prechargement(self):
        tts_module._piper_prechargement_lance = True          # préchargement du démarrage, déjà lancé
        tts_module._piper_prechargee_pour = tts_module.piper_model_name
        with patch.object(tts_module, "load_piper_model"), patch.object(tts_module.threading, "Thread") as fil:
            assert tts_module.definir_voix_tts("piper", "fr_FR-upmc-medium") is True
            assert fil.call_count == 1
            tts_module.precharger_piper()                      # même voix : pas de second thread
            assert fil.call_count == 1
        assert tts_module.piper_model_name == "fr_FR-upmc-medium"

    def test_une_voix_chargee_n_ecrase_pas_un_choix_plus_recent(self):
        faux_piper = MagicMock()
        tts_module.piper_model_name = "fr_FR-upmc-medium"

        def charger_lentement(chemin):
            # la voix voulue change pendant le chargement
            tts_module.piper_model_name = "fr_FR-siwis-medium"
            return object()

        faux_piper.PiperVoice.load.side_effect = charger_lentement
        with patch.object(tts_module, "import_piper_tts", return_value=True), \
                patch.object(tts_module, "piper_tts", faux_piper), \
                patch.object(tts_module, "telecharger_voix_piper", return_value="voix.onnx"):
            assert tts_module.load_piper_model() is None
        assert tts_module.piper_voice is None
        assert tts_module.piper_model_name == "fr_FR-siwis-medium"


class TestVolumeEdgeTts:
    @staticmethod
    def module_edge():
        module = MagicMock()

        class Communication:
            dernier = None

            def __init__(self, texte, voix, rate="+0%", volume="+0%"):
                Communication.dernier = (texte, voix, rate, volume)

            async def save(self, chemin):
                with open(chemin, "wb") as fichier:
                    fichier.write(b"mp3")

        module.Communicate = Communication
        module.communication = Communication
        return module

    def test_le_volume_n_est_pas_demande_au_service(self, tmp_path):
        module = self.module_edge()
        with patch.object(tts_module, "edge_tts", module), \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio", return_value=True) as jouer:
            tts_module._volume = 0.5
            assert tts_module.lire_texte_edge_tts("Bonjour") is True
            assert tts_module.lire_texte_edge_tts("Bonjour") is True    # cache : une seule synthèse
        assert module.communication.dernier[3] == "+0%"
        assert jouer.call_count == 2
