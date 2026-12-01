"""
Sûreté du poste : une phrase ordinaire ne doit déclencher aucune action sur le bureau.

Chaque phrase est passée au handler concerné, appelé directement ; tous les effets
(touches, clics, lancements, applications ouvertes) sont simulés, et de toute façon
neutralisés par le filet de sécurité de conftest.
"""

import contextlib
import os
import platform as systeme_exploitation
import sys
import time
import types
import webbrowser
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PIL import Image

try:
    import cv2
except ImportError:          # OpenCV n'est pas indispensable à Whisp
    cv2 = None

import accessibility_commands as accessibilite
import browser_commands as navigateur
import keyboard_commands as clavier
import mouse_commands as souris
import pyautogui
import screen_reader as lecteur
import screen_context
import search_commands as recherche
import system_commands as systeme
import timers
import tts_module
import window.active_app as application_active
import window.commands as fenetres
import window.focus as mise_en_avant
from command_processor import COMMANDE_NON_RECONNUE

# conftest remplace ce nom par un simulacre pour chaque test : la vraie fonction est
# gardée ici, à l'import du module de test.
BASCULER = mise_en_avant.basculer_vers_fenetre

BUREAU = {"app_name": "explorer", "window_title": "Dossiers", "exe_path": "", "is_browser": False,
          "browser_name": None, "tab_url": None, "tab_title": None, "is_meet": False, "is_zoom": False,
          "is_teams": False, "is_office": False, "is_code_editor": False}
NAVIGATEUR = dict(BUREAU, app_name="chrome", window_title="Page - Google Chrome", is_browser=True,
                  browser_name="chrome", tab_title="Page")

# Les handlers, appelés directement comme la chaîne les appelle
HANDLERS = {
    "fenêtres": fenetres.executer_commande_fenetre,
    "navigateur": navigateur.executer_commande_navigateur,
    "souris": souris.executer_commande_souris,
    "clavier": clavier.executer_commande_clavier,
    "système": systeme.executer_commande_systeme,
    "accès": accessibilite.executer_commande_accessibilite,
    "recherche": recherche.executer_commande_recherche,
}


@pytest.fixture
def poste():
    """Le poste, simulé : Windows, aucune application ouverte, l'explorateur au premier
    plan (donc pas de navigateur). Tout ce qui partirait vers le poste est retenu :
    « touches » (raccourcis et touches, dans l'ordre), « actions » (clics, saisies,
    captures). Aucune application n'est lancée, aucun navigateur ouvert, aucune
    confirmation de sortie réellement demandée (elle parle et démarre un thread)."""
    touches, actions = [], []
    contextes = {navigateur: BUREAU, clavier: BUREAU}
    with contextlib.ExitStack() as pile:
        for nom in ("hotkey", "press"):
            pile.enter_context(patch.object(pyautogui, nom, side_effect=lambda *t, nom=nom: touches.append((nom,) + t)))
        for nom in ("click", "doubleClick", "rightClick", "moveTo", "scroll", "typewrite", "write",
                    "keyDown", "keyUp", "screenshot"):
            pile.enter_context(patch.object(pyautogui, nom, side_effect=lambda *a, nom=nom, **k: actions.append((nom,) + a)))
        pile.enter_context(patch.object(pyautogui, "size", return_value=(1920, 1080)))
        pile.enter_context(patch.object(systeme_exploitation, "system", return_value="Windows"))
        for module in (fenetres, souris):
            pile.enter_context(patch.object(module, "get_os_type", return_value="windows"))
        pile.enter_context(patch.object(fenetres, "obtenir_applications_ouvertes", return_value=[]))
        pile.enter_context(patch.object(fenetres, "obtenir_fenetres_ouvertes", return_value=[]))
        pile.enter_context(patch.object(fenetres, "_fenetre_active_agrandie", return_value=None))
        lancer_fenetre = pile.enter_context(patch.object(fenetres, "basculer_vers_fenetre", return_value=False))
        for module in (navigateur, clavier):
            pile.enter_context(patch.object(module, "detect_application_context",
                                            side_effect=lambda module=module: contextes[module]))
        pile.enter_context(patch.object(clavier, "obtenir_raccourci", return_value=("ctrl", "d")))
        run = pile.enter_context(patch.object(systeme.subprocess, "run"))
        popen = pile.enter_context(patch.object(systeme.subprocess, "Popen"))
        ouvrir = pile.enter_context(patch.object(webbrowser, "open"))
        for nom in ("ajouter_texte_a_lire", "preparer_feedback_court", "jouer_feedback_court"):
            pile.enter_context(patch.object(tts_module, nom))
        confirmation = pile.enter_context(patch.object(systeme, "demander_confirmation_sortie"))
        pile.enter_context(patch.object(accessibilite, "_narrateur_demarre", return_value=False))
        pile.enter_context(patch.object(accessibilite.keyboard, "press_and_release",
                                        side_effect=lambda *t: actions.append(("narrateur",) + t)))
        etat = types.SimpleNamespace(
            touches=touches, actions=actions, contextes=contextes, lancer_fenetre=lancer_fenetre,
            run=run, popen=popen, ouvrir=ouvrir, confirmation=confirmation)
        etat.executer = lambda handler, phrase: HANDLERS[handler](phrase)
        yield etat


def _est_win_chiffre(args):
    return bool(args) and args[0] == "win" and len(args) > 1 and str(args[1]).isdigit()

FENETRES = [
    {"hwnd": 11, "title": "Rapport - Word", "process_name": "winword", "pid": 101, "exe_path": "",
     "position": (0, 0, 800, 600)},
    {"hwnd": 22, "title": "WhatsApp", "process_name": "whatsapp", "pid": 102, "exe_path": "",
     "position": (100, 100, 800, 600)},
    {"hwnd": 33, "title": "Calculatrice", "process_name": "applicationframehost", "pid": 103, "exe_path": "",
     "position": (200, 200, 600, 800)},
    {"hwnd": 44, "title": "Nouveau message - Word", "process_name": "winword", "pid": 101, "exe_path": "",
     "position": (50, 50, 800, 600)},
]
APPS_DEMARRAGE = [
    ("Bloc-notes", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"),
    ("Calculatrice", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
    ("Courrier et calendrier", "Microsoft.WindowsCommunicationsApps_8wekyb3d8bbwe!App"),
    ("Visual Studio Code", "{PF}\\Microsoft VS Code\\Code.exe"),
]
DELAI_PREMIER_PLAN = 200000      # valeur du délai de verrouillage lue dans le simulacre


class _User32:
    """Fonctions de user32 : chacune est un simulacre, qui amène au premier plan la
    fenêtre prévue (« reussites ») ou lève l'erreur prévue (« erreurs »)."""

    def __init__(self, etat):
        self.etat = etat
        self.fonctions = {}

    def __getattr__(self, nom):
        if nom.startswith("_"):
            raise AttributeError(nom)
        if nom not in self.fonctions:
            self.fonctions[nom] = MagicMock(name=nom, side_effect=lambda *args: self.effet(nom, args))
        return self.fonctions[nom]

    def effet(self, nom, args):
        if nom in self.etat["erreurs"]:
            raise self.etat["erreurs"][nom]
        if nom == "SystemParametersInfoW" and args[0] == 0x2000:
            args[2].value = DELAI_PREMIER_PLAN            # lecture du délai actuel
        if nom in self.etat["reussites"]:
            self.etat["premier_plan"] = self.etat["reussites"][nom]
        return 1


@pytest.fixture
def bureau_windows():
    """Windows simulé : des fenêtres connues, une au premier plan (99), aucune touche envoyée."""
    etat = {"premier_plan": 99, "reussites": {}, "erreurs": {}}
    user32 = _User32(etat)

    gui = MagicMock()
    gui.error = type("error", (Exception,), {})
    gui.GetForegroundWindow.side_effect = lambda: etat["premier_plan"]
    gui.GetWindowPlacement.return_value = (0, 1, (0, 0), (0, 0), (0, 0, 100, 100))
    gui.SetForegroundWindow.side_effect = lambda handle: user32.effet("SetForegroundWindow", (handle,))
    con = types.SimpleNamespace(SW_SHOWMINIMIZED=2, SW_RESTORE=9, WM_SYSCOMMAND=0x112, SC_RESTORE=0xF120,
                                WM_ACTIVATE=6, WA_ACTIVE=1)
    ctypes_faux = types.SimpleNamespace(
        windll=types.SimpleNamespace(user32=user32, kernel32=MagicMock(GetCurrentThreadId=MagicMock(return_value=7))),
        c_ulong=lambda valeur=None: types.SimpleNamespace(value=valeur), byref=lambda x: x)

    touches = {}
    with contextlib.ExitStack() as pile:
        pile.enter_context(patch.dict(sys.modules, {"win32gui": gui, "win32con": con}))
        pile.enter_context(patch.object(mise_en_avant, "ctypes", ctypes_faux, create=True))
        pile.enter_context(patch.object(mise_en_avant, "time", types.SimpleNamespace(
            sleep=lambda duree: None, monotonic=time.monotonic, time=time.time)))
        pile.enter_context(patch.object(mise_en_avant, "get_os_type", return_value="windows"))
        pile.enter_context(patch.object(mise_en_avant, "obtenir_fenetres_ouvertes", side_effect=lambda: FENETRES))
        active = pile.enter_context(patch.object(mise_en_avant, "get_active_application",
                                                 return_value=("explorer", "", "")))
        pile.enter_context(patch.object(mise_en_avant, "_applications_demarrage", return_value=APPS_DEMARRAGE))
        lancer = pile.enter_context(patch.object(mise_en_avant.subprocess, "Popen"))
        for nom in ("hotkey", "press", "click", "moveTo", "keyDown", "keyUp", "typewrite", "write"):
            touches[nom] = pile.enter_context(patch.object(mise_en_avant.pyautogui, nom))
        yield {"etat": etat, "gui": gui, "user32": user32, "touches": touches, "lancer": lancer, "active": active}


def _touches_envoyees(bureau):
    return [(nom, appel.args) for nom, simulacre in bureau["touches"].items()
            for appel in simulacre.call_args_list]


class TestMiseAuPremierPlan:
    """`basculer_vers_fenetre` : jamais Win+chiffre, aucun repli qui agit sur la fenêtre au
    premier plan, la réussite annoncée seulement si la cible est au premier plan."""

    @pytest.mark.parametrize("demande, hwnd", [
        ("whatsapp", 22),       # l'ancienne « Méthode 0 » envoyait Win+1 à Win+9…
        ("calculatrice", 33),   # …puis annonçait la réussite dès qu'ApplicationFrameHost, l'hôte
        ("rapport", 11),        # de toutes les applications du Store, était au premier plan
    ])
    def test_jamais_win_chiffre(self, bureau_windows, demande, hwnd):
        # Au passage de chaque méthode, c'est une autre fenêtre qui reste au premier plan
        for methode in ("SetForegroundWindow", "SwitchToThisWindow"):
            bureau_windows["etat"]["reussites"][methode] = 99
        assert BASCULER(demande) is False
        assert _touches_envoyees(bureau_windows) == []
        bureau_windows["user32"].SendInput.assert_not_called()
        bureau_windows["user32"].mouse_event.assert_not_called()
        bureau_windows["user32"].keybd_event.assert_not_called()

    def test_aucun_repli_par_entree_simulee(self, bureau_windows):
        """Toutes les méthodes directes échouent : ni Alt+Tab, ni Alt+Espace, ni clic."""
        assert BASCULER("rapport") is False
        assert _touches_envoyees(bureau_windows) == []
        bureau_windows["user32"].SendInput.assert_not_called()
        bureau_windows["user32"].mouse_event.assert_not_called()

    def test_deja_au_premier_plan_rien_est_envoye(self, bureau_windows):
        bureau_windows["etat"]["premier_plan"] = 22
        assert BASCULER("whatsapp") is True
        assert _touches_envoyees(bureau_windows) == []
        bureau_windows["gui"].SetForegroundWindow.assert_not_called()
        bureau_windows["user32"].SwitchToThisWindow.assert_not_called()
        bureau_windows["lancer"].assert_not_called()

    def test_application_demandee_deja_au_premier_plan(self, bureau_windows):
        """« word » désigne l'application : une autre fenêtre de Word suffit, rien n'est envoyé."""
        bureau_windows["etat"]["premier_plan"] = 44
        bureau_windows["active"].return_value = ("winword", "", "")
        assert BASCULER("winword", par_titre=False, par_process=True) is True
        assert _touches_envoyees(bureau_windows) == []
        bureau_windows["gui"].SetForegroundWindow.assert_not_called()

    def test_fenetre_demandee_une_autre_fenetre_ne_suffit_pas(self, bureau_windows):
        """« rapport » désigne une fenêtre : l'autre fenêtre de Word au premier plan ne
        compte pas pour une réussite."""
        bureau_windows["etat"]["premier_plan"] = 44
        assert BASCULER("rapport") is False
        bureau_windows["gui"].SetForegroundWindow.assert_called()

    def test_reussite_sur_la_fenetre_demandee(self, bureau_windows):
        bureau_windows["etat"]["reussites"]["SetForegroundWindow"] = 22
        assert BASCULER("whatsapp") is True
        assert _touches_envoyees(bureau_windows) == []
        bureau_windows["lancer"].assert_not_called()

    def test_application_du_store_activee_par_le_menu_demarrage(self, bureau_windows):
        """Fenêtre UWP : `explorer.exe shell:AppsFolder\\<identifiant>`, puis constat."""
        def activer(*args, **options):
            bureau_windows["etat"]["premier_plan"] = 33      # l'activation a bien eu lieu
        bureau_windows["lancer"].side_effect = activer
        assert BASCULER("calculatrice") is True
        bureau_windows["lancer"].assert_called_once_with(
            ["explorer.exe", "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"], shell=False)
        assert _touches_envoyees(bureau_windows) == []

    def test_application_du_store_sans_entree_les_methodes_generales_suivent(self, bureau_windows):
        with patch.object(mise_en_avant, "_applications_demarrage", return_value=APPS_DEMARRAGE[:1]):
            bureau_windows["etat"]["reussites"]["SwitchToThisWindow"] = 33
            assert BASCULER("calculatrice") is True
        bureau_windows["lancer"].assert_not_called()

    def test_application_du_store_activee_par_un_morceau_du_titre(self, bureau_windows):
        def activer(*args, **options):
            bureau_windows["etat"]["premier_plan"] = 77
        bureau_windows["lancer"].side_effect = activer
        assert mise_en_avant._activer_application_uwp(77, "Boîte de réception - Courrier") is True
        assert bureau_windows["lancer"].call_args.args[0] == [
            "explorer.exe", "shell:AppsFolder\\Microsoft.WindowsCommunicationsApps_8wekyb3d8bbwe!App"]

    def test_application_du_store_au_titre_inconnu_rien_n_est_lance(self, bureau_windows):
        """Le titre de la fenêtre ne nomme aucune application du menu Démarrer : on ne
        lance rien, les méthodes générales suivent."""
        assert mise_en_avant._activer_application_uwp(33, "Fenêtre sans rapport") is False
        bureau_windows["lancer"].assert_not_called()

    @pytest.mark.parametrize("titre, nom, attendu", [
        ("Calculatrice", "Calculatrice", True),
        ("Courrier", "Courrier et calendrier", True),
        ("Pho", "Photos", False),              # simple début de nom : une autre application
        ("Calculatrice", "Photos", False),
    ])
    def test_le_titre_doit_nommer_l_application(self, titre, nom, attendu):
        assert mise_en_avant._titre_nomme_l_application(titre, nom) is attendu

    def test_erreur_de_setforegroundwindow_tout_est_restaure(self, bureau_windows):
        """Le délai de verrouillage du premier plan restait à 0 et les threads attachés
        quand SetForegroundWindow levait : le finally les restaure."""
        bureau_windows["etat"]["erreurs"]["SetForegroundWindow"] = RuntimeError("refusé")
        bureau_windows["etat"]["reussites"]["SwitchToThisWindow"] = 22
        assert BASCULER("whatsapp") is True
        reglages = [appel.args for appel in bureau_windows["user32"].SystemParametersInfoW.call_args_list]
        assert reglages[0][0] == 0x2000                       # lecture du délai actuel
        assert reglages[1][:2] == (0x2001, 0) and reglages[1][2].value == 0
        assert reglages[-1][:2] == (0x2001, 0)                # restauration, en dernier
        assert reglages[-1][2].value == DELAI_PREMIER_PLAN
        attache = [appel.args[2] for appel in bureau_windows["user32"].AttachThreadInput.call_args_list]
        assert attache[0] is True and attache[-1] is False

    def test_sans_windows_rien_n_est_envoye(self, bureau_windows):
        with patch.object(mise_en_avant, "get_os_type", return_value="linux"):
            assert BASCULER("whatsapp", lancer=False) is False
        assert _touches_envoyees(bureau_windows) == []


# ------------------------------------------------------------------ la table des phrases
TABLE = [
    # Fenêtres : des mots courts étaient reconnus par simple sous-chaîne
    ("fenêtres", "réduis le volume", []),
    ("fenêtres", "ouvre le dossier bureau", []),
    ("fenêtres", "débloque", []),
    ("fenêtres", "horloge", []),
    ("fenêtres", "block", []),
    ("fenêtres", "clock", []),
    ("fenêtres", "unlock", []),
    ("fenêtres", "lock", []),
    ("fenêtres", "agrandis la police", []),
    ("fenêtres", "supprime l'espace suivant le mot", []),
    ("fenêtres", "bureau", [("hotkey", "win", "d")]),
    ("fenêtres", "affiche le bureau", [("hotkey", "win", "d")]),
    ("fenêtres", "réduit la fenêtre", [("hotkey", "win", "down")]),
    ("fenêtres", "réduis", [("hotkey", "win", "down")]),
    ("fenêtres", "minimise la fenêtre", [("hotkey", "win", "down")]),
    ("fenêtres", "maximise la fenêtre", [("hotkey", "win", "up")]),
    ("fenêtres", "verrouille l'écran", [("hotkey", "win", "l")]),
    ("fenêtres", "espace suivant", [("hotkey", "win", "ctrl", "right")]),
    # Navigateur : sans navigateur au premier plan, aucune touche ne part
    ("navigateur", "mets à jour les dépendances", []),
    ("navigateur", "note rapide mettre à jour le site", []),
    ("navigateur", "mets à jour", []),
    ("navigateur", "mise à jour", []),
    ("navigateur", "actualisation", []),
    ("navigateur", "actualise la page", []),
    ("navigateur", "ferme cette page", []),
    ("navigateur", "nouvel onglet", []),
    ("navigateur", "retour", []),
    ("navigateur", "suivant", []),
    ("navigateur", "plein écran", []),
    # « page up » / « page down » pressent la touche, ils ne font pas défiler la molette
    ("souris", "page up", [("press", "pageup")]),
    ("souris", "page down", [("press", "pagedown")]),
    ("accès", "page up", [("press", "pageup")]),
    ("accès", "page down", [("press", "pagedown")]),
]


@pytest.mark.parametrize("handler, phrase, raccourcis", TABLE,
                         ids=[f"{h} : {p}" for h, p, _ in TABLE])
def test_une_phrase_ne_declenche_que_ses_touches(poste, handler, phrase, raccourcis):
    poste.executer(handler, phrase)
    assert poste.touches == raccourcis
    assert poste.actions == []                    # ni clic, ni saisie, ni capture
    poste.lancer_fenetre.assert_not_called()      # aucune application lancée ou activée
    poste.ouvrir.assert_not_called()              # aucun navigateur ouvert
    poste.run.assert_not_called()
    poste.popen.assert_not_called()
    poste.confirmation.assert_not_called()


@pytest.mark.parametrize("phrase, raccourcis", [
    ("actualise la page", [("hotkey", "f5")]),
    ("rafraîchis la page", [("hotkey", "f5")]),
    ("recharge la page", [("hotkey", "f5")]),
    ("mets à jour la page", [("hotkey", "f5")]),
    ("ferme cette page", [("hotkey", "ctrl", "w")]),
    ("fermer cette page", [("hotkey", "ctrl", "w")]),
    ("ferme la page", [("hotkey", "ctrl", "w")]),
    ("fermer la page", [("hotkey", "ctrl", "w")]),
    ("ferme l'onglet", [("hotkey", "ctrl", "w")]),
    ("nouvel onglet", [("hotkey", "ctrl", "t")]),
    ("plein écran", [("press", "f11")]),
    ("retour", [("hotkey", "alt", "left")]),
    ("suivant", [("hotkey", "alt", "right")]),
    # Même avec un navigateur au premier plan, ces phrases ne sont pas des siennes
    ("mets à jour les dépendances", []),
    ("note rapide mettre à jour le site", []),
    ("mets à jour", []),
    ("mise à jour", []),
    # Un navigateur nommé est lancé par le handler de fenêtres, pas par ici
    ("ouvre firefox", []),
    ("ouvre chrome", []),
    ("ouvre edge", []),
])
def test_touches_du_navigateur_seulement_a_un_navigateur(poste, phrase, raccourcis):
    poste.contextes[navigateur] = NAVIGATEUR
    poste.executer("navigateur", phrase)
    assert poste.touches == raccourcis
    assert not any(_est_win_chiffre(touche) for touche in poste.touches)
    assert poste.actions == []
    poste.ouvrir.assert_not_called()


def test_le_navigateur_par_defaut_s_ouvre_sur_demande(poste):
    assert poste.executer("navigateur", "ouvre le navigateur") == "Navigateur ouvert"
    poste.ouvrir.assert_called_once_with("https://www.google.com")
    assert poste.touches == []


class TestFenetres:
    """Le handler de fenêtres passe avant ceux de système et de productivité."""

    @pytest.mark.parametrize("phrase", [
        "affiche la date", "affiche mes notes", "montre mes notes", "affiche l'heure",
        "affiche le calendrier", "montre mes rappels", "affiche les tâches", "affiche mon agenda",
    ])
    def test_afficher_une_information_n_est_pas_une_navigation(self, poste, phrase):
        """« affiche mes notes » lançait Sticky Notes, « affiche la date » cherchait une
        application dont le nom contient « date »."""
        assert poste.executer("fenêtres", phrase) is None
        poste.lancer_fenetre.assert_not_called()
        poste.ouvrir.assert_not_called()

    def test_une_application_connue_se_lance_sur_affiche(self, poste):
        poste.lancer_fenetre.return_value = True
        assert poste.executer("fenêtres", "affiche chrome") == "chrome : lancement demandé"
        assert poste.lancer_fenetre.call_args.kwargs["lancer"] is True

    def test_une_autre_application_ne_se_lance_pas_sur_affiche(self, poste):
        """« affiche X », X n'étant pas une application connue : activée si elle est
        ouverte, jamais lancée."""
        poste.lancer_fenetre.return_value = True
        assert poste.executer("fenêtres", "affiche zcode") == "Navigation vers zcode réussie"
        assert poste.lancer_fenetre.call_args.args == ("zcode",)
        assert poste.lancer_fenetre.call_args.kwargs["lancer"] is False

    def test_application_connue_absente_du_menu_demarrage(self, poste):
        poste.lancer_fenetre.return_value = False
        assert "ne semble pas installé" in poste.executer("fenêtres", "ouvre firefox")

    @pytest.mark.parametrize("phrase", [
        "arrange les fenêtres côte à côte", "organise les fenêtres en cascade",
    ])
    def test_arrangement_sans_touches(self, poste, phrase):
        """Win+Gauche puis Win+Droite allaient à la même fenêtre ; le « clic droit sur la
        barre des tâches » visait le coin supérieur gauche de l'écran, puis « c » était tapé."""
        resultat = poste.executer("fenêtres", phrase)
        assert poste.touches == [] and poste.actions == []
        assert "ancre" in resultat or "clic droit" in resultat

    def test_restaure_d_un_seul_win_bas_si_la_fenetre_est_agrandie(self, poste):
        with patch.object(fenetres, "_fenetre_active_agrandie", return_value=True):
            assert poste.executer("fenêtres", "restaure la fenêtre") == "Fenêtre restaurée à sa taille normale"
        assert poste.touches == [("hotkey", "win", "down")]

    def test_restaure_ne_minimise_pas_une_fenetre_normale(self, poste):
        """Deux Win+Bas minimisaient la fenêtre dans tous les cas."""
        with patch.object(fenetres, "_fenetre_active_agrandie", return_value=False):
            assert "n'est pas agrandie" in poste.executer("fenêtres", "restaure la fenêtre")
        assert poste.touches == []

    def test_ancre_en_bas_n_envoie_rien(self, poste):
        assert "Aucun raccourci" in poste.executer("fenêtres", "ancre en bas")
        assert poste.touches == []

    @pytest.mark.parametrize("phrase, candidats, attendu", [
        ("bureau", ["bureau"], True),
        ("Bureau.", ["bureau"], True),
        ("ouvre le dossier bureau", ["bureau"], False),
        ("bureau suivant", ["bureau"], False),
        ("débloque", ["lock"], False),
        ("minimise la fenêtre du navigateur", ["minimise la fenêtre"], True),
        ("minimise la fenêtre", ["minimise la fenêtre"], True),
        ("réduis le volume", ["réduis"], False),
        ("réduis", ["réduis"], True),
        ("minimise les risques", ["minimise"], False),
        ("affiche le bureau", ["affiche le bureau", "bureau"], True),
    ])
    def test_commande_dans(self, phrase, candidats, attendu):
        assert fenetres.commande_dans(phrase, candidats) is attendu


class TestSysteme:
    VEILLE = ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]

    @pytest.mark.parametrize("phrase", ["ne mets pas en veille", "ne mets pas l'ordinateur en veille",
                                         "mets en veille sans fermer les applications",
                                         "annule la mise en veille", "n'utilise pas la mise en veille"])
    def test_une_negation_ne_met_pas_en_veille(self, poste, phrase):
        systeme.executer_commande_systeme(phrase)
        poste.run.assert_not_called()
        poste.popen.assert_not_called()

    @pytest.mark.parametrize("phrase", ["mets en veille", "mets l'ordinateur en veille", "mets le pc en veille",
                                         "mets en veille l'ordinateur", "Mets en veille."])
    def test_la_demande_explicite_met_en_veille(self, poste, phrase):
        assert systeme.executer_commande_systeme(phrase) == "Mise en veille de l'ordinateur"
        poste.run.assert_called_once_with(self.VEILLE, shell=False, check=False, capture_output=True, timeout=10)

    @pytest.mark.parametrize("phrase", ["fini", "ciao", "fin", "stoppe", "désactive", "éteins",
                                         "à la prochaine", "éteins-toi", "ferme le programme"])
    def test_mots_de_sortie_demandent_une_confirmation(self, poste, phrase):
        """Ces mots arrêtaient l'assistant sans confirmation, alors que « quitter » en demande une."""
        from config import get_running, set_running
        set_running(True)
        try:
            resultat = systeme.executer_commande_systeme(phrase)
            poste.confirmation.assert_called_once_with()
            assert "confirmation" in resultat.lower()
            assert get_running() is True
        finally:
            set_running(True)

    @pytest.mark.parametrize("phrase, programme", [
        ("ouvre le bloc-notes", "notepad"), ("ouvre la calculatrice", "calc"),
        ("ouvre l'explorateur", "explorer"), ("ouvre mes documents", "explorer"),
    ])
    def test_programmes_lances_sous_windows(self, poste, phrase, programme):
        assert systeme.executer_commande_systeme(phrase)
        poste.popen.assert_called_once_with(programme, shell=False)

    @pytest.mark.parametrize("phrase", ["ouvre le bloc-notes", "ouvre la calculatrice", "ouvre l'explorateur"])
    def test_programmes_hors_windows(self, poste, phrase):
        with patch.object(systeme_exploitation, "system", return_value="Linux"):
            resultat = systeme.executer_commande_systeme(phrase)
        assert "Windows" in resultat
        poste.popen.assert_not_called()

    def test_programme_impossible_a_lancer(self, poste):
        poste.popen.side_effect = FileNotFoundError("notepad")
        assert "Impossible de lancer notepad" in systeme.executer_commande_systeme("ouvre le bloc-notes")

    def test_capture_dans_le_dossier_des_donnees(self, poste):
        """La capture s'écrivait dans le dossier courant, celui d'où l'assistant est lancé."""
        dossier = os.path.normcase(os.path.abspath(os.path.join(os.environ["WHISP_DATA_DIR"], "captures")))
        resultat = systeme.executer_commande_systeme("prends une capture d'écran")
        nom, chemin, *reste = poste.actions[0]
        assert nom == "screenshot" and not reste
        assert os.path.normcase(os.path.dirname(os.path.abspath(chemin))) == dossier and os.path.isdir(dossier)
        assert chemin in resultat


class TestMinuteurs:
    @pytest.fixture(autouse=True)
    def aucun_minuteur(self):
        timers.annuler()
        yield
        timers.annuler()

    @pytest.mark.parametrize("phrase", ["lance une pause de 5 minutes", "pause de 5 minutes",
                                         "démarre une pause de 5 minutes", "une pause de 5 minutes"])
    def test_pause_demandee(self, phrase):
        assert "Minuteur « pause » démarré" in timers.executer_commande(phrase)
        assert [fiche["nom"] for fiche in timers.en_cours()] == ["pause"]

    @pytest.mark.parametrize("phrase", ["mets la vidéo en pause", "mets en pause", "mets la musique en pause",
                                         "mets le film en pause"])
    def test_mettre_quelque_chose_en_pause_n_est_pas_un_minuteur(self, phrase):
        """« mets la vidéo en pause » répondait « Quelle durée ? »."""
        timers.executer_commande("minuteur de 5 minutes")
        assert timers.executer_commande(phrase) is None
        assert len(timers.en_cours()) == 1

    @pytest.mark.parametrize("phrase", ["où en est la réunion", "où en est le projet", "où en est-on"])
    def test_ou_en_est_sans_minuteur(self, phrase):
        """Tout « où en est … » répondait « Aucun minuteur en cours »."""
        assert timers.executer_commande(phrase) is None

    def test_ou_en_est_le_minuteur(self):
        timers.executer_commande("minuteur pour le thé de 10 minutes")
        assert "le thé" in timers.executer_commande("où en est le minuteur")

    def test_stoppe_la_pause_n_annule_que_la_pause(self):
        timers.executer_commande("minuteur de 5 minutes")
        timers.executer_commande("lance une pause de 5 minutes")
        assert timers.executer_commande("stoppe la pause") == "Pause annulée."
        assert [fiche["nom"] for fiche in timers.en_cours()] == [""]
        assert timers.executer_commande("arrête la pause") == "Aucune pause en cours."
        assert len(timers.en_cours()) == 1


class TestNarrateur:
    """Le raccourci du Narrateur est une bascule : par sous-chaîne, « arrête le narrateur »
    le démarrait. Le Narrateur est supposé arrêté, sauf indication contraire."""
    RACCOURCI = ("narrateur", "windows+ctrl+enter")

    @pytest.mark.parametrize("phrase", ["arrête le narrateur", "stoppe le narrateur", "coupe le narrateur",
                                         "désactive le narrateur", "ferme le narrateur", "quitte le narrateur",
                                         "éteins le narrateur"])
    def test_l_arreter_ne_le_demarre_pas(self, poste, phrase):
        resultat = poste.executer("accès", phrase)
        assert self.RACCOURCI not in poste.actions
        assert "n'est pas démarré" in resultat

    @pytest.mark.parametrize("phrase", ["active le narrateur", "lance le narrateur", "démarre le narrateur",
                                         "ouvre le narrateur", "narrateur"])
    def test_il_se_demarre_sur_demande(self, poste, phrase):
        assert "activé" in poste.executer("accès", phrase)
        assert poste.actions == [self.RACCOURCI]

    def test_il_s_arrete_quand_il_tourne(self):
        with patch.object(accessibilite, "_narrateur_demarre", side_effect=[True, True]), \
                patch.object(systeme_exploitation, "system", return_value="Windows"), \
                patch.object(accessibilite.keyboard, "press_and_release") as raccourci:
            assert "arrêté" in accessibilite.executer_commande_accessibilite("arrête le narrateur")
            raccourci.assert_called_once_with("windows+ctrl+enter")
            assert "déjà actif" in accessibilite.executer_commande_accessibilite("lance le narrateur")
            raccourci.assert_called_once()          # déjà actif : rien n'est envoyé

    @pytest.mark.parametrize("phrase", ["lis l'écran", "le narrateur lit l'écran", "décris le narrateur",
                                         "supprime le rappel narrateur"])
    def test_hors_phrase_explicite_rien_ne_se_passe(self, poste, phrase):
        assert poste.executer("accès", phrase) is None
        assert self.RACCOURCI not in poste.actions

    def test_defiler_reste_un_defilement(self, poste):
        assert "Défilement" in poste.executer("accès", "défiler vers le haut")
        assert poste.actions == [("scroll", 300)]
        assert poste.touches == []


def test_recherche_de_fichier_sans_touche_ni_saisie(poste):
    """Win+F puis le nom du fichier étaient envoyés à l'application au premier plan."""
    assert "rapport" in poste.executer("recherche", "recherche fichier rapport")
    poste.popen.assert_called_once_with(["explorer.exe", "search-ms:query=rapport"], shell=False)
    assert poste.touches == [] and poste.actions == []


def test_recherche_de_fichier_hors_windows(poste):
    with patch.object(systeme_exploitation, "system", return_value="Linux"):
        assert "Windows" in poste.executer("recherche", "recherche fichier rapport")
    poste.popen.assert_not_called()
    assert poste.touches == []


class TestRaccourcisDApplication:
    """Un raccourci clavier va à la fenêtre au premier plan : nommer une application dans
    la commande (« dans Teams », « raccourci word gras ») ne l'y amène pas."""

    @pytest.mark.parametrize("phrase", [
        "couper le micro dans teams", "couper la caméra dans zoom", "lève la main dans zoom",
        "partage écran dans meet", "afficher participants dans teams", "quitter la réunion dans zoom",
        "raccourci zoom couper micro", "raccourci word gras", "raccourci excel somme automatique",
        "activer sous-titres", "épingler participant dans meet",
    ])
    def test_application_absente_du_premier_plan(self, poste, phrase):
        resultat = poste.executer("clavier", phrase)
        assert poste.touches == [], phrase
        assert "n'est pas au premier plan" in resultat, phrase

    def test_au_premier_plan_le_raccourci_est_envoye(self, poste):
        poste.contextes[clavier] = dict(BUREAU, app_name="msteams", window_title="Réunion - Microsoft Teams", is_teams=True)
        assert "dans teams" in poste.executer("clavier", "couper le micro dans teams")
        assert poste.touches == [("hotkey", "ctrl", "d")]
        poste.touches.clear()
        poste.contextes[clavier] = dict(BUREAU, app_name="winword", is_office=True)
        assert "word" in poste.executer("clavier", "raccourci word gras")
        assert poste.touches == [("hotkey", "ctrl", "d")]

    @pytest.mark.parametrize("application, contexte, attendu", [
        ("word", dict(BUREAU, app_name="winword"), True),
        ("word", dict(BUREAU, app_name="wordpad"), False),
        ("powerpoint", dict(BUREAU, app_name="powerpnt"), True),
        ("zoom", dict(BUREAU, app_name="zoom"), True),
        ("zoom", BUREAU, False),
        ("google meet", dict(NAVIGATEUR, window_title="Meet – abc-defg-hij"), True),
        ("google meet", dict(NAVIGATEUR, window_title="Réunion Zoom"), False),
        ("navigateur", NAVIGATEUR, True),
        ("navigateur", BUREAU, False),
    ])
    def test_application_au_premier_plan(self, application, contexte, attendu):
        assert clavier._application_au_premier_plan(application, contexte) is attendu


def _ocr(*lignes):
    """Résultat d'image_to_data simulé : des lignes de mots, chaque mot étant
    (texte, gauche, haut, largeur, hauteur)."""
    dict_ = {cle: [] for cle in ("level", "page_num", "block_num", "par_num", "line_num", "word_num",
                                 "left", "top", "width", "height", "conf", "text")}
    for numero, ligne in enumerate(lignes, 1):
        for texte, gauche, haut, largeur, hauteur in ligne:
            dict_["block_num"].append(1)
            dict_["par_num"].append(1)
            dict_["line_num"].append(numero)
            dict_["text"].append(texte)
            dict_["left"].append(gauche)
            dict_["top"].append(haut)
            dict_["width"].append(largeur)
            dict_["height"].append(hauteur)
    return dict_


@pytest.mark.skipif(cv2 is None, reason="OpenCV absent")
class TestEcran:
    IMAGE = Image.new("RGB", (20, 20), (255, 0, 0))

    def test_ocr_sans_resultat_renvoie_none(self):
        """Le repli prenait, par OpenCV, le contour d'interface le plus central de l'écran,
        sans tenir compte de la description : le clic suivait dessus."""
        with patch.object(screen_context, "capture_ecran", return_value=self.IMAGE), \
                patch.object(screen_context.pytesseract, "image_to_data",
                             return_value=_ocr([("Annuler", 10, 10, 60, 20)])), \
                patch.object(screen_context, "detecter_formes_geometriques") as formes:
            assert screen_context.localiser_element_ecran("bouton enregistrer") is None
        formes.assert_not_called()

    def test_ocr_en_erreur_renvoie_none(self):
        with patch.object(screen_context, "capture_ecran", return_value=self.IMAGE), \
                patch.object(screen_context.pytesseract, "image_to_data", side_effect=RuntimeError("tesseract absent")):
            assert screen_context.localiser_element_ecran("enregistrer") is None

    def test_ocr_trouve_le_texte_entier(self):
        menu = _ocr([("Fichier", 0, 0, 50, 20), ("Enregistrer", 100, 0, 90, 20), ("sous", 200, 0, 40, 20)],
                    [("Annuler", 100, 40, 70, 20)])
        with patch.object(screen_context, "capture_ecran", return_value=self.IMAGE), \
                patch.object(screen_context.pytesseract, "image_to_data", return_value=menu) as ocr:
            assert screen_context.localiser_element_ecran("enregistrer") == (145, 10)
            assert screen_context.localiser_element_ecran("Enregistrer sous") == (170, 10)
            assert screen_context.localiser_element_ecran("annule") == (135, 50)       # « Annuler »
            assert screen_context.localiser_element_ecran("enregistrer tout") is None
            assert screen_context.localiser_element_ecran("le bouton") is None
        assert ocr.call_count == 5

    def test_les_mots_doivent_etre_sur_une_meme_ligne(self):
        ecran = _ocr([("Enregistrer", 100, 0, 90, 20)], [("sous", 100, 40, 40, 20)])
        with patch.object(screen_context, "capture_ecran", return_value=self.IMAGE), \
                patch.object(screen_context.pytesseract, "image_to_data", return_value=ecran):
            assert screen_context.localiser_element_ecran("enregistrer sous") is None

    def test_un_texte_n_est_pas_une_forme(self):
        """« bouton enregistrer » : le premier rectangle de l'écran recevait le clic."""
        with patch.object(screen_context, "capture_ecran") as capture:
            assert screen_context.localiser_element_par_attributs("bouton enregistrer") is None
        capture.assert_not_called()

    def test_conversion_rvb_en_bvr(self):
        """L'image de PIL est en RVB ; donnée telle quelle à OpenCV, le rouge était lu
        comme du bleu (« clique sur le bouton rouge » cliquait sur du bleu)."""
        attendu = cv2.cvtColor(np.array(self.IMAGE), cv2.COLOR_RGB2BGR)
        assert attendu[0, 0].tolist() == [0, 0, 255]        # OpenCV attend le bleu en premier
        with patch.object(screen_context, "capture_ecran", return_value=self.IMAGE), \
                patch.object(screen_context, "detecter_formes_geometriques", return_value=[]) as formes, \
                patch.object(screen_context, "detecter_elements_par_couleur", return_value=[]) as couleurs:
            assert screen_context.localiser_element_par_attributs("bouton rouge") is None
        np.testing.assert_array_equal(formes.call_args.args[0], attendu)
        np.testing.assert_array_equal(couleurs.call_args.args[0], attendu)

    def test_elements_interactifs_en_cinq_valeurs(self):
        """Des éléments en six valeurs étaient mêlés aux autres : le repli « élément
        interactif » de la souris échouait à les lire."""
        six = (10, 20, 30, 40, 0.9, {"x": 10})
        with patch.object(screen_context, "detecter_formes_geometriques", return_value=[six]), \
                patch.object(screen_context, "detecter_elements_par_couleur", return_value=[six]):
            elements = screen_context.detecter_elements_interactifs(self.IMAGE)
        assert elements[:2] == [(10, 20, 30, 40, 0.9)] * 2
        assert all(len(element) == 5 for element in elements)


@pytest.mark.skipif(cv2 is None, reason="OpenCV absent")
class TestSouris:
    def test_bouton_enregistrer_passe_par_le_texte(self, poste):
        """« clique sur le bouton enregistrer » s'arrêtait à « bouton » : la forme était
        cherchée, sans « enregistrer ». Introuvable, aucun clic n'est fait."""
        with patch.object(souris, "localiser_element_ecran", return_value=None) as lire, \
                patch.object(souris, "localiser_element_par_attributs") as attributs, \
                patch.object(souris.mouse, "click") as clic:
            resultat = souris.executer_commande_souris("clique sur le bouton enregistrer")
        attributs.assert_not_called()
        lire.assert_called_once_with("enregistrer")
        clic.assert_not_called()
        assert "aucun clic" in resultat

    def test_bouton_enregistrer_trouve_est_clique(self, poste):
        with patch.object(souris, "localiser_element_ecran", return_value=(400, 300)) as lire, \
                patch.object(souris, "localiser_element_par_attributs") as attributs, \
                patch.object(souris.mouse, "click") as clic:
            assert "enregistrer" in souris.executer_commande_souris("clique sur le bouton enregistrer")
        lire.assert_called_once_with("enregistrer")
        attributs.assert_not_called()
        clic.assert_called_once_with('left')

    def test_bouton_droit_fait_un_clic_droit(self, poste):
        """« clique sur le bouton droit » faisait un clic gauche sur un rectangle."""
        with patch.object(souris.mouse, "click") as clic:
            assert souris.executer_commande_souris("clique sur le bouton droit") == "Clic droit effectué"
        clic.assert_called_once_with('right')

    def test_bouton_seul_ne_clique_pas(self, poste):
        with patch.object(souris.mouse, "click") as clic:
            assert "Précisez" in souris.executer_commande_souris("clique sur le bouton")
        clic.assert_not_called()

    def test_bouton_rouge_reste_une_recherche_visuelle(self, poste):
        with patch.object(souris, "localiser_element_par_attributs", return_value=None) as attributs, \
                patch.object(souris.mouse, "click") as clic:
            assert "Impossible" in souris.executer_commande_souris("clique sur le bouton rouge")
        attributs.assert_called_once_with("bouton rouge")
        clic.assert_not_called()

    def test_texte_introuvable_aucun_clic_et_message(self, poste):
        """Le repli sur le premier mot (« enregistrer ») cliquait sur « Enregistrer »
        alors que « Enregistrer sous » était demandé."""
        with patch.object(souris, "localiser_element_ecran", return_value=None) as lire, \
                patch.object(souris.mouse, "click") as clic:
            resultat = souris.executer_commande_souris("clique sur enregistrer sous")
        lire.assert_called_once_with("enregistrer sous")
        clic.assert_not_called()
        assert "aucun clic" in resultat

    def test_repli_element_interactif_deplace_la_souris(self, poste):
        with patch.object(souris, "localiser_element_ecran", return_value=None), \
                patch.object(screen_context, "detecter_elements_interactifs",
                             return_value=[(300, 200, 40, 20, 0.9)]) as interactifs:
            resultat = souris.executer_commande_souris("déplace la souris sur enregistrer")
        interactifs.assert_called_once()
        assert ("moveTo", 300, 200) in poste.actions
        assert "élément interactif" in resultat

    def test_glisser_deposer_relache_le_bouton(self, poste):
        """Une interruption d'urgence (souris dans un coin de l'écran) laissait le bouton
        gauche enfoncé."""
        with patch.object(souris.mouse, "press") as appuyer, patch.object(souris.mouse, "release") as relacher, \
                patch.object(pyautogui, "position", return_value=(0, 0)), \
                patch.object(pyautogui, "moveTo", side_effect=pyautogui.FailSafeException):
            with pytest.raises(pyautogui.FailSafeException):
                souris.executer_commande_souris("glisse jusqu'à 500 400")
        appuyer.assert_called_once_with('left')
        relacher.assert_called_once_with('left')


class TestLectureDEcran:
    """L'application au premier plan était le premier processus de la liste : l'extraction
    propre au navigateur, à l'explorateur, aux éditeurs et à Office ne s'appliquait jamais."""

    def test_processus_de_la_fenetre_active(self):
        with patch.object(lecteur, "get_active_application",
                          return_value=("chrome", "Titre - Google Chrome", "")) as active:
            assert lecteur.get_active_window_process() == ("chrome", "Titre - Google Chrome")
            assert lecteur.get_active_window_title() == "Titre - Google Chrome"
        active.assert_called()

    def test_extraction_propre_au_navigateur(self):
        with patch.object(lecteur, "get_active_application", return_value=("chrome", "Titre", "")), \
                patch.object(lecteur.pyautogui, "screenshot", return_value=Image.new("RGB", (20, 20))), \
                patch.object(lecteur, "extraire_contenu_navigateur", return_value="contenu du navigateur") as navigateur, \
                patch.object(lecteur, "extraire_contenu_generique", return_value="contenu générique") as generique, \
                patch.object(lecteur, "ajouter_texte_a_lire") as dire:
            assert "contenu du navigateur" in lecteur.lire_ecran_intelligemment()
        navigateur.assert_called_once()
        generique.assert_not_called()
        dire.assert_called_once()

    def test_erreur_de_detection_trois_valeurs(self):
        """Le except renvoyait deux valeurs, que tous les appelants dépaquettent en trois."""
        win32gui = types.SimpleNamespace(GetForegroundWindow=MagicMock(side_effect=OSError("refusé")))
        with patch.object(application_active, "get_os_type", return_value="windows"), \
                patch.dict(sys.modules, {"win32gui": win32gui}):
            assert application_active.get_active_application() == ("unknown", "", "")


class TestDansLaChaine:
    """La chaîne réelle (les effets sont neutralisés par conftest) : la phrase ordinaire
    tombe sur le handler qui la concerne, et les handlers du bureau restent silencieux.
    L'application au premier plan est simulée : sinon les handlers lisent le vrai."""

    def executer(self, phrase, premier_plan=BUREAU, **simulacres):
        from command_processor import CommandProcessor
        import command_processor as processeur
        with contextlib.ExitStack() as pile:
            pile.enter_context(patch.object(processeur, "web_interface_available", False))
            pile.enter_context(patch.object(systeme_exploitation, "system", return_value="Windows"))
            pile.enter_context(patch.object(accessibilite, "_narrateur_demarre", return_value=False))
            for module in (navigateur, clavier):
                pile.enter_context(patch.object(module, "detect_application_context", return_value=premier_plan))
            # Rien n'est ouvert : la liste réelle des fenêtres dépend du poste (et, forcé en
            # « Windows » sous Linux, tombait sur « tasklist »)
            for nom in ("obtenir_applications_ouvertes", "obtenir_fenetres_ouvertes"):
                pile.enter_context(patch.object(fenetres, nom, return_value=[]))
            for nom, simulacre in simulacres.items():
                pile.enter_context(patch.object(systeme, nom, simulacre))
            return CommandProcessor.__new__(CommandProcessor)._executer(phrase, "web")

    @pytest.mark.parametrize("phrase, debut", [
        ("affiche la date", "Nous sommes le"),
        ("affiche mes notes", ""),
        ("ne mets pas en veille", "Je ne mets pas l'ordinateur en veille"),
        ("arrête le narrateur", "Le Narrateur Windows n'est pas démarré"),
    ])
    def test_le_bon_handler_repond(self, phrase, debut):
        resultat = self.executer(phrase)
        if debut:
            assert resultat.startswith(debut), resultat
        assert resultat != COMMANDE_NON_RECONNUE, resultat
        fenetres.basculer_vers_fenetre.assert_not_called()      # le simulacre posé par conftest

    def test_les_notes_sont_affichees(self):
        assert "note" in self.executer("affiche mes notes").lower()

    def test_un_navigateur_nomme_est_lance_par_le_handler_de_fenetres(self):
        """Plus le navigateur par défaut sur google.com."""
        with patch.object(webbrowser, "open") as ouvrir:
            assert self.executer("ouvre firefox") == "firefox : lancement demandé"
        ouvrir.assert_not_called()

    def test_fini_demande_une_confirmation(self):
        from config import get_running
        demander = MagicMock(return_value=True)
        assert self.executer("fini", demander_confirmation_sortie=demander) == \
            "Demande de confirmation pour quitter l'assistant..."
        demander.assert_called_once_with()
        assert get_running() is not False

    def test_mettre_en_pause_ne_deroule_aucun_minuteur(self):
        timers.annuler()
        try:
            assert self.executer("mets la vidéo en pause") == COMMANDE_NON_RECONNUE
            assert timers.en_cours() == []
        finally:
            timers.annuler()

    def test_ferme_cette_page_sans_navigateur_n_envoie_rien(self):
        with patch.object(pyautogui, "hotkey") as raccourci:
            assert "navigateur" in self.executer("ferme cette page").lower()
        raccourci.assert_not_called()

    def test_ferme_cette_page_ferme_l_onglet(self):
        """Jamais Alt+F4, qui fermait toute la fenêtre."""
        with patch.object(pyautogui, "hotkey") as raccourci:
            assert "fermé" in self.executer("ferme cette page", premier_plan=NAVIGATEUR).lower()
        assert ("ctrl", "w") in [appel.args for appel in raccourci.call_args_list]
        assert ("alt", "f4") not in [appel.args for appel in raccourci.call_args_list]
