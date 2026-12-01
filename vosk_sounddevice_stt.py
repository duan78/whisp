"""
Module de reconnaissance vocale Vosk avec sounddevice
Alternative complète à PyAudio pour Windows et Python 3.14+
"""

import os
import json
import threading
import queue
import time
from collections import deque
import numpy as np
from typing import Optional, Callable, Dict, Any

from core.chemins import RACINE_APPLICATION

# Imports conditionnels. L'import de sounddevice initialise PortAudio : il échoue sans
# serveur audio (ex. « PulseAudio_Initialize: Can't connect to server » sur un Linux sans
# bureau). Toute erreur, pas seulement l'absence du module, doit être traitée comme
# « indisponible » — sinon l'import échoue et l'application entière ne démarre pas.
try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
    SOUNDDEVICE_ERROR = None
except Exception as _erreur_sd:
    sd = None
    SOUNDDEVICE_AVAILABLE = False
    SOUNDDEVICE_ERROR = str(_erreur_sd)

try:
    import vosk
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False

# Audio conservé avant le premier mot d'une phrase, pour que l'échantillon enregistré
# commence au début de la parole (1 s à 16 kHz, 16 bits, mono)
PRE_BUFFER_OCTETS = 16000 * 2


def _assistant_parle():
    """Vrai pendant une lecture de l'assistant et juste après : le micro risque alors de
    réentendre sa voix dans les haut-parleurs."""
    try:
        from tts_module import echo_possible
        return echo_possible()
    except Exception:
        return False


def _enregistrement_demande():
    """Vrai si l'utilisateur a coché « Enregistrer les phrases entendues »."""
    try:
        from speech_recognition_module import stt_settings
        return stt_settings.get("record_samples") is True
    except Exception:
        return False


class VoskSTTEngine:
    """
    Moteur STT utilisant Vosk + sounddevice
    Ne nécessite PAS PyAudio
    """

    def __init__(self, model_path: Optional[str] = None, sample_rate: int = 16000):
        """
        Initialise le moteur STT Vosk

        Args:
            model_path: Chemin vers le modèle Vosk (None = auto-détection)
            sample_rate: Taux d'échantillonnage (défaut: 16000 Hz)
        """
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError(
                "sounddevice n'est pas disponible. "
                "Installez-le avec: pip install sounddevice"
            )

        if not VOSK_AVAILABLE:
            raise RuntimeError(
                "vosk n'est pas disponible. "
                "Installez-le avec: pip install vosk"
            )

        self.sample_rate = sample_rate
        self.model_path = model_path
        self.model = None
        self.recognizer = None
        self.is_running = False
        self.audio_queue = queue.Queue()
        self.result_queue = queue.Queue()
        self.stream = None
        self.process_thread = None
        self.device = None  # Périphérique d'entrée effectif (None = défaut)
        self._pre_buffer = deque()      # dernière seconde entendue
        self._audio_phrase = []         # audio de la phrase en cours (si enregistrement demandé)
        self._debut_phrase = None
        self._echo_ignore = False       # l'écho de l'assistant est en cours d'être ignoré
        self._garder_audio = False      # échantillon de la phrase conservé (option record_samples)

        # Charger le modèle
        self._load_model()

    def _load_model(self):
        """Charge le modèle Vosk"""
        if self.model_path:
            # Chemin spécifié
            self.model = vosk.Model(self.model_path)
            print(f"Modèle Vosk chargé depuis: {self.model_path}")
        else:
            # Chercher dans les emplacements par défaut : le dossier models/ de l'application
            # (où qu'elle soit lancée), puis ceux du dossier courant et du dossier personnel
            dossier_modeles = os.path.join(RACINE_APPLICATION, "models")
            possible_paths = [
                os.path.join(dossier_modeles, "vosk-model-fr-0.22"),          # Modèle français
                os.path.join(dossier_modeles, "vosk-model-small-fr-0.22"),   # Modèle français léger
                "models/vosk-model-fr-0.22",
                "models/vosk-model-small-fr-0.22",
                os.path.expanduser("~/.vosk/vosk-model-fr-0.22"),
                "vosk-model-fr-0.22",
            ]

            for path in possible_paths:
                if os.path.exists(path):
                    self.model = vosk.Model(path)
                    self.model_path = path
                    print(f"Modèle Vosk trouvé et chargé: {path}")
                    break

            if self.model is None:
                raise RuntimeError(
                    "Aucun modèle Vosk trouvé. "
                    "Téléchargez un modèle depuis: https://alphacephei.com/vosk/models "
                    "et extrayez-le dans le dossier 'models/'"
                )

    def _audio_callback(self, indata, frames, time_info, status):
        """
        Callback appelé par sounddevice quand l'audio est disponible
        """
        # Aucun print ici : ce rappel tourne en temps réel dans le thread PortAudio.
        # `indata` est un tableau numpy float32 (flux ouvert en InputStream ; avec
        # RawInputStream ce serait un buffer brut et la conversion ci-dessous échouerait,
        # le flux serait abandonné au premier bloc et aucun audio n'arriverait à Vosk).
        audio_data = np.clip(indata.reshape(-1) * 32768, -32768, 32767).astype(np.int16)
        self.audio_queue.put(audio_data.tobytes())

    def _process_audio(self):
        """
        Thread qui traite l'audio et effectue la reconnaissance
        """
        while self.is_running:
            try:
                # Récupérer l'audio de la queue
                audio_data = self.audio_queue.get(timeout=0.5)

                if _assistant_parle():
                    # L'assistant parle, ou vient de finir : sa propre voix ne doit pas être
                    # retranscrite. Son écho est ignoré et ce qui précède est oublié.
                    if not self._echo_ignore:
                        self.recognizer.Reset()
                        self._echo_ignore = True
                    self._pre_buffer.clear()
                    self._audio_phrase.clear()
                    self._debut_phrase = None
                    continue
                self._echo_ignore = False

                self._pre_buffer.append(audio_data)
                octets = sum(len(bloc) for bloc in self._pre_buffer)
                while octets > PRE_BUFFER_OCTETS and len(self._pre_buffer) > 1:
                    octets -= len(self._pre_buffer.popleft())

                # Reconnaissance avec Vosk
                if self.recognizer.AcceptWaveform(audio_data):
                    result = json.loads(self.recognizer.Result())
                    text = result.get('text', '').strip()

                    if text:
                        fin = time.monotonic()
                        self.result_queue.put({
                            'type': 'final',
                            'text': text,
                            'latence': (fin - self._debut_phrase) if self._debut_phrase else None,
                            'audio': b"".join(self._audio_phrase) if self._audio_phrase else None,
                        })
                    self._debut_phrase = None
                    self._audio_phrase.clear()
                else:
                    # Résultat partiel (optionnel)
                    partial = json.loads(self.recognizer.PartialResult())
                    partial_text = partial.get('partial', '').strip()

                    if partial_text:
                        if self._debut_phrase is None:
                            self._debut_phrase = time.monotonic()
                            self._garder_audio = _enregistrement_demande()
                            if self._garder_audio:
                                self._audio_phrase.extend(self._pre_buffer)
                        if self._garder_audio and sum(len(bloc) for bloc in self._audio_phrase) < 2 * 16000 * 60:
                            self._audio_phrase.append(audio_data)
                        self.result_queue.put({
                            'type': 'partial',
                            'text': partial_text
                        })

            except queue.Empty:
                continue
            except Exception as e:
                print(f"Erreur lors du traitement audio: {e}")
                continue

    def _candidate_input_devices(self):
        """Liste ordonnée des périphériques d'entrée candidats.

        Les périphériques hors WDM-KS (MME, DirectSound, WASAPI) sont
        essayés en premier : le host WDM-KS est le plus fragile sur
        Windows et échoue souvent avec des erreurs ioctl.
        """
        try:
            devices = sd.query_devices()
        except Exception:
            return []
        wdm_ks_indices = set()
        try:
            for host in sd.query_hostapis():
                if 'WDM-KS' in host.get('name', ''):
                    wdm_ks_indices.update(host.get('devices', []))
        except Exception:
            pass
        standard = []
        wdm = []
        for idx, dev in enumerate(devices):
            if dev.get('max_input_channels', 0) <= 0:
                continue
            (wdm if idx in wdm_ks_indices else standard).append((idx, dev))
        return standard + wdm

    def _open_stream(self, callback):
        """Ouvre un flux d'entrée, avec repli sur les périphériques explicites.

        sounddevice peut lever « Error querying device -1 » quand le
        périphérique d'entrée par défaut est invalide (ex. casque Bluetooth
        par défaut mais éteint). On essaie d'abord le défaut, puis chaque
        périphérique d'entrée disponible jusqu'à en trouver un fonctionnel.
        """
        if sd is None:
            raise RuntimeError(f"Audio indisponible sur cette machine : {SOUNDDEVICE_ERROR}")

        stream_kwargs = dict(
            samplerate=self.sample_rate,
            blocksize=8000,  # 0.5 seconde
            dtype=np.float32,
            channels=1,
            callback=callback,
        )
        errors = []

        try:
            stream = sd.InputStream(**stream_kwargs)
            stream.start()
            self.device = None
            return stream
        except Exception as default_err:
            errors.append(f"défaut: {default_err}")

        for idx, dev in self._candidate_input_devices():
            try:
                stream = sd.InputStream(device=idx, **stream_kwargs)
                stream.start()
                print(f"Périphérique d'entrée sélectionné: {idx} ({dev.get('name', '?')})")
                self.device = idx
                return stream
            except Exception as dev_err:
                errors.append(f"{idx} ({dev.get('name', '?')}): {dev_err}")

        raise RuntimeError(
            "Aucun périphérique d'entrée utilisable — " + " | ".join(errors[-3:])
        )

    def start_listening(self, callback: Optional[Callable[[str], None]] = None):
        """
        Démarre l'écoute en continu

        Args:
            callback: Fonction appelée avec le texte reconnu (optionnel)
        """
        if self.model is None:
            raise RuntimeError("Modèle Vosk non chargé")

        self.is_running = True

        # Rien de ce qui a été entendu avant l'arrêt ne doit être retranscrit
        self.audio_queue = queue.Queue()
        self.result_queue = queue.Queue()
        self._pre_buffer.clear()
        self._audio_phrase.clear()
        self._debut_phrase = None
        self._echo_ignore = False

        # Créer le recognizer
        self.recognizer = vosk.KaldiRecognizer(self.model, self.sample_rate)

        # Démarrer le stream audio
        try:
            self.stream = self._open_stream(self._audio_callback)
        except Exception as e:
            self.is_running = False
            raise RuntimeError(f"Erreur lors du démarrage du stream audio: {e}")

        # Démarrer le thread de traitement
        self.process_thread = threading.Thread(
            target=self._process_audio,
            daemon=True,
            name="vosk_audio_processor"
        )
        self.process_thread.start()

        print("Écoute Vosk démarrée")

        # Si un callback est fourni, démarrer un thread pour gérer les résultats
        if callback:
            self.callback_thread = threading.Thread(
                target=self._handle_results,
                args=(callback,),
                daemon=True,
                name="vosk_callback_handler"
            )
            self.callback_thread.start()

    def _handle_results(self, callback: Callable[[str], None]):
        """
        Gère les résultats de reconnaissance et appelle le callback
        """
        while self.is_running:
            try:
                result = self.result_queue.get(timeout=0.5)

                if result['type'] == 'final' and result['text']:
                    self._relever(result)
                    # Appeler le callback avec le texte final
                    callback(result['text'])

            except queue.Empty:
                continue
            except Exception as e:
                print(f"Erreur lors du traitement des résultats: {e}")
                continue

        # Une phrase reconnue juste avant l'arrêt est quand même remise
        while True:
            try:
                result = self.result_queue.get_nowait()
            except queue.Empty:
                return
            if result['type'] == 'final' and result['text']:
                self._relever(result)
                callback(result['text'])

    @staticmethod
    def _relever(result):
        """Métriques et échantillon de fine-tuning, comme pour les autres moteurs."""
        try:
            from speech_recognition_module import save_audio_for_fine_tuning, update_stt_metrics
            audio = result.get('audio')
            update_stt_metrics("vosk", success=True, latency=result.get('latence') or 0,
                               audio_duration=len(audio) / (2 * 16000) if audio else 0,
                               text=result['text'])
            if audio:
                save_audio_for_fine_tuning(audio, result['text'], "vosk", sample_rate=16000)
        except Exception as e:
            print(f"Métriques de la reconnaissance indisponibles : {e}")

    def get_result(self, timeout: float = None) -> Optional[Dict[str, Any]]:
        """
        Récupère un résultat de reconnaissance (bloquant)

        Args:
            timeout: Timeout en secondes (None = bloquant indéfiniment)

        Returns:
            Dictionnaire avec 'type' ('final' ou 'partial') et 'text'
        """
        try:
            return self.result_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def listen_once(self, duration: float = 5.0, phrase_timeout: float = 1.0) -> Optional[str]:
        """
        Écoute une seule phrase

        Args:
            duration: Durée maximale d'écoute en secondes
            phrase_timeout: Silence considéré comme fin de phrase

        Returns:
            Texte reconnu ou None
        """
        if self.model is None:
            raise RuntimeError("Modèle Vosk non chargé")

        self.recognizer = vosk.KaldiRecognizer(self.model, self.sample_rate)

        # Enregistrer l'audio
        print(f"Écoute pendant {duration} secondes...")
        recording = sd.rec(
            int(duration * self.sample_rate),
            samplerate=self.sample_rate,
            channels=1,
            dtype=np.float32,
            device=self.device
        )
        sd.wait()

        # Convertir en int16
        audio_data = np.clip(recording * 32768, -32768, 32767).astype(np.int16)

        # Reconnaître : une phrase non suivie d'assez de silence doit être finalisée,
        # sinon elle est perdue
        if self.recognizer.AcceptWaveform(audio_data.tobytes()):
            result = json.loads(self.recognizer.Result())
        else:
            result = json.loads(self.recognizer.FinalResult())
        return result.get('text', '').strip() or None

    def stop_listening(self, wait_for_stop: bool = False):
        """Arrête l'écoute.

        ``wait_for_stop`` est accepté (et ignoré) pour être compatible avec
        l'API des autres fonctions stop, appelées avec ce paramètre par le
        gestionnaire d'arrêt de l'application.
        """
        self.is_running = False

        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass  # le flux peut déjà être fermé
            self.stream = None

        print("Écoute Vosk arrêtée")

    def __del__(self):
        """Nettoyage à la destruction"""
        try:
            self.stop_listening()
        except Exception:
            pass


def create_vosk_engine(model_path: Optional[str] = None) -> VoskSTTEngine:
    """
    Crée et initialise un moteur Vosk

    Args:
        model_path: Chemin vers le modèle Vosk (optionnel)

    Returns:
        Instance de VoskSTTEngine
    """
    return VoskSTTEngine(model_path=model_path)


def test_vosk_stt():
    """Test du moteur Vosk + sounddevice"""
    print("=== Test Reconnaissance Vocale Vosk + sounddevice ===\n")

    if not SOUNDDEVICE_AVAILABLE:
        print("[X] sounddevice n'est pas installe")
        print("   Installez-le avec: pip install sounddevice")
        return

    if not VOSK_AVAILABLE:
        print("[X] vosk n'est pas installe")
        print("   Installez-le avec: pip install vosk")
        return

    # Lister les périphériques audio
    print("[OK] Peripheriques d'entree disponibles:")
    devices = sd.query_devices()
    for i, dev in enumerate(devices):
        if dev['max_input_channels'] > 0:
            print(f"   {i}: {dev['name']} (entrees: {dev['max_input_channels']})")

    print("\n" + "="*60)
    print("Pour utiliser la reconnaissance vocale:")
    print("="*60)
    print("\n1. Telechargez un modele Vosk francais:")
    print("   https://alphacephei.com/vosk/models")
    print("   Recommande: vosk-model-small-fr-0.22 (~50 Mo)")
    print("\n2. Extrayez le modele dans le dossier 'models/'")
    print("\n3. Utilisez le code:")
    print("""
    from vosk_sounddevice_stt import create_vosk_engine

    # Creer le moteur
    engine = create_vosk_engine("models/vosk-model-small-fr-0.22")

    # Definir le callback
    def on_text(text):
        print(f"Reconnu: {text}")

    # Demarrer l'ecoute
    engine.start_listening(on_text)

    try:
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        engine.stop_listening()
    """)


if __name__ == "__main__":
    test_vosk_stt()
