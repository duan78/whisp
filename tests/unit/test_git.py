"""Commandes git dictées : un chemin (« git add main.py », « git add . ») n'est pas un nom de
branche, une révision peut contenir un point (« v1.0 »), et le verbe de création ne fait pas
partie du nom de la branche."""

from unittest.mock import patch

import pytest

import git_commands as git


def lance(phrase, reussite=(True, "")):
    with patch.object(git, "dossier_projet", return_value="C:/projet"), \
            patch.object(git, "_git", return_value=reussite) as appel:
        reponse = git.executer_commande_git(phrase)
    return reponse, appel


@pytest.mark.parametrize("phrase, arguments", [
    ("git add main.py", ("add", "--", "main.py")),
    ("git add .", ("add", "--", ".")),
    ("git add src/core/x.py", ("add", "--", "src/core/x.py")),
    ("git add install.py", ("add", "--", "install.py")),
    ("git add tout", ("add", "-A")),
    ("git add --all", ("add", "-A")),
])
def test_ajout(phrase, arguments):
    reponse, appel = lance(phrase)
    appel.assert_called_once_with(*arguments)
    assert "ajouté" in reponse or "ajoutés" in reponse


@pytest.mark.parametrize("phrase", [
    "git add ../x", "git add C:/x", "git add /etc/x", "git add -A",
    "git add \\Users\\x", "git add C:fichier.py",
])
def test_ajout_refuse_hors_projet_ou_option(phrase):
    reponse, appel = lance(phrase)
    appel.assert_not_called()
    assert "invalide" in reponse


@pytest.mark.parametrize("phrase, arguments", [
    ("git checkout v1.0", ("checkout", "v1.0")),
    ("git basculer vers release/2.3", ("checkout", "release/2.3")),
    ("git checkout feature/x", ("checkout", "feature/x")),
    ("git merge develop", ("merge", "--no-edit", "develop")),
    ("git branch crée fonctionnalité-x", ("branch", "fonctionnalité-x")),
    ("git branch nouvelle branche-test", ("branch", "branche-test")),
    ("git branch nommée connexion", ("branch", "connexion")),
])
def test_branches_et_revisions(phrase, arguments):
    _, appel = lance(phrase)
    appel.assert_called_once_with(*arguments)


@pytest.mark.parametrize("nom, valide", [
    ("main", True), ("v1.0", True), ("release/2.3", True), ("feature/connexion", True),
    ("a..b", False), ("--force", False), ("x y", False), ("a//b", False), ("a/", False), ("/a", False),
])
def test_validation_des_noms(nom, valide):
    assert git.validate_branch_name(nom) is valide
