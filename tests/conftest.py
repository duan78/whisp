"""
Configuration pytest pour les tests Whisp Assistant

Deux garanties pour la machine où la suite est lancée :

- **aucune donnée personnelle n'est touchée** : avant tout import d'un module de
  l'application, le dossier personnel (~/.whisp, ~/Documents…) et le dossier des
  données (base, sauvegardes) sont redirigés vers un dossier temporaire ;
- **aucun effet sur le poste** : touches, clics, son, sous-processus, réseau,
  notifications, lancement d'applications sont bloqués pour chaque test (voir
  « bureau_inactif »). Un test qui vérifie un de ces effets le simule lui-même :
  son simulacre, posé à l'intérieur du test, remplace celui-ci. Un test qui a
  réellement besoin d'un effet le déclare par la fixture « effets_exterieurs ».
"""

import atexit
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

# --- Isolation des données, avant tout import de l'application -----------------
# `Path.home()` et `expanduser("~")` lisent HOME (POSIX) et USERPROFILE (Windows).
DOSSIER_ESSAI = tempfile.mkdtemp(prefix="whisp_tests_")
_accueil = os.path.join(DOSSIER_ESSAI, "accueil")
_donnees = os.path.join(DOSSIER_ESSAI, "donnees")
os.makedirs(_accueil)
os.makedirs(_donnees)
for _variable in ("HOME", "USERPROFILE"):
    os.environ[_variable] = _accueil
os.environ["WHISP_DATA_DIR"] = _donnees


@atexit.register
def _supprimer_dossier_essai():
    # Les journaux de l'application tiennent leurs fichiers ouverts : fermés d'abord, sinon
    # le dossier ne peut pas être retiré sous Windows
    logging.shutdown()
    for _ in range(5):
        shutil.rmtree(DOSSIER_ESSAI, ignore_errors=True)
        if not os.path.exists(DOSSIER_ESSAI):
            break
        time.sleep(0.2)


# Ajouter le parent au path pour importer les modules
root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))


# --- Effets extérieurs ---------------------------------------------------------
class EffetExterieurInterdit(RuntimeError):
    """Un test a tenté d'agir sur le poste : processus, réseau, son…"""


class _GardeEffets:
    """Refuse un effet et le retient : l'application avalant souvent les exceptions,
    le test est mis en échec à la fin, même si l'appel n'a rien fait remonter."""

    def __init__(self):
        self.tentatives = []
        self.autorises = set()

    def refuser(self, effet, detail):
        if effet in self.autorises:
            return
        self.tentatives.append(f"{effet} : {detail}")
        raise EffetExterieurInterdit(f"effet extérieur bloqué — {effet} : {detail}")


_garde_courante = None      # posée par bureau_inactif, lue par effets_exterieurs


@pytest.fixture
def effets_exterieurs():
    """Ensemble des effets autorisés pour ce test (« subprocess », « reseau », « son »,
    « notification »). À n'utiliser que pour un effet réellement inoffensif."""
    return _garde_courante.autorises


@pytest.fixture
def garde_effets():
    """La garde elle-même : réservé aux tests du filet."""
    return _garde_courante


@pytest.fixture
def mock_config():
    """Configuration de test"""
    from config import WhispConfig
    config = WhispConfig()
    config.running = True
    config.stt_engine = "speechrecognition"
    config.tts_engine = "gtts"
    return config


@pytest.fixture
def mock_validator():
    """Validateur de test"""
    from input_validation import InputValidator
    return InputValidator()


@pytest.fixture
def sample_audio_input():
    """Entrée audio simulée"""
    return b"fake audio data for testing"


@pytest.fixture
def sample_commands():
    """Commandes de test"""
    return {
        "safe": "ouvre notepad",
        "with_injection": "ouvre notepad && rm -rf /",
        "with_path_traversal": "ouvre ../../etc/passwd",
    }


@pytest.fixture
def temp_log_dir(tmp_path):
    """Répertoire temporaire pour les logs de test"""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    return log_dir


# Modules dont l'import a échoué pendant la session : il n'est pas retenté à chaque test.
# Un import en échec n'est pas mis en cache par Python, et celui de sounddevice, sous Linux
# sans serveur audio, cherche PortAudio avec « ldconfig -p » avant d'échouer.
_MODULES_ABSENTS = set()


def _module(nom):
    """Module importable, ou None s'il manque de cette installation."""
    import importlib
    if nom in _MODULES_ABSENTS:
        return None
    try:
        return importlib.import_module(nom)
    except Exception:
        _MODULES_ABSENTS.add(nom)
        return None


@pytest.fixture(autouse=True)
def bureau_inactif():
    """Aucun test ne doit agir sur le poste où la suite est lancée.

    Touches, clics, défilement, captures d'écran, presse-papiers, lancement
    d'applications, navigation et envoi direct au clavier sont neutralisés pour
    chaque test, ainsi que tout sous-processus, toute connexion réseau, toute
    sortie son et toute notification. Un test qui vérifie un de ces effets le
    simule lui-même : son simulacre, posé à l'intérieur du test, remplace
    celui-ci.
    """
    import contextlib
    import socket
    import subprocess
    from unittest.mock import patch

    import pyautogui
    import webbrowser

    # Les modules facultatifs sont cherchés AVANT d'armer le filet : charger une
    # bibliothèque peut interroger le système (sounddevice cherche PortAudio avec
    # « ldconfig -p » sous Linux) — c'est l'interpréteur qui charge, pas le test qui agit.
    sounddevice = _module("sounddevice")
    pyttsx3 = _module("pyttsx3")
    winsound = _module("winsound")
    plyer_notification = _module("plyer.notification")
    application_active = _module("window.active_app")
    if sounddevice is None and "sounddevice" not in sys.modules:
        # L'application sonde sounddevice par des imports paresseux (à chaque lecture) :
        # une fois l'échec constaté, ces imports échouent aussitôt au lieu de recharger.
        # Une entrée None dans sys.modules est le mécanisme prévu pour cela.
        sys.modules["sounddevice"] = None

    global _garde_courante
    garde = _GardeEffets()
    _garde_courante = garde

    class _PopenGarde(subprocess.Popen):
        def __init__(self, args, *autres, **options):
            garde.refuser("subprocess", repr(args if args is not None else options.get("args")))
            super().__init__(args, *autres, **options)

    def _interdire(effet):
        def refus(*args, **kwargs):
            garde.refuser(effet, "")
        return refus

    _getaddrinfo = socket.getaddrinfo
    _nom_machine = socket.gethostname().lower()

    def _est_local(hote):
        hote = str(hote or "").lower().rstrip(".")
        return (not hote or hote in ("localhost", "::1") or hote.startswith("127.")
                or hote == _nom_machine)

    def _refuser_connexion(hote, port):
        """Boucle locale autorisée (asyncio s'y crée un tube interne), sauf vers les ports
        de l'application elle-même : un test ne doit jamais joindre une instance réelle."""
        if not _est_local(hote) or (port is not None and 5000 <= int(port) < 5020):
            garde.refuser("reseau", f"connexion vers {hote}:{port}")

    def _getaddrinfo_garde(hote, *args, **kwargs):
        if not _est_local(hote):
            garde.refuser("reseau", f"résolution de {hote}")
        return _getaddrinfo(hote, *args, **kwargs)

    _connect = socket.socket.connect
    _connect_ex = socket.socket.connect_ex

    def _connect_garde(soi, adresse):
        hote = adresse[0] if isinstance(adresse, tuple) else adresse
        port = adresse[1] if isinstance(adresse, tuple) and len(adresse) > 1 else None
        _refuser_connexion(hote, port)
        return _connect(soi, adresse)

    def _connect_ex_garde(soi, adresse):
        hote = adresse[0] if isinstance(adresse, tuple) else adresse
        port = adresse[1] if isinstance(adresse, tuple) and len(adresse) > 1 else None
        _refuser_connexion(hote, port)
        return _connect_ex(soi, adresse)

    actions = (
        "press", "write", "hotkey", "keyDown", "keyUp", "typewrite", "hold", "click", "doubleClick",
        "rightClick", "middleClick", "tripleClick", "mouseDown", "mouseUp", "moveTo", "moveRel", "dragTo",
        "scroll", "hscroll", "screenshot", "alert", "confirm", "prompt",
    )
    with contextlib.ExitStack() as pile:
        for nom in actions:
            pile.enter_context(patch.object(pyautogui, nom))
        pile.enter_context(patch.object(webbrowser, "open"))
        for cible in ("keyboard.press_and_release", "keyboard.press", "keyboard.write", "keyboard.send",
                      "mouse_commands.mouse.click", "mouse_commands.mouse.press", "mouse_commands.mouse.release",
                      "pyperclip.copy", "pyperclip.paste", "os.startfile", "text_processing._send_input",
                      "window.commands.basculer_vers_fenetre", "window.focus.basculer_vers_fenetre",
                      "window_manager.basculer_vers_fenetre",
                      "text_processing._planifier_restauration", "text_processing._rendre_presse_papiers"):
            try:
                simulacre = patch(cible, create=True)
            except Exception:
                continue        # module absent de cette installation
            pile.enter_context(simulacre)

        # Processus : tout passe par subprocess.Popen (run, call, check_output, os.popen…)
        pile.enter_context(patch.object(subprocess, "Popen", _PopenGarde))
        pile.enter_context(patch.object(os, "system", _interdire("subprocess")))

        # Réseau : résolution hors machine et toute connexion
        pile.enter_context(patch.object(socket, "getaddrinfo", _getaddrinfo_garde))
        pile.enter_context(patch.object(socket.socket, "connect", _connect_garde))
        pile.enter_context(patch.object(socket.socket, "connect_ex", _connect_ex_garde))

        # Son : flux et lecteurs sounddevice, voix système, haut-parleur Windows
        if sounddevice is not None:
            def classe_garde(nom):
                classe = getattr(sounddevice, nom)

                class Garde(classe):
                    def __init__(self, *args, **kwargs):
                        garde.refuser("son", nom)
                        super().__init__(*args, **kwargs)
                return Garde

            for nom in ("OutputStream", "InputStream", "Stream", "PlayRecStream"):
                if hasattr(sounddevice, nom):
                    pile.enter_context(patch.object(sounddevice, nom, classe_garde(nom)))
            for nom in ("play", "rec", "playrec"):
                if hasattr(sounddevice, nom):
                    pile.enter_context(patch.object(sounddevice, nom, _interdire("son")))
        if pyttsx3 is not None:
            pile.enter_context(patch.object(pyttsx3, "init", _interdire("son")))
        if winsound is not None:
            for nom in ("PlaySound", "Beep"):
                if hasattr(winsound, nom):
                    pile.enter_context(patch.object(winsound, nom, _interdire("son")))

        # Notifications de bureau
        if plyer_notification is not None and hasattr(plyer_notification, "notify"):
            pile.enter_context(patch.object(plyer_notification, "notify", _interdire("notification")))

        # L'application au premier plan ne doit dépendre ni du poste, ni de ce que
        # l'utilisateur a ouvert, ni d'un appel système (xdotool sous Linux) : elle est
        # simulée. Un test qui la vérifie pose son propre simulacre, qui remplace celui-ci.
        if application_active is not None:
            from unittest.mock import MagicMock
            originale = application_active.get_active_application
            simulacre = MagicMock(name="application_active", return_value=("unknown", "", ""))
            for module in list(sys.modules.values()):
                if getattr(module, "get_active_application", None) is originale:
                    try:
                        pile.enter_context(patch.object(module, "get_active_application", simulacre))
                    except (AttributeError, TypeError):
                        continue

        yield

    _garde_courante = None
    assert not garde.tentatives, (
        "Effets extérieurs tentés pendant le test (à simuler, ou à autoriser par "
        "effets_exterieurs) :\n" + "\n".join(garde.tentatives))
