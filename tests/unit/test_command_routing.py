"""
Tests du routage des commandes : ordre de la chaîne, projet courant, projet
courant obligatoire pour le développement, prononciation des réponses,
anti-écho et verrou d'exécution. Tous les handlers sont simulés : rien n'est
exécuté sur la machine, aucun texte n'est saisi.
"""

import os
import subprocess
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

import command_processor as cp
import project_management_commands as pmc
from command_processor import CommandProcessor, COMMANDE_NON_RECONNUE, MESSAGE_PAS_DE_PROJET

HANDLERS = [
    "executer_commande_projet_courant", "executer_commande_accessibilite", "executer_commande_traduction",
    "executer_commande_analyse", "executer_commande_navigateur", "executer_commande_souris",
    "executer_commande_recherche", "executer_commande_lecture_ecran", "executer_commande_clavier",
    "executer_commande_systeme", "executer_commande_productivite", "executer_commande_git",
    "executer_commande_dev", "executer_commande_projet", "executer_commande_web_dev",
    "executer_commande_database", "executer_commande_rappel", "executer_commande_fichier",
]


@pytest.fixture
def processeur():
    """Un processeur dont tous les handlers et effets sont simulés."""
    prefs = {}
    p = CommandProcessor.__new__(CommandProcessor)   # sans __init__ : pas de thread de rappels

    def sauver(cle, valeur):
        prefs[cle] = valeur

    def lire(cle, default=None):
        return prefs.get(cle, default)

    sims = {nom: MagicMock(name=nom, return_value=None) for nom in HANDLERS}
    fenetre = MagicMock(name="executer_commande_fenetre_wrapper", return_value=None)
    with patch.multiple(cp, **sims), \
         patch.object(CommandProcessor, "executer_commande_fenetre_wrapper", fenetre), \
         patch.object(cp, "web_interface_available", False), \
         patch.object(cp, "est_commande_arret_tts", return_value=False), \
         patch.object(cp, "est_commande_sortie", return_value=False), \
         patch.object(cp, "get_translation_mode", return_value=False), \
         patch.object(cp, "get_dictation_mode", return_value=False), \
         patch.object(cp, "traiter_commande_ecriture", return_value=None), \
         patch.object(cp, "est_commande_lecture_ecran", return_value=False), \
         patch.object(cp, "executer_raccourci_personnalise", return_value=False), \
         patch.object(cp, "ecrire_texte_avec_accents") as ecrire, \
         patch.object(cp, "lecture_en_cours", return_value=False), \
         patch.object(cp, "ajouter_texte_a_lire") as ajouter, \
         patch.object(cp, "interrompre_lecture") as interrompre, \
         patch.object(cp, "compteur_file_attente", return_value=0), \
         patch("config.get_preference", side_effect=lire), \
         patch("config.save_preference", side_effect=sauver), \
         patch("project_management_commands.get_preference", side_effect=lire), \
         patch("project_management_commands.save_preference", side_effect=sauver), \
         patch("database_manager.delete_user_preference", side_effect=lambda cle: prefs.pop(cle, None)):
        p._sims = sims
        p._fenetre = fenetre
        p._ecrire = ecrire
        p._ajouter = ajouter
        p._interrompre = interrompre
        yield p


class TestChaineDeCommandes:
    def test_commande_systeme_inconnue_rend_la_main(self):
        from system_commands import executer_commande_systeme
        # Avant : renvoyait toujours « Commande non reconnue », ce qui masquait
        # les 8 handlers suivants (git, rappels, fichiers…)
        assert executer_commande_systeme("crée un dossier toto") is None
        assert executer_commande_systeme("git status") is None

    def test_handler_systeme_laisse_passer_les_autres(self, processeur):
        processeur._sims["executer_commande_rappel"].return_value = "Rappel créé"
        assert processeur._executer("crée un rappel réunion dans 10 minutes", "web") == "Rappel créé"
        processeur._sims["executer_commande_rappel"].assert_called_once()

    def test_commande_inconnue_n_est_pas_saisie(self, processeur):
        resultat = processeur._executer("dis bonjour whisp", "web")
        assert resultat == COMMANDE_NON_RECONNUE
        processeur._ecrire.assert_not_called()

    def test_saisie_libre_desactivee_par_defaut(self, processeur):
        assert processeur._executer("bonjour tout le monde", "voice") == COMMANDE_NON_RECONNUE
        processeur._ecrire.assert_not_called()

    def test_saisie_libre_activee_par_preference(self, processeur):
        with patch("config.get_preference", return_value=True):
            resultat = processeur._executer("bonjour tout le monde", "voice")
        assert resultat == "Texte écrit : bonjour tout le monde"
        processeur._ecrire.assert_called_once_with("bonjour tout le monde")

    def test_projet_courant_avant_tout(self, processeur):
        """« ouvre le projet X » commence par « ouvre » : il doit passer avant la navigation."""
        processeur._sims["executer_commande_projet_courant"].return_value = "Projet courant : X"
        assert processeur._executer("ouvre le projet X", "web") == "Projet courant : X"
        processeur._fenetre.assert_not_called()

    def test_aucun_handler_ne_repond(self, processeur):
        assert processeur._executer("phrase sans rapport", "web") == COMMANDE_NON_RECONNUE
        for nom, sim in processeur._sims.items():
            if nom in ("executer_commande_git", "executer_commande_dev", "executer_commande_projet",
                       "executer_commande_web_dev", "executer_commande_database"):
                # Sans projet courant, un texte qui n'est pas du développement ne leur parvient pas
                assert sim.call_count == 0, nom
            else:
                assert sim.call_count == 1, nom


class TestProjetCourant:
    def test_git_sans_projet_est_refuse(self, processeur):
        resultat = processeur._executer("git status", "web")
        assert resultat == MESSAGE_PAS_DE_PROJET
        processeur._sims["executer_commande_git"].assert_not_called()

    def test_git_dans_le_projet_courant(self, processeur, tmp_path):
        import git_commands
        pmc.definir_projet_courant(str(tmp_path))
        reponse = MagicMock(returncode=0, stdout="ok", stderr="")
        with patch.object(subprocess, "run", return_value=reponse) as run:
            resultat = processeur._dans_projet(git_commands.executer_commande_git)("git status")
        assert "Statut Git" in resultat
        assert run.call_args.kwargs["cwd"] == str(tmp_path)
        assert os.getcwd() != str(tmp_path)   # dossier courant rétabli après la commande

    def test_handler_de_developpement_execute_dans_le_projet(self, processeur, tmp_path):
        pmc.definir_projet_courant(str(tmp_path))
        vus = []
        processeur._sims["executer_commande_git"].side_effect = lambda t: vus.append(os.getcwd()) or "fait"
        assert processeur._executer("git status", "web") == "fait"
        assert vus == [str(tmp_path)]
        assert os.getcwd() != str(tmp_path)

    def test_commande_hors_developpement_passe_outre(self, processeur):
        """Sans projet, un texte qui n'est pas du développement arrive aux handlers suivants."""
        processeur._sims["executer_commande_rappel"].return_value = "Rappel créé"
        assert processeur._executer("crée un rappel réunion dans 10 minutes", "web") == "Rappel créé"

    def test_ouvre_projet_inexistant(self, processeur):
        resultat = pmc.executer_commande_projet_courant("ouvre le projet dossier-qui-n-existe-pas")
        assert "introuvable" in resultat

    def test_ferme_et_interroge_le_projet(self, processeur, tmp_path):
        assert MESSAGE_PAS_DE_PROJET in pmc.executer_commande_projet_courant("quel est le projet courant")
        pmc.executer_commande_projet_courant(f"ouvre le projet {tmp_path}")
        assert str(tmp_path) in pmc.executer_commande_projet_courant("quel est mon projet")
        assert pmc.executer_commande_projet_courant("ferme le projet") == "Projet fermé."
        assert pmc.dossier_projet() is None

    def test_nom_de_projet_dans_le_dossier_des_projets(self, processeur, tmp_path):
        (tmp_path / "mon-site").mkdir()
        with patch("project_management_commands.dossier_projets_par_defaut", return_value=str(tmp_path)):
            assert pmc.executer_commande_projet_courant("ouvre le projet mon-site").endswith("mon-site")
            pmc.executer_commande_projet_courant("ferme le projet")


class TestGit:
    def _git_simule(self):
        return patch("git_commands._git", return_value=(True, ""))

    def test_reset_hard_exige_une_confirmation(self):
        import git_commands as git
        with patch("git_commands.dossier_projet", return_value=os.getcwd()), self._git_simule() as lancer:
            assert "confirme" in git.executer_commande_git("git reset hard")
            lancer.assert_not_called()
            git.executer_commande_git("confirme git reset hard")
            lancer.assert_called_once_with("reset", "--hard", "HEAD")

    def test_commit_sans_message_n_ouvre_pas_d_editeur(self):
        import git_commands as git
        with patch("git_commands.dossier_projet", return_value=os.getcwd()), self._git_simule() as lancer:
            assert "message" in git.executer_commande_git("git commit").lower()
            lancer.assert_not_called()

    def test_message_de_commit_garde_sa_casse(self):
        import git_commands as git
        with patch("git_commands.dossier_projet", return_value=os.getcwd()), self._git_simule() as lancer:
            git.executer_commande_git("git commit avec message Ajoute la fonctionnalité X")
        assert lancer.call_args.args == ("commit", "-m", "Ajoute la fonctionnalité X")

    def test_nom_commencant_par_un_tiret_est_refuse(self):
        import git_commands as git
        assert git.validate_branch_name("--force") is False
        assert git.validate_branch_name("feature/connexion") is True
        with patch("git_commands.dossier_projet", return_value=os.getcwd()), self._git_simule() as lancer:
            git.executer_commande_git("git checkout --force")
            lancer.assert_not_called()

    def test_git_est_lance_dans_le_projet(self, tmp_path):
        import git_commands as git
        with patch("git_commands.dossier_projet", return_value=str(tmp_path)):
            ok, _ = git._git("status")
        assert ok is False   # pas un dépôt : git répond par une erreur, proprement attrapée


class TestPrononciationDesReponses:
    def test_reponse_vocale_prononcee(self, processeur):
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        assert processeur.process_command("quelle heure est-il", source="voice") == "Il est 21:07"
        processeur._ajouter.assert_called_once_with("Il est 21:07")

    def test_reponse_web_non_prononcee_par_defaut(self, processeur):
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        processeur.process_command("quelle heure est-il", source="web")
        processeur._ajouter.assert_not_called()

    def test_reponse_web_prononcee_si_demande(self, processeur):
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        with patch("config.get_preference", return_value=True):
            processeur.process_command("quelle heure est-il", source="web")
        processeur._ajouter.assert_called_once_with("Il est 21:07")

    def test_pas_de_double_annonce(self, processeur):
        """Si le handler a déjà mis sa réponse dans la file, elle n'est pas répétée."""
        def handler(texte):
            cp.ajouter_texte_a_lire("Réponse déjà annoncée")
            return "Réponse déjà annoncée"

        processeur._sims["executer_commande_systeme"].side_effect = handler
        with patch.object(cp, "compteur_file_attente", side_effect=[7, 8]):
            processeur.process_command("quelle heure est-il", source="voice")
        processeur._ajouter.assert_called_once_with("Réponse déjà annoncée")

    @pytest.mark.parametrize("reponse", [
        "Dictée en cours... (42 caractères)", "Texte écrit : bonjour",
        "Raccourci personnalisé exécuté : x", "Traitement de la confirmation de sortie",
    ])
    def test_comptes_rendus_silencieux(self, processeur, reponse):
        processeur._sims["executer_commande_productivite"].return_value = reponse
        processeur.process_command("une commande", source="voice")
        processeur._ajouter.assert_not_called()

    def test_fin_de_dictee_annoncee_sans_le_texte(self, processeur):
        processeur._sims["executer_commande_productivite"].return_value = "Mode dictée terminé. Texte écrit : secrète"
        processeur.process_command("une commande", source="voice")
        processeur._ajouter.assert_called_once_with("Mode dictée terminé.")


class TestAntiEchoEtVerrou:
    def test_commande_vocale_ignoree_pendant_la_lecture(self, processeur):
        with patch.object(cp, "lecture_en_cours", return_value=True):
            assert processeur.process_command("quelle heure est-il", source="voice") is None
        assert all(sim.call_count == 0 for sim in processeur._sims.values())

    def test_stop_interrompt_meme_pendant_la_lecture(self, processeur):
        with patch.object(cp, "lecture_en_cours", return_value=True), \
             patch.object(cp, "est_commande_arret_tts", return_value=True):
            processeur.process_command("stop", source="voice")
        processeur._interrompre.assert_called_once()

    def test_commande_web_non_ignoree_pendant_la_lecture(self, processeur):
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        with patch.object(cp, "lecture_en_cours", return_value=True):
            assert processeur.process_command("quelle heure est-il", source="web") == "Il est 21:07"

    def test_commandes_executees_une_a_la_fois(self, processeur):
        simultanees, maximum = [0], [0]
        verrou = threading.Lock()

        def handler(texte):
            with verrou:
                simultanees[0] += 1
                maximum[0] = max(maximum[0], simultanees[0])
            time.sleep(0.05)
            with verrou:
                simultanees[0] -= 1
            return "fait"

        processeur._sims["executer_commande_systeme"].side_effect = handler
        threads = [threading.Thread(target=processeur.process_command, args=(f"cmd {i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert maximum[0] == 1

    def test_commande_vide_ignoree(self, processeur):
        assert processeur.process_command("   ") is None
        assert processeur.process_command(None) is None


class TestDeclencheursDeDictee:
    @pytest.mark.parametrize("phrase, attendu", [
        ("écris", ""), ("ecris", ""), ("écris bonjour tout le monde", "bonjour tout le monde"),
        ("note", ""), ("écris s'il te plait ceci: mon texte", "mon texte"),
        ("note rapide: acheter du pain", None),          # note, pas une dictée
        ("ouvre le bloc-notes", None),                    # contient « note »
        ("décris l'écran", None),                         # contient « écris »
        ("affiche mes notes", None), ("tape entrée", None),
    ])
    def test_declencheurs(self, phrase, attendu):
        from dictation_mode import declencheur_dictation
        assert declencheur_dictation(phrase) == attendu


class TestConfirmationDeSortie:
    @pytest.mark.parametrize("phrase", ["oui", "Oui, je confirme", "ok", "c'est ça"])
    def test_confirmations_positives(self, phrase):
        import exit_commands as e
        assert e.est_confirmation_positive(phrase) is True
        assert e.est_confirmation_negative(phrase) is False

    @pytest.mark.parametrize("phrase", ["non", "Non, pas de token", "plus tard", "non merci je préfère rester"])
    def test_confirmations_negatives(self, phrase):
        import exit_commands as e
        assert e.est_confirmation_negative(phrase) is True
        assert e.est_confirmation_positive(phrase) is False

    @pytest.mark.parametrize("phrase", ["incorrect", "token", "je n'en sais rien du tout moi"])
    def test_phrases_ambigues_ne_sont_pas_des_confirmations(self, phrase):
        import exit_commands as e
        assert e.est_confirmation_positive(phrase) is False
        assert e.est_confirmation_negative(phrase) is False


class TestRaccourcisClavier:
    def test_table_sans_cles_en_double(self):
        import shortcuts_database as s
        for os_type, apps in s.DEFAULT_RACCOURCIS.items():
            assert isinstance(apps, dict) and "global" in apps and "google meet" in apps

    def test_raccourcis_globaux_retrouves(self):
        from shortcuts_database import obtenir_raccourci
        assert obtenir_raccourci("global", "copier")
        assert obtenir_raccourci("word", "gras")
        assert obtenir_raccourci("navigateur", "nouvel onglet")


class TestNavigationFenetres:
    def test_ouverture_introuvable_rend_la_main(self):
        import window.commands as wc
        with patch.object(wc, "obtenir_applications_ouvertes", return_value=[]), \
             patch.object(wc, "basculer_vers_fenetre", return_value=False) as basculer:
            assert wc.executer_commande_fenetre("ouvre le fichier rapport.txt") is None
        # Une ouverture ne tente de lancer que la cible, après les articles
        assert basculer.call_args.kwargs.get("lancer") is True
        assert "fichier rapport.txt" in str(basculer.call_args)

    def test_bascule_introuvable_est_signalee(self):
        import window.commands as wc
        with patch.object(wc, "obtenir_applications_ouvertes", return_value=[]), \
             patch.object(wc, "basculer_vers_fenetre", return_value=False) as basculer:
            resultat = wc.executer_commande_fenetre("va sur firefox")
        assert "introuvable" in resultat
        assert all(c.kwargs.get("lancer") is False for c in basculer.call_args_list)
