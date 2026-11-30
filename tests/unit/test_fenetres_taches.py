"""
Commandes de fenêtres, mode concentration, tâches. Touches, clics et lancements sont
simulés (et neutralisés de toute façon par le filet de sécurité de conftest).
"""

import contextlib
from unittest.mock import patch

import pytest

import productivity_commands as productivite
import project_management_commands as projets
import window.commands as fenetres


@pytest.fixture
def bureau():
    """Touches simulées, aucune application ouverte, aucun lancement. Les raccourcis sont
    ceux de Windows : la CI tourne aussi sous Ubuntu, où ils ne sont pas envoyés."""
    with contextlib.ExitStack() as pile:
        touches = pile.enter_context(patch.object(fenetres.pyautogui, "hotkey"))
        pile.enter_context(patch.object(fenetres.pyautogui, "press"))
        pile.enter_context(patch.object(fenetres, "get_os_type", return_value="windows"))
        pile.enter_context(patch.object(fenetres, "obtenir_fenetres_ouvertes", return_value=[]))
        ouvertes = pile.enter_context(patch.object(fenetres, "obtenir_applications_ouvertes", return_value=[]))
        basculer = pile.enter_context(patch.object(fenetres, "basculer_vers_fenetre", return_value=False))
        yield {"touches": touches, "ouvertes": ouvertes, "basculer": basculer}


class TestFenetresAvantNavigation:
    """Ces commandes commencent par un verbe d'ouverture (« affiche », « montre »…) : le
    bloc de navigation les prenait pour le lancement d'une application de ce nom."""

    @pytest.mark.parametrize("phrase, touches", [
        ("affiche le bureau", ("win", "d")),
        ("montre le bureau", ("win", "d")),
        ("affiche toutes les fenêtres", ("win", "tab")),
        ("bureau suivant", ("win", "ctrl", "right")),
        ("bureau précédent", ("win", "ctrl", "left")),
        ("nouveau bureau", ("win", "ctrl", "d")),
        ("ferme le bureau", ("win", "ctrl", "f4")),
        ("verrouille l'écran", ("win", "l")),
    ])
    def test_touches_sans_lancement(self, bureau, phrase, touches):
        fenetres.executer_commande_fenetre(phrase)
        assert touches in [appel.args for appel in bureau["touches"].call_args_list]
        bureau["basculer"].assert_not_called()

    def test_montre_les_applications_ouvertes(self, bureau):
        bureau["ouvertes"].return_value = ["chrome.exe"]
        resultat = fenetres.executer_commande_fenetre("montre les applications ouvertes")
        assert "chrome.exe" in resultat
        bureau["basculer"].assert_not_called()


class TestNavigation:
    def test_ouvre_une_application_fermee(self, bureau):
        """« ouvre X » autorise le lancement."""
        fenetres.executer_commande_fenetre("ouvre le bloc-notes")
        bureau["basculer"].assert_called_once_with("bloc-notes", lancer=True)

    def test_va_vers_une_application_fermee(self, bureau):
        """« va sur X » ne lance rien : l'application est signalée introuvable."""
        resultat = fenetres.executer_commande_fenetre("va sur le bloc-notes")
        assert "introuvable" in resultat
        bureau["basculer"].assert_not_called()      # un verbe de bascule ne lance rien

    def test_active_une_application_ouverte(self, bureau):
        bureau["ouvertes"].return_value = ["chrome.exe"]
        bureau["basculer"].return_value = True
        assert fenetres.executer_commande_fenetre("ouvre chrome") == "Navigation vers chrome.exe réussie"
        assert all(appel.kwargs.get("lancer") is False for appel in bureau["basculer"].call_args_list)

    def test_ouvre_un_site_connu(self, bureau):
        """« ouvre github » : le nom du site se saisissait dans la recherche Windows, puis Entrée."""
        with patch.object(fenetres.webbrowser, "open") as ouvrir:
            assert fenetres.executer_commande_fenetre("ouvre github") == "Ouverture de github"
        ouvrir.assert_called_once_with("https://github.com")
        bureau["basculer"].assert_not_called()

    def test_une_application_dont_le_nom_est_aussi_un_site(self, bureau):
        """« teams » est aussi un site connu : c'est l'application qui est lancée."""
        fenetres.executer_commande_fenetre("ouvre teams")
        bureau["basculer"].assert_called_once_with("teams", lancer=True)

    def test_phrase_sans_rapport(self, bureau):
        assert fenetres.executer_commande_fenetre("quelle heure est-il") is None
        bureau["basculer"].assert_not_called()


class TestModeConcentration:
    def test_la_phrase_conseillee_fonctionne(self):
        """L'assistant conseille « confirme mode concentration » : elle ne correspondait à rien."""
        with patch.object(productivite.subprocess, "run", return_value=type("R", (), {"returncode": 0})()) as run:
            resultat = productivite.executer_commande_productivite("confirme mode concentration")
        assert resultat.startswith("Mode concentration activé")
        assert run.call_count == 6            # une demande de fermeture par application

    def test_demande_confirmation(self):
        with patch.object(productivite.subprocess, "run") as run:
            resultat = productivite.executer_commande_productivite("active le mode concentration")
        assert "confirme mode concentration" in resultat
        run.assert_not_called()


class TestTachesAvecArticle:
    @pytest.fixture
    def taches(self):
        contenu = {"tasks": []}

        def sauver(donnees):
            contenu["tasks"] = donnees["tasks"]
        with patch.object(projets, "load_tasks", side_effect=lambda: {"tasks": list(contenu["tasks"])}), \
                patch.object(projets, "save_tasks", side_effect=sauver):
            yield contenu

    def test_ajout(self, taches):
        assert projets.executer_commande_projet("ajoute une tâche préparer le café") == "Tâche ajoutée : préparer le café"
        assert projets.executer_commande_projet("créer une tâche acheter du pain") == "Tâche ajoutée : acheter du pain"
        assert projets.executer_commande_projet("nouvelle tâche ranger") == "Tâche ajoutée : ranger"
        assert [t["description"] for t in taches["tasks"]] == ["préparer le café", "acheter du pain", "ranger"]

    def test_liste(self, taches):
        assert projets.executer_commande_projet("liste les tâches") == "Aucune tâche enregistrée"
        projets.executer_commande_projet("ajoute une tâche ranger")
        assert projets.executer_commande_projet("quelles sont mes tâches") == "Liste des tâches :\n□ 1. ranger"

    def test_terminee_et_supprimee(self, taches):
        projets.executer_commande_projet("ajoute une tâche ranger")
        assert projets.executer_commande_projet("termine la tâche 1") == "Tâche 1 marquée comme terminée : ranger"
        assert projets.executer_commande_projet("supprime la tâche 1") == "Tâche 1 supprimée : ranger"
        assert taches["tasks"] == []
