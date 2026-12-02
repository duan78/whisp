"""
Commandes de développement, de base de données et serveurs web, raccourcis personnels,
scripts d'installation : exécutables résolus, délais des sous-processus, chemins validés,
URL et applications des raccourcis, scripts SQL, serveurs liés à 127.0.0.1, PATH intact.
Tout est simulé : aucun processus lancé, rien d'ouvert ; la base et le dossier personnel
sont ceux que tests/conftest.py redirige.
"""

import ast
import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import database_commands as bdd
import database_manager
import dev_environment_commands as dev
import install_ffmpeg
import install_vosk_model
import shortcuts_database as raccourcis
import web_dev_commands as webdev


def resultat(sortie="", code=0):
    """Un résultat de subprocess.run."""
    return MagicMock(returncode=code, stdout=sortie, stderr="")


def un_raccourci(type_action, donnees):
    return {"id": 1, "name": "test", "voice_command": "test",
            "action_type": type_action, "action_data": donnees}


@contextlib.contextmanager
def comme_sous_windows():
    """Pendant le bloc, le module se comporte comme sous Windows (os.startfile, .exe).
    Rend le simulacre de os.startfile."""
    with patch("shortcuts_database.os.name", "nt"), patch("shortcuts_database.sys.platform", "win32"), \
         patch("os.startfile", create=True) as lancer:
        yield lancer


@pytest.fixture(autouse=True)
def serveurs_maitrises():
    """Le registre des serveurs ne garde rien d'un test à l'autre : à la sortie de
    l'interpréteur, arreter_serveurs() passerait sinon aux faux processus."""
    webdev._serveurs.clear()
    yield
    webdev._serveurs.clear()


@pytest.fixture
def client():
    """L'interface web réduite aux routes des raccourcis personnels."""
    from flask import Flask
    from web.blueprints.shortcuts import bp
    application = Flask(__name__)
    application.config["TESTING"] = True
    application.register_blueprint(bp)
    return application.test_client()


@pytest.fixture
def dossier_sql(tmp_path, monkeypatch):
    """Un projet contenant une base SQLite ; le dossier courant y est placé."""
    monkeypatch.chdir(tmp_path)
    with contextlib.closing(sqlite3.connect("test.db")) as connexion, connexion:
        connexion.execute("CREATE TABLE clients (nom TEXT)")
        connexion.execute("INSERT INTO clients VALUES ('Léa')")
    return tmp_path


def lignes(chemin="test.db"):
    with contextlib.closing(sqlite3.connect(chemin)) as connexion:
        return connexion.execute("SELECT nom FROM clients ORDER BY nom").fetchall()


# ---------------------------------------------------------------- environnements de développement
class TestExecutablesResolus:
    """code et npm sont des « .cmd » sous Windows : donné seul à CreateProcess, le nom
    lève FileNotFoundError."""

    @pytest.mark.parametrize("formule, nom", [("ouvre vs code", "code"), ("lance pycharm", "pycharm")])
    def test_resolu_par_which(self, formule, nom):
        with patch("dev_environment_commands.shutil.which", return_value=f"C:/outils/{nom}.cmd") as which, \
             patch("dev_environment_commands.subprocess.Popen") as popen:
            reponse = dev.executer_commande_dev(formule)
        which.assert_called_once_with(nom)
        popen.assert_called_once_with([f"C:/outils/{nom}.cmd"])
        assert "ouvert" in reponse.lower()

    def test_npm_resolu_par_which(self):
        with patch("dev_environment_commands.shutil.which", return_value="C:/node/npm.cmd"), \
             patch("dev_environment_commands.subprocess.run", return_value=resultat("")) as run:
            reponse = dev.executer_commande_dev("npm install lodash")
        assert run.call_args.args[0][:2] == ["C:/node/npm.cmd", "install"]
        assert run.call_args.kwargs["timeout"] == dev.TIMEOUT_INSTALLATION_S
        assert "lodash installé" in reponse

    def test_vs_code_absent(self):
        with patch("dev_environment_commands.shutil.which", return_value=None), \
             patch("dev_environment_commands.subprocess.Popen",
                   side_effect=FileNotFoundError(2, "introuvable")):
            reponse = dev.executer_commande_dev("ouvre vs code")
        assert reponse.startswith("Impossible d'ouvrir VS Code")
        assert "introuvable" in reponse       # la cause n'est plus avalée par un except nu

    def test_npm_absent(self):
        with patch("dev_environment_commands.shutil.which", return_value=None), \
             patch("dev_environment_commands.subprocess.run",
                   side_effect=FileNotFoundError(2, "introuvable")) as run:
            reponse = dev.executer_commande_dev("npm install")
        assert run.call_args.args[0][0] == "npm"
        assert "npm" in reponse and "pas installé" in reponse

    def test_le_dossier_dans_vs_code_est_un_chemin_du_projet(self):
        """code.cmd est relu par cmd.exe : « src&calc » y lancerait calc."""
        with patch("dev_environment_commands.shutil.which", return_value="code.cmd"), \
             patch("dev_environment_commands.subprocess.Popen") as popen:
            reponse = dev.executer_commande_dev("ouvre dossier dans vs code dossier src&calc")
            popen.assert_not_called()
            assert "non autorisé" in reponse
            assert dev.executer_commande_dev("ouvre dossier dans vs code dossier src") == \
                "Dossier src ouvert dans VS Code"
            assert popen.call_args.args[0] == ["code.cmd", "src"]
            assert dev.executer_commande_dev("ouvre dossier dans vs code") == \
                "Dossier courant ouvert dans VS Code"
            assert popen.call_args.args[0] == ["code.cmd", "."]

    def test_plus_aucun_except_nu(self):
        """Les 28 « except: » masquaient l'échec du lancement."""
        arbre = ast.parse(Path(dev.__file__).read_text(encoding="utf-8"))
        assert not [n for n in ast.walk(arbre) if isinstance(n, ast.ExceptHandler) and n.type is None]


class TestCheminsDuProjet:
    @pytest.mark.parametrize("chemin, attendu", [
        (".", True), ("./src", True), ("src/app.py", True), ("mon-module", True),
        ("", False), ("..", False), ("../x", False), ("a..b", False), ("/etc", False), ("C:/x", False),
        ("--check", False), ("src&calc", False), ("mon dossier", False),
    ])
    def test_safe_path(self, chemin, attendu):
        assert dev._safe_path(chemin) is attendu

    @pytest.mark.parametrize("formule", [
        "formate le code black fichier ../x", "formate le code black dossier ../x",
        "formate le code black fichier /etc", "formate le code black fichier C:/x",
        "formate le code black fichier --check",
    ])
    def test_black_hors_projet_refuse(self, formule):
        with patch("dev_environment_commands.subprocess.run") as run:
            reponse = dev.executer_commande_dev(formule)
        run.assert_not_called()
        assert "non autorisé" in reponse

    @pytest.mark.parametrize("formule", ["formate le code autopep8 fichier ../x.py",
                                         "formate le code autopep8 dossier C:/x"])
    def test_autopep8_hors_projet_refuse(self, formule):
        with patch("dev_environment_commands.subprocess.run") as run:
            reponse = dev.executer_commande_dev(formule)
        run.assert_not_called()
        assert "non autorisé" in reponse

    @pytest.mark.parametrize("formule, args", [
        ("formate le code black fichier src", ["black", "src"]),
        ("formate le code black", ["black", "."]),
        ("formate le code autopep8 dossier mon_module.py",
         ["autopep8", "--in-place", "--aggressive", "--aggressive", "mon_module.py"]),
    ])
    def test_chemin_relatif_du_projet_accepte(self, formule, args):
        with patch("dev_environment_commands.subprocess.run", return_value=resultat("")) as run:
            reponse = dev.executer_commande_dev(formule)
        assert run.call_args.args[0] == args
        assert run.call_args.kwargs["timeout"] == dev.TIMEOUT_COMMANDE_S
        assert "Erreur" not in reponse and "non autorisé" not in reponse

    @pytest.mark.parametrize("formule", [
        "vérifie le code flake8 fichier ../x", "vérifie le code flake8 dossier /etc",
        "vérifie le code flake8 fichier --config=/etc/x",
        "lint le code pylint fichier --init-hook=import_os",
        "vérifie le code pylint fichier ../x.py", "vérifie le code pylint dossier C:/x",
    ])
    def test_flake8_et_pylint_hors_projet_ou_option_refuses(self, formule):
        """Une option en lieu et place du chemin (« --init-hook=… ») fait exécuter du code par pylint."""
        with patch("dev_environment_commands.subprocess.run") as run:
            reponse = dev.executer_commande_dev(formule)
        run.assert_not_called()
        assert "non autorisé" in reponse

    def test_un_lien_hors_du_projet_est_refuse(self, tmp_path, monkeypatch):
        from tests.unit.test_fichiers_et_projets import cree_lien
        projet = tmp_path / "projet"
        ailleurs = tmp_path / "ailleurs"
        projet.mkdir()
        ailleurs.mkdir()
        cree_lien(ailleurs, projet / "evasion")
        monkeypatch.chdir(projet)
        assert dev._safe_path("evasion") is False
        assert dev._safe_path("evasion/app.py") is False
        with patch("dev_environment_commands.subprocess.run") as run:
            reponse = dev.executer_commande_dev("formate le code black dossier evasion")
        run.assert_not_called()
        assert "non autorisé" in reponse

    def test_nom_d_environnement_virtuel_invalide(self):
        with patch("dev_environment_commands.subprocess.run") as run:
            reponse = dev.executer_commande_dev("crée venv ../x")
        run.assert_not_called()
        assert reponse == "Nom d'environnement virtuel invalide"


class TestDelaisEtEchecs:
    """Les sous-processus tournent sous le verrou des commandes : sans délai, un pip
    install ou un pytest bloqué fige la voix et le chat."""

    def test_au_dela_du_delai_message_explicite(self):
        delai = subprocess.TimeoutExpired(cmd=["pip", "install", "requests"], timeout=900)
        with patch("dev_environment_commands.subprocess.run", side_effect=delai) as run:
            reponse = dev.executer_commande_dev("pip install requests")
        assert run.call_args.kwargs["timeout"] == dev.TIMEOUT_INSTALLATION_S
        assert "dépassé" in reponse and "900" in reponse
        assert "installé" not in reponse

    @pytest.mark.parametrize("formule, delai", [
        ("pip install requests", dev.TIMEOUT_INSTALLATION_S),
        ("npm install", dev.TIMEOUT_INSTALLATION_S),
        ("lance les tests", dev.TIMEOUT_TESTS_S),
        ("lance les tests pytest", dev.TIMEOUT_TESTS_S),
        ("lance les tests unittest", dev.TIMEOUT_TESTS_S),
        ("docker status", dev.TIMEOUT_COMMANDE_S),
        ("docker images", dev.TIMEOUT_COMMANDE_S),
        ("pip list", dev.TIMEOUT_COMMANDE_S),
        ("vérifie le code flake8", dev.TIMEOUT_COMMANDE_S),
        ("vérifie le code pylint fichier src", dev.TIMEOUT_COMMANDE_S),
        ("formate le code black", dev.TIMEOUT_COMMANDE_S),
        ("crée venv", dev.TIMEOUT_COMMANDE_S),
    ])
    def test_tout_sous_processus_a_un_delai(self, formule, delai):
        with patch("dev_environment_commands.shutil.which", return_value=None), \
             patch("dev_environment_commands.subprocess.run", return_value=resultat("sortie")) as run:
            dev.executer_commande_dev(formule)
        assert run.call_args.kwargs["timeout"] == delai

    def test_une_commande_en_echec_n_annonce_pas_le_succes(self):
        echec = subprocess.CalledProcessError(1, ["pip", "install"], stderr="ERROR: no matching distribution")
        with patch("dev_environment_commands.subprocess.run", side_effect=echec):
            reponse = dev.executer_commande_dev("pip install requests")
        assert "Erreur" in reponse and "ERROR: no matching distribution" in reponse
        assert "installé" not in reponse

    def test_un_outil_absent_est_dit(self):
        with patch("dev_environment_commands.subprocess.run",
                   side_effect=FileNotFoundError(2, "introuvable")):
            reponse = dev.executer_commande_dev("vérifie le code flake8")
        assert "flake8" in reponse and "pas installé" in reponse


# ---------------------------------------------------------------- raccourcis personnels
class TestToucheEspace:
    def test_la_table_par_defaut_ne_contient_plus_espace(self):
        touches = {touche for systeme in raccourcis.DEFAULT_RACCOURCIS.values()
                   for commandes in systeme.values() for combinaison in commandes.values()
                   for touche in combinaison}
        assert "espace" not in touches
        assert "space" in touches

    def test_style_normal_renvoie_space(self):
        raccourcis.refresh_shortcuts_cache()
        touches = raccourcis.obtenir_raccourci("word", "style normal")
        assert touches[-1] == "space"
        if sys.platform != "darwin":       # sous macOS, ctrl devient command
            assert touches == ("ctrl", "space")

    def test_base_anterieure_au_correctif_corrigee(self):
        """Les bases créées avant le correctif contiennent « espace » : la ligne est corrigée."""
        with contextlib.closing(sqlite3.connect(database_manager.DB_PATH)) as connexion, connexion:
            connexion.execute(
                "UPDATE shortcuts SET shortcut = ? WHERE os_type = ? AND command = 'style normal'",
                (json.dumps(["ctrl", "espace"]), raccourcis.get_os_type()))
        raccourcis.initialize_shortcuts_database()
        raccourcis.refresh_shortcuts_cache()
        assert raccourcis.obtenir_raccourci("word", "style normal")[-1] == "space"


URLS_REFUSEES = ["file:///C:/x", "\\\\hôte\\partage\\x.exe", "C:/x.exe", "https://",
                 "ftp://x", "javascript:alert(1)", "https://x\nevil", ["https://x"]]


class TestUrlDesRaccourcis:
    def test_https_accepte(self):
        with patch("webbrowser.open", return_value=True) as ouvrir:
            assert raccourcis.executer_action_raccourci(un_raccourci("url", "https://example.com/page?a=1")) is True
        ouvrir.assert_called_once_with("https://example.com/page?a=1")

    @pytest.mark.parametrize("url", URLS_REFUSEES)
    def test_refusee_a_l_execution(self, url):
        """webbrowser.open passe sous Windows par os.startfile, qui ouvre un fichier
        local, un chemin réseau ou un exécutable."""
        with patch("webbrowser.open") as ouvrir, patch("os.startfile", create=True) as lancer:
            assert raccourcis.executer_action_raccourci(un_raccourci("url", url)) is False
        ouvrir.assert_not_called()
        lancer.assert_not_called()

    def test_acceptee_a_la_creation_par_la_voix(self):
        assert raccourcis._analyser_action("le site https://example.com")[2] is None

    @pytest.mark.parametrize("url", ["file:///C:/x", "\\\\hôte\\partage\\x.exe", "C:/x.exe", "https://x y"])
    def test_refusee_a_la_creation_par_la_voix(self, url):
        assert raccourcis._analyser_action("l'adresse " + url)[2] is not None

    def test_refusee_a_la_creation_dans_la_base(self):
        for url in URLS_REFUSEES:
            assert database_manager.save_custom_shortcut("test", "cmd " + str(url), "url", url) is None
        assert not any(s["action_data"] in URLS_REFUSEES for s in database_manager.get_custom_shortcuts())

    def test_refusee_par_la_route_d_ajout(self, client):
        for url in URLS_REFUSEES:
            reponse = client.post("/add_custom_shortcut", json={
                "name": "test", "voice_command": "cmd " + str(url), "action_type": "url", "action_data": url})
            assert reponse.get_json()["success"] is False
            assert "http" in reponse.get_json()["error"]
        assert not any(s["action_data"] in URLS_REFUSEES for s in database_manager.get_custom_shortcuts())

    def test_https_acceptee_par_la_route_d_ajout(self, client):
        reponse = client.post("/add_custom_shortcut", json={
            "name": "test", "voice_command": "route https", "action_type": "url",
            "action_data": "https://example.com/page"})
        assert reponse.get_json()["success"] is True
        assert database_manager.delete_custom_shortcut(reponse.get_json()["id"]) is True

    def test_sans_fausse_erreur_a_l_execution_d_un_raccourci_texte_simple(self):
        """get_custom_shortcut_by_command décodait tout en JSON : chaque raccourci url,
        text, app ou command inscrivait une erreur DATABASE, et « 123 » devenait un entier."""
        import core.error_handler as gestion_erreurs
        ids = []
        try:
            ids.append(database_manager.save_custom_shortcut("t1", "mon lien", "url", "https://example.com"))
            ids.append(database_manager.save_custom_shortcut("t2", "mon code", "text", "123"))
            ids.append(database_manager.save_custom_shortcut("t3", "mon json", "keyboard", {"keys": ["ctrl", "c"]}))
            with patch.object(gestion_erreurs.error_handler, "log_error") as journal:
                assert database_manager.get_custom_shortcut_by_command("mon lien")["action_data"] == \
                    "https://example.com"
                code = database_manager.get_custom_shortcut_by_command("mon code")["action_data"]
                assert code == "123" and isinstance(code, str)
                assert database_manager.get_custom_shortcut_by_command("mon json")["action_data"] == \
                    {"keys": ["ctrl", "c"]}
            journal.assert_not_called()
        finally:
            for identifiant in ids:
                if identifiant:
                    database_manager.delete_custom_shortcut(identifiant)

    def test_refusee_par_la_route_de_mise_a_jour(self, client):
        identifiant = database_manager.save_custom_shortcut("test", "route url", "url", "https://example.com")
        try:
            for champs in ({"action_data": "file:///C:/x"},
                           {"action_type": "url", "action_data": "\\\\hôte\\partage\\x.exe"},
                           {"action_type": "app", "action_data": "C:/nulle/part/outil.exe"}):
                reponse = client.post("/update_custom_shortcut", json=dict(id=identifiant, **champs))
                assert reponse.get_json()["success"] is False, champs
            assert database_manager.get_custom_shortcut_by_command("route url")["action_data"] == "https://example.com"
            reponse = client.post("/update_custom_shortcut", json={
                "id": identifiant, "action_data": "https://example.org"})
            assert reponse.get_json()["success"] is True
        finally:
            database_manager.delete_custom_shortcut(identifiant)

    def test_refusee_par_la_mise_a_jour_en_base(self):
        identifiant = database_manager.save_custom_shortcut("test", "base url", "text", "bonjour")
        try:
            assert database_manager.update_custom_shortcut(
                identifiant, action_type="url", action_data="file:///C:/x") is False
            assert database_manager.update_custom_shortcut(
                identifiant, action_type="url", action_data="https://example.com") is True
            # Seules les données changent : elles sont jugées avec le type inscrit, url
            assert database_manager.update_custom_shortcut(identifiant, action_data="C:/x.exe") is False
            assert database_manager.update_custom_shortcut(identifiant, action_data="https://example.org") is True
            assert database_manager.get_custom_shortcut_by_command("base url")["action_data"] == "https://example.org"
        finally:
            database_manager.delete_custom_shortcut(identifiant)


class TestApplicationDesRaccourcis:
    """os.startfile lance n'importe quel fichier existant, y compris depuis un partage réseau."""

    @pytest.mark.parametrize("plateforme, nom", [("win32", "outil.exe"), ("win32", "raccourci.lnk"),
                                                 ("darwin", "Outil.app"), ("linux", "outil")])
    def test_application_locale_existante_acceptee(self, tmp_path, monkeypatch, plateforme, nom):
        cible = tmp_path / nom
        cible.write_bytes(b"binaire")
        cible.chmod(0o755)
        monkeypatch.setattr(sys, "platform", plateforme)
        assert raccourcis.valider_action_raccourci("app", str(cible)) is None

    @pytest.mark.parametrize("nom", ["outil.exe", "notes.txt", "raccourci.lnk", "outil"])
    def test_fichier_local_inexistant_refuse(self, tmp_path, nom):
        assert raccourcis.valider_action_raccourci("app", str(tmp_path / "absent" / nom)) is not None

    @pytest.mark.parametrize("plateforme", ["win32", "darwin"])
    def test_fichier_qui_n_est_pas_une_application_refuse(self, tmp_path, monkeypatch, plateforme):
        (tmp_path / "notes.txt").write_text("note")
        monkeypatch.setattr(sys, "platform", plateforme)
        assert raccourcis.valider_action_raccourci("app", str(tmp_path / "notes.txt")) is not None

    def test_fichier_non_executable_refuse_sous_linux(self, tmp_path, monkeypatch):
        """os.access dit « exécutable » pour tout fichier sous Windows : le droit est simulé."""
        (tmp_path / "notes.txt").write_text("note")
        monkeypatch.setattr(sys, "platform", "linux")
        with patch("shortcuts_database.os.access", return_value=False):
            assert raccourcis.valider_action_raccourci("app", str(tmp_path / "notes.txt")) is not None

    @pytest.mark.parametrize("chemin", [
        "\\\\hôte\\partage\\outil.exe", "//hôte/outil.exe", "shell:startup",
        "shell:AppsFolder\\..\\x", "shell:AppsFolder\\a b", ["C:/x.exe"],
    ])
    def test_chemin_refuse(self, chemin):
        assert raccourcis.valider_action_raccourci("app", chemin) is not None

    def test_exe_local_existant_lance_a_l_execution(self, tmp_path):
        exe = tmp_path / "outil.exe"
        exe.write_bytes(b"MZ")
        with comme_sous_windows() as lancer:
            execute = raccourcis.executer_action_raccourci(un_raccourci("app", str(exe)))
        assert execute is True
        lancer.assert_called_once_with(str(exe))

    def test_application_du_store_acceptee(self):
        app_id = "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"
        with comme_sous_windows() as lancer:
            execute = raccourcis.executer_action_raccourci(un_raccourci("app", app_id))
        assert execute is True
        lancer.assert_called_once_with(app_id)

    @pytest.mark.parametrize("nom", ["C:/nulle/part/outil.exe", "notes.txt", "\\\\hôte\\partage\\outil.exe"])
    def test_refusee_a_l_execution(self, tmp_path, nom):
        (tmp_path / "notes.txt").write_text("note")
        chemin = str(tmp_path / "notes.txt") if nom == "notes.txt" else nom
        with patch("os.startfile", create=True) as lancer, patch("shortcuts_database.subprocess.Popen") as popen:
            assert raccourcis.executer_action_raccourci(un_raccourci("app", chemin)) is False
        lancer.assert_not_called()
        popen.assert_not_called()

    def test_refusee_par_la_base_et_la_route(self, client):
        for chemin in ("notes.txt", "\\\\hôte\\partage\\outil.exe", "C:/nulle/part/outil.exe"):
            assert database_manager.save_custom_shortcut("test", "app " + chemin, "app", chemin) is None
            reponse = client.post("/add_custom_shortcut", json={
                "name": "test", "voice_command": "app " + chemin, "action_type": "app", "action_data": chemin})
            assert reponse.get_json()["success"] is False


class TestScriptDesRaccourcis:
    def test_interpreteur_de_whisp_et_environnement_sans_cles(self, tmp_path, monkeypatch):
        (tmp_path / "outil.py").write_text("print('ok')", encoding="utf-8")
        for nom in ("MISTRAL_API_KEY", "OPENAI_API_KEY", "AUTRE_API_KEY", "ma_api_key"):
            monkeypatch.setenv(nom, "secret")
        with patch("shortcuts_database.SCRIPTS_DIR", tmp_path), \
             patch("shortcuts_database.subprocess.run", return_value=resultat("ok")) as run:
            assert raccourcis.executer_action_raccourci(un_raccourci("script", "outil.py")) is True
        args, environnement = run.call_args.args[0], run.call_args.kwargs["env"]
        assert args == [sys.executable, str(tmp_path / "outil.py")]
        assert not any(nom.upper().startswith(("MISTRAL", "OPENAI"))
                       or "API_KEY" in nom.upper() for nom in environnement)
        assert "PATH" in environnement


# ---------------------------------------------------------------- bases de données
class TestScriptSql:
    # Syntaxe attendue par le module : le SGBD est dit dans la phrase, le nom de la
    # base suit « dans » ou « base »
    LECTURE = "exécute script sql {fichier} sqlite dans test"
    CONFIRMATION = "confirme l'exécution du script sql {fichier} sqlite dans test"

    def test_consultation_executee(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text(
            "-- liste\nSELECT nom FROM clients; PRAGMA table_info(clients);", encoding="utf-8")
        reponse = bdd.executer_commande_database(self.LECTURE.format(fichier="lecture.sql"))
        assert reponse == "Script SQL 'lecture.sql' exécuté sur la base SQLite 'test.db'"
        assert lignes() == [("Léa",)]

    def test_ecriture_refusee_sans_confirmation(self, dossier_sql):
        (dossier_sql / "ecriture.sql").write_text("DROP TABLE clients;", encoding="utf-8")
        reponse = bdd.executer_commande_database(self.LECTURE.format(fichier="ecriture.sql"))
        assert "confirme l'exécution du script" in reponse
        assert "exécuté sur" not in reponse
        assert lignes() == [("Léa",)]

    def test_ecriture_executee_avec_confirmation(self, dossier_sql):
        (dossier_sql / "ecriture.sql").write_text("DROP TABLE clients;", encoding="utf-8")
        reponse = bdd.executer_commande_database(self.CONFIRMATION.format(fichier="ecriture.sql"))
        assert reponse == "Script SQL 'ecriture.sql' exécuté sur la base SQLite 'test.db'"
        with contextlib.closing(sqlite3.connect("test.db")) as connexion:
            assert connexion.execute("SELECT name FROM sqlite_master WHERE name = 'clients'").fetchall() == []

    def test_lecture_seule_vraiment(self, dossier_sql):
        """Sans confirmation, la connexion est en lecture seule : un réglage qui passe le
        filtre des mots-clé (PRAGMA) ne modifie pas la base."""
        (dossier_sql / "reglage.sql").write_text("PRAGMA user_version = 7;", encoding="utf-8")
        bdd.executer_commande_database(self.LECTURE.format(fichier="reglage.sql"))
        with contextlib.closing(sqlite3.connect("test.db")) as connexion:
            assert connexion.execute("PRAGMA user_version").fetchone()[0] == 0

    def test_base_absente(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        reponse = bdd.executer_commande_database("exécute script sql lecture.sql sqlite dans absente")
        assert reponse == "Base de données 'absente.db' non trouvée"
        assert not (dossier_sql / "absente.db").exists()

    @pytest.mark.parametrize("script", [
        "SELECT 'a;--' ; DROP TABLE clients;",       # instruction cachée dans une chaîne
        'SELECT "a--b"; DELETE FROM clients;',       # … ou dans un identifiant entre guillemets
        "SELECT `a;b`; DELETE FROM clients;",
        "/* SELECT 1 */ UPDATE clients SET nom = 'x';",
        "WITH c AS (SELECT 1) DELETE FROM clients;",
        "SELECT 1; VACUUM;", "SELECT 1; ATTACH DATABASE 'x' AS y;",
        "BEGIN;", "", "   ", "-- seulement un commentaire",
    ])
    def test_contournements_refuses(self, script):
        assert bdd.validate_sql_script(script) is False

    @pytest.mark.parametrize("script", [
        "SELECT 1;", "SELECT nom FROM clients", "-- liste\nSELECT nom FROM clients /* ; */;",
        "SELECT 'a--b' FROM clients;", "SELECT \"a;b\" FROM clients;", "PRAGMA table_info(clients);",
    ])
    def test_consultations_reconnues(self, script):
        assert bdd.validate_sql_script(script) is True

    def test_mysql_recoit_le_script_sur_l_entree_standard(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        with patch("database_commands.subprocess.run", return_value=resultat("")) as run:
            reponse = bdd.executer_commande_database("exécute script sql lecture.sql")
        assert run.call_args.args[0] == ["mysql", "-u", "root"]
        assert run.call_args.kwargs["input"] == "SELECT 1;"
        assert run.call_args.kwargs["timeout"] == bdd.TIMEOUT_CLIENT_S
        assert reponse == "Script SQL 'lecture.sql' exécuté sur MySQL"

    def test_mysql_ne_demande_jamais_le_mot_de_passe_a_la_console(self, dossier_sql):
        """« -p » sans valeur faisait lire au client le terminal (CONIN$, /dev/tty) :
        la commande restait suspendue jusqu'à son délai. Le mot de passe se donne au
        client lui-même, et l'échec le rappelle."""
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        for stderr, aide_attendue in [
                ("ERROR 1045 (28000): Access denied for user 'root'@'localhost' (using password: NO)", True),
                ("ERROR 1698 (28000): Access denied for user 'root'@'localhost'", True),
                ("ERROR 1045 (28000): Accès refusé pour l'utilisateur: 'root'@'localhost'", True),
                ("ERROR 1064 (42000): You have an error in your SQL syntax", False),
        ]:
            echec = MagicMock(returncode=1, stdout="", stderr=stderr)
            with patch("database_commands.subprocess.run", return_value=echec):
                reponse = bdd.executer_commande_database("exécute script sql lecture.sql")
            assert stderr in reponse                      # la cause reste celle du client
            assert ("mysql_config_editor" in reponse) is aide_attendue, stderr
            assert "exécuté sur MySQL" not in reponse

    def test_postgres_ne_demande_jamais_le_mot_de_passe_a_la_console(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        refus = 'psql: error: FATAL:  password authentication failed for user "postgres"'
        with patch("database_commands.subprocess.run", return_value=MagicMock(
                returncode=2, stdout="", stderr=refus)) as run:
            reponse = bdd.executer_commande_database("exécute script sql lecture.sql postgresql")
        assert run.call_args.args[0] == ["psql", "-w", "-U", "postgres", "-f", "lecture.sql"]
        assert "pgpass" in reponse and "exécuté sur PostgreSQL" not in reponse

    def test_mysql_en_echec_n_annonce_pas_le_succes(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        with patch("database_commands.subprocess.run", return_value=resultat("", code=1)):
            reponse = bdd.executer_commande_database("exécute script sql lecture.sql")
        assert "Erreur" in reponse and "exécuté sur MySQL" not in reponse

    def test_mysql_au_dela_du_delai(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        delai = subprocess.TimeoutExpired(cmd=["mysql"], timeout=bdd.TIMEOUT_CLIENT_S)
        with patch("database_commands.subprocess.run", side_effect=delai):
            reponse = bdd.executer_commande_database("exécute script sql lecture.sql")
        assert "dépassé" in reponse and "exécuté sur MySQL" not in reponse

    def test_mysql_ecriture_refusee_sans_confirmation(self, dossier_sql):
        (dossier_sql / "ecriture.sql").write_text("DROP TABLE clients;", encoding="utf-8")
        with patch("database_commands.subprocess.run") as run:
            reponse = bdd.executer_commande_database("exécute script sql ecriture.sql")
        run.assert_not_called()
        assert "confirme l'exécution du script" in reponse

    def test_psql_sans_entree(self, dossier_sql):
        (dossier_sql / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        with patch("database_commands.subprocess.run", return_value=resultat("")) as run:
            bdd.executer_commande_database("exécute script sql lecture.sql postgresql")
        assert run.call_args.args[0] == ["psql", "-w", "-U", "postgres", "-f", "lecture.sql"]
        assert run.call_args.kwargs["stdin"] == subprocess.DEVNULL
        assert run.call_args.kwargs["timeout"] == bdd.TIMEOUT_CLIENT_S

    @pytest.mark.parametrize("formule", [
        "exécute script sql ../lecture.sql", "exécute script sql ../../lecture.sql",
        "exécute script sql /etc/lecture.sql", "exécute script sql C:\\lecture.sql",
        "exécute script sql \\lecture.sql", "exécute script sql C:lecture.sql",
        "exécute script sql -lecture.sql",
    ])
    def test_script_sql_hors_du_projet_refuse(self, dossier_sql, formule):
        """Sous Python 3.13+, « \\lecture.sql » et « C:lecture.sql » ne sont plus
        « absolus » pour os.path.isabs : ils passaient le contrôle et se lisaient à la
        racine du lecteur."""
        with patch("database_commands.subprocess.run") as run:
            reponse = bdd.executer_commande_database(formule)
        run.assert_not_called()
        assert reponse == "Chemin de fichier SQL non autorisé"

    def test_script_sql_dans_un_sous_dossier_du_projet(self, dossier_sql):
        (dossier_sql / "scripts").mkdir()
        (dossier_sql / "scripts" / "lecture.sql").write_text("SELECT 1;", encoding="utf-8")
        with patch("database_commands.subprocess.run", return_value=resultat("")) as run:
            reponse = bdd.executer_commande_database("exécute script sql scripts/lecture.sql")
        assert reponse == "Script SQL 'scripts/lecture.sql' exécuté sur MySQL"
        assert run.call_args.kwargs["input"] == "SELECT 1;"

    @pytest.mark.parametrize("formule, service, verbe, args_windows", [
        ("lance mysql", "mysql", "start", ["net", "start", "MySQL"]),
        ("arrête mysql", "mysql", "stop", ["net", "stop", "MySQL"]),
        ("démarre mongodb", "mongod", "start", ["net", "start", "MongoDB"]),
        ("stoppe mongodb", "mongod", "stop", ["net", "stop", "MongoDB"]),
    ])
    def test_services_avec_delai_et_sans_entree(self, formule, service, verbe, args_windows):
        # « sudo -n » : jamais de demande de mot de passe dans le terminal
        attendus = args_windows if os.name == "nt" else ["sudo", "-n", "service", service, verbe]
        with patch("database_commands.subprocess.run", return_value=resultat("")) as run:
            assert bdd.executer_commande_database(formule) is not None
        assert run.call_args.args[0] == attendus
        assert run.call_args.kwargs["timeout"] == bdd.TIMEOUT_SERVICE_S
        assert run.call_args.kwargs["stdin"] == subprocess.DEVNULL

    def test_service_en_echec_n_annonce_pas_le_succes(self):
        with patch("database_commands.subprocess.run", return_value=resultat("", code=2)):
            reponse = bdd.executer_commande_database("lance mysql")
        assert "Erreur" in reponse and "démarré" not in reponse


class TestSauvegarde:
    def test_coherante_d_une_base_en_cours_d_ecriture(self, dossier_sql):
        """Une copie du fichier (shutil.copy2) prenait la base à moitié : les lignes
        validées mais encore dans le journal WAL manquaient."""
        source = sqlite3.connect("test.db")
        try:
            source.execute("PRAGMA journal_mode=WAL")
            source.execute("INSERT INTO clients VALUES ('Codey')")
            source.commit()
            reponse = bdd.executer_commande_database("sauvegarde base de données test sqlite")
        finally:
            source.close()
        assert reponse.startswith("Base de données SQLite 'test.db' sauvegardée dans 'test_backup_")
        (sauvegarde,) = dossier_sql.glob("test_backup_*.db")
        assert lignes(sauvegarde) == [("Codey",), ("Léa",)]

    def test_base_introuvable(self, dossier_sql):
        reponse = bdd.executer_commande_database("sauvegarde base de données absente sqlite")
        assert reponse == "Base de données 'absente.db' non trouvée"
        assert not (dossier_sql / "absente.db").exists()

    @pytest.mark.parametrize("formule", ["sauvegarde base de données ../../x",
                                         "sauvegarde base de données -x",
                                         "sauvegarde base de données ../../x mysql"])
    def test_nom_de_base_invalide(self, tmp_path, monkeypatch, formule):
        monkeypatch.chdir(tmp_path)
        with patch("database_commands.subprocess.run") as run:
            reponse = bdd.executer_commande_database(formule)
        run.assert_not_called()
        assert reponse == "Nom de base de données invalide"
        assert list(tmp_path.iterdir()) == []

    def test_dump_mysql_ecrit_dans_le_projet(self, dossier_sql):
        with patch("database_commands.subprocess.run",
                   return_value=resultat("CREATE TABLE clients (nom TEXT);")) as run:
            reponse = bdd.executer_commande_database("sauvegarde base de données clients")
        assert run.call_args.args[0] == ["mysqldump", "-u", "root", "clients"]
        assert run.call_args.kwargs["timeout"] == bdd.TIMEOUT_CLIENT_S
        (sauvegarde,) = dossier_sql.glob("clients_backup_*.sql")
        assert sauvegarde.read_text(encoding="utf-8").startswith("CREATE TABLE")
        assert "sauvegardée" in reponse

    def test_pg_dump_sans_demande_de_mot_de_passe(self, dossier_sql):
        with patch("database_commands.subprocess.run", return_value=resultat("")) as run:
            bdd.executer_commande_database("sauvegarde base de données clients postgresql")
        assert run.call_args.args[0][:5] == ["pg_dump", "-w", "-U", "postgres", "-d"]

    def test_dump_mysql_sans_demande_de_mot_de_passe(self, dossier_sql):
        refus = 'mysqldump: Got error: 1045: "Access denied for user \'root\'@\'localhost\' (using password: NO)"'
        with patch("database_commands.subprocess.run", return_value=MagicMock(
                returncode=2, stdout="", stderr=refus)):
            reponse = bdd.executer_commande_database("sauvegarde base de données clients")
        assert "mysql_config_editor" in reponse and "sauvegardée" not in reponse

    def test_nom_d_utilisateur_invalide(self, dossier_sql):
        with patch("database_commands.subprocess.run") as run:
            reponse = bdd.executer_commande_database(
                "sauvegarde base de données clients mysql utilisateur --host=x")
        run.assert_not_called()
        assert reponse == "Nom d'utilisateur invalide"


# ---------------------------------------------------------------- développement web
class TestServeursDeDeveloppement:
    def test_http_server_lie_a_127_0_0_1(self):
        with patch("web_dev_commands.subprocess.Popen") as popen:
            reponse = webdev.executer_commande_web_dev("lance serveur http port 8080")
        assert popen.call_args.args[0] == [sys.executable, "-m", "http.server", "8080", "--bind", "127.0.0.1"]
        assert "127.0.0.1:8080" in reponse and "réseau" not in reponse

    def test_django_lie_a_127_0_0_1(self):
        with patch("web_dev_commands.subprocess.Popen") as popen:
            webdev.executer_commande_web_dev("lance serveur django")
        assert popen.call_args.args[0][-2:] == ["runserver", "127.0.0.1:8000"]

    @pytest.mark.parametrize("formule, dernier_argument", [
        ("lance serveur http sur le réseau", "0.0.0.0"),
        ("lance serveur http 0.0.0.0", "0.0.0.0"),
        ("démarre serveur django toutes les interfaces", "0.0.0.0:8000"),
    ])
    def test_exposition_sur_reseau_sur_demande_explicite(self, formule, dernier_argument):
        with patch("web_dev_commands.subprocess.Popen") as popen:
            webdev.executer_commande_web_dev(formule)
        assert popen.call_args.args[0][-1] == dernier_argument

    def test_port_invalide(self):
        with patch("web_dev_commands.subprocess.Popen") as popen:
            reponse = webdev.executer_commande_web_dev("lance serveur http port 99999")
        popen.assert_not_called()
        assert "Port invalide" in reponse

    def test_serveurs_gardes_et_arretes(self, tmp_path, monkeypatch):
        (tmp_path / "app.py").write_text("")
        monkeypatch.chdir(tmp_path)
        processus = [MagicMock(pid=4242), MagicMock(pid=4243)]
        for faux in processus:
            faux.poll.return_value = None
        with patch("web_dev_commands.subprocess.Popen", side_effect=processus) as popen, \
             patch("web_dev_commands.subprocess.run", return_value=resultat("")) as run, \
             patch("os.killpg", create=True) as tuer_groupe:
            assert "Serveur HTTP démarré" in webdev.executer_commande_web_dev("lance serveur http")
            assert "avec app.py" in webdev.executer_commande_web_dev("lance serveur flask")
            assert len(webdev._serveurs) == 2
            reponse = webdev.executer_commande_web_dev("arrête les serveurs")
        assert popen.call_count == 2
        assert reponse == "2 serveurs de développement arrêtés"
        assert webdev._serveurs == []
        for faux in processus:
            faux.wait.assert_called_once_with(timeout=10)
        if os.name == "nt":
            assert [appel.args[0] for appel in run.call_args_list] == [
                ["taskkill", "/PID", "4242", "/T", "/F"], ["taskkill", "/PID", "4243", "/T", "/F"]]
        else:
            assert [appel.args[0] for appel in tuer_groupe.call_args_list] == [4242, 4243]
            assert popen.call_args.kwargs["start_new_session"] is True
        assert webdev.executer_commande_web_dev("stoppe le serveur") == \
            "Aucun serveur de développement lancé par Whisp n'est en cours"

    def test_arret_a_la_sortie(self):
        assert "atexit.register(arreter_serveurs)" in Path(webdev.__file__).read_text(encoding="utf-8")

    def test_squelette_express_sans_cors(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert "créée" in webdev.executer_commande_web_dev("crée api rest tâches")
        (dossier,) = [p for p in tmp_path.iterdir() if p.is_dir()]
        assert "cors" not in (dossier / "server.js").read_text(encoding="utf-8").lower()
        assert "cors" not in (dossier / "package.json").read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------- génération de fichiers
class TestGenerateursDeFichiers:
    """Composant React, page HTML, style, script, API : le nom vient de la voix, il
    devenait un chemin du projet sans contrôle (« ../../x » sortait du projet) et les
    fichiers étaient écrits par-dessus les existants."""

    @pytest.fixture
    def projet(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        return tmp_path

    @pytest.mark.parametrize("formule, cles", [
        ("crée composant react nommé bouton", ["components/Bouton.js", "components/Bouton.css"]),
        ("nouveau composant react bouton", ["components/Bouton.js"]),
        ("crée page html contact", ["contact.html"]),
        ("nouvelle page html nommée page contact", ["page_contact.html"]),
        ("crée style css principal", ["css/principal.css"]),
        ("nouveau fichier css nommé style principal", ["css/style_principal.css"]),
        ("crée script javascript main", ["js/main.js"]),
        ("nouveau fichier javascript nommé app", ["js/app.js"]),
        ("crée api rest tâches", ["tâches_api/server.js", "tâches_api/routes/api.js",
                                  "tâches_api/models/Item.js", "tâches_api/controllers/itemController.js",
                                  "tâches_api/package.json"]),
    ])
    def test_un_nom_valide_genere_les_fichiers(self, projet, formule, cles):
        reponse = webdev.executer_commande_web_dev(formule)
        assert reponse and "Erreur" not in reponse and "existe déjà" not in reponse and "valide" not in reponse
        for cle in cles:
            assert (projet / cle).is_file(), cle
        if "bouton" in formule:
            assert "function Bouton()" in (projet / "components/Bouton.js").read_text(encoding="utf-8")
        if "api rest" in formule:
            assert "cors" not in (projet / "tâches_api/server.js").read_text(encoding="utf-8").lower()

    @pytest.mark.parametrize("formule", [
        "crée composant react nommé bouton", "crée page html contact", "crée style css principal",
        "crée script javascript main", "crée api rest tâches",
    ])
    def test_un_nom_qui_est_un_chemin_est_refuse(self, projet, formule):
        reponse = webdev.executer_commande_web_dev(formule + " ../../ailleurs")
        assert "n'est pas un nom de" in reponse and "sans séparateur de chemin" in reponse
        assert list(projet.iterdir()) == []
        assert not (projet.parent / "ailleurs").exists()

    @pytest.mark.parametrize("nom", ['""', "a/b", "..", ".cache", "c:\\x", "a&calc", "x;y", "a|b",
                                     "é" * 70])
    def test_un_nom_invalide_est_refuse(self, projet, nom):
        for formule in (f"crée page html nommé {nom}", f"crée composant react nommé {nom}",
                        f"crée style css nommé {nom}", f"crée script javascript nommé {nom}",
                        f"crée api rest nommé {nom}"):
            reponse = webdev.executer_commande_web_dev(formule)
            assert any(mot in reponse for mot in ("valide", "non spécifié", "validation")), (formule, reponse)
        assert list(projet.iterdir()) == []

    def test_un_sous_dossier_qui_est_un_lien_hors_projet_est_refuse(self, tmp_path, monkeypatch):
        from tests.unit.test_fichiers_et_projets import cree_lien
        projet = tmp_path / "projet"
        ailleurs = tmp_path / "ailleurs"
        projet.mkdir()
        ailleurs.mkdir()
        cree_lien(ailleurs, projet / "css")
        monkeypatch.chdir(projet)
        reponse = webdev.executer_commande_web_dev("crée style css principal")
        assert "hors du projet" in reponse
        assert list(ailleurs.iterdir()) == []

    def test_un_composant_est_un_identifiant(self, projet):
        """Un nom à espace ou à tiret ne ferait pas un identifiant JavaScript."""
        reponse = webdev.executer_commande_web_dev("crée composant react mon bouton")
        assert "n'est pas un nom de composant React valide" in reponse
        assert list(projet.iterdir()) == []

    @pytest.mark.parametrize("formule", ["crée composant react", "crée page html", "crée style css",
                                         "crée script javascript", "crée api rest", "crée page html nommé \" \""])
    def test_sans_nom(self, projet, formule):
        assert "non spécifié" in webdev.executer_commande_web_dev(formule)
        assert list(projet.iterdir()) == []

    def test_rien_n_est_ecrase(self, projet):
        (projet / "contact.html").write_text("à moi", encoding="utf-8")
        reponse = webdev.executer_commande_web_dev("crée page html contact")
        assert reponse == "« contact.html » existe déjà : rien n'a été modifié. Choisissez un autre nom"
        assert (projet / "contact.html").read_text(encoding="utf-8") == "à moi"

    def test_un_composant_dont_le_css_existe_n_est_pas_cree_a_moitie(self, projet):
        (projet / "components").mkdir()
        (projet / "components" / "Bouton.css").write_text("à moi", encoding="utf-8")
        reponse = webdev.executer_commande_web_dev("crée composant react bouton")
        assert "existe déjà" in reponse
        assert sorted(p.name for p in (projet / "components").iterdir()) == ["Bouton.css"]
        assert (projet / "components" / "Bouton.css").read_text(encoding="utf-8") == "à moi"

    def test_une_api_dont_un_fichier_existe_n_est_pas_creee_a_moitie(self, projet):
        (projet / "tâches_api" / "routes").mkdir(parents=True)
        (projet / "tâches_api" / "routes" / "api.js").write_text("à moi", encoding="utf-8")
        reponse = webdev.executer_commande_web_dev("crée api rest tâches")
        assert "existe déjà" in reponse
        assert [p.relative_to(projet).as_posix() for p in (projet / "tâches_api").rglob("*")
                if p.is_file()] == ["tâches_api/routes/api.js"]

    def test_les_dossiers_existants_sont_reutilisables(self, projet):
        (projet / "css").mkdir()
        assert "créé" in webdev.executer_commande_web_dev("crée style css principal")
        assert (projet / "css" / "principal.css").is_file()


# ---------------------------------------------------------------- scripts d'installation
class TestInstallFfmpeg:
    def test_ni_setx_ni_script_telecharge_ni_path_modifie(self):
        arbre = ast.parse(Path(install_ffmpeg.__file__).read_text(encoding="utf-8"))
        arguments = [elt.value for noeud in ast.walk(arbre) if isinstance(noeud, ast.Call)
                     for arg in noeud.args if isinstance(arg, ast.List)
                     for elt in arg.elts if isinstance(elt, ast.Constant)]
        assert not any(argument in ("setx", "bash", "/bin/bash", "curl")
                       or (isinstance(argument, str) and "install.sh" in argument)
                       for argument in arguments)
        cibles = [ast.unparse(cible) for noeud in ast.walk(arbre)
                  if isinstance(noeud, (ast.Assign, ast.AugAssign, ast.AnnAssign))
                  for cible in getattr(noeud, "targets", [getattr(noeud, "target", None)])]
        assert not any("environ" in cible for cible in cibles)

    def test_instructions_sans_modifier_le_path(self):
        texte = install_ffmpeg.instructions_path("C:/Users/lea/ffmpeg/bin")
        assert "C:/Users/lea/ffmpeg/bin" in texte
        assert "PATH" in texte and "brew" not in texte

    def test_installation_windows_dans_le_domicile_sans_trace_temporaire(self, tmp_path, monkeypatch, capsys):
        domicile = tmp_path / "domicile"
        domicile.mkdir()
        for variable in ("HOME", "USERPROFILE"):
            monkeypatch.setenv(variable, str(domicile))

        def telecharger(url, chemin):
            with zipfile.ZipFile(chemin, "w") as archive:
                archive.writestr("ffmpeg-x/bin/ffmpeg.exe", "MZ")
                archive.writestr("ffmpeg-x/bin/ffprobe.exe", "MZ")

        with patch("install_ffmpeg.urllib.request.urlretrieve", side_effect=telecharger) as televerse, \
             patch("install_ffmpeg.shutil.rmtree", wraps=shutil.rmtree) as effacer:
            assert install_ffmpeg.install_ffmpeg_windows("https://exemple.invalid/ffmpeg.zip") is True
        televerse.assert_called_once()
        assert (domicile / "ffmpeg" / "bin" / "ffmpeg.exe").read_text() == "MZ"
        assert not (domicile / "ffmpeg" / "bin" / "ffplay.exe").exists()
        (dossier_temporaire,) = [appel.args[0] for appel in effacer.call_args_list]
        assert not Path(dossier_temporaire).exists()
        assert not Path(dossier_temporaire).is_relative_to(domicile)
        assert "ffmpeg_temp" not in str(dossier_temporaire)
        assert str(domicile / "ffmpeg" / "bin") in capsys.readouterr().out

    def test_archive_piegee_refusee(self, tmp_path, monkeypatch, capsys):
        domicile = tmp_path / "domicile"
        domicile.mkdir()
        for variable in ("HOME", "USERPROFILE"):
            monkeypatch.setenv(variable, str(domicile))

        def telecharger(url, chemin):
            with zipfile.ZipFile(chemin, "w") as archive:
                archive.writestr("../ffmpeg.exe", "MZ")

        with patch("install_ffmpeg.urllib.request.urlretrieve", side_effect=telecharger), \
             patch("install_ffmpeg.shutil.rmtree", wraps=shutil.rmtree) as effacer:
            assert install_ffmpeg.install_ffmpeg_windows("https://exemple.invalid/ffmpeg.zip") is False
        assert not domicile.joinpath("ffmpeg").exists()
        (dossier_temporaire,) = [appel.args[0] for appel in effacer.call_args_list]
        assert not Path(dossier_temporaire).exists()
        assert "inutilisable" in capsys.readouterr().out

    def test_macos_sans_homebrew_affiche_la_commande(self, capsys):
        with patch("install_ffmpeg.subprocess.run", side_effect=FileNotFoundError) as run:
            assert install_ffmpeg.install_ffmpeg_macos() is False
        assert run.call_count == 1 and run.call_args.args[0] == ["brew", "--version"]
        assert "brew install ffmpeg" in capsys.readouterr().out

    def test_macos_avec_homebrew(self):
        with patch("install_ffmpeg.subprocess.run", return_value=resultat("")) as run:
            assert install_ffmpeg.install_ffmpeg_macos() is True
        assert [appel.args[0] for appel in run.call_args_list] == [
            ["brew", "--version"], ["brew", "install", "ffmpeg"]]


class TestInstallVoskModel:
    def test_extraction_normale(self, tmp_path):
        archive = tmp_path / "modele.zip"
        with zipfile.ZipFile(archive, "w") as contenu:
            contenu.writestr("modele/README.txt", "lu")
        assert install_vosk_model.extract_zip(str(archive), str(tmp_path / "sortie")) is True
        assert (tmp_path / "sortie" / "modele" / "README.txt").read_text() == "lu"

    def test_archive_piegee_refusee(self, tmp_path):
        archive = tmp_path / "piege.zip"
        with zipfile.ZipFile(archive, "w") as contenu:
            contenu.writestr("../dehors.txt", "piégé")
        assert install_vosk_model.extract_zip(str(archive), str(tmp_path / "sortie")) is False
        assert not (tmp_path / "dehors.txt").exists()
        assert not (tmp_path / "sortie").exists() or list((tmp_path / "sortie").iterdir()) == []
