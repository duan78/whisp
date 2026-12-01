"""
Précision du déclenchement : une commande ne réagit qu'aux phrases qui la visent. Chaque test
correspond à un détournement constaté — un raccourci clavier envoyé à l'application au premier
plan, un clic, un mode activé, un texte saisi à la place d'une action. Tous les effets sont
simulés : rien n'est pressé, cliqué, saisi ni lancé.
"""

import contextlib
from unittest.mock import patch

import pytest

import accessibility_commands as accessibilite
import system_commands
import analysis_commands as traduction
import browser_commands
import dictation_mode
import keyboard_commands as clavier
import mouse_commands

BUREAU = {"app_name": "explorer", "window_title": "Dossiers", "exe_path": "", "is_browser": False,
          "browser_name": None, "tab_url": None, "tab_title": None, "is_meet": False, "is_zoom": False,
          "is_teams": False, "is_office": False, "is_code_editor": False, "is_terminal": False}


@pytest.fixture(autouse=True)
def aucune_traduction_reelle():
    """Jamais d'appel réel à la traduction : il toucherait le réseau et le presse-papiers."""
    with patch.object(traduction, "traduire_texte", return_value="hello"):
        yield


@pytest.fixture
def clavier_simule():
    """Le handler clavier, des touches simulées, aucune visioconférence au premier plan."""
    touches, raccourcis = [], []

    def faux_raccourci(application, action):
        raccourcis.append((application, action))
        return ("ctrl", "z") if action == "annuler" else ("ctrl", "d")

    with contextlib.ExitStack() as pile:
        pile.enter_context(patch.object(clavier.pyautogui, "press", side_effect=lambda t: touches.append(t)))
        pile.enter_context(patch.object(clavier.pyautogui, "hotkey", side_effect=lambda *t: touches.append("+".join(t))))
        pile.enter_context(patch.object(clavier, "detect_application_context", return_value=BUREAU))
        pile.enter_context(patch.object(clavier, "obtenir_raccourci", side_effect=faux_raccourci))
        yield touches, raccourcis


class TestClavier:
    def test_annuler_fait_ctrl_z_et_pas_echap(self, clavier_simule):
        """« annuler » était attrapé par la liste de la touche Échap et pressait Échap."""
        touches, raccourcis = clavier_simule
        for phrase in ("annuler", "annule"):
            touches.clear()
            clavier.executer_commande_clavier(phrase)
            assert touches == ["ctrl+z"], phrase
            assert raccourcis[-1] == ("global", "annuler"), phrase

    def test_echap_reste_echap(self, clavier_simule):
        touches, _ = clavier_simule
        clavier.executer_commande_clavier("échappe")
        assert touches == ["escape"]

    def test_pas_de_raccourci_sans_visioconference(self, clavier_simule):
        """Sans visioconférence nommée ni détectée, le raccourci de Google Meet partait à
        l'application au premier plan, quelle qu'elle soit."""
        touches, raccourcis = clavier_simule
        for phrase in ("couper le micro", "couper la caméra", "lève la main", "partage écran"):
            touches.clear()
            resultat = clavier.executer_commande_clavier(phrase)
            assert touches == [], phrase
            assert "Aucune application de visioconférence" in resultat, phrase
        assert raccourcis == []

    def test_l_application_nommee_au_premier_plan_est_utilisee(self, clavier_simule):
        touches, raccourcis = clavier_simule
        teams = dict(BUREAU, app_name="msteams", window_title="Réunion - Microsoft Teams", is_teams=True)
        with patch.object(clavier, "detect_application_context", return_value=teams):
            clavier.executer_commande_clavier("couper le micro dans teams")
        assert raccourcis == [("teams", "activer/désactiver micro")]
        assert touches == ["ctrl+d"]

    def test_l_application_nommee_hors_premier_plan_ne_recoit_rien(self, clavier_simule):
        """« dans Teams » ne place pas Teams au premier plan : son raccourci partait à
        l'application au premier plan, quelle qu'elle soit."""
        touches, raccourcis = clavier_simule
        resultat = clavier.executer_commande_clavier("couper le micro dans teams")
        assert touches == [] and raccourcis == []
        assert "Teams n'est pas au premier plan" in resultat

    def test_muet_sans_micro_coupe_le_son_du_systeme(self, clavier_simule):
        touches, raccourcis = clavier_simule
        for phrase in ("muet", "couper le son"):
            touches.clear()
            assert "Son du système" in clavier.executer_commande_clavier(phrase)
            assert touches == ["volumemute"], phrase
        assert raccourcis == []


class TestAccessibilite:
    def test_lire_l_ecran_ne_lance_pas_le_narrateur(self):
        """« lis l'écran » démarrait le Narrateur Windows, qui parle par-dessus l'assistant.
        La lecture de l'écran revient au handler dédié, plus loin dans la chaîne."""
        phrases = ("lis l'écran", "lire l'écran", "lecture d'écran", "lis le contenu de l'écran",
                   "active la lecture", "lis l'écran à partir de Bienvenue")
        with patch.object(accessibilite.keyboard, "press_and_release") as narrateur:
            for phrase in phrases:
                assert accessibilite.executer_commande_accessibilite(phrase) is None, phrase
        narrateur.assert_not_called()

    def test_narrateur_quand_il_est_nomme(self):
        """Le Narrateur est supposé arrêté : son raccourci est une bascule, envoyée seulement
        si l'état demandé n'est pas déjà le sien."""
        with patch.object(accessibilite.keyboard, "press_and_release") as narrateur, \
                patch.object(accessibilite, "_narrateur_demarre", return_value=False), \
                patch.object(accessibilite.platform, "system", return_value="Windows"):
            resultat = accessibilite.executer_commande_accessibilite("active le narrateur")
        narrateur.assert_called_once_with("windows+ctrl+enter")
        assert "Narrateur" in resultat

    def test_tape_une_touche_ne_saisit_pas_le_mot(self):
        """« tape entrée » saisissait le mot « entrée » dans l'application active."""
        with patch.object(accessibilite, "ecrire_texte_avec_accents") as ecrire:
            for phrase in ("tape entrée", "tape échap", "taper tab", "tape un clic"):
                assert accessibilite.executer_commande_accessibilite(phrase) is None, phrase
        ecrire.assert_not_called()

    @pytest.mark.parametrize("phrase, texte", [
        ("dicte bonjour", "bonjour"),
        ("écris Bonjour toi", "Bonjour toi"),
        ("tape le rapport", "le rapport"),
        ("saisir deux mots", "deux mots"),
    ])
    def test_dictee_immediate(self, phrase, texte):
        with patch.object(accessibilite, "ecrire_texte_avec_accents") as ecrire:
            resultat = accessibilite.executer_commande_accessibilite(phrase)
        ecrire.assert_called_once_with(texte)
        assert resultat == f"Texte dicté : {texte}"

    def test_ecris_dans_une_langue_est_une_traduction(self):
        with patch.object(accessibilite, "ecrire_texte_avec_accents") as ecrire:
            assert accessibilite.executer_commande_accessibilite("écris en anglais bonjour") is None
            assert accessibilite.executer_commande_accessibilite("écris en anglais") is None
        ecrire.assert_not_called()

    def test_ecris_en_majuscules_est_une_dictee(self):
        """« écris en majuscules » est une mise en forme dictée, pas une langue."""
        with patch.object(accessibilite, "ecrire_texte_avec_accents") as ecrire:
            accessibilite.executer_commande_accessibilite("écris en majuscules bonjour")
        ecrire.assert_called_once_with("en majuscules bonjour")


class TestPhrasesDeTraduction:
    @pytest.mark.parametrize("phrase, langue, texte", [
        ("traduis en anglais bonjour", "anglais", "bonjour"),
        ("traduis en anglais Bonjour tout le monde", "anglais", "Bonjour tout le monde"),
        ("traduis en anglais : hello", "anglais", "hello"),
        ("traduis en espagnol bonjour tout le monde", "espagnol", "bonjour tout le monde"),
        ("écris en anglais bonjour", "anglais", "bonjour"),
        ("dis en italien grazie mille", "italien", "grazie mille"),
        ("comment dit-on au revoir en allemand", "allemand", "au revoir"),
        ("comment dit-on au revoir en allemand ?", "allemand", "au revoir"),
        ("traduis en francais hello", "français", "hello"),
        ("traduis en anglais britannique bonjour", "anglais britannique", "bonjour"),
        ("traduis en chinois simplifié bonjour", "chinois simplifié", "bonjour"),
        ("traduis en klingon bonjour", "klingon", "bonjour"),
    ])
    def test_traduction_immediate(self, phrase, langue, texte):
        assert traduction.est_commande_traduction(phrase) == (langue, texte)

    @pytest.mark.parametrize("phrase, langue", [
        ("traduis en anglais", "anglais"),
        ("traduis en klingon", "klingon"),
        ("écris en anglais", "anglais"),
        ("commence la traduction en italien", "italien"),
        ("mode traduction en espagnol", "espagnol"),
        ("active le mode traduction en japonais", "japonais"),
        ("je voudrais traduire en russe", "russe"),
        ("j'aimerais écrire en portugais", "portugais"),
    ])
    def test_activation_du_mode(self, phrase, langue):
        assert traduction.langue_du_mode_traduction(phrase) == langue
        assert traduction.est_commande_traduction(phrase) is None

    @pytest.mark.parametrize("phrase", [
        "écris en majuscules", "écris en gras", "écris en majuscules bonjour",
        "mets en ligne la vidéo", "met en favori cette page", "traduis ce texte",
        "dis en rire de cette histoire", "écris une lettre",
    ])
    def test_ce_n_est_pas_une_traduction(self, phrase):
        assert traduction.langue_du_mode_traduction(phrase) is None
        assert traduction.est_commande_traduction(phrase) is None

    def test_une_langue_inconnue_ne_separe_pas_le_texte(self):
        """« traduis en klingon » : la langue tient en un mot, il n'y a rien à traduire."""
        assert traduction.est_commande_traduction("traduis en klingon") is None

    def test_execution_traduit_avant_d_activer_le_mode(self):
        with contextlib.ExitStack() as pile:
            traduire = pile.enter_context(patch.object(traduction, "traduire_texte", return_value="hello"))
            mode = pile.enter_context(patch.object(traduction, "activer_mode_traduction"))
            ecrire = pile.enter_context(patch.object(traduction, "ecrire_texte_avec_accents"))
            pile.enter_context(patch.object(traduction, "get_translation_mode", return_value=False))
            resultat = traduction.executer_commande_traduction("traduis en anglais bonjour")
        assert resultat == "Traduit en anglais : hello"
        traduire.assert_called_once_with("anglais", "bonjour")
        ecrire.assert_called_once_with("hello")
        mode.assert_not_called()

    def test_execution_langue_seule_active_le_mode(self):
        with patch.object(traduction, "activer_mode_traduction", return_value="Mode traduction activé en anglais.") as mode, \
                patch.object(traduction, "get_translation_mode", return_value=False):
            assert traduction.executer_commande_traduction("traduis en anglais") == "Mode traduction activé en anglais."
            assert traduction.executer_commande_traduction("écris en majuscules") is None
        mode.assert_called_once_with("anglais")

    def test_erreur_annoncee_et_jamais_saisie(self):
        """Sans clé API, le message d'erreur était saisi dans l'application active."""
        erreur = "Erreur: Clé API Mistral non configurée."
        with patch.object(traduction, "traduire_texte", return_value=erreur), \
                patch.object(traduction, "ecrire_texte_avec_accents") as ecrire, \
                patch.object(traduction, "get_translation_mode", return_value=False):
            assert traduction.executer_commande_traduction("traduis en anglais bonjour") == erreur
        ecrire.assert_not_called()

    def test_erreur_en_fin_de_traduction_conserve_le_texte(self):
        erreur = "Erreur: Clé API Mistral non configurée."
        with patch.object(traduction, "traduire_texte", return_value=erreur), \
                patch.object(traduction, "ecrire_texte_avec_accents") as ecrire, \
                patch.object(traduction, "get_translation_text", return_value="bonjour"), \
                patch.object(traduction, "get_target_language", return_value="anglais"), \
                patch.object(traduction, "set_translation_mode") as mode:
            resultat = traduction.terminer_traduction()
        ecrire.assert_not_called()
        assert resultat.startswith(erreur)
        assert "conservé" in resultat
        mode.assert_not_called()

    def test_traduction_reussie_est_saisie(self):
        with patch.object(traduction, "ecrire_texte_avec_accents") as ecrire, \
                patch.object(traduction, "get_translation_text", return_value="bonjour"), \
                patch.object(traduction, "get_target_language", return_value="anglais"), \
                patch.object(traduction, "set_translation_mode") as mode:
            assert traduction.terminer_traduction() == "Traduit en anglais : hello"
        ecrire.assert_called_once_with("hello")
        mode.assert_called_once_with(False)

    def test_fin_de_traduction(self):
        """En mode traduction, « c'est tout » ne termine la traduction que s'il est dit seul."""
        with contextlib.ExitStack() as pile:
            terminer = pile.enter_context(patch.object(traduction, "terminer_traduction", return_value="Traduit"))
            ajouter = pile.enter_context(patch.object(traduction, "traiter_texte_traduction", return_value="Ajouté"))
            pile.enter_context(patch.object(traduction, "get_translation_mode", return_value=True))
            phrase = "après tout c'est tout à fait normal"
            assert traduction.executer_commande_traduction(phrase) == "Ajouté"
            assert traduction.executer_commande_traduction("c'est tout") == "Traduit"
            assert traduction.executer_commande_traduction("Voilà.") == "Traduit"
        ajouter.assert_called_once_with(phrase)
        assert terminer.call_count == 2


class TestNavigateur:
    def test_retour_ne_reagit_qu_a_sa_phrase(self):
        """« supprime le rappel précédent » envoyait Alt+Gauche au navigateur."""
        with patch.object(browser_commands.pyautogui, "hotkey") as raccourci:
            for phrase in ("supprime le rappel précédent", "continue le rapport", "retourne voir le fichier"):
                assert browser_commands.executer_commande_navigateur(phrase) is None, phrase
        raccourci.assert_not_called()

    def test_site_au_mot_pres(self):
        """« va sur xbox » n'ouvre pas le site « x », « va sur meetup » pas « meet »."""
        with patch.object(browser_commands.webbrowser, "open") as ouvrir, \
                patch.object(browser_commands.pyautogui, "hotkey") as raccourci:
            browser_commands.executer_commande_navigateur("va sur xbox")
            browser_commands.executer_commande_navigateur("va sur meetup")
        ouvrir.assert_not_called()
        raccourci.assert_not_called()


class TestMiseEnVeille:
    @pytest.mark.parametrize("systeme, commande", [
        ("Windows", ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]),
        ("Darwin", ["pmset", "sleepnow"]),
        ("Linux", ["systemctl", "suspend"]),
    ])
    def test_chaque_systeme_a_sa_commande(self, systeme, commande):
        """Sous Linux et macOS, l'appel à rundll32 levait une erreur : « commande non reconnue »."""
        with patch.object(system_commands.platform, "system", return_value=systeme), \
                patch.object(system_commands.subprocess, "run") as run:
            assert system_commands.executer_commande_systeme("mets en veille") == "Mise en veille de l'ordinateur"
        run.assert_called_once_with(commande, shell=False, check=False, capture_output=True, timeout=10)

    def test_commande_absente(self):
        with patch.object(system_commands.platform, "system", return_value="Linux"), \
                patch.object(system_commands.subprocess, "run", side_effect=FileNotFoundError("systemctl")):
            assert "impossible" in system_commands.executer_commande_systeme("mets en veille")


class TestSouris:
    def test_appuie_sur_une_touche_ne_clique_pas(self):
        """« appuie sur entrée » cherchait le mot « entrée » à l'écran et cliquait dessus."""
        with patch.object(mouse_commands.mouse, "click") as clic:
            for phrase in ("appuie sur entrée", "sélectionne le texte", "va sur wikipédia"):
                assert mouse_commands.executer_commande_souris(phrase) is None, phrase
        clic.assert_not_called()

    @pytest.mark.parametrize("phrase", ["monte le volume", "monte le son", "descends le prix",
                                        "monte dans le train", "descendre l'escalier"])
    def test_monte_et_descends_ne_defilent_que_dits_seuls(self, phrase):
        """« monte » et « descends » ne défilent la page que seuls, pas au début d'une phrase."""
        assert mouse_commands.executer_commande_souris(phrase) is None

    @pytest.mark.parametrize("phrase, unites", [("monte", 3), ("descends", -3), ("vers le haut", 3)])
    def test_mots_seuls_defilent(self, phrase, unites):
        with patch.object(mouse_commands, "get_os_type", return_value="linux"), \
                patch.object(mouse_commands.pyautogui, "scroll") as defile:
            assert mouse_commands.executer_commande_souris(phrase) is not None
        defile.assert_called_once_with(unites)

    @pytest.mark.parametrize("systeme, unites", [("windows", -360), ("linux", -3)])
    def test_defilement_de_trois_crans(self, systeme, unites):
        """Sous Windows, pyautogui.scroll attend le delta brut de la molette : 120 par cran."""
        with patch.object(mouse_commands, "get_os_type", return_value=systeme), \
                patch.object(mouse_commands.pyautogui, "scroll") as defile:
            mouse_commands.executer_commande_souris("défile vers le bas")
        defile.assert_called_once_with(unites)


class TestFinDeDictee:
    def test_formes_avec_article(self):
        """« arrête la dictée », « stop la dictée » ne terminaient pas la dictée : tout
        continuait à être dicté, phrase d'arrêt comprise."""
        with patch.object(dictation_mode, "terminer_dictee", return_value="Dictée terminée") as terminer, \
                patch.object(dictation_mode, "get_dictated_text", return_value="bonjour"):
            for phrase in ("arrête la dictée", "stop la dictée", "fin de la dictée", "termine la dictée"):
                assert dictation_mode.traiter_dictee(phrase) == "Dictée terminée", phrase
        assert terminer.call_count == 4

    def test_la_dictee_continue_sans_phrase_arret(self):
        with patch.object(dictation_mode, "terminer_dictee") as terminer:
            dictation_mode.traiter_dictee("la réunion est reportée")
        terminer.assert_not_called()
