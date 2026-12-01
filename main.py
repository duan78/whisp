"""
Point d'entrée principal de l'assistant vocal Whisp
"""

import time
import sys
import os
import logging
import warnings
import threading
import signal

# Supprimer les avertissements concernant ffmpeg
warnings.filterwarnings("ignore", message="Couldn't find ffmpeg or avconv")

# Correction pour NeMo sur Windows
if not hasattr(signal, 'SIGKILL'):
    signal.SIGKILL = signal.SIGTERM

def _charger_fichier_env():
    """Charge .env / config.env sans écraser les variables déjà présentes.

    Documenté dans config.example.env : les clés API, WEB_PORT, WEB_HOST et
    FLASK_DEBUG peuvent être posées dans ce fichier. Les variables réellement
    présentes dans l'environnement gardent la priorité.
    """
    for nom in ("config.env", ".env"):
        chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), nom)
        if not os.path.exists(chemin):
            continue
        chargees = 0
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                cle, _, valeur = ligne.partition("=")
                cle = cle.strip()
                valeur = valeur.strip().strip('"').strip("'")
                if cle and cle not in os.environ:
                    os.environ[cle] = valeur
                    chargees += 1
        print(f"Fichier {nom} chargé ({chargees} variables)")
        break

_charger_fichier_env()

# Configurer le logging AVANT tout autre import : plusieurs modules appellent
# logging.basicConfig à l'import — le premier importé gagne et impose sa
# config au reste de l'application. Ce branchement garantit une config
# cohérente (fichier tournant + console) quel que soit l'ordre d'import.
try:
    from logger_config import setup_logging
    setup_logging(log_to_file=True, log_to_console=True)
except Exception as _log_err:
    print(f"Configuration du logging impossible, repli sur basicConfig: {_log_err}")
    logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("whisp.main")

# Imports essentiels pour le démarrage
from os_detection import get_os_type
from config import set_running, get_running, get_paused, get_stt_engine
from web_interface import start_web_server, log_to_web, command_to_web, response_to_web
from web_interface import set_command_processor, set_redemarrage_ecoute
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity

# Importer le processeur de commandes
from command_processor import CommandProcessor

# Initialiser le gestionnaire d'erreurs
error_handler = get_error_handler()

# Fonction d'arrêt des threads de reconnaissance (remplacée dès que le module est chargé)
arreter_threads_reconnaissance = lambda: None

# Processeur de commandes (créé au démarrage)
command_processor = None

# État de l'écoute vocale. Un seul accès à la fois : l'interface web peut
# demander pause, reprise ou changement de moteur pendant que le démarrage est
# encore en cours.
ecoute_verrou = threading.RLock()
ecoute = {
    "moteur": None,          # VoskSTTEngine du moteur universel (écoute sans PyAudio)
    "stop": None,            # fonction d'arrêt des moteurs hérités
    "ecoute_demarree": False,
}
NOUVELLE_TENTATIVE_S = 20    # micro indisponible : on réessaie régulièrement (casque allumé après coup)
_echec_ecoute_signale = False # l'échec de l'écoute n'est signalé dans le journal qu'une fois

def load_speech_recognition_module():
    """Charge le module de reconnaissance vocale à la demande"""
    global arreter_threads_reconnaissance
    
    try:
        # Import conditionnel pour éviter les erreurs d'importation
        from speech_recognition_module import setup_recognition, start_continuous_listening
        from speech_recognition_module import arreter_threads_reconnaissance as real_arreter_threads
        from speech_recognition_module import moteur_au_demarrage
        # Remplacer la fonction de secours par la vraie fonction
        arreter_threads_reconnaissance = real_arreter_threads
        return setup_recognition, start_continuous_listening, moteur_au_demarrage
    except Exception as e:
        print(f"Erreur lors de l'importation du module de reconnaissance vocale: {e}")
        print("Tentative de correction...")
        
        # Réessayer l'importation. Le moteur enregistré n'est pas modifié : l'ancienne
        # correction forçait « speechrecognition » (audio envoyé à Google) dans la base.
        try:
            from speech_recognition_module import setup_recognition, start_continuous_listening
            from speech_recognition_module import arreter_threads_reconnaissance as real_arreter_threads
            from speech_recognition_module import moteur_au_demarrage
            # Remplacer la fonction de secours par la vraie fonction
            arreter_threads_reconnaissance = real_arreter_threads
            return setup_recognition, start_continuous_listening, moteur_au_demarrage
        except Exception as e:
            print(f"Échec de la réimportation: {e}")
            print("Utilisation de fonctions de secours")
            return None, None, None

def _traiter_texte_reconnu(texte):
    """Transmet à l'assistant une phrase reconnue par le moteur Vosk"""
    try:
        command_processor.process_command(texte, source="voice")
    except Exception as e:
        print(f"Erreur lors du traitement de la commande Vosk: {e}")
        log_to_web(f"Erreur: {e}", "error")

def arreter_ecoute():
    """Arrête l'écoute vocale en cours (tous moteurs), sans toucher au reste de l'application."""
    arreter_threads_reconnaissance()
    if ecoute["stop"] is not None:
        try:
            ecoute["stop"](wait_for_stop=False)
        except Exception as e:
            logger.debug(f"Arrêt de l'écoute: {e}")
        ecoute["stop"] = None
    if ecoute["moteur"] is not None:
        try:
            ecoute["moteur"].stop_listening()
        except Exception as e:
            logger.debug(f"Arrêt de l'écoute Vosk: {e}")
    ecoute["ecoute_demarree"] = False

def demarrer_ecoute():
    """Démarre l'écoute vocale. True si l'assistant écoute.

    Avec Vosk (moteur hors ligne, sans PyAudio), le moteur est conservé pour
    pouvoir suspendre et reprendre l'écoute sans rouvrir le micro ni recharger
    le modèle.
    """
    with ecoute_verrou:
        if ecoute["ecoute_demarree"]:
            return True
        setup_recognition, start_continuous_listening, moteur_voulu = load_speech_recognition_module()
        if setup_recognition is None:
            log_to_web("Impossible de charger le module de reconnaissance vocale.", "error")
            return False

        print("Initialisation du système de reconnaissance vocale...")
        moteur_conserve = ecoute["moteur"] if moteur_voulu() == "vosk" else None
        if moteur_conserve is not None:
            # Reprise après pause, ou nouvelle tentative : le modèle Vosk est déjà chargé
            microphone, recognizer = moteur_conserve, None
        else:
            try:
                recognizer, microphone, stop_listening_fn = setup_recognition()
            except Exception as e:
                log_to_web(f"Initialisation de la reconnaissance vocale impossible : {e}", "error")
                return False
        if microphone is None:
            return False

        try:
            from vosk_sounddevice_stt import VoskSTTEngine
            est_vosk = isinstance(microphone, VoskSTTEngine)
        except ImportError:
            est_vosk = False

        try:
            if est_vosk:
                ecoute["moteur"] = microphone
                microphone.start_listening(callback=_traiter_texte_reconnu)
                print("✅ Écoute Vosk démarrée")
            else:
                if start_continuous_listening is None:
                    return False
                ecoute["stop"] = start_continuous_listening(recognizer, microphone, command_processor)
                if ecoute["stop"] is None:
                    return False
        except Exception as e:
            # Micro absent, occupé ou pilote récalcitrant : l'assistant reste utilisable
            # depuis l'interface web, et une nouvelle tentative sera faite plus tard.
            if moteur_conserve is None:
                ecoute["moteur"] = None          # moteur défaillant tout juste créé
            else:
                try:
                    moteur_conserve.stop_listening()   # modèle conservé, flux refermé
                except Exception:
                    pass
            ecoute["stop"] = None
            logger.debug(f"Écoute vocale indisponible : {e}")
            global _echec_ecoute_signale
            if not _echec_ecoute_signale:
                _echec_ecoute_signale = True
                log_to_web(f"Écoute vocale indisponible ({str(e)[:200]}) - mode web uniquement. "
                           "Une nouvelle tentative sera faite automatiquement.", "warning")
            return False
        _echec_ecoute_signale = False
        ecoute["ecoute_demarree"] = True
        return True

def redemarrer_ecoute(moteur):
    """Relance l'écoute avec le moteur demandé — appelée par l'interface web après
    un changement de moteur STT. True si l'écoute a repris."""
    with ecoute_verrou:
        arreter_ecoute()
        if moteur == "vosk":
            # Le moteur universel Vosk fonctionne sans PyAudio : c'est lui qu'on relance
            if demarrer_ecoute():
                return True
        # Un autre moteur : le moteur Vosk conservé ne doit plus servir à la reprise
        ecoute["moteur"] = None
        try:
            from speech_recognition_module import redemarrer_reconnaissance_vocale
            if not redemarrer_reconnaissance_vocale(command_processor):
                return False
            # L'écoute héritée tourne : sans ce drapeau, la boucle de surveillance croyait
            # le micro arrêté et relançait un moteur Vosk en parallèle.
            ecoute["ecoute_demarree"] = True
            return True
        except Exception as e:
            ecoute["ecoute_demarree"] = False
            log_to_web(f"Redémarrage de la reconnaissance vocale impossible : {e}", "error")
            return False

def _initialiser_tts():
    """Initialise la synthèse vocale (thread de fond). Le salut suit, une fois le micro traité."""
    try:
        from tts_module import initialiser_tts
        initialiser_tts()
    except Exception as e:
        print(f"Erreur lors de l'initialisation du TTS : {e}")
        error_handler.log_error(ErrorCategory.TTS, f"Error: {e}", ErrorSeverity.MEDIUM)

def _phrase_mot_declencheur():
    """Court énoncé du mot déclencheur pour le salut et les conseils (« dites Whisp, puis… »)."""
    import mot_declencheur
    actif, mot = mot_declencheur.reglages()
    if not actif or not mot:
        return None
    return f"dites {mot.capitalize()}, puis votre commande"

def _saluer(ecoute_ok):
    """Salue l'utilisateur à voix haute, dans la file de lecture (thread de fond)."""
    try:
        from tts_module import ajouter_texte_a_lire
        regle = _phrase_mot_declencheur()
        if not ecoute_ok:
            ajouter_texte_a_lire("L'assistant vocal est prêt, depuis l'interface web.")
        elif regle:
            ajouter_texte_a_lire(f"L'assistant vocal est prêt. Pour me parler, {regle}.")
        else:
            ajouter_texte_a_lire("L'assistant vocal est prêt. Je vous écoute.")
    except Exception as e:
        logger.debug(f"Salut non annoncé : {e}")

def _instructions(url, ecoute_ok):
    """Conseils de démarrage affichés dans la console"""
    print(f"Assistant vocal prêt. Interface web disponible à l'adresse {url}")
    if not ecoute_ok:
        print("Microphone indisponible : l'assistant fonctionne depuis l'interface web.")
        print("Il réessaiera régulièrement : allumez ou branchez votre micro, ou utilisez le chat.")
        return
    regle = _phrase_mot_declencheur()
    if regle:
        print(f"Parlez maintenant : {regle} (le mot seul ouvre une courte écoute).")
    else:
        print("Parlez maintenant.")
    print("Dites 'aide' pour connaître les commandes disponibles,")
    print("'écris' pour commencer la dictée puis 'fin de dictée' pour la terminer,")
    print("'ouvre le projet <nom>' pour choisir le dossier de travail des commandes de développement,")
    print("'quitte l'assistant' pour arrêter le programme.")

def assistant_vocal():
    """Fonction principale de l'assistant vocal"""
    global command_processor

    start_time = time.time()
    set_running(True)

    verrou = _verrou_instance_unique()
    if verrou is None:
        print("Whisp est déjà en cours d'exécution : une seule instance peut utiliser le micro et la base.")
        sys.exit(2)

    # Avant de quitter, le journal est écrit (os._exit ne passe pas par atexit) et les
    # serveurs de développement lancés à la voix sont arrêtés
    from web.state import arreter_journal_web
    from exit_commands import definir_arret
    enregistrer_arret(arreter_journal_web)
    try:
        from web_dev_commands import arreter_serveurs
        enregistrer_arret(arreter_serveurs)
    except Exception as e:
        print(f"Arrêt des serveurs de développement indisponible : {e}")
    definir_arret(_quitter)

    # Ctrl+C, arrêt demandé par le système, fermeture de la console : arrêt propre. Posés
    # avant tout le reste — le chargement du modèle ou un téléchargement peut être long.
    def signal_handler(sig, frame):
        print("\nInterruption par l'utilisateur - Arrêt immédiat...")
        set_running(False)
        _arreter_tout()
        _quitter()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    if hasattr(signal, "SIGBREAK"):       # fermeture de la console sous Windows
        signal.signal(signal.SIGBREAK, signal_handler)
    
    # Démarrer l'interface web en premier pour montrer rapidement quelque chose à l'utilisateur
    print("Démarrage de l'interface web...")
    url = start_web_server()
    
    log_to_web("Assistant vocal en cours d'initialisation...", "info")
    log_to_web(f"Interface web disponible à l'adresse {url}", "info")
    
    os_type = get_os_type()
    log_to_web(f"Système d'exploitation détecté: {os_type.capitalize()}", "info")
    print(f"Système d'exploitation détecté: {os_type.capitalize()}")
    
    # Vérifier si ffmpeg est installé (en arrière-plan)
    def check_ffmpeg():
        try:
            import subprocess
            subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            print("Avertissement: ffmpeg n'est pas installé. Certaines fonctionnalités audio pourraient ne pas fonctionner correctement.")
            print("Exécutez 'python install_ffmpeg.py' pour installer ffmpeg.")
            log_to_web("Avertissement: ffmpeg n'est pas installé. Certaines fonctionnalités audio pourraient ne pas fonctionner correctement.", "warning")

    threading.Thread(target=check_ffmpeg, daemon=True).start()
    
    # Initialisation du processeur de commandes, partagé avec l'interface web (chat)
    command_processor = CommandProcessor()
    set_command_processor(command_processor)
    set_redemarrage_ecoute(redemarrer_ecoute)

    # Synthèse vocale en arrière-plan : elle salue l'utilisateur une fois prête
    threading.Thread(target=_initialiser_tts, daemon=True).start()
    
    # Écoute vocale
    print("Initialisation du système de reconnaissance vocale...")
    ecoute_ok = demarrer_ecoute()
    derniere_tentative = time.time()
    if not ecoute_ok:
        log_to_web("Microphone non disponible - mode web uniquement", "warning")
        print("\n=== MODE DÉGRADÉ ===")
        print("Le microphone n'est pas disponible.")
        print(f"L'assistant fonctionne en mode web uniquement : {url}")
        print("===================\n")
        try:
            from platform_audio_config import get_installation_instructions
            print(get_installation_instructions())
        except ImportError:
            print("\nPour activer la reconnaissance vocale, installez sounddevice:")
            print("   pip install sounddevice vosk")
    else:
        try:
            from universal_audio_backend import get_universal_backend
            info = get_universal_backend().get_backend_info()
            if info['current_backend']:
                hors_ligne = next((b.get('offline') for b in info['available_backends']
                                   if b['name'] == info['current_backend']), None)
                print(f"\n✅ Backend audio actif: {info['current_backend']}"
                      + ("  (hors ligne)" if hors_ligne else "  (en ligne)"))
                log_to_web(f"Backend audio: {info['current_backend']}", "info")
        except Exception:
            pass  # information de confort seulement

    _saluer(ecoute_ok)
    _instructions(url, ecoute_ok)
    startup_time = time.time() - start_time
    print(f"Assistant vocal démarré en {startup_time:.2f} secondes")
    log_to_web(f"Assistant vocal démarré en {startup_time:.2f} secondes", "info")

    # Boucle principale : applique la pause demandée depuis l'interface web et
    # réessaie le micro s'il manquait au démarrage.
    pause_appliquee = False
    while get_running():
        time.sleep(0.1)

        pause_demandee = get_paused()
        if pause_demandee != pause_appliquee:
            with ecoute_verrou:
                if pause_demandee:
                    arreter_ecoute()
                    print("Écoute vocale suspendue (pause).")
                elif not demarrer_ecoute():
                    print("Reprise impossible : microphone toujours indisponible.")
            pause_appliquee = pause_demandee

        if not ecoute["ecoute_demarree"] and not pause_demandee and time.time() - derniere_tentative >= NOUVELLE_TENTATIVE_S:
            derniere_tentative = time.time()
            with ecoute_verrou:
                if demarrer_ecoute():
                    print("Microphone disponible : écoute vocale démarrée.")
                    log_to_web("Microphone disponible : écoute vocale démarrée.", "info")

    print("Arrêt demandé")
    _arreter_tout()
    print("Assistant vocal arrêté.")
    _quitter()


def _arreter_tout():
    """Arrête l'écoute, la synthèse vocale et ce qui reste en cours."""
    set_running(False)
    with ecoute_verrou:
        try:
            arreter_ecoute()
        except Exception as e:
            print(f"Erreur lors de l'arrêt de l'écoute: {e}")
    try:
        from tts_module import arreter_tts_immediatement
        arreter_tts_immediatement()
    except Exception as e:
        print(f"Erreur lors de l'arrêt du TTS : {e}")


def _quitter(code=0):
    """Quitte réellement. Les threads d'écoute et de synthèse sont démon : on n'attend pas
    leur fin, mais le journal est écrit et les serveurs lancés à la voix sont arrêtés —
    `os._exit` saute `atexit`, il faut donc le faire ici."""
    for arret in _ARRETS_AVANT_SORTIE:
        try:
            arret()
        except Exception as e:
            print(f"Erreur à l'arrêt ({arret.__name__}): {e}")
    os._exit(code)


# Appelés juste avant de quitter, quoi que soit la raison (Ctrl+C, sortie vocale, arrêt)
_ARRETS_AVANT_SORTIE = []


def enregistrer_arret(fonction):
    _ARRETS_AVANT_SORTIE.append(fonction)


def _verrou_instance_unique():
    """Refuse une seconde instance : deux assistants partageraient le micro et la base.
    Retourne le fichier à garder ouvert jusqu'à l'arrêt, ou None si Whisp tourne déjà."""
    from core.chemins import chemin_donnees
    chemin = chemin_donnees("whisp.lock")
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fichier = open(chemin, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            fichier.seek(0)
            msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fichier.close()
        return None
    return fichier


if __name__ == "__main__":
    assistant_vocal()
