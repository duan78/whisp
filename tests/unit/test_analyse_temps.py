"""Analyse des expressions de temps en français : durées, heures, dates, moments."""

import datetime

import pytest

import analyse_temps as at

# Un lundi après-midi
MAINTENANT = datetime.datetime(2026, 11, 30, 14, 22, 0)


@pytest.mark.parametrize("phrase, attendu", [
    ("5 minutes", datetime.timedelta(minutes=5)),
    ("cinq minutes", datetime.timedelta(minutes=5)),
    ("une minute", datetime.timedelta(minutes=1)),
    ("30 secondes", datetime.timedelta(seconds=30)),
    ("trente secondes", datetime.timedelta(seconds=30)),
    ("90 minutes", datetime.timedelta(minutes=90)),
    ("une heure et demie", datetime.timedelta(minutes=90)),
    ("une heure et quart", datetime.timedelta(minutes=75)),
    ("1h30", datetime.timedelta(minutes=90)),
    ("2h05", datetime.timedelta(minutes=125)),
    ("2 h 30", datetime.timedelta(minutes=150)),
    ("deux heures trente", datetime.timedelta(minutes=150)),
    ("demi-heure", datetime.timedelta(minutes=30)),
    ("une demi-heure", datetime.timedelta(minutes=30)),
    ("un quart d'heure", datetime.timedelta(minutes=15)),
    ("trois quarts d'heure", datetime.timedelta(minutes=45)),
    ("3 jours", datetime.timedelta(days=3)),
    ("2 semaines", datetime.timedelta(days=14)),
    ("vingt-cinq minutes", datetime.timedelta(minutes=25)),
    ("soixante-dix minutes", datetime.timedelta(minutes=70)),
    ("1 heure 30 minutes", datetime.timedelta(minutes=90)),
    ("dans 20 minutes", datetime.timedelta(minutes=20)),
])
def test_durees(phrase, attendu):
    duree, debut, fin = at.parse_duree(phrase)
    assert duree == attendu, phrase
    assert at.parse_duree(phrase[debut:fin])[0] == attendu     # l'extrait est bien l'expression


@pytest.mark.parametrize("phrase", ["pas de durée ici", "dans la soirée", "3 pommes", "une maison"])
def test_pas_de_duree(phrase):
    assert at.parse_duree(phrase) == (None, None, None)


def test_description_de_duree():
    assert at.decrire_duree(datetime.timedelta(minutes=30)) == "30 minutes"
    assert at.decrire_duree(datetime.timedelta(hours=1, minutes=30)) == "1 heure 30 minutes"
    assert at.decrire_duree(datetime.timedelta(days=2, hours=3)) == "2 jours 3 heures"
    assert at.decrire_duree(datetime.timedelta(seconds=45)) == "45 secondes"


@pytest.mark.parametrize("phrase, moment, libelle", [
    ("dans 20 minutes", MAINTENANT + datetime.timedelta(minutes=20), "dans 20 minutes (à 14 h 42)"),
    ("dans une heure et demie", MAINTENANT + datetime.timedelta(minutes=90), "dans 1 heure 30 minutes (à 15 h 52)"),
    ("dans 3 jours", datetime.datetime(2026, 12, 3, 14, 22), "dans 3 jours (le 3 décembre à 14 h 22)"),
    ("à 15h", datetime.datetime(2026, 11, 30, 15, 0), "à 15 h 00"),
    ("à 15h30", datetime.datetime(2026, 11, 30, 15, 30), "à 15 h 30"),
    ("à 9 h 45", datetime.datetime(2026, 12, 1, 9, 45), "demain à 9 h 45"),     # heure passée : demain
    ("à 18:20", datetime.datetime(2026, 11, 30, 18, 20), "à 18 h 20"),
    ("à midi", datetime.datetime(2026, 12, 1, 12, 0), "demain à 12 h 00"),
    ("à midi et demi", datetime.datetime(2026, 12, 1, 12, 30), "demain à 12 h 30"),
    ("demain à 9h", datetime.datetime(2026, 12, 1, 9, 0), "demain à 9 h 00"),
    ("demain", datetime.datetime(2026, 12, 1, 12, 0), "demain à 12 h 00"),
    ("aujourd'hui à 18h", datetime.datetime(2026, 11, 30, 18, 0), "à 18 h 00"),
    ("après-demain à 8h", datetime.datetime(2026, 12, 2, 8, 0), "le 2 décembre à 8 h 00"),
    ("le 12 mars", datetime.datetime(2027, 3, 12, 12, 0), "le 12 mars 2027 à 12 h 00"),
    ("le 12 mars à 18h", datetime.datetime(2027, 3, 12, 18, 0), "le 12 mars 2027 à 18 h 00"),
    ("le 25 décembre 2026", datetime.datetime(2026, 12, 25, 12, 0), "le 25 décembre à 12 h 00"),
    ("le 25 decembre", datetime.datetime(2026, 12, 25, 12, 0), "le 25 décembre à 12 h 00"),
    ("lundi à 8h", datetime.datetime(2026, 12, 7, 8, 0), "le 7 décembre à 8 h 00"),   # un lundi, 8 h passées
    ("lundi", datetime.datetime(2026, 12, 7, 12, 0), "le 7 décembre à 12 h 00"),
    ("mardi à 9h", datetime.datetime(2026, 12, 1, 9, 0), "demain à 9 h 00"),
    ("samedi", datetime.datetime(2026, 12, 5, 12, 0), "le 5 décembre à 12 h 00"),
])
def test_moments(phrase, moment, libelle):
    assert at.parse_moment(phrase, MAINTENANT) == (moment, 0, len(phrase), libelle)


@pytest.mark.parametrize("phrase", ["dans la soirée de partir", "à 25h", "sans moment", "peu importe"])
def test_pas_de_moment(phrase):
    assert at.parse_moment(phrase, MAINTENANT) == (None, None, None, None)


def test_moment_passe():
    moment, _, _, libelle = at.parse_moment("aujourd'hui à 8h", MAINTENANT)
    assert moment is None and libelle == "ce moment est passé"


def test_date_inexistante():
    moment, _, _, libelle = at.parse_moment("le 30 février", MAINTENANT)
    assert moment is None and libelle == "cette date n'existe pas"


def test_position_du_moment_dans_une_phrase():
    """Les positions délimitent l'expression : la commande en tire la description."""
    phrase = "de prendre le médicament dans 30 minutes"
    moment, debut, fin, _ = at.parse_moment(phrase, MAINTENANT)
    assert phrase[debut:fin] == "dans 30 minutes"
    assert (phrase[:debut], phrase[fin:]) == ("de prendre le médicament ", "")


def test_description_d_un_moment():
    assert at.decrire_moment(datetime.datetime(2026, 11, 30, 15, 30), MAINTENANT) == "à 15 h 30"
    assert at.decrire_moment(datetime.datetime(2026, 12, 1, 9, 0), MAINTENANT) == "demain à 9 h 00"
    assert at.decrire_moment(datetime.datetime(2027, 1, 2, 18, 5), MAINTENANT) == "le 2 janvier 2027 à 18 h 05"
