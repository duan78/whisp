"""
L'import de sounddevice initialise PortAudio et peut lever une erreur — pas seulement
ImportError — quand aucun serveur audio n'est disponible (runner CI sans PulseAudio,
machine sans bureau). Les modules de l'assistant doivent alors se déclarer
« indisponibles » au lieu de faire échouer leur import, ce qui empêcherait
l'application entière de démarrer.
"""

import builtins
import importlib
import sys

import pytest

ERREUR_PORTAUDIO = ("Error initializing PortAudio: Unanticipated host error "
                    "[PaErrorCode -9999]: 'PulseAudio_Initialize: Can't connect to server'")


@pytest.fixture
def sans_serveur_audio(monkeypatch):
    """Fait échouer « import sounddevice » comme sur une machine sans serveur audio."""
    importer_vrai = builtins.__import__

    def importer_piege(nom, globals=None, locals=None, fromlist=(), level=0):
        if nom == "sounddevice" or nom.startswith("sounddevice."):
            raise RuntimeError(ERREUR_PORTAUDIO)
        return importer_vrai(nom, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", importer_piege)
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    yield


def test_le_piege_fait_bien_echouer_l_import(sans_serveur_audio):
    with pytest.raises(RuntimeError, match="PortAudio"):
        import sounddevice  # noqa: F401


def test_moteur_vosk_se_declare_indisponible(sans_serveur_audio):
    import vosk_sounddevice_stt as module
    module = importlib.reload(module)
    try:
        assert module.sd is None
        assert module.SOUNDDEVICE_AVAILABLE is False
        assert "PortAudio" in module.SOUNDDEVICE_ERROR
        moteur = object.__new__(module.VoskSTTEngine)
        assert moteur._candidate_input_devices() == []
        with pytest.raises(RuntimeError, match="PortAudio"):
            moteur._open_stream(lambda *args: None)
    finally:
        importlib.reload(module)


def test_backend_universel_se_replie_sur_le_mode_web(sans_serveur_audio):
    import universal_audio_backend as module
    module = importlib.reload(module)
    try:
        info = module.get_universal_backend().get_backend_info()
        noms = [b["name"] for b in info["available_backends"]]
        assert "vosk_sounddevice" not in noms
        assert "sounddevice_google" not in noms
        assert "web_only" in noms
    finally:
        importlib.reload(module)


def test_detection_microphone_repond_false_sans_lever(sans_serveur_audio):
    import platform_audio_config as module
    module = importlib.reload(module)
    try:
        assert module.check_microphone_available() is False
        dependances = module.check_audio_dependencies()
        assert dependances.get("sounddevice") is False
    finally:
        importlib.reload(module)


def test_module_de_reconnaissance_s_importe_sans_portaudio(sans_serveur_audio):
    """L'import du module de reconnaissance ne doit lever aucune erreur."""
    import speech_recognition_module as module
    module = importlib.reload(module)
    try:
        assert module.SOUNDDEVICE_AVAILABLE is False
        assert module.sd is None
    finally:
        importlib.reload(module)
