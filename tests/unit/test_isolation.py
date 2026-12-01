"""Le filet de la suite : aucune donnée personnelle n'est touchée, aucun effet n'atteint le poste.
Ces tests protègent la protection elle-même : si elle casse, tout le reste perd sa valeur."""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import tests.conftest as conftest
from tests.conftest import EffetExterieurInterdit


class TestDonneesIsolees:
    def test_le_dossier_personnel_est_un_dossier_essai(self):
        accueil = Path(os.environ["USERPROFILE" if os.name == "nt" else "HOME"]).resolve()
        assert "whisp_tests_" in accueil.parent.name
        assert Path.home().resolve() == accueil

    def test_la_base_est_celle_des_essais(self):
        from database_manager import DB_PATH
        chemin = Path(DB_PATH).resolve()
        assert chemin.parent == Path(os.environ["WHISP_DATA_DIR"]).resolve()
        assert chemin.name == "whisp_data.db"

    def test_les_donnees_ne_sont_pas_dans_le_depot(self):
        from core.chemins import RACINE_APPLICATION
        assert Path(os.environ["WHISP_DATA_DIR"]).resolve() != Path(RACINE_APPLICATION).resolve()


class TestEffetsBloques:
    def verifie_blocage(self, garde_effets, effet, action):
        """L'action doit être refusée, et la tentative retenue pour mettre le test en échec."""
        with pytest.raises(EffetExterieurInterdit):
            action()
        assert [tentative.split(" :")[0] for tentative in garde_effets.tentatives] == [effet]
        garde_effets.tentatives.clear()      # le blocage est voulu ici : la fin du test doit passer

    def test_sous_processus(self, garde_effets):
        self.verifie_blocage(garde_effets, "subprocess",
                             lambda: subprocess.run([sys.executable, "-c", "pass"]))

    def test_sous_processus_en_arriere_plan(self, garde_effets):
        self.verifie_blocage(garde_effets, "subprocess",
                             lambda: subprocess.Popen([sys.executable, "-c", "pass"]))

    def test_shell(self, garde_effets):
        self.verifie_blocage(garde_effets, "subprocess", lambda: os.system("echo interdit"))

    def test_connexion_hors_machine(self, garde_effets):
        with socket.socket() as prise:
            # Adresse littérale : le refus précède tout envoi de paquet
            self.verifie_blocage(garde_effets, "reseau", lambda: prise.connect(("192.0.2.1", 80)))

    def test_resolution_hors_machine(self, garde_effets):
        self.verifie_blocage(garde_effets, "reseau", lambda: socket.getaddrinfo("example.org", 443))

    def test_instance_reelle_de_l_application(self, garde_effets):
        with socket.socket() as prise:
            self.verifie_blocage(garde_effets, "reseau", lambda: prise.connect(("127.0.0.1", 5000)))

    def test_son(self, garde_effets):
        # Même recherche que le filet : retenter l'import ici le repasserait, sous Linux sans
        # serveur audio, par « ldconfig -p » — un sous-processus, donc bloqué
        sounddevice = conftest._module("sounddevice")
        if sounddevice is None:
            pytest.skip("sounddevice indisponible sur cette machine (pas de serveur audio)")
        numpy = pytest.importorskip("numpy")
        self.verifie_blocage(garde_effets, "son",
                             lambda: sounddevice.play(numpy.zeros(160, dtype=numpy.int16), 16000))


class TestEffetAutorise:
    def test_un_effet_declare_passe(self, effets_exterieurs):
        effets_exterieurs.add("subprocess")
        resultat = subprocess.run([sys.executable, "-c", "print('autorise')"], capture_output=True, text=True)
        assert resultat.returncode == 0
        assert "autorise" in resultat.stdout
