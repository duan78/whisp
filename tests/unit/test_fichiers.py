"""
Commandes de fichiers : nom de fichier, ouverture d'un dossier, suppression d'un dossier
confirmée. Tout se passe dans un dossier temporaire présenté comme le dossier Documents
de l'utilisateur : rien n'est créé, ouvert ni supprimé ailleurs.
"""

import contextlib
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import file_commands as fichiers


@pytest.fixture
def documents(tmp_path):
    """Le dossier temporaire tient lieu de ~/Documents ; l'ouverture passe par un simulacre."""
    dossier = tmp_path / "Documents"
    dossier.mkdir()
    fichiers.validator.allowed_directories = [str(dossier)]
    ouverts = []
    with contextlib.ExitStack() as pile:
        pile.enter_context(patch("input_validation.os.path.expanduser",
                                 side_effect=lambda p: str(dossier) if p.startswith("~") else p))
        pile.enter_context(patch.object(fichiers, "ouvrir_chemin", side_effect=lambda c: ouverts.append(c)))
        yield dossier, ouverts


class TestNomDeFichier:
    def test_le_mot_texte_ne_fait_pas_partie_du_nom(self, documents):
        """« crée un fichier texte notes » créait « texte notes.txt »."""
        reponse = fichiers.executer_commande_fichier("crée un fichier texte notes")
        assert reponse.endswith("notes.txt' créé")
        assert [p.name for p in documents[0].iterdir()] == ["notes.txt"]

    @pytest.mark.parametrize("phrase, attendu", [
        ("crée un fichier texte nommé rapport", "rapport.txt"),
        ("crée un fichier notes", "notes.txt"),
        ("nouveau fichier texte liste de courses", "liste de courses.txt"),
    ])
    def test_formes(self, documents, phrase, attendu):
        fichiers.executer_commande_fichier(phrase)
        assert (documents[0] / attendu).exists()

    def test_les_accents_sont_gardes(self, documents):
        fichiers.executer_commande_fichier("crée un fichier texte résumé été")
        assert (documents[0] / "résumé été.txt").exists()


class TestOuvertureDeDossier:
    def test_dossier_personnel(self, documents):
        """« ouvre le dossier documents » partait pour le lancement d'une application de ce nom."""
        assert fichiers.executer_commande_fichier("ouvre le dossier documents").endswith("Documents » ouvert")
        assert documents[1] == [str(documents[0])]

    @pytest.mark.parametrize("nom", ["téléchargements", "bureau", "images"])
    def test_autres_dossiers_personnels(self, documents, nom):
        assert "ouvert" in fichiers.executer_commande_fichier(f"ouvre le dossier {nom}")
        assert documents[1] == [str(documents[0])]

    def test_dossier_existant(self, documents):
        (documents[0] / "projets").mkdir()
        assert fichiers.executer_commande_fichier("ouvre le dossier projets").endswith("projets » ouvert")
        assert documents[1] == [str(documents[0] / "projets")]

    def test_dossier_absent(self, documents):
        reponse = fichiers.executer_commande_fichier("ouvre le dossier projets")
        assert "n'existe pas" in reponse and "crée un dossier projets" in reponse
        assert documents[1] == []

    def test_hors_dossiers_autorises(self, documents):
        # Hors des dossiers personnels ET des dossiers temporaires (autorisés eux aussi)
        ailleurs = r"C:\Windows\ailleurs" if os.name == "nt" else "/usr/ailleurs"
        reponse = fichiers.executer_commande_fichier(f"ouvre le dossier {ailleurs}")
        assert "non autorisé" in reponse
        assert documents[1] == []

    def test_ouvrir_un_fichier(self, documents):
        (documents[0] / "notes.txt").write_text("bonjour", encoding="utf-8")
        assert fichiers.executer_commande_fichier("ouvre le fichier notes.txt").endswith("notes.txt' ouvert")
        assert documents[1] == [str(documents[0] / "notes.txt")]


class TestSuppressionDeDossier:
    def test_dossier_vide(self, documents):
        (documents[0] / "ancien").mkdir()
        assert "supprimé" in fichiers.executer_commande_fichier("supprime le dossier ancien")
        assert not (documents[0] / "ancien").exists()

    def test_dossier_plein_demande_confirmation(self, documents):
        """Un dossier et son contenu disparaissaient sans demande."""
        (documents[0] / "projets").mkdir()
        (documents[0] / "projets" / "notes.txt").write_text("du travail", encoding="utf-8")
        reponse = fichiers.executer_commande_fichier("supprime le dossier projets")
        assert "contient 1 élément." in reponse
        assert "confirme la suppression du dossier projets" in reponse
        assert (documents[0] / "projets" / "notes.txt").exists()

    def test_apres_confirmation(self, documents):
        (documents[0] / "projets").mkdir()
        (documents[0] / "projets" / "notes.txt").write_text("du travail", encoding="utf-8")
        assert "supprimé" in fichiers.executer_commande_fichier("confirme la suppression du dossier projets")
        assert not (documents[0] / "projets").exists()

    def test_un_dossier_principal_n_est_jamais_supprime(self, documents):
        (documents[0] / "notes.txt").write_text("tout le travail", encoding="utf-8")
        reponse = fichiers.executer_commande_fichier("confirme la suppression du dossier ~/Documents")
        assert "dossiers principaux" in reponse
        assert (documents[0] / "notes.txt").exists()

    def test_dossier_absent(self, documents):
        assert "n'existe pas" in fichiers.executer_commande_fichier("supprime le dossier projets")
