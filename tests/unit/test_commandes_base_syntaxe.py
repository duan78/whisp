"""Commandes de base de données dictées : la base visée est bien retrouvée quelle que soit
la tournure, et la requête s'arrête là où la base est nommée. « dans la base test » donnait
« la », « sqlite dans test » donnait « dans », et la requête repartait de « ite SELECT… »."""

import sqlite3

import pytest

import database_commands as bdd


@pytest.mark.parametrize("phrase, attendu", [
    ("exécute script sql lecture.sql sqlite dans absente", "absente"),
    ("exécute script sql lecture.sql dans la base clients", "clients"),
    ("crée table users dans la base test", "test"),
    ("crée table users sqlite dans test", "test"),
    ("crée table users base test", "test"),
    ("sauvegarde base de données clients", "clients"),
    ("sauvegarde base de données test sqlite", "test"),
    ("exécute requête sqlite SELECT * FROM users dans test", "test"),
    ("exécute requête sqlite SELECT * FROM clients base clients", "clients"),
])
def test_la_base_visee_est_retrouvee(phrase, attendu):
    assert bdd._nom_de_base(phrase) == attendu


@pytest.mark.parametrize("phrase, attendu", [
    ("exécute requête sqlite SELECT * FROM users dans test", "SELECT * FROM users"),
    ("exécute requête sqlite SELECT nom FROM clients base clients", "SELECT nom FROM clients"),
    ("exécute requête sqlite SELECT 1", "SELECT 1"),
    ("exécute requête SELECT count(*) FROM clients sqlite dans clients", "SELECT count(*) FROM clients"),
])
def test_la_requete_s_arrete_ou_la_base_commence(phrase, attendu):
    assert bdd._MOTIF_REQUETE.search(phrase).group(1).strip() == attendu


def test_une_requete_dans_une_tournure_naturelle(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with sqlite3.connect("clients.db") as connexion:
        connexion.execute("CREATE TABLE clients (nom TEXT)")
        connexion.execute("INSERT INTO clients VALUES ('Dupont')")
    reponse = bdd.executer_commande_database("exécute requête sqlite SELECT nom FROM clients dans la base clients")
    assert "Dupont" in reponse


def test_une_table_dans_une_tournure_naturelle(tmp_path, monkeypatch):
    """« crée table X » n'entrait dans la commande qu'avec le mot « sqlite » dans la phrase."""
    monkeypatch.chdir(tmp_path)
    reponse = bdd.executer_commande_database("crée table clients dans la base test")
    assert "créée" in reponse
    with sqlite3.connect("test.db") as connexion:
        assert connexion.execute("SELECT count(*) FROM clients").fetchone()[0] == 0
