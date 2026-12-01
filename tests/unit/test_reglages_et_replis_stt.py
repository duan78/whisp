"""Réglages de la reconnaissance : sauvegarde sans corrompre les valeurs en mémoire, bornes
vérifiées côté serveur, valeurs illisibles tolérées ; et fin des bascules silencieuses vers la
reconnaissance Google ou d'un téléchargement de 1,2 Go non demandé."""

from unittest.mock import patch

import pytest

import speech_recognition_module as srm
from database_manager import save_stt_settings


@pytest.fixture(autouse=True)
def reglages_reinitialises():
    srm.stt_settings.clear()
    srm.stt_settings.update(srm.DEFAULT_STT_SETTINGS)
    yield
    srm.stt_settings.clear()
    srm.stt_settings.update(srm.DEFAULT_STT_SETTINGS)


class TestReglages:
    def test_la_sauvegarde_ne_modifie_pas_les_valeurs_en_memoire(self):
        """Le dictionnaire était réécrit en place : « record_samples » valait ensuite la
        chaîne « false », qui est vraie, et les seuils des chaînes faisaient échouer le moteur."""
        reglages = {"pause_threshold": 0.8, "record_samples": False, "energy_threshold": 150}
        assert save_stt_settings(reglages) is True
        assert reglages == {"pause_threshold": 0.8, "record_samples": False, "energy_threshold": 150}

    def test_les_reglages_sont_relus_avec_leur_type(self):
        save_stt_settings({"pause_threshold": 0.8, "record_samples": True, "energy_threshold": 150})
        assert srm.load_stt_settings() is True
        assert srm.stt_settings["pause_threshold"] == 0.8
        assert srm.stt_settings["record_samples"] is True
        assert srm.stt_settings["energy_threshold"] == 150

    def test_une_valeur_illisible_laisse_le_defaut(self):
        """Une préférence supprimée (valeur nulle) faisait ignorer tous les réglages."""
        with patch("database_manager.load_stt_settings",
                   return_value={"pause_threshold": None, "energy_threshold": 300, "inconnu": "x"}):
            assert srm.load_stt_settings() is True
        assert srm.stt_settings["pause_threshold"] == srm.DEFAULT_STT_SETTINGS["pause_threshold"]
        assert srm.stt_settings["energy_threshold"] == 300

    @pytest.mark.parametrize("cle, valeur", [
        ("pause_threshold", -1), ("pause_threshold", "abc"), ("phrase_timeout", 0),
        ("energy_threshold", 10 ** 9), ("vosk_silence_chunks", 0), ("reglage_invente", 1), (None, 1),
    ])
    def test_une_valeur_hors_bornes_est_refusee(self, cle, valeur):
        assert srm.update_stt_setting(cle, valeur) is False
        assert srm.stt_settings == srm.DEFAULT_STT_SETTINGS

    def test_une_valeur_admise_est_appliquee(self):
        assert srm.update_stt_setting("pause_threshold", "2.5") is True
        assert srm.stt_settings["pause_threshold"] == 2.5
        assert srm.update_stt_setting("record_samples", "false") is True
        assert srm.stt_settings["record_samples"] is False


class TestReplisVersGoogle:
    def test_sans_choix_explicite_la_reconnaissance_google_ne_demarre_pas(self):
        """Une quarantaine de replis de ce module basculaient vers Google : l'audio partait en
        clair, sans que l'utilisateur ait jamais choisi ce moteur."""
        with patch.object(srm, "_choix_du_moteur_confirme", return_value=False):
            assert srm.setup_speechrecognition() == (None, None, None)

    def test_un_repli_ne_reecrit_pas_le_moteur_enregistre(self):
        with patch.object(srm, "_choix_du_moteur_confirme", return_value=False), \
                patch.object(srm, "_set_stt_engine_config") as enregistrer:
            assert srm.set_stt_engine("speechrecognition") is False
        enregistrer.assert_not_called()

    def test_un_choix_explicite_est_transmis(self):
        with patch.object(srm, "_choix_du_moteur_confirme", return_value=True), \
                patch.object(srm, "_set_stt_engine_config", return_value=True) as enregistrer:
            assert srm.set_stt_engine("speechrecognition") is True
        enregistrer.assert_called_once_with("speechrecognition")

    def test_les_autres_moteurs_sont_toujours_transmis(self):
        with patch.object(srm, "_choix_du_moteur_confirme", return_value=False), \
                patch.object(srm, "_set_stt_engine_config", return_value=True) as enregistrer:
            assert srm.set_stt_engine("whisper_ct2") is True
        enregistrer.assert_called_once_with("whisper_ct2")


class TestTelechargement:
    def test_le_modele_vosk_ne_se_telecharge_pas_tout_seul(self, tmp_path, monkeypatch):
        """1,2 Go partaient seuls au démarrage, sans contrôle d'intégrité."""
        monkeypatch.setattr(srm, "VOSK_MODEL_PATH", str(tmp_path / "vosk-model-absent"))
        monkeypatch.delenv("WHISP_TELECHARGER_MODELES", raising=False)
        with patch.object(srm, "vosk_model", None), patch("shutil.copyfileobj") as copier:
            assert srm.setup_vosk_model() is False
        copier.assert_not_called()
        assert not list(tmp_path.iterdir()) or all(p.is_dir() for p in tmp_path.iterdir())
