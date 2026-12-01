"""Mise en forme du texte dicté : les mots de ponctuation ne comptent que comme mots entiers,
les adresses et les mots courants restent intacts, et les segments dictés sont toujours
séparés par une espace (« bonjourcomment ça va »)."""

from unittest.mock import patch

import pytest

import dictation_mode
from dictation_mode import declencheur_dictation, traiter_dictee
from text_processing import ameliorer_formatage


@pytest.mark.parametrize("dicte, attendu", [
    ("il n'est plus là", "Il n'est plus là"),
    ("quel âge as-tu point d'interrogation", "Quel âge as-tu?"),
    ("c'est fini point", "C'est fini."),
    ("va sur example point org", "Va sur example.org"),
    ("www point example point org", "www.example.org"),
    ("www.example.org", "www.example.org"),
    ("le point de vue", "Le point de vue"),
    ("deux points de vue", "Deux points de vue"),
    ("2 plus 2 égal 4", "2 + 2 = 4"),
    ("il a dit ouvre guillemets bonjour ferme guillemets", "Il a dit « bonjour »"),
    ("dupont arobase exemple point com", "dupont@exemple.com"),
    ("bonjour virgule comment ça va", "Bonjour, comment ça va"),
    ("rendez tiret vous", "Rendez-vous"),
    ("point point point", "..."),
    ("tiret du bas", "_"),
    ("il est parti point puis il est revenu", "Il est parti. Puis il est revenu"),
    ("version 2 point 3", "Version 2.3"),
    ("cinquante pourcentage", "Cinquante%"),
])
def test_mots_de_ponctuation(dicte, attendu):
    assert ameliorer_formatage(dicte) == attendu


@pytest.fixture
def dictee():
    from config import set_dictation_mode
    set_dictation_mode(False)
    set_dictation_mode(True, "")
    yield
    set_dictation_mode(False)


def texte_dicte():
    from config import get_dictated_text
    return get_dictated_text()


def test_les_segments_sont_toujours_separes(dictee):
    for segment in ("bonjour", "comment ça va"):
        traiter_dictee(segment)
    assert texte_dicte() == "bonjour comment ça va"


@pytest.mark.parametrize("segments, attendu", [
    (("c'est un", "uniquement"), "c'est un uniquement"),
    (("je pense que", "question de goût"), "je pense que question de goût"),
    (("l'", "avion"), "l'avion"),
    (("rendez-", "vous"), "rendez-vous"),
    (("bonjour", ", comment ça va"), "bonjour, comment ça va"),
])
def test_jonction_des_segments(dictee, segments, attendu):
    for segment in segments:
        traiter_dictee(segment)
    assert texte_dicte() == attendu


def test_texte_dit_avec_la_fin_de_dictee(dictee):
    """« bonjour fin de dictée » jetait « bonjour » : seul le texte accumulé était écrit."""
    traiter_dictee("bonsoir")
    with patch.object(dictation_mode, "ecrire_texte_avec_accents") as ecrire:
        reponse = traiter_dictee("bonjour fin de dictée")
    assert "Mode dictée terminé" in reponse
    assert ecrire.call_args.args[0] == "Bonsoir bonjour"


def test_merci_est_dicte(dictee):
    traiter_dictee("merci")
    assert texte_dicte() == "merci"


@pytest.mark.parametrize("phrase", ["tape espace", "taper espace", "tape échap", "tape entrée", "tape une adresse",
                                    "tape tabulation"])
def test_tape_une_touche_ne_demarre_pas_une_dictee(phrase):
    assert declencheur_dictation(phrase) is None


@pytest.mark.parametrize("phrase, initial", [("tape bonjour", "bonjour"), ("écris bonjour", "bonjour"),
                                             ("écris s'il te plaît bonjour", "bonjour"), ("note que c'est fait", "c'est fait")])
def test_dictee_avec_texte_initial(phrase, initial):
    assert declencheur_dictation(phrase) == initial
