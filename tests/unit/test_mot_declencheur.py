"""Mot déclencheur : les petits mots autour ne sont retirés que comme mots entiers.

Sans frontière, « moins fort », « monte le volume », « disque dur » ou « bonne nuit »
perdaient leur première syllabe (« ns fort », « nte le volume », « que dur », « ne nuit »).
"""

import pytest

import mot_declencheur as md


@pytest.mark.parametrize("phrase, reste", [
    ("Whisp, moins fort", "moins fort"),
    ("Whisp, monte le volume", "monte le volume"),
    ("Whisp, disque dur", "disque dur"),
    ("Whisp, dispose les fenêtres", "dispose les fenêtres"),
    ("Whisp, bonne nuit", "bonne nuit"),
    ("Whisp, mets le volume à 50", "mets le volume à 50"),
    ("Whisp, ouvre le bloc-notes", "ouvre le bloc-notes"),
    ("Salut Whisp, quelle heure est-il", "quelle heure est-il"),
    ("Whisp, s'il te plaît ouvre chrome", "ouvre chrome"),
    ("Whisp, ok ouvre chrome", "ouvre chrome"),
    ("Whisp, dis-moi quelle heure il est", "quelle heure il est"),
    ("Dis Whisp, ouvre chrome", "ouvre chrome"),
    ("Whisp, ben ouvre chrome", "ouvre chrome"),
    ("Whisp", ""),
    ("Hey Whisp", ""),
])
def test_petits_mots_retires_comme_mots_entiers(phrase, reste):
    assert md.extraire(phrase, "whisp") == (True, reste)


@pytest.mark.parametrize("phrase", ["moins fort", "ouvre chrome", "bonjour"])
def test_sans_mot_declencheur(phrase):
    assert md.extraire(phrase, "whisp") == (False, "")


def test_les_variantes_sont_reconnues_quelle_que_soit_la_casse_du_mot():
    for mot in ("whisp", "Whisp", "WHISP"):
        assert md.extraire("houisse, ouvre chrome", mot) == (True, "ouvre chrome")


def test_mot_declencheur_en_plusieurs_mots():
    assert md.extraire("Salut mon assistant, ouvre chrome", "mon assistant") == (True, "ouvre chrome")
    assert md.extraire("assistant, ouvre chrome", "mon assistant") == (False, "")


def test_reglages_gardes_en_memoire():
    """Sans cache, chaque phrase ambiante ouvrait SQLite quatre fois (est_actif puis extraire)."""
    from unittest.mock import patch
    prefs = {"mot_declencheur_actif": True, "mot_declencheur": "whisp"}
    md.invalider_reglages()
    try:
        with patch("config.get_preference", side_effect=lambda cle, defaut=None: prefs.get(cle, defaut)) as lire, \
             patch("config.save_preference", side_effect=lambda cle, v: prefs.__setitem__(cle, v)):
            assert md.est_actif() is True
            assert md.extraire("bonjour tout le monde") == (False, "")
            assert md.est_actif() is True
            assert md.extraire("whisp quelle heure") == (True, "quelle heure")
            # Une seule lecture des deux clés pour toute la série
            assert lire.call_count == 2

            # definir() met le cache à jour aussitôt, sans relire la base
            assert md.definir(actif=True, mot="jarvis") == (True, "jarvis")
            assert md.extraire("jarvis ouvre chrome") == (True, "ouvre chrome")
            assert lire.call_count == 2

            # invalider_reglages() fait relire la base au prochain appel
            prefs["mot_declencheur"] = "echo"
            md.invalider_reglages()
            assert md.reglages() == (True, "echo")
            assert lire.call_count == 4
    finally:
        md.invalider_reglages()
