"""Préférences de l'interface : une préférence supprimée disparaît, les réglages internes ne
passent pas par le tableau général."""

import pytest

import web_interface
from config import get_all_preferences, save_preference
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
