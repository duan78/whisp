"""Nombres en lettres dans les durées : 80 à 99 manquaient (« quatre-vingt-dix minutes »
valait 30 minutes, « quatre-vingts minutes » 20 secondes) et « vingt-dix » valait 30."""

import datetime

import pytest

import analyse_temps as at


@pytest.mark.parametrize("phrase, minutes", [
    ("vingt et une minutes", 21),
    ("vingt-cinq minutes", 25),
    ("soixante-dix minutes", 70),
    ("soixante et onze minutes", 71),
    ("soixante-quinze minutes", 75),
    ("soixante-dix-neuf minutes", 79),
    ("quatre-vingts minutes", 80),
    ("quatre-vingt minutes", 80),
    ("quatre vingt minutes", 80),
    ("quatre-vingt-un minutes", 81),
    ("quatre vingt une minutes", 81),
    ("quatre-vingt-dix minutes", 90),
    ("quatre vingt dix minutes", 90),
    ("quatre-vingt-onze minutes", 91),
    ("quatre-vingt-quinze minutes", 95),
    ("quatre-vingt-dix-neuf minutes", 99),
    ("cent minutes", 100),
    ("cent vingt minutes", 120),
    ("cent quatre-vingt-dix-neuf minutes", 199),
    ("deux cents minutes", 200),
])
def test_duree_en_lettres(phrase, minutes):
    assert at.parse_duree(phrase)[0] == datetime.timedelta(minutes=minutes)


def test_mille():
    assert at.parse_duree("deux mille secondes")[0] == datetime.timedelta(seconds=2000)


def test_les_nombres_en_lettres_couvrent_les_dizaines_et_les_centaines():
    """Chaque nombre de 1 à 199 se lit, sous sa forme canonique."""
    for n in range(1, 200):
        assert at._vers_nombre(at._en_lettres(n)) == n, n
