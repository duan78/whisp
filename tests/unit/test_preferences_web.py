"""Préférences de l'interface : une préférence supprimée disparaît, les réglages internes ne
passent pas par le tableau général."""

import pytest

import web_interface
from config import save_preference
from database_manager import delete_user_preference, load_user_preferences

client = web_interface.app.test_client()


@pytest.fixture(autouse=True)
def preferences_d_essai(monkeypatch):
    # Toutes les fonctions ci-dessus lisent la base des essais (redirigée par conftest)
    yield
    for cle in ("une_preference_de_test", "stt_setting_pause_threshold", "stt_engine_confirme", "a_supprimer"):
        delete_user_preference(cle)


def test_une_preference_supprimee_disparait():
    save_preference("a_supprimer", "une valeur")
    assert load_user_preferences().get("a_supprimer") is not None
    reponse = client.post("/set_preference", json={"key": "a_supprimer", "value": None})
    assert reponse.get_json()["success"] is True
    assert "a_supprimer" not in load_user_preferences()


def test_une_preference_est_definie():
    reponse = client.post("/set_preference", json={"key": "une_preference_de_test", "value": "x"})
    assert reponse.get_json()["value"] == "x"
    assert load_user_preferences().get("une_preference_de_test") == "x"


def test_les_reglages_internes_ne_passent_pas_par_le_tableau_general():
    save_preference("stt_setting_pause_threshold", 0.8)
    save_preference("stt_engine_confirme", True)
    save_preference("une_preference_de_test", "visible")
    affichees = client.get("/get_preferences").get_json()["preferences"]
    assert "une_preference_de_test" in affichees
    assert not [cle for cle in affichees if cle.startswith("stt_setting_") or cle == "stt_engine_confirme"]
    # Et elles refusent toute modification par cette voie
    reponse = client.post("/set_preference", json={"key": "stt_setting_pause_threshold", "value": None})
    assert reponse.get_json()["success"] is False
    assert load_user_preferences().get("stt_setting_pause_threshold") == 0.8


def test_set_preference_invalide_le_cache_du_mot_declencheur():
    import mot_declencheur
    mot_declencheur.invalider_reglages()
    try:
        client.post("/set_preference", json={"key": "mot_declencheur", "value": "jarvis"})
        assert mot_declencheur.reglages()[1] == "jarvis"
        client.post("/set_preference", json={"key": "mot_declencheur", "value": None})
        assert mot_declencheur.reglages()[1] == mot_declencheur.MOT_PAR_DEFAUT
    finally:
        delete_user_preference("mot_declencheur")
        mot_declencheur.invalider_reglages()


class TestValidateursEntrees:
    """Les validateurs de InputValidator suivent les moteurs réels et le français."""

    def test_moteurs_stt_alignes_avec_l_interface(self):
        from input_validation import InputValidator, ValidationError
        for moteur in web_interface.MOTEURS_STT:
            assert InputValidator.validate_stt_engine(moteur) == moteur
        with pytest.raises(ValidationError):
            InputValidator.validate_stt_engine("nemo")

    def test_moteurs_tts_alignes_avec_tts_module(self):
        import tts_module
        from input_validation import InputValidator, ValidationError
        for moteur in tts_module.MOTEURS_TTS:
            assert InputValidator.validate_tts_engine(moteur) == moteur
        with pytest.raises(ValidationError):
            InputValidator.validate_tts_engine("moteur_inconnu")

    def test_alias_francais_avec_accents_et_apostrophe(self):
        from input_validation import InputValidator, ValidationError
        valide = InputValidator.validate_alias({"alias": "verrouille l'écran", "command": "verrouiller"})
        assert valide["alias"] == "verrouille l'écran"
        assert InputValidator.validate_alias({"alias": "défile vers le haut", "command": "scroll_up"})["alias"] == \
            "défile vers le haut"
        with pytest.raises(ValidationError):
            InputValidator.validate_alias({"alias": "test;rm -rf /", "command": "copy"})
