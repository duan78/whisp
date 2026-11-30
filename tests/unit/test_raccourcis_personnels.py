"""
Raccourcis personnels : gestion à la voix, type « commande » (une phrase Whisp rejouée),
exécution par nom, suppression, liste. La base est simulée : aucun raccourci n'est écrit
dans celle de l'utilisateur, aucun texte n'est saisi, rien n'est ouvert.
"""

import contextlib
from unittest.mock import MagicMock, patch

import pytest

import shortcuts_database as raccourcis

EXEMPLES = "Exemples"


@pytest.fixture
def base():
    """Base de raccourcis en mémoire, présentée comme le code la cherche (database_manager)."""
    contenu = {}
    identifiant = {"valeur": 0}

    def sauver(name, voice_command, action_type, action_data):
        if any(s["voice_command"] == voice_command.lower() for s in contenu.values()):
            return None
        identifiant["valeur"] += 1
        contenu[identifiant["valeur"]] = {
            "id": identifiant["valeur"], "name": name, "voice_command": voice_command.lower(),
            "action_type": action_type, "action_data": action_data}
        return identifiant["valeur"]

    def par_commande(voice_command):
        return next((dict(s) for s in contenu.values() if s["voice_command"] == voice_command.lower()), None)

    def mettre_a_jour(shortcut_id, name=None, voice_command=None, action_type=None, action_data=None):
        existant = contenu.get(shortcut_id)
        if existant is None:
            return False
        for cle, valeur in (("name", name), ("voice_command", voice_command),
                            ("action_type", action_type), ("action_data", action_data)):
            if valeur is not None:
                existant[cle] = valeur.lower() if cle == "voice_command" else valeur
        return True

    with contextlib.ExitStack() as pile:
        pile.enter_context(patch("database_manager.save_custom_shortcut", side_effect=sauver))
        pile.enter_context(patch("database_manager.get_custom_shortcut_by_command", side_effect=par_commande))
        pile.enter_context(patch("database_manager.get_custom_shortcuts",
                                side_effect=lambda action_type=None: [dict(s) for s in contenu.values()]))
        pile.enter_context(patch("database_manager.update_custom_shortcut", side_effect=mettre_a_jour))
        pile.enter_context(patch("database_manager.update_custom_shortcut_usage"))
        pile.enter_context(patch("database_manager.delete_custom_shortcut", side_effect=lambda i: contenu.pop(i, None) is not None))
        yield contenu


class TestCreation:
    def test_une_commande_whisp(self, base):
        """« crée un raccourci mail pour ouvre gmail » ouvrait Gmail au lieu de créer le raccourci."""
        reponse = raccourcis.executer_commande_raccourci("crée un raccourci mail pour ouvre gmail")
        assert reponse == ("Raccourci « mail » créé : la commande « ouvre gmail ». Dites « mail » pour l'utiliser.")
        assert (base[1]["action_type"], base[1]["action_data"]) == ("command", "ouvre gmail")
        assert base[1]["voice_command"] == "mail"

    @pytest.mark.parametrize("phrase, type_action, donnees", [
        ("crée un raccourci signature pour le texte Cordialement, Léa", "text", "Cordialement, Léa"),
        ("crée un raccourci git pour le site github", "url", "https://github.com"),
        ("crée un raccourci doc pour le site exemple.com/page", "url", "https://exemple.com/page"),
        ("crée un raccourci recherche pour les touches ctrl majuscule f", "keyboard", "ctrl+shift+f"),
        ("crée un raccourci colle pour les touches ctrl plus v", "keyboard", "ctrl+v"),
        ("crée un raccourci tableur pour l'application excel", "command", "ouvre excel"),
        ("nouveau raccourci statut pour git status", "command", "git status"),
    ])
    def test_formes(self, base, phrase, type_action, donnees):
        assert raccourcis.executer_commande_raccourci(phrase) is not None
        assert (base[1]["action_type"], base[1]["action_data"]) == (type_action, donnees)

    @pytest.mark.parametrize("phrase, erreur", [
        ("crée un raccourci doc pour le site inconnu", "site inconnu"),
        ("crée un raccourci x pour les touches n'importe quoi n'importe comment", "touches non reconnues"),
        ("crée un raccourci vide pour a", "commande vide"),
    ])
    def test_refus(self, base, phrase, erreur):
        assert erreur in raccourcis.executer_commande_raccourci(phrase)
        assert EXEMPLES in raccourcis.executer_commande_raccourci(phrase)
        assert base == {}

    def test_mise_a_jour(self, base):
        raccourcis.executer_commande_raccourci("crée un raccourci mail pour ouvre gmail")
        reponse = raccourcis.executer_commande_raccourci("crée un raccourci mail pour le site gmail")
        assert reponse.startswith("Raccourci « mail » mis à jour : l'ouverture de")
        assert len(base) == 1 and base[1]["action_type"] == "url"


class TestExecution:
    @pytest.fixture
    def processeur(self, base):
        raccourcis.executer_commande_raccourci("crée un raccourci mail pour ouvre gmail")
        processeur = MagicMock()
        with patch("web_interface.get_command_processor", return_value=processeur):
            yield processeur

    def test_par_nom(self, base, processeur):
        """« exécute le raccourci mail » répondait « Format incorrect »."""
        reponse = raccourcis.executer_commande_raccourci("exécute le raccourci mail")
        assert reponse == "Raccourci « mail » exécuté : la commande « ouvre gmail »."
        processeur.process_command.assert_called_once_with("ouvre gmail", source="raccourci")

    def test_par_la_phrase_du_raccourci(self, base, processeur):
        assert raccourcis.executer_raccourci_personnalise("Mail") is True
        processeur.process_command.assert_called_once_with("ouvre gmail", source="raccourci")

    def test_nom_inconnu(self, base, processeur):
        assert "Aucun raccourci nommé « facture »" in raccourcis.executer_commande_raccourci("lance le raccourci facture")
        processeur.process_command.assert_not_called()

    def test_pas_recursif(self, base, processeur):
        """Un raccourci dont la commande le relance lui-même s'arrête au second passage."""
        base[1]["action_data"] = "exécute le raccourci mail"
        appels = []

        def relancer(phrase, source="voice"):
            appels.append(phrase)
            return raccourcis.executer_action_raccourci(base[1]) if len(appels) < 4 else "stop"
        processeur.process_command.side_effect = relancer
        assert raccourcis.executer_commande_raccourci("exécute le raccourci mail") is not None
        assert appels == ["exécute le raccourci mail"]

    def test_erreur_du_processeur(self, base, processeur):
        processeur.process_command.side_effect = RuntimeError("panne")
        assert "n'a pas pu être exécuté" in raccourcis.executer_commande_raccourci("exécute le raccourci mail")


class TestAutresActions:
    def test_saisie_de_texte_accents_compris(self, base):
        """pyautogui.write laissait tomber les accents."""
        base[1] = {"id": 1, "name": "signature", "voice_command": "signature", "action_type": "text",
                   "action_data": "Cordialement, Léa"}
        with patch("text_processing.ecrire_texte_avec_accents") as ecrire:
            assert raccourcis.executer_raccourci_personnalise("signature") is True
        ecrire.assert_called_once_with("Cordialement, Léa")

    def test_suppression_et_liste(self, base):
        raccourcis.executer_commande_raccourci("crée un raccourci mail pour ouvre gmail")
        assert raccourcis.executer_commande_raccourci("liste les raccourcis") == \
            "Vos raccourcis : mail (la commande « ouvre gmail »)."
        assert raccourcis.executer_commande_raccourci("supprime le raccourci mail") == "Raccourci « mail » supprimé."
        assert base == {}
        assert "aucun raccourci personnel" in raccourcis.executer_commande_raccourci("affiche mes raccourcis")

    @pytest.mark.parametrize("phrase", ["raccourci word gras", "ouvre gmail", "quelle heure est-il",
                                        "supprime le rappel précédent", "liste les applications"])
    def test_pas_une_commande_de_raccourci(self, base, phrase):
        assert raccourcis.executer_commande_raccourci(phrase) is None
        assert base == {}

    def test_type_command_autorise(self):
        from core.database_manager import ALLOWED_SHORTCUT_ACTION_TYPES
        assert "command" in raccourcis.ALLOWED_ACTION_TYPES and "command" in ALLOWED_SHORTCUT_ACTION_TYPES
