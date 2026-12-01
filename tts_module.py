"""
Module de synthèse vocale (Text-to-Speech) pour l'assistant Whisp.

Moteurs pris en charge :
  - piper     : voix neurale hors ligne, rapide et naturelle (piper-tts ; la voix,
                ~60 Mo, est téléchargée une seule fois dans ~/.whisp/piper_voices)
  - edge_tts  : voix Microsoft très naturelle, en ligne
  - pyttsx3   : voix du système (SAPI5 sous Windows, espeak sous Linux)
  - gtts      : Google TTS, en ligne
  - coqui     : Coqui TTS, hors ligne mais très lourd (torch) — optionnel
  - macos_say : commande `say` de macOS
  - espeak    : commande `espeak` de Linux

Toute la lecture passe par une file traitée par un unique thread : une seule
phrase à la fois, quel que soit le thread appelant, et un seul moteur qui parle.
Si le moteur choisi échoue (réseau coupé, module absent…), la phrase est
reprise automatiquement par un moteur de repli disponible.
"""

import asyncio
import hashlib
import importlib
import importlib.util
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import warnings
import wave
from pathlib import Path

from os_detection import is_windows, is_mac, is_linux
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity, catch_errors

logger = logging.getLogger("whisp.tts")
error_handler = get_error_handler()


class MoteurIndisponible(Exception):
    """Le moteur demandé ne peut pas fonctionner sur cette machine."""


# ==============================================================================
# MOTEURS
# ==============================================================================

MOTEURS_TTS = ("piper", "edge_tts", "pyttsx3", "gtts", "coqui", "macos_say", "espeak")

INFOS_MOTEURS = {
    "piper": {
        "nom": "Piper",
        "hors_ligne": True,
        "description": "Voix neurale hors ligne, rapide et naturelle. La voix (~60 Mo) est téléchargée au premier usage.",
    },
    "edge_tts": {
        "nom": "Edge-TTS",
        "hors_ligne": False,
        "description": "Voix Microsoft très naturelle. Nécessite une connexion Internet.",
    },
    "pyttsx3": {
        "nom": "Voix système",
        "hors_ligne": True,
        "description": "Voix intégrée au système (SAPI5 sous Windows, espeak sous Linux).",
    },
    "gtts": {
        "nom": "Google TTS",
        "hors_ligne": False,
        "description": "Voix de Google Traduction. Nécessite une connexion Internet.",
    },
    "coqui": {
        "nom": "Coqui TTS",
        "hors_ligne": True,
        "description": "Voix neurale lourde (torch, plusieurs Go). Optionnelle : pip install coqui-tts",
    },
    "macos_say": {
        "nom": "macOS « say »",
        "hors_ligne": True,
        "description": "Commande `say` de macOS.",
    },
    "espeak": {
        "nom": "espeak",
        "hors_ligne": True,
        "description": "Commande `espeak` de Linux.",
    },
}

# Ordre d'essai du moteur par défaut et ordre de repli : le hors ligne léger d'abord.
ORDRE_PAR_DEFAUT = ("piper", "pyttsx3", "edge_tts", "gtts", "macos_say", "espeak", "coqui")
# Moteurs qui confient le texte à un service en ligne (Microsoft, Google)
MOTEURS_EN_LIGNE = frozenset({"edge_tts", "gtts"})

# Vitesse de parole : facteur commun à tous les moteurs (1.0 = normale).
# Les moteurs système le convertissent en mots/minute via VITESSE_BASE_WPM.
FACTEUR_MIN, FACTEUR_MAX = 0.5, 2.0
VITESSE_BASE_WPM = {"pyttsx3": 180, "macos_say": 180, "espeak": 160}
tts_rate = {moteur: 1.0 for moteur in MOTEURS_TTS}

LONGUEUR_MAX_TEXTE = 3000
ATTENTE_MODELE_S = 10.0      # attente maximale de la voix Piper avant de replier sur un autre moteur
MAX_FICHIERS_CACHE = 400

# ==============================================================================
# ÉTAT
# ==============================================================================

# Moteur par défaut : Piper (voix neurale hors ligne). Si le module ou la voix ne
# sont pas disponibles, initialiser_tts bascule sur le meilleur moteur disponible
# (voir ORDRE_PAR_DEFAUT) ; le choix de l'utilisateur en base reste prioritaire.
tts_engine_type = "piper"
tts_is_speaking = False       # True pendant une lecture
tts_queue = queue.Queue()
tts_thread = None
tts_thread_running = False

tts_lock = threading.RLock()  # une seule lecture à la fois, quel que soit le thread appelant
_etat_lock = threading.Lock()
_nb_textes_ajoutes = 0        # permet de savoir si un handler a déjà mis sa réponse dans la file
_preferences_chargees = False
_volume = 1.0
_langue = "fr"
_echecs_signales = set()
_feedback_court = ""

# Bibliothèques des moteurs, importées à la demande (des tests patchent ces globales)
pyttsx3 = None
gTTS = None
edge_tts = None
piper_tts = None
pygame = None
_imports_tentes = set()
_modules_testes = {}

# Lecture audio
_sounddevice = None
_numpy = None
_flux_actif = None           # "sounddevice" | "pygame" pendant une lecture
_processus_actif = None      # lecteur externe (say, espeak, ffplay) en cours

# pyttsx3 : un moteur fraîchement créé par phrase (un moteur réutilisé ne parle
# plus sur certaines versions de SAPI5), et jamais deux en même temps.
_pyttsx3_actif = None
_voix_pyttsx3 = None


def _log_web(message, type="info"):
    """Publie un message dans le journal de l'interface web, si elle est chargée."""
    web = sys.modules.get("web_interface")
    if web is not None and hasattr(web, "log_to_web"):
        try:
            web.log_to_web(message, type)
        except Exception:
            pass


def _sauver_preference(cle, valeur):
    try:
        from config import save_preference
        save_preference(cle, valeur)
    except Exception as e:
        logger.debug(f"Préférence '{cle}' non sauvegardée : {e}")


def _lire_preference(cle, default=None):
    try:
        from config import get_preference
        valeur = get_preference(cle)
        return default if valeur is None else valeur
    except Exception:
        return default


def _charger_preferences():
    """Lit une seule fois les préférences TTS depuis la base de données."""
    global tts_engine_type, _volume, _langue, edge_tts_voice, piper_model_name
    global _preferences_chargees
    if _preferences_chargees:
        return
    with _etat_lock:
        if _preferences_chargees:
            return
        for moteur in MOTEURS_TTS:
            valeur = _lire_preference(f"tts_rate_{moteur}")
            if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) and valeur > 0:
                tts_rate[moteur] = float(valeur)
        volume = _lire_preference("tts_volume")
        if isinstance(volume, (int, float)) and not isinstance(volume, bool) and 0.0 <= volume <= 1.0:
            _volume = float(volume)
        langue = _lire_preference("tts_langue")
        if isinstance(langue, str) and re.fullmatch(r"[a-z]{2,3}", langue):
            _langue = langue
        voix_edge = _lire_preference("tts_voice_edge_tts")
        if isinstance(voix_edge, str) and voix_edge:
            edge_tts_voice = voix_edge
        voix_piper = _lire_preference("tts_voice_piper")
        if isinstance(voix_piper, str) and voix_piper:
            piper_model_name = voix_piper
        sauve = _lire_preference("tts_engine")
        if sauve in MOTEURS_TTS:
            tts_engine_type = sauve
        _preferences_chargees = True


def _module_importable(nom):
    if nom not in _modules_testes:
        try:
            ok = importlib.util.find_spec(nom) is not None
        except (ImportError, ValueError, AttributeError):
            ok = False
        _modules_testes[nom] = ok
    return _modules_testes[nom]


def _importer_modules():
    """Importe les bibliothèques des moteurs. Une valeur déjà présente n'est jamais
    remplacée (les tests patchent ces globales) et un import échoué n'est pas retenté."""
    global gTTS
    for nom_module, nom_globale in (("pyttsx3", "pyttsx3"), ("edge_tts", "edge_tts"), ("piper", "piper_tts")):
        if globals()[nom_globale] is not None or nom_module in _imports_tentes:
            continue
        _imports_tentes.add(nom_module)
        try:
            globals()[nom_globale] = importlib.import_module(nom_module)
        except Exception as e:
            logger.debug(f"Module {nom_module} non disponible : {e}")
    # gTTS : on garde la classe (et non le module) dans la globale
    if gTTS is None and "gtts" not in _imports_tentes:
        _imports_tentes.add("gtts")
        try:
            from gtts import gTTS as classe_gTTS
            gTTS = classe_gTTS
        except Exception as e:
            logger.debug(f"Module gtts non disponible : {e}")


def _pygame_disponible():
    """Importe pygame à la demande (repli de lecture audio uniquement)."""
    global pygame
    if pygame is None and "pygame" not in _imports_tentes:
        _imports_tentes.add("pygame")
        try:
            import pygame as module_pygame
            pygame = module_pygame
        except Exception:
            pygame = None
    return pygame is not None


def _charger_lecteur():
    """Retourne (sounddevice, numpy), l'un ou l'autre valant None s'il est indisponible.

    NumPy est chargé indépendamment de sounddevice : l'import de sounddevice initialise
    PortAudio et échoue quand aucun serveur audio n'est disponible (Linux sans bureau),
    alors que NumPy reste nécessaire (synthèse, fichiers son)."""
    global _sounddevice, _numpy
    if _numpy is None and "numpy" not in _imports_tentes:
        _imports_tentes.add("numpy")
        try:
            import numpy as np
            _numpy = np
        except Exception as e:
            logger.debug(f"numpy indisponible : {e}")
    if _sounddevice is None:
        try:
            import sounddevice as sd
            _sounddevice = sd
        except Exception as e:
            logger.debug(f"Lecture audio sounddevice indisponible : {e}")
    return _sounddevice, _numpy


def _verifier_lecteur():
    """(ok, raison) : au moins un moyen de lire un fichier audio."""
    if _charger_lecteur()[0] is not None or _pygame_disponible():
        return True, ""
    if is_mac() and shutil.which("afplay"):
        return True, ""
    if shutil.which("ffplay"):
        return True, ""
    return False, "Aucun moyen de lecture audio (pip install sounddevice)"


def moteur_tts_disponible(moteur):
    """Retourne (disponible, raison) pour un moteur de synthèse vocale."""
    _importer_modules()
    if moteur == "piper":
        if piper_tts is None and not _module_importable("piper"):
            return False, "piper-tts n'est pas installé (pip install piper-tts)"
        return _verifier_lecteur()
    if moteur == "edge_tts":
        if edge_tts is None and not _module_importable("edge_tts"):
            return False, "edge-tts n'est pas installé (pip install edge-tts)"
        return _verifier_lecteur()
    if moteur == "gtts":
        if gTTS is None and not _module_importable("gtts"):
            return False, "gTTS n'est pas installé (pip install gTTS)"
        return _verifier_lecteur()
    if moteur == "pyttsx3":
        if pyttsx3 is None and not _module_importable("pyttsx3"):
            return False, "pyttsx3 n'est pas installé (pip install pyttsx3)"
        if is_linux():
            import ctypes.util
            if not (ctypes.util.find_library("espeak") or ctypes.util.find_library("espeak-ng")):
                return False, "Bibliothèque espeak absente (apt install espeak-ng)"
        return True, ""
    if moteur == "coqui":
        if TTS_API is None and not _module_importable("TTS"):
            return False, "Coqui TTS n'est pas installé (pip install coqui-tts)"
        return _verifier_lecteur()
    if moteur == "macos_say":
        if not is_mac() or not shutil.which("say"):
            return False, "La commande `say` n'est disponible que sur macOS"
        return True, ""
    if moteur == "espeak":
        if not shutil.which("espeak"):
            return False, "La commande `espeak` n'est pas installée (apt install espeak-ng)"
        return True, ""
    return False, f"Moteur TTS inconnu : {moteur}"


def lister_moteurs_tts():
    """Décrit les moteurs TTS pour l'interface (disponibilité, réglages courants)."""
    _charger_preferences()
    moteurs = []
    for moteur in MOTEURS_TTS:
        disponible, raison = moteur_tts_disponible(moteur)
        info = INFOS_MOTEURS[moteur]
        moteurs.append({
            "id": moteur,
            "nom": info["nom"],
            "description": info["description"],
            "hors_ligne": info["hors_ligne"],
            "disponible": disponible,
            "raison": raison,
            "actif": moteur == tts_engine_type,
        })
    return moteurs


def _ordonnancer_moteurs(courant):
    """Ordre d'essai : le moteur choisi d'abord, puis les replis. Un moteur qui envoie le
    texte à un service en ligne n'est jamais un repli automatique : il ne sert que s'il est
    choisi lui-même, ou si l'option « moteurs_tts_en_ligne » est activée."""
    moteurs = [courant] + [m for m in ORDRE_PAR_DEFAUT if m != courant]
    if not _moteurs_en_ligne_autorises():
        moteurs = [courant] + [m for m in moteurs[1:] if m not in MOTEURS_EN_LIGNE]
    return moteurs


def _moteurs_en_ligne_autorises():
    try:
        return _lire_preference("moteurs_tts_en_ligne", False) is True
    except Exception:
        return False


def _meilleur_moteur_disponible():
    autorises = _moteurs_en_ligne_autorises()
    for moteur in ORDRE_PAR_DEFAUT:
        if moteur in MOTEURS_EN_LIGNE and not autorises:
            continue
        if moteur_tts_disponible(moteur)[0]:
            return moteur
    return None


def _facteur_vitesse(moteur):
    return min(FACTEUR_MAX, max(FACTEUR_MIN, float(tts_rate.get(moteur, 1.0))))


def _preparer_texte(texte):
    texte_propre = re.sub(r"\s+", " ", str(texte or "")).strip()
    if len(texte_propre) > LONGUEUR_MAX_TEXTE:
        logger.warning(f"Texte TTS tronqué à {LONGUEUR_MAX_TEXTE} caractères")
        texte_propre = texte_propre[:LONGUEUR_MAX_TEXTE - 1].rstrip() + "…"
    return texte_propre


def _decouper_phrases(texte):
    phrases = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", texte) if p.strip()]
    return phrases or [texte]


def _set_speaking(valeur):
    global tts_is_speaking
    with _etat_lock:
        tts_is_speaking = valeur
        if not valeur:
            _armer_garde_echo()


# Une lecture terminée, le micro ignore encore ce temps : les haut-parleurs et la salle
# rendent la fin de la voix de l'assistant, que la reconnaissance finalisait ~0,5 s après.
GARDE_ECHO_S = 0.6
_garde_echo_jusqu_a = 0.0


def _armer_garde_echo():
    global _garde_echo_jusqu_a
    _garde_echo_jusqu_a = time.monotonic() + GARDE_ECHO_S


def echo_possible():
    """Vrai pendant une lecture et juste après : le micro risque alors de réentendre la voix
    de l'assistant dans les haut-parleurs."""
    return lecture_en_cours() or time.monotonic() < _garde_echo_jusqu_a


def lecture_en_cours():
    """True si une phrase est en cours de lecture ou en attente dans la file."""
    return tts_is_speaking or not tts_queue.empty()


# ==============================================================================
# LECTURE AUDIO (commune à tous les moteurs qui produisent un son)
# ==============================================================================

def _decoder_avec_ffmpeg(chemin):
    if not shutil.which("ffmpeg"):
        raise RuntimeError("Impossible de décoder le fichier audio (pip install soundfile ou installez ffmpeg)")
    sortie = _fichier_temporaire("wav")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(chemin),
             "-acodec", "pcm_s16le", str(sortie)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=60, check=True,
        )
        return _lire_wav(sortie)
    finally:
        _supprimer(sortie)


def _lire_wav(chemin):
    """Lit un WAV PCM 16 bits avec la bibliothèque standard -> (données int16, fréquence)."""
    with wave.open(str(chemin), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise RuntimeError("WAV non PCM 16 bits")
        canaux = wav.getnchannels()
        brut = wav.readframes(wav.getnframes())
    np = _numpy_obligatoire()
    donnees = np.frombuffer(brut, dtype=np.int16)
    if canaux > 1:
        donnees = donnees.reshape(-1, canaux)
    return donnees, wav.getframerate()


def _numpy_obligatoire():
    _charger_lecteur()
    if _numpy is None:
        raise RuntimeError("numpy est requis pour la lecture audio")
    return _numpy


def decoder_audio(chemin):
    """Décode un fichier audio (wav, mp3, flac, ogg) -> (échantillons int16, fréquence)."""
    if str(chemin).lower().endswith(".wav"):
        try:
            return _lire_wav(chemin)
        except Exception:
            pass   # WAV compressé ou exotique : on passe par un décodeur complet
    try:
        import soundfile as sf
        donnees, frequence = sf.read(str(chemin), dtype="int16", always_2d=True)
        if donnees.shape[1] == 1:
            donnees = donnees[:, 0]   # mono : même forme (n,) qu'avec le lecteur standard
        return donnees, int(frequence)
    except Exception:
        pass
    return _decoder_avec_ffmpeg(chemin)


def _jouer_sounddevice(donnees, frequence):
    """Joue des échantillons via sounddevice, en interrompible. True si la lecture a eu lieu."""
    global _flux_actif
    sd, np = _charger_lecteur()
    if _volume < 1.0:
        donnees = (donnees.astype(np.int32) * _volume).astype(np.int16)
    with _etat_lock:
        if not tts_is_speaking:
            return True
        sd.play(donnees, frequence, blocking=False)
        _flux_actif = "sounddevice"
    try:
        flux = sd.get_stream()
        while flux.active:
            if not tts_is_speaking:
                sd.stop()
                break
            sd.sleep(30)
    finally:
        with _etat_lock:
            _flux_actif = None
    return True


def _jouer_pygame(chemin):
    """Repli : lecture d'un fichier via pygame (si installé)."""
    global _flux_actif
    if not _pygame_disponible():
        return False
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
    except Exception:
        pygame.mixer.init()
    pygame.mixer.music.load(str(chemin))
    pygame.mixer.music.set_volume(_volume)
    with _etat_lock:
        if not tts_is_speaking:
            return True
        pygame.mixer.music.play()
        _flux_actif = "pygame"
    try:
        while pygame.mixer.music.get_busy():
            if not tts_is_speaking:
                pygame.mixer.music.stop()
                break
            time.sleep(0.03)
    finally:
        with _etat_lock:
            _flux_actif = None
    return True


def jouer_audio(chemin=None, donnees=None, frequence=None):
    """Joue un son (fichier ou échantillons int16) et attend la fin, sauf interruption.
    Lève RuntimeError si aucun moyen de lecture n'est disponible."""
    if donnees is None:
        donnees, frequence = decoder_audio(chemin)
    if _charger_lecteur()[0] is not None:
        try:
            return _jouer_sounddevice(donnees, frequence)
        except Exception as e:
            logger.warning(f"Lecture sounddevice impossible ({e}), tentative de repli")
    if chemin is not None and _jouer_pygame(chemin):
        return True
    if chemin is not None:
        lecteur = shutil.which("afplay") if is_mac() else None
        if lecteur:
            return _lire_avec_commande([lecteur, str(chemin)])
        lecteur = shutil.which("ffplay")
        if lecteur:
            return _lire_avec_commande(
                [lecteur, "-nodisp", "-autoexit", "-loglevel", "error", str(chemin)])
    raise RuntimeError("Aucun moyen de lecture audio disponible (pip install sounddevice)")


def arrester_lecture_audio():
    """Stoppe immédiatement le son en cours, quel que soit le lecteur."""
    with _etat_lock:
        flux, processus = _flux_actif, _processus_actif
    if flux == "sounddevice" and _sounddevice is not None:
        try:
            _sounddevice.stop()
        except Exception:
            pass
    if flux == "pygame" and pygame is not None:
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
    if processus is not None:
        try:
            processus.terminate()
        except Exception:
            pass


def jouer_bip(frequence=880.0, duree=0.12, volume=0.3):
    """Joue un très court bip : accusé de réception du mot déclencheur.

    Un bip plutôt qu'une phrase : plus rapide, et il ne déclenche pas la
    protection anti-écho (le micro reste attentif à la commande qui suit).
    Ne fait rien si la sortie audio est indisponible."""
    sd, np = _charger_lecteur()
    if sd is None or np is None:
        return False
    taux = 22050
    try:
        t = np.linspace(0, duree, int(taux * duree), endpoint=False)
        # Fondu entrée/sortie : pas de clic
        fondu = np.clip(np.minimum(t / 0.01, (duree - t) / 0.02), 0, 1)
        ton = np.sin(frequence * 2 * np.pi * t) * fondu * volume
        sd.play((ton * 32767).astype(np.int16), taux)
        sd.wait()
        return True
    except Exception as e:
        logger.debug(f"Bip impossible : {e}")
        return False


def _lire_avec_commande(commande):
    """Lance un lecteur externe bloquant et surveille l'interruption. True s'il a terminé normalement."""
    global _processus_actif
    processus = subprocess.Popen(commande, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with _etat_lock:
        _processus_actif = processus
    try:
        while processus.poll() is None:
            if not tts_is_speaking:
                processus.terminate()
                processus.wait(timeout=3)
                return False
            time.sleep(0.05)
    finally:
        with _etat_lock:
            _processus_actif = None
    return processus.returncode == 0


# ==============================================================================
# FICHIERS TEMPORAIRES ET CACHE
# ==============================================================================

def _dossier_cache():
    dossier = Path(tempfile.gettempdir()) / "whisp_tts_cache"
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def _chemin_cache(moteur, cle, extension):
    empreinte = hashlib.md5(cle.encode("utf-8"), usedforsecurity=False).hexdigest()
    return _dossier_cache() / f"{moteur}_{empreinte}.{extension}"


def _fichier_temporaire(extension):
    dossier = Path(tempfile.gettempdir()) / "whisp_tts_tmp"
    dossier.mkdir(parents=True, exist_ok=True)
    handle, chemin = tempfile.mkstemp(prefix=f"tts_{os.getpid()}_", suffix=f".{extension}", dir=dossier)
    os.close(handle)
    return Path(chemin)


def _supprimer(chemin):
    try:
        os.remove(chemin)
    except OSError:
        pass


def _ranger_dans_cache(source, cible):
    """Déplace le fichier généré dans le cache disque et borne la taille de celui-ci."""
    temporaire = cible.with_name(f"{cible.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, temporaire)
    os.replace(temporaire, cible)

    fichiers = [f for f in cible.parent.iterdir() if f.is_file()]
    if len(fichiers) > MAX_FICHIERS_CACHE:
        fichiers.sort(key=lambda f: f.stat().st_mtime)
        for ancien in fichiers[:len(fichiers) - MAX_FICHIERS_CACHE // 2]:
            if ancien.name.endswith(".tmp"):
                continue
            _supprimer(ancien)


def vider_cache_tts():
    """Supprime tous les sons mis en cache (ils seront régénérés à la demande)."""
    dossier = Path(tempfile.gettempdir()) / "whisp_tts_cache"
    supprimes = 0
    if dossier.exists():
        for fichier in dossier.iterdir():
            if fichier.is_file():
                _supprimer(fichier)
                supprimes += 1
    return supprimes


def _ecrire_wav(chemin, donnees, frequence):
    canaux = 1 if donnees.ndim == 1 else donnees.shape[1]
    with wave.open(str(chemin), "wb") as wav:
        wav.setnchannels(canaux)
        wav.setsampwidth(2)
        wav.setframerate(int(frequence))
        wav.writeframes(donnees.astype(_numpy_obligatoire().int16).tobytes())


# ==============================================================================
# PIPER TTS (hors ligne, voix neurale)
# ==============================================================================

PIPER_VOIX_PAR_DEFAUT = "fr_FR-siwis-medium"
PIPER_DOSSIER_VOIX = Path.home() / ".whisp" / "piper_voices"
PIPER_VOIX = (
    {"id": "fr_FR-siwis-medium", "langue": "fr", "label": "Français (France) — Siwis, femme"},
    {"id": "fr_FR-gilles-low", "langue": "fr", "label": "Français (France) — Gilles, homme (très rapide)"},
    {"id": "fr_FR-tom-medium", "langue": "fr", "label": "Français (France) — Tom, homme"},
    {"id": "fr_FR-mls-medium", "langue": "fr", "label": "Français (France) — MLS, femme"},
    {"id": "fr_FR-upmc-medium", "langue": "fr", "label": "Français (France) — UPMC, deux locuteurs"},
    {"id": "en_US-lessac-medium", "langue": "en", "label": "Anglais (États-Unis) — Lessac, femme"},
    {"id": "en_GB-alba-medium", "langue": "en", "label": "Anglais (Royaume-Uni) — Alba, femme"},
    {"id": "de_DE-thorsten-medium", "langue": "de", "label": "Allemand — Thorsten, homme"},
    {"id": "es_ES-davefx-medium", "langue": "es", "label": "Espagnol — Davefx, homme"},
    {"id": "it_IT-paola-medium", "langue": "it", "label": "Italien — Paola, femme"},
    {"id": "pt_BR-faber-medium", "langue": "pt", "label": "Portugais (Brésil) — Faber, homme"},
)
_MOTIF_VOIX_PIPER = re.compile(
    r"^(?P<langue>[a-z]{2,3})_(?P<region>[A-Z]+)-(?P<nom>[a-z0-9_]+)-(?P<qualite>x_low|low|medium|high)$"
)

piper_model_name = PIPER_VOIX_PAR_DEFAUT   # voix configurée (nom Piper)
piper_voice = None                         # PiperVoice chargée
piper_cache = {}                           # conservé pour compatibilité : le cache est désormais sur disque
_piper_verrou = threading.Lock()
_piper_voice_chargee = None
_piper_prechargement_lance = False
_piper_prechargee_pour = None


def import_piper_tts():
    """Importe le module `piper` de piper-tts à la demande."""
    global piper_tts
    if piper_tts is None:
        if not _module_importable("piper"):
            return False
        try:
            import piper as module
        except Exception as e:
            logger.debug(f"piper-tts non disponible : {e}")
            return False
        # Piper signale en warning chaque phonème absent du modèle (fréquent en français)
        logging.getLogger("piper").setLevel(logging.ERROR)
        piper_tts = module
    return True


def lister_voix_piper():
    return [{"id": v["id"], "label": v["label"], "langue": v["langue"]} for v in PIPER_VOIX]


def _telecharger(url, cible):
    partiel = cible.with_name(cible.name + ".part")
    requete = urllib.request.Request(url, headers={"User-Agent": "whisp-assistant"})
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse, open(partiel, "wb") as fichier:  # nosec B310
            shutil.copyfileobj(reponse, fichier)
        os.replace(partiel, cible)
    finally:
        _supprimer(partiel)


def telecharger_voix_piper(nom, force=False):
    """Télécharge (une seule fois) la voix Piper demandée depuis le dépôt officiel
    rhasspy/piper-voices. Retourne le chemin du modèle .onnx."""
    correspondance = _MOTIF_VOIX_PIPER.match((nom or "").strip())
    if not correspondance:
        raise ValueError(
            f"Voix Piper invalide : '{nom}'. Format attendu : fr_FR-siwis-medium "
            "(langue_RÉGION-nom-qualité)"
        )
    PIPER_DOSSIER_VOIX.mkdir(parents=True, exist_ok=True)
    code_langue = f"{correspondance['langue']}_{correspondance['region']}"
    base = (
        f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        f"{correspondance['langue']}/{code_langue}/{correspondance['nom']}/"
        f"{correspondance['qualite']}/{nom.strip()}"
    )
    for extension in (".onnx", ".onnx.json"):
        cible = PIPER_DOSSIER_VOIX / f"{nom.strip()}{extension}"
        if cible.exists() and cible.stat().st_size > 0 and not force:
            continue
        logger.info(f"Téléchargement de la voix Piper {nom}{extension}…")
        _telecharger(f"{base}{extension}?download=true", cible)
    return PIPER_DOSSIER_VOIX / f"{nom.strip()}.onnx"


def load_piper_model(model_name=None, timeout=None):
    """Charge la voix Piper (téléchargée au besoin). Appel bloquant : réservé au
    thread de préchargement ou à la lecture. Retourne la PiperVoice, ou None."""
    global piper_voice, piper_model_name, _piper_voice_chargee
    if not import_piper_tts():
        return None
    nom = (model_name or piper_model_name or PIPER_VOIX_PAR_DEFAUT).strip()
    with _piper_verrou:
        if piper_voice is not None and _piper_voice_chargee == nom:
            return piper_voice
        debut = time.time()
        try:
            chemin = telecharger_voix_piper(nom)
            voix = piper_tts.PiperVoice.load(chemin)
        except Exception as e:
            piper_voice = None
            _piper_voice_chargee = None
            raise RuntimeError(f"Impossible de charger la voix Piper {nom} : {e}") from e
        if not model_name and nom != piper_model_name:
            # La voix voulue a changé pendant le chargement : on ne l'impose pas.
            return None
        piper_voice = voix
        _piper_voice_chargee = nom
        if model_name:
            piper_model_name = nom
        logger.info(f"Voix Piper {nom} chargée en {time.time() - debut:.1f}s")
        return piper_voice


def precharger_piper():
    """Charge en arrière-plan la voix Piper voulue : une fois par voix, un changement
    de voix relance le préchargement."""
    global _piper_prechargement_lance, _piper_prechargee_pour
    with _etat_lock:
        if _piper_prechargement_lance and _piper_prechargee_pour == piper_model_name:
            return
        _piper_prechargement_lance = True
        _piper_prechargee_pour = piper_model_name

    def precharger():
        try:
            load_piper_model()
        except Exception as e:
            logger.warning(f"Préchargement Piper impossible : {e}")

    threading.Thread(target=precharger, name="WhispTTS-precharge", daemon=True).start()


def _attendre_voix_piper(attendre=ATTENTE_MODELE_S):
    """Retourne la voix Piper si elle est disponible, en attendant au plus `attendre` secondes
    un téléchargement/chargement en cours (ou à lancer)."""
    if piper_voice is not None:
        return piper_voice
    if piper_tts is None and not _module_importable("piper"):
        return None
    terminee = threading.Event()

    def charger():
        try:
            load_piper_model()
        except Exception as e:
            logger.warning(f"Voix Piper non disponible : {e}")
        finally:
            terminee.set()

    threading.Thread(target=charger, name="WhispTTS-piper", daemon=True).start()
    terminee.wait(attendre)
    return piper_voice


def lire_texte_piper(texte):
    """Synthétise avec Piper (hors ligne) puis joue le résultat. True si la phrase a été lue."""
    if not import_piper_tts():
        raise MoteurIndisponible("piper-tts n'est pas installé (pip install piper-tts)")
    facteur = _facteur_vitesse("piper")
    chemin = _chemin_cache("piper", f"{piper_model_name}|{facteur}|{texte}", "wav")
    if not (chemin.exists() and chemin.stat().st_size > 0):
        voix = _attendre_voix_piper()
        if voix is None:
            return False   # pas prête à temps : un moteur de repli prend le relais
        morceaux = list(voix.synthesize(
            texte, syn_config=piper_tts.SynthesisConfig(length_scale=1.0 / facteur)))
        if not morceaux:
            return True    # rien de prononçable (ponctuation seule)
        audio = _numpy_obligatoire().concatenate([m.audio_int16_array for m in morceaux])
        temporaire = _fichier_temporaire("wav")
        try:
            _ecrire_wav(temporaire, audio, voix.config.sample_rate)
            _ranger_dans_cache(temporaire, chemin)
        finally:
            _supprimer(temporaire)
    jouer_audio(chemin=chemin)
    return True


# ==============================================================================
# EDGE TTS (en ligne, voix Microsoft)
# ==============================================================================

EDGE_VOIX_PAR_DEFAUT = "fr-FR-DeniseNeural"
EDGE_VOIX_FRANCAISES = (
    "fr-FR-DeniseNeural", "fr-FR-EloiseNeural", "fr-FR-HenriNeural",
    "fr-FR-VivienneMultilingualNeural", "fr-FR-RemyMultilingualNeural",
    "fr-CA-SylvieNeural", "fr-CA-AntoineNeural", "fr-CA-JeanNeural",
    "fr-BE-CharlineNeural", "fr-BE-GerardNeural", "fr-CH-ArianeNeural",
    "fr-CH-FabriceNeural",
)
edge_tts_voice = EDGE_VOIX_PAR_DEFAUT
edge_tts_cache = {}


def lister_voix_edge():
    """Voix Edge-TTS (liste en ligne, repli sur les voix françaises connues)."""
    if edge_tts is None:
        return [{"id": v, "label": v, "langue": v[:2]} for v in EDGE_VOIX_FRANCAISES]
    try:
        voix = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), timeout=20))
        return sorted(
            ({"id": v["ShortName"], "langue": v["Locale"][:2],
              "label": f"{v['Locale']} — {v['ShortName'].split('-')[-1]} ({v['Gender']})"}
             for v in voix),
            key=lambda v: (v["langue"] != _langue, v["langue"], v["id"]),
        )
    except Exception as e:
        logger.debug(f"Liste des voix Edge-TTS indisponible : {e}")
        return [{"id": v, "label": v, "langue": "fr"} for v in EDGE_VOIX_FRANCAISES]


def lire_texte_edge_tts(texte):
    """Synthétise avec Edge-TTS (en ligne) puis joue le résultat. True si la phrase a été lue."""
    if edge_tts is None:
        raise MoteurIndisponible("edge-tts n'est pas installé (pip install edge-tts)")
    facteur = _facteur_vitesse("edge_tts")
    # Le volume n'entre ni dans la synthèse ni dans la clé du cache : il est appliqué une
    # seule fois, à la lecture (le demander aussi au service l'appliquait deux fois).
    chemin = _chemin_cache("edge_tts", f"{edge_tts_voice}|{facteur}|{texte}", "mp3")
    if not (chemin.exists() and chemin.stat().st_size > 0):
        temporaire = _fichier_temporaire("mp3")
        try:
            communication = edge_tts.Communicate(
                texte, edge_tts_voice,
                rate=f"{round((facteur - 1) * 100):+d}%",
                volume="+0%",
            )
            asyncio.run(asyncio.wait_for(communication.save(str(temporaire)), timeout=60))
            if not temporaire.exists() or temporaire.stat().st_size == 0:
                raise RuntimeError("Edge-TTS n'a renvoyé aucun audio")
            _ranger_dans_cache(temporaire, chemin)
        finally:
            _supprimer(temporaire)
    jouer_audio(chemin=chemin)
    return True


# ==============================================================================
# GOOGLE TTS (en ligne)
# ==============================================================================

def lire_texte_gtts(texte):
    """Synthétise avec Google TTS (en ligne) puis joue le résultat. True si la phrase a été lue."""
    if gTTS is None:
        raise MoteurIndisponible("gTTS n'est pas installé (pip install gTTS)")
    chemin = _chemin_cache("gtts", f"{_langue}|{texte}", "mp3")
    if not (chemin.exists() and chemin.stat().st_size > 0):
        temporaire = _fichier_temporaire("mp3")
        try:
            gTTS(text=texte, lang=_langue, slow=False, lang_check=False, timeout=(5, 15)).save(str(temporaire))
            _ranger_dans_cache(temporaire, chemin)
        finally:
            _supprimer(temporaire)
    jouer_audio(chemin=chemin)
    return True


# ==============================================================================
# PYTTSX3 (voix du système)
# ==============================================================================

def _initialiser_com():
    """Initialise COM dans le thread courant : requis par SAPI5 (pyttsx3) sous Windows."""
    if not is_windows():
        return
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass   # déjà initialisé dans un autre mode, ou pywin32 absent


def _voix_pyttsx3_disponibles():
    """Liste les voix pyttsx3 (créée dans le thread courant)."""
    global _voix_pyttsx3
    _initialiser_com()
    moteur = pyttsx3.init()
    voices = moteur.getProperty("voices") or []
    _voix_pyttsx3 = [
        {"id": str(v.id), "label": str(v.name),
         "langues": [str(x) for x in (getattr(v, "languages", None) or [])]}
        for v in voices
    ]
    moteur = None
    return _voix_pyttsx3

def _choisir_voix_pyttsx3(moteur):
    """Applique sur le moteur la voix préférée, sinon la première voix de la langue configurée."""
    global _voix_pyttsx3
    try:
        voices = moteur.getProperty("voices") or []
    except Exception:
        return
    _voix_pyttsx3 = [
        {"id": str(v.id), "label": str(v.name),
         "langues": [str(x) for x in (getattr(v, "languages", None) or [])]}
        for v in voices
    ]
    pref = _lire_preference("tts_voice_pyttsx3")
    cible = None
    if isinstance(pref, str) and any(v.id == pref for v in voices):
        cible = pref
    else:
        noms = {"fr": ("french", "français"), "en": ("english",), "es": ("spanish", "español"),
                "de": ("german", "deutsch"), "it": ("italian", "italiano"), "pt": ("portuguese",)}
        for v in voices:
            langues = [str(x).lower() for x in (getattr(v, "languages", None) or [])]
            texte = " ".join(langues + [str(v.id).lower(), str(v.name).lower()])
            if any(x == _langue or x.startswith(_langue + "-") or x.startswith(_langue + "_")
                   for x in langues) or any(n in texte for n in noms.get(_langue, ())):
                cible = v.id
                break
    if cible:
        moteur.setProperty("voice", cible)


def _creer_moteur_pyttsx3():
    _initialiser_com()
    moteur = pyttsx3.init()
    moteur.setProperty("rate", int(VITESSE_BASE_WPM["pyttsx3"] * _facteur_vitesse("pyttsx3")))
    moteur.setProperty("volume", _volume)
    _choisir_voix_pyttsx3(moteur)
    return moteur


def lire_texte_pyttsx3(texte):
    """Lit avec la voix du système. True si la phrase a été lue.

    Un moteur est créé pour chaque phrase : réutilisé, un moteur pyttsx3 peut
    retourner immédiatement sans rien dire. Si SAPI5 « avale » une phrase juste
    après une interruption, elle est rejouée."""
    global _pyttsx3_actif
    if pyttsx3 is None:
        raise MoteurIndisponible("pyttsx3 n'est pas installé (pip install pyttsx3)")
    attendue = max(0.3, len(texte.split()) * 60.0 / max(60, VITESSE_BASE_WPM["pyttsx3"] * _facteur_vitesse("pyttsx3")))
    for _ in range(3):
        if not tts_is_speaking:
            return False
        moteur = _creer_moteur_pyttsx3()
        with _etat_lock:
            _pyttsx3_actif = moteur
        debut = time.time()
        try:
            moteur.say(texte)
            moteur.runAndWait()
        finally:
            with _etat_lock:
                _pyttsx3_actif = None
            moteur = None   # références libérées tout de suite : le moteur n'est pas réutilisable
        if not tts_is_speaking:
            return False
        if time.time() - debut >= max(0.15, 0.2 * attendue):
            return True
        time.sleep(0.3)
    return False


# ==============================================================================
# LECTEURS EXTERNES (macOS `say`, Linux `espeak`)
# ==============================================================================

_voix_say = None


def _lister_voix_say():
    global _voix_say
    if _voix_say is None:
        _voix_say = []
        try:
            resultat = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10)
            for ligne in resultat.stdout.splitlines():
                morceaux = ligne.split()
                if len(morceaux) >= 3 and morceaux[1] in ("fr_FR", "fr_CA", "fr_BE", "fr_CH"):
                    _voix_say.append({"id": morceaux[0], "label": f"{morceaux[0]} ({morceaux[1]})"})
        except (OSError, subprocess.SubprocessError):
            pass
    return _voix_say


def lire_texte_macos_say(texte):
    if not is_mac() or not shutil.which("say"):
        raise MoteurIndisponible("La commande `say` n'est disponible que sur macOS")
    voix = _lire_preference("tts_voice_macos_say")
    if not isinstance(voix, str) or not voix:
        voix = None
    for phrase in _decouper_phrases(texte):
        if not tts_is_speaking:
            return False
        commande = ["say"]
        if voix:
            commande += ["-v", voix]
        commande += ["-r", str(int(VITESSE_BASE_WPM["macos_say"] * _facteur_vitesse("macos_say"))), phrase]
        if not _lire_avec_commande(commande) and tts_is_speaking:
            # Voix indisponible sur cette machine : retenter avec la voix par défaut
            if not _lire_avec_commande(["say", phrase]):
                raise RuntimeError("La commande `say` a échoué")
    return True


def lire_texte_espeak(texte):
    if not shutil.which("espeak"):
        raise MoteurIndisponible("La commande `espeak` n'est pas installée (apt install espeak-ng)")
    vitesse = int(VITESSE_BASE_WPM["espeak"] * _facteur_vitesse("espeak"))
    volume = int(_volume * 200)
    for phrase in _decouper_phrases(texte):
        if not tts_is_speaking:
            return False
        if not _lire_avec_commande(["espeak", "-v", _langue, "-s", str(vitesse), "-a", str(volume), phrase]):
            raise RuntimeError("La commande `espeak` a échoué")
    return True


# ==============================================================================
# COQUI TTS (optionnel : pip install coqui-tts)
# ==============================================================================

COQUI_MODELS = [
    {"id": "vits-fr", "name": "tts_models/fr/css10/vits", "description": "VITS français (haute qualité)"},
    {"id": "tacotron2-fr", "name": "tts_models/fr/mai/tacotron2-DDC", "description": "Tacotron2 français (classique)"},
    {"id": "glow-tts-en", "name": "tts_models/en/ljspeech/glow-tts", "description": "GlowTTS anglais (repli)"},
]
DEFAULT_COQUI_MODEL_ID = "vits-fr"

coqui_available = False
coqui_model = None
coqui_model_name = ""
coqui_model_id = DEFAULT_COQUI_MODEL_ID
TTS_API = None          # classe TTS.api.TTS, importée à la demande
coqui_cache = {}
_coqui_verrou = threading.Lock()
_coqui_modele_en_cours = False


def import_coqui_tts():
    """Importe Coqui TTS à la demande (package `TTS`, fourni par coqui-tts)."""
    global coqui_available, TTS_API
    if not coqui_available:
        if not _module_importable("TTS"):
            return False
        try:
            from TTS.api import TTS as classe_TTS
            TTS_API = classe_TTS
            coqui_available = True
        except Exception as e:
            coqui_available = False
            logger.debug(f"Coqui TTS non disponible : {e}")
    return coqui_available


def get_coqui_models():
    return [dict(modele) for modele in COQUI_MODELS]


def get_current_coqui_model():
    return coqui_model_id


def get_coqui_model_description(model_id):
    for modele in COQUI_MODELS:
        if modele["id"] == model_id:
            return modele["description"]
    return ""


def load_coqui_model(model_id=None):
    """Charge le modèle Coqui (téléchargé au premier usage, plusieurs centaines de Mo).
    Appel bloquant. Retourne le modèle, ou None."""
    global coqui_model, coqui_model_name, coqui_model_id, _coqui_modele_en_cours
    if not import_coqui_tts():
        return None
    identifiant = model_id or coqui_model_id
    selection = next((m for m in COQUI_MODELS if m["id"] == identifiant), None)
    if selection is None:
        logger.warning(f"Modèle Coqui inconnu : {identifiant}")
        return None
    with _coqui_verrou:
        if coqui_model is not None and coqui_model_id == identifiant:
            return coqui_model
        _coqui_modele_en_cours = True
        try:
            logger.info(f"Chargement du modèle Coqui {selection['description']}…")
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore")
                coqui_model = TTS_API(model_name=selection["name"], progress_bar=False)
            coqui_model_id = identifiant
            coqui_model_name = selection["description"]
            return coqui_model
        except Exception as e:
            coqui_model = None
            logger.warning(f"Impossible de charger le modèle Coqui : {e}")
            return None
        finally:
            _coqui_modele_en_cours = False


def _syntheser_coqui(modele, texte, chemin):
    arguments = {"text": texte, "file_path": str(chemin)}
    locuteurs = list(getattr(modele, "speakers", None) or [])
    langues = list(getattr(modele, "languages", None) or [])
    if locuteurs:
        arguments["speaker"] = locuteurs[0]
    if getattr(modele, "is_multi_lingual", False) and langues:
        arguments["language"] = langues[0]
    try:
        modele.tts_to_file(**arguments)
    except TypeError:
        modele.tts_to_file(text=texte, file_path=str(chemin))


def definir_coqui_model(model_id):
    """Sélectionne le modèle Coqui ; il sera chargé en arrière-plan."""
    global coqui_model, coqui_model_id
    if not any(m["id"] == model_id for m in COQUI_MODELS):
        return False
    with _coqui_verrou:
        coqui_model = None      # l'ancien modèle est libéré, le nouveau sera chargé à la demande
        coqui_model_id = model_id
    threading.Thread(target=load_coqui_model, daemon=True).start()
    return True


def lire_texte_coqui(texte):
    if not import_coqui_tts():
        raise MoteurIndisponible("Coqui TTS n'est pas installé (pip install coqui-tts)")
    if _coqui_modele_en_cours:
        return False   # téléchargement en cours : un moteur de repli prend le relais
    modele = load_coqui_model()
    if modele is None:
        raise RuntimeError("Modèle Coqui TTS non chargé")
    for phrase in _decouper_phrases(texte):
        if not tts_is_speaking:
            return False
        temporaire = _fichier_temporaire("wav")
        try:
            _syntheser_coqui(modele, phrase, temporaire)
            jouer_audio(chemin=temporaire)
        finally:
            _supprimer(temporaire)
    return True


LECTURES = {
    "piper": lire_texte_piper,
    "edge_tts": lire_texte_edge_tts,
    "pyttsx3": lire_texte_pyttsx3,
    "gtts": lire_texte_gtts,
    "coqui": lire_texte_coqui,
    "macos_say": lire_texte_macos_say,
    "espeak": lire_texte_espeak,
}


# ==============================================================================
# LECTURE (dispatcheur + replis)
# ==============================================================================

def _signaler_echec(moteur, erreur):
    message = str(erreur) or erreur.__class__.__name__
    logger.warning(f"Moteur TTS {moteur} en échec : {message}")
    if moteur not in _echecs_signales:
        _echecs_signales.add(moteur)
        _log_web(
            f"Synthèse vocale : {INFOS_MOTEURS[moteur]['nom']} indisponible ({message}). "
            f"Repli sur un autre moteur.",
            "warning",
        )


def _resoudre_moteur():
    """Bascule (en mémoire) sur un moteur disponible si le moteur configuré ne l'est pas."""
    global tts_engine_type
    disponible, raison = moteur_tts_disponible(tts_engine_type)
    if disponible:
        return
    moteur = _meilleur_moteur_disponible()
    if moteur is None:
        logger.error("Aucun moteur de synthèse vocale disponible")
        _log_web("Aucun moteur de synthèse vocale n'est disponible : l'assistant ne pourra pas parler.", "error")
        return
    nom = INFOS_MOTEURS[tts_engine_type]["nom"]
    logger.warning(f"Moteur TTS {nom} indisponible ({raison}) : utilisation de {INFOS_MOTEURS[moteur]['nom']}")
    _log_web(f"Synthèse vocale : {nom} est indisponible ({raison}). "
             f"Utilisation de « {INFOS_MOTEURS[moteur]['nom']} ».", "warning")
    tts_engine_type = moteur


@catch_errors(category=ErrorCategory.TTS, severity=ErrorSeverity.MEDIUM, notify_user=False)
def lire_texte(texte):
    """Prononce un texte avec le moteur courant, ou un moteur de repli si celui-ci échoue.
    Retourne True si la phrase a été lue (entièrement ou jusqu'à une interruption)."""
    texte_propre = _preparer_texte(texte)
    if not texte_propre:
        return True
    _charger_preferences()

    with tts_lock:
        for moteur in _ordonnancer_moteurs(tts_engine_type):
            if not moteur_tts_disponible(moteur)[0]:
                continue
            _set_speaking(True)
            lu = False
            try:
                lu = bool(LECTURES[moteur](texte_propre))
            except Exception as e:
                _signaler_echec(moteur, e)
            finally:
                interrompu = not tts_is_speaking
                _set_speaking(False)
                arrester_lecture_audio()
            if lu:
                return True
            if interrompu:
                return False   # demandé par l'utilisateur : on ne replie pas sur un autre moteur

    logger.error("Aucun moteur de synthèse vocale n'a réussi à lire le texte")
    if "tous" not in _echecs_signales:
        _echecs_signales.add("tous")
        _log_web("Impossible de lire le texte : aucun moteur de synthèse vocale n'a réussi.", "error")
    return False


def initialiser_moteur_tts():
    """Vérifie que le moteur courant est utilisable, sinon bascule sur un moteur de repli.
    Retourne True si un moteur est disponible."""
    _importer_modules()
    _charger_preferences()
    _resoudre_moteur()
    return tts_engine_type in MOTEURS_TTS and moteur_tts_disponible(tts_engine_type)[0]


def processus_tts():
    """Thread de lecture : prononce les textes de la file, l'un après l'autre."""
    while tts_thread_running:
        try:
            texte = tts_queue.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            if texte:
                lire_texte(texte)
        except Exception as e:
            logger.error(f"Erreur dans le thread TTS : {e}")
        finally:
            tts_queue.task_done()
    logger.debug("Thread TTS arrêté")


def _precharger_modele(moteur):
    if moteur == "piper":
        precharger_piper()
    elif moteur == "coqui":
        import_coqui_tts()
        threading.Thread(target=load_coqui_model, daemon=True).start()


def initialiser_tts():
    """Charge les préférences et démarre le thread de lecture (idempotent)."""
    global tts_thread, tts_thread_running
    _importer_modules()
    _charger_preferences()
    _resoudre_moteur()
    with _etat_lock:
        if tts_thread is not None and tts_thread.is_alive():
            return
        tts_thread_running = True
        tts_thread = threading.Thread(target=processus_tts, name="WhispTTS", daemon=True)
        tts_thread.start()
    _precharger_modele(tts_engine_type)


# ==============================================================================
# FILE D'ATTENTE, INTERRUPTION
# ==============================================================================

def ajouter_texte_a_lire(texte):
    """Ajoute un texte à la file d'attente de lecture. True si le texte a été accepté."""
    global _nb_textes_ajoutes
    if not texte or not str(texte).strip():
        return False
    initialiser_tts()
    with _etat_lock:
        tts_queue.put(str(texte))
        _nb_textes_ajoutes += 1
    return True


def compteur_file_attente():
    """Nombre de textes ajoutés à la file depuis le démarrage (détecte si un handler
    a déjà mis sa propre réponse dans la file)."""
    with _etat_lock:
        return _nb_textes_ajoutes


def vider_file_attente():
    while True:
        try:
            tts_queue.get_nowait()
        except queue.Empty:
            return
        tts_queue.task_done()


def attendre_fin_lecture(timeout=None):
    """Attend que la file soit vide et la lecture terminée. True si tout a été lu."""
    echeance = None if timeout is None else time.time() + timeout
    while lecture_en_cours():
        if echeance is not None and time.time() > echeance:
            return False
        time.sleep(0.05)
    return True


def interrompre_lecture():
    """Interrompt la lecture en cours et vide la file d'attente.
    Retourne True si quelque chose était en cours ou en attente."""
    global tts_is_speaking
    with _etat_lock:
        en_cours = tts_is_speaking
        attente = not tts_queue.empty()
        tts_is_speaking = False
        moteur = _pyttsx3_actif
    vider_file_attente()
    arrester_lecture_audio()
    if moteur is not None:
        # SAPI5 : l'arrêt vient d'un autre thread, COM doit y être initialisé
        _initialiser_com()
        try:
            moteur.stop()
        except Exception as e:
            logger.debug(f"Arrêt pyttsx3 impossible : {e}")
    return en_cours or attente


def arreter_tts_immediatement():
    """Arrête immédiatement le TTS (lecture, file d'attente et thread)."""
    global tts_thread_running
    tts_thread_running = False
    interrompre_lecture()


def est_commande_arret_tts(texte):
    """Vérifie si le texte est une commande d'arrêt de la lecture vocale (phrase exacte ;
    la ponctuation finale ajoutée par certains moteurs est ignorée)."""
    texte_lower = " ".join((texte or "").lower().replace("’", "'").strip().strip(".,!?…").split())
    commandes_arret_exactes = [
        "stop", "arrête", "pause", "ok", "j'ai compris",
        "ça suffit", "c'est bon", "merci", "tais-toi", "tais toi",
        "silence", "chut", "assez", "stop tts", "arrête tts",
        # Alias de la page Commandes, annoncés par elle, et leurs formes conjuguées
        "arrête de parler", "arrêtes de parler", "arrêter de parler", "stoppe de parler",
        "stop parole", "stop voix", "arrête la lecture", "arrêter la lecture",
        "stop lecture", "stopper la lecture", "arrêter tts"
    ]
    return texte_lower in commandes_arret_exactes


def preparer_feedback_court(message):
    """Compatibilité : le feedback court est désormais simplement mis dans la file."""
    global _feedback_court
    _feedback_court = message


def jouer_feedback_court():
    """Compatibilité : prononce le dernier feedback préparé."""
    if _feedback_court:
        ajouter_texte_a_lire(_feedback_court)


# ==============================================================================
# RÉGLAGES (moteur, voix, vitesse, volume)
# ==============================================================================

def definir_moteur_tts(type_moteur):
    """Définit et persiste le moteur TTS. False si le moteur est inconnu ou indisponible."""
    global tts_engine_type
    if type_moteur not in MOTEURS_TTS:
        logger.warning(f"Type de moteur TTS non reconnu : {type_moteur}")
        return False
    disponible, raison = moteur_tts_disponible(type_moteur)
    if not disponible:
        logger.warning(f"Moteur TTS {type_moteur} indisponible : {raison}")
        return False
    _charger_preferences()
    interrompre_lecture()
    tts_engine_type = type_moteur
    _sauver_preference("tts_engine", type_moteur)
    _echecs_signales.discard(type_moteur)
    logger.info(f"Moteur TTS défini sur : {type_moteur}")
    _precharger_modele(type_moteur)
    return True


def obtenir_moteur_tts():
    """Retourne l'identifiant du moteur TTS courant."""
    _charger_preferences()
    return tts_engine_type


def definir_vitesse_tts(facteur, moteur=None):
    """Définit la vitesse de parole (facteur : 1.0 = normale, 1.3 = 30 % plus vite).
    Persistée pour le moteur courant ou celui donné. True si la valeur a été appliquée."""
    try:
        valeur = float(facteur)
    except (TypeError, ValueError):
        return False
    if valeur <= 0:
        return False
    valeur = min(FACTEUR_MAX, max(FACTEUR_MIN, valeur))
    moteur = moteur or obtenir_moteur_tts()
    if moteur not in MOTEURS_TTS:
        return False
    tts_rate[moteur] = valeur
    _sauver_preference(f"tts_rate_{moteur}", valeur)
    return True


def obtenir_vitesse_tts(moteur=None):
    return _facteur_vitesse(moteur or obtenir_moteur_tts())


def definir_volume_tts(volume):
    """Définit le volume (0.0 à 1.0), persisté. True si la valeur a été appliquée."""
    global _volume
    try:
        valeur = float(volume)
    except (TypeError, ValueError):
        return False
    valeur = min(1.0, max(0.0, valeur))
    _volume = valeur
    _sauver_preference("tts_volume", valeur)
    return True


def obtenir_volume_tts():
    _charger_preferences()
    return _volume


def obtenir_voix_tts(moteur=None):
    """Retourne la voix configurée pour un moteur ('' si le moteur n'en a pas)."""
    _charger_preferences()
    moteur = moteur or tts_engine_type
    if moteur == "piper":
        return piper_model_name
    if moteur == "edge_tts":
        return edge_tts_voice
    if moteur in ("pyttsx3", "macos_say"):
        return _lire_preference(f"tts_voice_{moteur}") or ""
    return ""


def lister_voix_tts(moteur=None):
    """Liste les voix disponibles pour un moteur : [{id, label, langue}]."""
    moteur = moteur or obtenir_moteur_tts()
    if moteur == "piper":
        return lister_voix_piper()
    if moteur == "edge_tts":
        return lister_voix_edge()
    if moteur == "pyttsx3":
        if pyttsx3 is None and not _module_importable("pyttsx3"):
            return []
        if _voix_pyttsx3 is None:
            _voix_pyttsx3_disponibles()
        return list(_voix_pyttsx3 or [])
    if moteur == "macos_say":
        return list(_lister_voix_say())
    return []


def definir_voix_tts(moteur, voix):
    """Choisit et persiste la voix d'un moteur. True si la voix a été acceptée."""
    global edge_tts_voice, piper_model_name, piper_voice
    if moteur not in MOTEURS_TTS or not isinstance(voix, str) or not voix.strip():
        return False
    voix = voix.strip()
    _charger_preferences()
    if moteur == "piper":
        if not _MOTIF_VOIX_PIPER.match(voix):
            return False
        piper_model_name = voix
        piper_voice = None   # la nouvelle voix sera chargée en arrière-plan
        _sauver_preference("tts_voice_piper", voix)
        precharger_piper()
    elif moteur == "edge_tts":
        if not re.fullmatch(r"[a-z]{2,3}-[A-Z]{2,4}-\w+Neural", voix):
            return False
        edge_tts_voice = voix
        _sauver_preference("tts_voice_edge_tts", voix)
    elif moteur in ("pyttsx3", "macos_say"):
        if voix not in [v["id"] for v in lister_voix_tts(moteur)]:
            return False
        _sauver_preference(f"tts_voice_{moteur}", voix)
    else:
        return False
    interrompre_lecture()
    return True
