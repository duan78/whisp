"""
Tests du routage des commandes : ordre de la chaîne, projet courant, projet
courant obligatoire pour le développement, prononciation des réponses,
anti-écho et verrou d'exécution. Tous les handlers sont simulés : rien n'est
exécuté sur la machine, aucun texte n'est saisi.
"""

import contextlib
import os
import subprocess
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
import pyautogui

import command_processor as cp
import mot_declencheur
import project_management_commands as pmc
from command_processor import CommandProcessor, COMMANDE_NON_RECONNUE, MESSAGE_PAS_DE_PROJET

HANDLERS = [
    "executer_commande_projet_courant", "executer_commande_accessibilite", "executer_commande_traduction",
    "executer_commande_rappel", "executer_commande_minuteur", "executer_commande_raccourci",
    "executer_commande_analyse", "executer_commande_navigateur", "executer_commande_souris",
    "executer_commande_recherche", "executer_commande_lecture_ecran", "executer_commande_clavier",
    "executer_commande_systeme", "executer_commande_productivite", "executer_commande_git",
    "executer_commande_dev", "executer_commande_projet", "executer_commande_web_dev",
    "executer_commande_database", "executer_commande_fichier",
]


@pytest.fixture
def processeur():
    """Un processeur dont tous les handlers et effets sont simulés.

    Le mot déclencheur y est désactivé : les tests envoient des commandes vocales
    « nues ». Son comportement est couvert par TestMotDeclencheur.
    """
    prefs = {}
    p = CommandProcessor.__new__(CommandProcessor)   # sans __init__ : pas de thread de rappels

    def sauver(cle, valeur):
        prefs[cle] = valeur

    def lire(cle, default=None):
        return prefs.get(cle, default)

    sims = {nom: MagicMock(name=nom, return_value=None) for nom in HANDLERS}
    fenetre = MagicMock(name="executer_commande_fenetre_wrapper", return_value=None)
    simulacres = [
        patch.multiple(cp, **sims),
        patch.object(CommandProcessor, "executer_commande_fenetre_wrapper", fenetre),
        patch.object(cp, "web_interface_available", False),
        patch.object(cp, "est_commande_arret_tts", return_value=False),
        patch.object(cp, "est_commande_sortie", return_value=False),
        patch.object(cp, "get_translation_mode", return_value=False),
        patch.object(cp, "get_dictation_mode", return_value=False),
        patch.object(cp, "traiter_commande_ecriture", return_value=None),
        patch.object(cp, "est_commande_lecture_ecran", return_value=False),
        patch.object(cp, "executer_raccourci_personnalise", return_value=False),
        patch.object(cp, "ecrire_texte_avec_accents"),
        patch.object(cp, "lecture_en_cours", return_value=False),
        patch.object(cp, "ajouter_texte_a_lire"),
        patch.object(cp, "interrompre_lecture"),
        patch.object(cp, "compteur_file_attente", return_value=0),
        patch.object(cp, "jouer_bip"),
        patch("mot_declencheur.est_actif", return_value=False),
        patch("config.get_preference", side_effect=lire),
        patch("config.save_preference", side_effect=sauver),
        patch("project_management_commands.get_preference", side_effect=lire),
        patch("project_management_commands.save_preference", side_effect=sauver),
        patch("database_manager.delete_user_preference", side_effect=lambda cle: prefs.pop(cle, None)),
    ]
    with contextlib.ExitStack() as pile:
        ecrire = pile.enter_context(simulacres[10])
        ajouter = pile.enter_context(simulacres[12])
        interrompre = pile.enter_context(simulacres[13])
        for element in simulacres[:10] + simulacres[11:12] + simulacres[14:]:
            pile.enter_context(element)
        p._sims = sims
        p._fenetre = fenetre
        p._ecrire = ecrire
        p._ajouter = ajouter
        p._interrompre = interrompre
        p._pile = pile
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

    def test_git_est_lance_dans_le_projet(self, tmp_path, effets_exterieurs):
        import git_commands as git
        effets_exterieurs.add("subprocess")     # « git status », en lecture seule sur un dossier vide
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
            assert wc.executer_commande_fenetre("ouvre le tableur mystere") is None
        # Une ouverture ne tente de lancer que la cible, après les articles
        assert basculer.call_args.kwargs.get("lancer") is True
        assert "tableur mystere" in str(basculer.call_args)

    def test_bascule_introuvable_est_signalee(self):
        import window.commands as wc
        with patch.object(wc, "obtenir_applications_ouvertes", return_value=[]), \
             patch.object(wc, "basculer_vers_fenetre", return_value=False) as basculer:
            resultat = wc.executer_commande_fenetre("va sur firefox")
        assert "introuvable" in resultat
        assert all(c.kwargs.get("lancer") is False for c in basculer.call_args_list)


class TestMotDeclencheur:
    """L'écoute est continue : seules les phrases adressées à l'assistant (« Whisp… »)
    sont traitées, le reste de ce qui est dit dans la pièce est ignoré en silence."""

    @pytest.fixture
    def avec_mot(self, processeur):
        processeur._pile.enter_context(patch("mot_declencheur.est_actif", return_value=True))
        processeur._pile.enter_context(patch("mot_declencheur.reglages", return_value=(True, "whisp")))
        mot_declencheur.fermer_fenetre()
        yield processeur
        mot_declencheur.fermer_fenetre()

    def test_module_extraction(self):
        for phrase, reste in {
            "whisp quelle heure est-il": "quelle heure est-il",
            "Whisp, s'il te plaît, ouvre le bloc-notes": "ouvre le bloc-notes",
            "wisp ouvre le bloc-notes": "ouvre le bloc-notes",
            "salut whisp quelle heure est-il": "quelle heure est-il",
            "whisp": "",
        }.items():
            assert mot_declencheur.extraire(phrase, "whisp") == (True, reste), phrase

    def test_module_rejette_les_autres_phrases(self):
        for phrase in ("quelle heure est-il", "ouvre le bloc-notes", "whisky", "ouest",
                       "il fait beau", "oui", "vipère", "arrête la dictée"):
            assert mot_declencheur.extraire(phrase, "whisp") == (False, ""), phrase

    def test_module_accepte_les_transcriptions_proches(self):
        for transcription in ("wisp", "ouisp", "hwisp", "whispe", "houisse", "wissp"):
            assert mot_declencheur.extraire(f"{transcription} quelle heure est-il", "whisp")[0]

    def test_mot_dans_la_phrase_la_commande_est_traitee(self, avec_mot):
        avec_mot._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        assert avec_mot.process_command("Whisp, quelle heure est-il", source="voice") == "Il est 21:07"
        avec_mot._sims["executer_commande_systeme"].assert_called_once_with("quelle heure est-il")

    def test_phrase_sans_mot_ignoree_en_silence(self, avec_mot):
        # Avant : toute phrase entendue était traitée, et répondait « Commande non reconnue » à voix haute
        assert avec_mot.process_command("il fait beau aujourd'hui", source="voice") is None
        assert all(sim.call_count == 0 for sim in avec_mot._sims.values())
        assert not avec_mot._ajouter.called

    def test_mot_seul_ouvre_une_fenetre_et_bipe(self, avec_mot):
        assert avec_mot.process_command("whisp", source="voice") is None
        assert mot_declencheur.dans_fenetre(consommer=False)
        avec_mot._interrompre.assert_not_called()

    def test_commande_dans_la_fenetre_puis_fermeture(self, avec_mot):
        avec_mot.process_command("wisp", source="voice")
        assert avec_mot.process_command("quelle heure est-il", source="voice") == COMMANDE_NON_RECONNUE
        # La fenêtre se referme après la première phrase
        assert avec_mot.process_command("et maintenant ouvre le bloc-notes", source="voice") is None

    def test_stop_fonctionne_sans_le_mot(self, avec_mot):
        """« stop » passe outre le mot déclencheur : une lecture en cours est interrompue."""
        avec_mot._pile.enter_context(patch.object(cp, "est_commande_arret_tts", return_value=True))
        avec_mot._pile.enter_context(patch.object(cp, "lecture_en_cours", return_value=True))
        avec_mot.process_command("stop", source="voice")
        avec_mot._interrompre.assert_called_once()

    def test_dictée_sans_mot(self, avec_mot):
        """En dictée, tout ce qui est dit est dicté : pas de mot déclencheur."""
        avec_mot._pile.enter_context(patch.object(cp, "get_dictation_mode", return_value=True))
        dictee = avec_mot._pile.enter_context(patch.object(cp, "traiter_dictee", return_value="Dictée en cours"))
        assert avec_mot.process_command("bonjour tout le monde", source="voice") == "Dictée en cours"
        dictee.assert_called_once_with("bonjour tout le monde")

    def test_commande_web_pas_soumise_au_mot(self, processeur):
        processeur._pile.enter_context(patch("mot_declencheur.est_actif", return_value=True))
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        assert processeur.process_command("quelle heure est-il", source="web") == "Il est 21:07"

    def test_filtre_tombe_en_repli_silencieux(self, processeur):
        """Un défaut du filtre ne doit jamais bloquer les commandes."""
        processeur._pile.enter_context(patch("mot_declencheur.est_actif", return_value=True))
        processeur._pile.enter_context(patch("mot_declencheur.extraire", side_effect=RuntimeError("panne")))
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21:07"
        assert processeur.process_command("quelle heure est-il", source="voice") == "Il est 21:07"


class TestArretDUrgence:
    def test_fail_safe_interrompt_la_chaine(self, processeur):
        """La souris dans un coin de l'écran interrompt l'automatisation : c'est l'arrêt
        d'urgence de PyAutoGUI. Il est annoncé, et les handlers suivants ne sont pas essayés
        (ils pourraient reprendre le déplacement interrompu)."""
        processeur._sims["executer_commande_souris"].side_effect = pyautogui.FailSafeException()
        resultat = processeur._executer("clique sur le bouton", "web")
        assert "arrêt d'urgence" in resultat
        processeur._sims["executer_commande_recherche"].assert_not_called()
        processeur._sims["executer_commande_clavier"].assert_not_called()


class TestRappelsEtMinuteursEnTete:
    """« définis un rappel … » partait en recherche web, « lance un pomodoro » en
    navigation entre applications (lancement d'une application), « combien de temps
    reste-t-il » au modèle de langage."""

    def test_rappel_avant_la_recherche_web(self, processeur):
        processeur._sims["executer_commande_rappel"].return_value = "C'est noté : réunion, dans 1 heure."
        assert processeur._executer("définis un rappel de réunion dans une heure", "web") == \
            "C'est noté : réunion, dans 1 heure."
        processeur._sims["executer_commande_recherche"].assert_not_called()

    def test_minuteur_avant_la_navigation_et_le_modele(self, processeur):
        processeur._sims["executer_commande_minuteur"].return_value = "Pomodoro de 25 minutes démarré."
        assert processeur._executer("lance un pomodoro", "web") == "Pomodoro de 25 minutes démarré."
        processeur._fenetre.assert_not_called()
        processeur._sims["executer_commande_analyse"].assert_not_called()
        processeur._sims["executer_commande_productivite"].assert_not_called()


class TestChatWeb:
    """La route du chat s'exécute dans un fil de son pool, avec le processeur réel : un test
    qui simule ce processeur ne voit pas ce qu'il reçoit."""

    def test_une_commande_du_chat_ne_demande_pas_le_mot_declencheur(self, processeur):
        """Le chat web appelait process_command sans préciser la source : la commande partait
        pour une phrase du micro et, sans mot déclencheur, était ignorée en silence."""
        import time

        import web_interface

        processeur._pile.enter_context(patch("mot_declencheur.est_actif", return_value=True))
        processeur._sims["executer_commande_systeme"].return_value = "Il est 21 h 07"
        web_interface.set_command_processor(processeur)
        try:
            reponse = web_interface.app.test_client().post("/process_command", json={"command": "quelle heure est-il"})
            assert reponse.get_json() == {"success": True}
            limite = time.monotonic() + 5
            while not processeur._sims["executer_commande_systeme"].called and time.monotonic() < limite:
                time.sleep(0.01)
        finally:
            web_interface.set_command_processor(None)
        processeur._sims["executer_commande_systeme"].assert_called_once_with("quelle heure est-il")


class TestRaccourcisPersonnelsEnTete:
    def test_avant_le_navigateur(self, processeur):
        """« crée un raccourci mail pour ouvre gmail » ouvrait Gmail au lieu de créer le raccourci."""
        processeur._sims["executer_commande_raccourci"].return_value = "Raccourci « mail » créé"
        assert processeur._executer("crée un raccourci mail pour ouvre gmail", "web") == "Raccourci « mail » créé"
        processeur._sims["executer_commande_navigateur"].assert_not_called()
        processeur._sims["executer_commande_clavier"].assert_not_called()
