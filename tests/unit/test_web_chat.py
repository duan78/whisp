"""
Tests du chat web : endpoints /process_command et /clear_logs,
et du routage questions locales vs IA.
"""

import time

from unittest.mock import patch

import pytest

from flask import Flask

from web_interface import app, set_command_processor, clear_logs
import system_commands
from system_commands import est_question_locale, executer_commande_systeme
from analysis_commands import est_commande_analyse


@pytest.fixture()
def client():
    """Client de test Flask avec processeur de commandes factice"""
    app.config["TESTING"] = True

    commands = []

    class FakeProcessor:
        def process_command(self, texte, source="voice"):
            commands.append((texte, source))
            return f"Réponse factice: {texte}"

    set_command_processor(FakeProcessor())
    with app.test_client() as client:
        yield client, commands


class TestProcessCommand:
    """Tests de l'endpoint /process_command"""

    def test_commande_valide(self, client):
        c, commands = client
        resp = c.post("/process_command", json={"command": "quelle heure est-il"})
        assert resp.status_code == 200
        assert resp.get_json()["success"] is True
        # La commande s'exécute dans un fil du pool : on attend qu'elle y arrive
        limite = time.monotonic() + 5
        while not commands and time.monotonic() < limite:
            time.sleep(0.01)
        # Avec sa source « web » : sinon la commande part pour une phrase du micro et,
        # sans mot déclencheur, elle est ignorée
        assert commands == [("quelle heure est-il", "web")]

    def test_commande_vide(self, client):
        c, commands = client
        resp = c.post("/process_command", json={"command": "   "})
        assert resp.status_code == 400
        assert "vide" in resp.get_json()["error"].lower()
        assert commands == []

    def test_commande_absente(self, client):
        c, _ = client
        resp = c.post("/process_command", json={})
        assert resp.status_code == 400

    def test_body_non_json(self, client):
        c, _ = client
        resp = c.post("/process_command", data="pas du json",
                      content_type="text/plain")
        assert resp.status_code == 400

    def test_commande_trop_longue(self, client):
        c, commands = client
        resp = c.post("/process_command", json={"command": "a" * 501})
        assert resp.status_code == 400
        assert "longue" in resp.get_json()["error"].lower()
        assert commands == []


class TestClearLogs:
    """Tests de l'endpoint /clear_logs"""

    def test_clear_logs(self, client):
        c, _ = client
        from web.state import assistant_state
        assistant_state["logs"].append({"timestamp": "12:00", "message": "x", "type": "info"})
        resp = c.post("/clear_logs")
        assert resp.status_code == 200
        assert resp.get_json()["success"] is True
        assert assistant_state["logs"] == []
        assert assistant_state["errors"] == []


class TestQuestionsLocales:
    """Le routage heure/date doit rester local et ne pas partir vers l'IA"""

    @pytest.mark.parametrize("phrase", [
        "quelle heure est-il",
        "il est quelle heure",
        "donne-moi l'heure",
        "quel jour sommes-nous",
        "quelle est la date",
        "on est quel jour",
    ])
    def test_questions_heure_date_sont_locales(self, phrase):
        assert est_question_locale(phrase)
        assert not est_commande_analyse(phrase)

    @pytest.mark.parametrize("phrase", [
        "quelle est la vitesse de la lumière",
        "explique-moi la relativité",
        "comment fonctionne un moteur",
        "qui est Newton",
    ])
    def test_questions_ouvertes_restent_ia(self, phrase):
        assert not est_question_locale(phrase)
        assert est_commande_analyse(phrase)

    def test_heure_repondue_localement(self):
        resultat = executer_commande_systeme("quelle heure est-il")
        assert resultat.startswith("Il est ")

    def test_date_repondue_en_francais(self):
        resultat = executer_commande_systeme("quel jour sommes-nous")
        assert resultat.startswith("Nous sommes le ")
        # Le nom du jour doit être en français, pas un weekday anglais
        jours_francais = ("lundi", "mardi", "mercredi", "jeudi",
                          "vendredi", "samedi", "dimanche")
        assert any(j in resultat for j in jours_francais)


class TestTriggersSortieEtAide:
    """Les mots génériques (stop, fin, aide…) ne doivent pas se déclencher
    au milieu d'une phrase plus longue, mais rester actifs seuls."""

    @pytest.fixture(autouse=True)
    def _running_on(self):
        from config import set_running
        set_running(True)
        yield
        set_running(True)

    @pytest.mark.parametrize("phrase", [
        "note fin de semaine",
        "cherche un bouton stop",
        "le projet arrêter demain",
        "recherche aide juridique gratuite",
    ])
    def test_phrases_innocentes_ne_stoppent_pas(self, phrase):
        from config import get_running
        executer_commande_systeme(phrase)
        assert get_running(), f"'{phrase}' ne doit pas arrêter l'assistant"

    @pytest.mark.parametrize("phrase", [
        "quitte l'assistant",
        "stop",
        "au revoir",
        "éteins-toi",
        "ferme le programme",
    ])
    def test_commandes_sortie_demandent_confirmation(self, phrase):
        """Comme « quitter » et ses alias : la sortie demande une confirmation, au lieu
        d'arrêter l'assistant sur un mot dit en passant. La demande elle-même est simulée :
        elle parle et démarre un thread."""
        from config import get_running
        with patch.object(system_commands, "demander_confirmation_sortie") as demander:
            resultat = executer_commande_systeme(phrase)
        demander.assert_called_once_with()
        assert "confirmation" in resultat.lower()
        assert get_running(), f"'{phrase}' ne doit pas arrêter l'assistant sans confirmation"

    def test_aide_seule_affiche_laide(self):
        resultat = executer_commande_systeme("aide")
        assert "commandes" in resultat.lower()

    def test_aide_developpeur(self):
        resultat = executer_commande_systeme("aide développeur")
        assert "développement" in resultat.lower()
