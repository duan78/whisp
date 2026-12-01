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
