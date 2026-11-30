"""
Configuration pytest pour les tests Whisp Assistant
"""

import pytest
import sys
from pathlib import Path

# Ajouter le parent au path pour importer les modules
root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))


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
    """Input audio simulé"""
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


@pytest.fixture(autouse=True)
def bureau_inactif():
    """Aucun test ne doit agir sur le poste où la suite est lancée.

    Touches, clics, défilement, captures d'écran, presse-papiers, lancement
    d'applications, navigation et envoi direct au clavier sont neutralisés pour
    chaque test. Un test qui vérifie un de ces effets le simule lui-même : son
    simulacre, posé à l'intérieur du test, remplace celui-ci.
    """
    import contextlib
    from unittest.mock import patch

    import pyautogui
    import webbrowser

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
        yield
