"""
Module d'interface web pour l'assistant vocal Whisp

Migrated to Flask 3:
- All request.json replaced with request.get_json()
- All route decorators updated to use shorthand decorators (@app.get, @app.post, @app.put, @app.delete)
- All JSON responses use jsonify() with proper status codes

Performance Optimizations:
- Lazy-loaded imports for better startup time
- Optimized import order
- Security modules loaded on-demand
- Async/await support for I/O-bound operations
- Concurrent execution with ThreadPoolExecutor
"""

from flask import Flask, render_template, request, jsonify, Response, stream_with_context, abort, send_file
import ipaddress
import threading
import queue
import time
import json
import os
import sys
import socket
import traceback
import hmac
import webbrowser
from urllib.parse import urlsplit

# Core imports (always needed)
from config import (
    get_paused, set_paused,
    get_stt_engine, set_stt_engine,
    get_openai_api_key, set_openai_api_key,
    get_mistral_api_key, set_mistral_api_key
)
from tts_module import obtenir_moteur_tts
from core.chemins import chemin_donnees
# Les métriques de la reconnaissance viennent de speech_recognition_module, lourd à importer
# (PortAudio, Vosk, scan CUDA) : il est chargé à la demande, dans les routes qui en ont besoin.

# Security modules - lazy loaded (only imported when needed)
security_available = False
_InputValidator = None
_ValidationError = None

def _init_security():
    """Charger la validation des entrées et le stockage chiffré des clés API dès le
    démarrage. Les clés passent ensuite par config (set_openai_api_key…), qui les
    écrit dans le stockage une seule fois."""
    global security_available, _InputValidator, _ValidationError
    if _InputValidator is None:
        try:
            from input_validation import ValidationError, InputValidator
            # Importé pour lui-même : il échoue sans cryptography, et la validation
            # reste alors désactivée comme avant
            import api_security  # noqa: F401
            _InputValidator = InputValidator
            _ValidationError = ValidationError
            security_available = True
        except ImportError:
            security_available = False
            print("Modules de sécurité non disponibles")

# Shared state and helpers (extracted to web.state to avoid duplication with Blueprints)
from web.state import (
    assistant_state,
    executor,
    run_async,
    add_log,
    add_command,
    add_response,
    get_error_handler,
    get_error_types,
    get_bug_tracker,
    register_sse_client,
    unregister_sse_client,
    publish_web_message,
)

# Types d'erreurs utilisés par les gestionnaires d'erreurs des routes
ErrorCategory, ErrorSeverity = get_error_types()

# Créer l'application Flask
app = Flask(__name__,
            template_folder='templates',
            static_folder='static')

# Register Blueprints extracted into the web.blueprints package
from web.blueprints.bugs import bp as bugs_bp
from web.blueprints.shortcuts import bp as shortcuts_bp
from web.blueprints.aliases import bp as aliases_bp
from web.blueprints.finetune import bp as finetune_bp

app.register_blueprint(bugs_bp)
app.register_blueprint(shortcuts_bp)
app.register_blueprint(aliases_bp)
app.register_blueprint(finetune_bp)

# Chargés au démarrage pour être les mêmes dans toute la session : la validation des
# entrées, et le stockage chiffré des clés API (sans cet import, la validation de
# /set_api_key restait désactivée).
_init_security()

# ------------------------------------------------------------------------------
# Durcissement de l'interface web (locale, sans authentification)
# ------------------------------------------------------------------------------
# L'API exécute des commandes système : elle ne doit être joignable que depuis
# cette machine, par l'interface elle-même.
#   - En-tête Host vérifié : bloque le « DNS rebinding » (une page web malveillante
#     fait pointer son domaine vers 127.0.0.1 et appelle l'API comme si elle était
#     de même origine). Un appel direct (curl, script local) passe sans en-tête Host
#     falsifié.
#   - X-Frame-Options: DENY : l'interface ne peut pas être encadrée dans un autre
#     site (clickjacking).
_hote_liaison = None   # hôte sur lequel le serveur écoute, connu au démarrage


def _hote_est_local(nom):
    if nom == "localhost" or nom.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(nom).is_loopback
    except ValueError:
        return False


@app.before_request
def _verifier_en_tete_host():
    if _hote_liaison is not None and _hote_est_local(_hote_liaison) \
            and not _hote_est_local(urlsplit(request.host_url).hostname or ""):
        abort(403)      # DNS rebinding : le nom d'hôte ne désigne pas cette machine
    _verifier_jeton()
    _refuser_autre_site()


def _verifier_jeton():
    """Avec WEB_TOKEN, chaque requête doit présenter le jeton (en-tête, cookie ou paramètre)."""
    jeton = os.environ.get("WEB_TOKEN")
    if not jeton:
        return
    fourni = (request.headers.get("X-Whisp-Token") or request.cookies.get("whisp_token")
              or request.args.get("token"))
    if not fourni or not hmac.compare_digest(fourni.encode("utf-8"), jeton.encode("utf-8")):
        abort(401)


def _refuser_autre_site():
    """Une page web quelconque ne doit pas piloter l'assistant : un formulaire posté depuis un
    autre site porte l'origine de celui-ci (en-tête Origin, ou Sec-Fetch-Site: cross-site)."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.headers.get("Sec-Fetch-Site", "").lower() in ("cross-site", "same-site"):
        abort(403)
    origine = request.headers.get("Origin")
    if origine and urlsplit(origine).netloc.lower() != urlsplit(request.host_url).netloc.lower():
        abort(403)


@app.after_request
def _en_tetes_de_securite(reponse):
    reponse.headers.setdefault("X-Frame-Options", "DENY")
    reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
    reponse.headers.setdefault("Referrer-Policy", "no-referrer")
    # Les pages ne chargent plus rien hors de ce serveur (bibliothèques dans static/vendor) :
    # un script injecté dans une page ne peut donc plus rien récupérer ailleurs. Les scripts
    # et styles restent inline dans les gabarits, d'où 'unsafe-inline'.
    reponse.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; media-src 'self' blob:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    jeton = os.environ.get("WEB_TOKEN")
    if jeton and request.args.get("token") == jeton:
        # L'interface a été ouverte avec le jeton dans l'adresse : il est retenu pour la session
        reponse.set_cookie("whisp_token", jeton, httponly=True, samesite="Strict")
    return reponse


def _port_libre(hote, port):
    """True si le port peut être lié (personne n'écoute dessus)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name != "nt":
            # Sous Windows, SO_REUSEADDR autoriserait à se lier à un port déjà écouté
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((hote, port))
            return True
        except OSError:
            return False


def _ouvrir_navigateur(url):
    """Ouvre l'interface dans le navigateur par défaut, une fois que le serveur répond."""
    import urllib.request
    for _ in range(100):   # attend au plus 10 s que le serveur réponde
        try:
            urllib.request.urlopen(url, timeout=1)  # nosec B310
            break
        except Exception:
            time.sleep(0.1)
    webbrowser.open(url)


def start_web_server(host=None, port=None):
    """Démarre le serveur web dans un thread séparé.

    Par défaut, le serveur se lie à 127.0.0.1 (localhost) uniquement, afin de
    ne pas exposer l'interface sur le réseau. Pour l'exposer (déconseillé), il
    faut définir explicitement WEB_HOST=0.0.0.0 dans l'environnement.
    """
    global _hote_liaison
    # Enregistrer l'interface web auprès du gestionnaire d'erreurs
    get_error_handler().register_web_interface(sys.modules[__name__])

    # Configuration depuis l'environnement (voir config.example.env).
    # Valeur par défaut sûre : 127.0.0.1 (accessible uniquement en local).
    if host is None:
        host = os.environ.get('WEB_HOST', '127.0.0.1')
    if port is None:
        port = int(os.environ.get('WEB_PORT', '5000'))
    debug = os.environ.get('FLASK_DEBUG', 'False').lower() in ('1', 'true', 'yes')

    # Port déjà occupé (autre instance, autre application) : on essaie les suivants
    # plutôt que de démarrer sans interface, sans que rien ne le signale.
    port_demande = port
    decalage = 0
    while not _port_libre(host, port + decalage) and decalage < 20:
        decalage += 1
    if decalage >= 20:
        raise OSError(f"Aucun port libre entre {port_demande} et {port_demande + 19}")
    port += decalage
    _hote_liaison = host
    if not _hote_est_local(_hote_liaison):
        add_log(
            f"ATTENTION : l'interface web est exposée sur le réseau ({_hote_liaison}:{port}). "
            "Tout appareil du réseau peut piloter l'assistant."
            + ("" if os.environ.get("WEB_TOKEN") else
               " Définissez WEB_TOKEN pour exiger un jeton d'accès."), "error")

    # Les requêtes HTTP ne doivent pas noyer la console et le journal
    import logging
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    # Démarrer le serveur dans un thread séparé
    threading.Thread(target=lambda: app.run(host=host, port=port, debug=debug, use_reloader=False),
                    daemon=True).start()

    url = f"http://{'localhost' if _hote_est_local(host) else host}:{port}"
    if decalage:
        print(f"Le port {port_demande} est occupé : interface démarrée sur le port {port}")
    print(f"Interface web disponible à l'adresse {url}")
    add_log(f"Interface web démarrée sur {url}", "info")

    # Ouvrir l'interface dans le navigateur (OPEN_BROWSER=0 pour désactiver)
    if os.environ.get('OPEN_BROWSER', '1').lower() not in ('0', 'false', 'no', 'non'):
        threading.Thread(target=_ouvrir_navigateur, args=(url,), daemon=True).start()
    return url

# ==============================================================================
# INFORMATION GPU (nvidia-smi, en arrière-plan et une seule fois)
# ==============================================================================
_info_gpu = {"valeur": None, "lance": False}
_info_gpu_verrou = threading.Lock()


def _calculer_info_gpu():
    info = {"available": False}
    try:
        import subprocess
        import shutil
        if shutil.which("nvidia-smi"):
            resultat = subprocess.run(
                ["nvidia-smi",
                 "--query-gpu=name,memory.total,memory.used,memory.free,driver_version,cuda_version",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10,
            )
            if resultat.returncode == 0 and resultat.stdout.strip():
                champs = resultat.stdout.strip().splitlines()[0].split(",")
                if len(champs) >= 6:
                    totale = int(champs[1].strip()) * 1024 * 1024      # Mio -> octets
                    utilisee = int(champs[2].strip()) * 1024 * 1024
                    libre = totale - utilisee
                    info.update({
                        "available": True,
                        "name": champs[0].strip(),
                        "memory_total": totale,
                        "memory_total_formatted": f"{totale / (1024 ** 3):.2f} GB",
                        "memory_allocated": utilisee,
                        "memory_allocated_formatted": f"{utilisee / (1024 ** 3):.2f} GB",
                        "memory_free": libre,
                        "memory_free_formatted": f"{libre / (1024 ** 3):.2f} GB",
                        "memory_usage_percent": int(utilisee / totale * 100) if totale else 0,
                        "driver_version": champs[4].strip(),
                        "cuda_version": champs[5].strip(),
                    })
    except Exception as e:
        info["error"] = str(e)
    _info_gpu["valeur"] = info


def _info_gpu_cachee():
    """Informations GPU, ou None tant que la détection (en arrière-plan) n'est pas finie."""
    with _info_gpu_verrou:
        if not _info_gpu["lance"]:
            _info_gpu["lance"] = True
            threading.Thread(target=_calculer_info_gpu, daemon=True, name="whisp-info-gpu").start()
    return _info_gpu["valeur"]


@app.get('/get_gpu_info')
def get_gpu_info_route():
    return jsonify({"success": True, "gpu": _info_gpu_cachee()})


@app.route('/')
def index():
    """Page d'accueil de l'interface web"""
    return render_template('index.html')

@app.route('/presentation')
def presentation():
    """Page de présentation de l'assistant"""
    return render_template('presentation.html')

@app.route('/roadmap')
def roadmap():
    """Page de roadmap des fonctionnalités futures"""
    return render_template('roadmap.html')

@app.route('/bugs')
def bugs():
    """Page d'analyse des bugs et incohérences"""
    from datetime import datetime

    # Récupérer les erreurs récentes depuis le gestionnaire d'erreurs
    recent_errors = get_error_handler().get_error_history(limit=20)

    # Formater les timestamps pour un affichage plus lisible
    for error in recent_errors:
        if 'timestamp' in error:
            try:
                # Convertir le timestamp ISO en objet datetime
                dt = datetime.fromisoformat(error['timestamp'])
                # Formater pour l'affichage
                error['timestamp'] = dt.strftime('%d/%m/%Y %H:%M:%S')
            except (ValueError, TypeError):
                # En cas d'erreur, garder le timestamp original
                pass

    # Récupérer les tickets de bugs
    bug_tickets = get_bug_tracker().get_all_tickets()

    return render_template('bugs.html', errors=recent_errors, bug_tickets=bug_tickets)

@app.route('/finetune')
def finetune():
    """Page de gestion des données pour le fine-tuning des modèles de reconnaissance vocale.
    Cette page n'est pas référencée dans le menu et est accessible uniquement via l'URL."""
    try:
        records_dir = os.path.join(chemin_donnees(), "records")
        if not os.path.exists(records_dir):
            return render_template('finetune.html', error="Dossier records non trouvé", samples=[])
        
        # Récupérer la liste des échantillons
        samples = []
        
        # Parcourir tous les moteurs
        engines = [d for d in os.listdir(records_dir) if os.path.isdir(os.path.join(records_dir, d))]
        
        for engine in engines:
            engine_dir = os.path.join(records_dir, engine)
            
            # Parcourir récursivement tous les fichiers JSON
            for root, dirs, files in os.walk(engine_dir):
                json_files = [f for f in files if f.endswith('.json')]
                
                for json_file in json_files:
                    json_path = os.path.join(root, json_file)
                    
                    try:
                        # Charger les métadonnées depuis le fichier JSON
                        with open(json_path, 'r', encoding='utf-8') as f:
                            metadata = json.load(f)
                        
                        # Obtenir le chemin du fichier audio
                        audio_file = metadata.get("audio_file")
                        if not audio_file:
                            continue
                            
                        audio_path = os.path.join(os.path.dirname(json_path), audio_file)
                        
                        # Obtenir le chemin du fichier texte (transcription)
                        base_name = os.path.splitext(audio_file)[0]
                        text_file = f"{base_name}.txt"
                        text_path = os.path.join(os.path.dirname(json_path), text_file)
                        
                        # Vérifier que les fichiers existent
                        if not os.path.exists(audio_path) or not os.path.exists(text_path):
                            continue
                        
                        # Lire le contenu du fichier texte
                        with open(text_path, 'r', encoding='utf-8') as f:
                            transcription = f.read().strip()
                        
                        # Déterminer le split (train, validation, test)
                        split_dir = os.path.basename(os.path.dirname(json_path))
                        split = split_dir if split_dir in ["train", "validation", "test"] else "unknown"
                        
                        # Déterminer les chemins relatifs pour le frontend
                        rel_audio_path = os.path.relpath(audio_path, chemin_donnees())
                        rel_json_path = os.path.relpath(json_path, chemin_donnees())
                        rel_text_path = os.path.relpath(text_path, chemin_donnees())
                        
                        # Ajouter l'échantillon à la liste
                        sample = {
                            "id": f"{engine}_{os.path.basename(audio_path)}",
                            "engine": engine,
                            "split": split,
                            "transcription": transcription,
                            "audio_path": rel_audio_path.replace("\\", "/"),
                            "json_path": rel_json_path.replace("\\", "/"),
                            "text_path": rel_text_path.replace("\\", "/"),
                            "timestamp": metadata.get("timestamp", 0),
                            "duration": metadata.get("duration", 0),
                            "metadata": metadata
                        }
                        
                        samples.append(sample)
                    except Exception as e:
                        print(f"Erreur lors du traitement du fichier {json_path}: {e}")
                        continue
        
        # Tri des échantillons par timestamp (du plus récent au plus ancien)
        samples.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        
        return render_template('finetune.html', samples=samples, error=None)
    except Exception as e:
        print(f"Erreur lors du chargement de la page finetune: {e}")
        import traceback
        traceback.print_exc()
        return render_template('finetune.html', error=str(e), samples=[])

@app.route('/config')
def config():
    """Page de configuration de l'assistant"""
    return render_template('config.html')

@app.route('/records/<path:filename>')
def serve_records(filename):
    """Sert les fichiers du dossier records.

    Sécurisé contre le path traversal : le chemin résolu doit rester dans le
    dossier ``records/`` (comparaison par realpath).
    """
    records_dir = os.path.realpath(os.path.join(chemin_donnees(), "records"))
    file_path = os.path.realpath(os.path.join(records_dir, filename))

    # Empêcher la sortie du dossier records (path traversal type ../).
    # Comparaison via commonpath + normcase : insensible à la casse sous Windows.
    records_norm = os.path.normcase(records_dir)
    try:
        in_records = os.path.commonpath((records_norm, os.path.normcase(file_path))) == records_norm
    except ValueError:
        in_records = False  # lecteurs différents (ex. C: vs D:)
    if not in_records:
        add_log(f"Tentative d'accès hors de records/ : {filename}", "warning")
        abort(403)

    if not os.path.isfile(file_path):
        abort(404)

    # Servi par tranches, jamais chargé en mémoire entier ; « conditional » honore les
    # requêtes Range : le lecteur <audio> de /finetune peut déplacer le curseur
    return send_file(file_path, mimetype='audio/wav' if file_path.lower().endswith('.wav') else None,
                     conditional=True)

@app.route('/aliases')
def aliases():
    """Page de gestion des alias de commandes"""
    try:
        # Importer le module des alias de commandes
        from command_aliases import command_aliases
            
        # Récupérer tous les alias pour les passer au template
        all_aliases = command_aliases.aliases
        
        # Obtenir la liste des commandes uniques pour le menu déroulant
        unique_commands = sorted(list(all_aliases.keys()))
        
        return render_template('aliases.html', 
                              commands=unique_commands,
                              aliases=all_aliases)
    except Exception as e:
        add_log(f"Erreur lors du chargement de la page des alias: {str(e)}", "error")
        return render_template('aliases.html')

@app.route('/status')
def status():
    """Retourne l'état actuel de l'assistant"""
    tts_engine = obtenir_moteur_tts()

    # Récupérer les informations sur le modèle Coqui si c'est le moteur actuel
    coqui_model_info = None
    if tts_engine == 'coqui':
        try:
            from tts_module import get_current_coqui_model
            coqui_model_info = get_current_coqui_model()
        except (ValueError, KeyError, AttributeError, OSError) as e:
            from error_handler import ErrorCategory, ErrorSeverity
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass

    return jsonify({
        # « running » : écoute active (compris par l'interface comme l'état de l'assistant)
        "running": not get_paused(),
        "paused": get_paused(),
        "last_command": assistant_state["last_command"],
        "last_response": assistant_state["last_response"],
        "logs": assistant_state["logs"][-20:],  # Retourner seulement les 20 derniers logs
        "stt_engine": _moteur_stt_effectif(),
        "tts_engine": tts_engine,
        "coqui_model": coqui_model_info
    })

@app.post('/toggle')
def toggle():
    """Suspend ou reprend l'écoute vocale (l'application et l'interface restent actives)."""
    nouvel_etat = not get_paused()
    set_paused(nouvel_etat)
    
    if nouvel_etat:
        add_log("Écoute vocale suspendue (pause)", "info")
    else:
        add_log("Écoute vocale reprise", "info")
    
    # Envoyer l'état mis à jour via SSE
    status_data = {
        "running": not nouvel_etat,
        "paused": nouvel_etat,
        "last_command": assistant_state["last_command"],
        "last_response": assistant_state["last_response"],
        "stt_engine": _moteur_stt_effectif(),
        "tts_engine": obtenir_moteur_tts()
    }
    publish_web_message(json.dumps({"type": "status", "data": status_data}))
    
    return jsonify({"success": True, "running": not nouvel_etat, "paused": nouvel_etat})

# Référence au processeur de commandes, enregistrée par main.py au démarrage.
# L'import est différé car command_processor importe lui-même web_interface.
_command_processor = None

def set_command_processor(processor):
    """Enregistre le processeur de commandes utilisé par /process_command.

    Appelé par main.py après la création du CommandProcessor ; sans cet
    enregistrement, une instance est créée à la demande au premier appel.
    """
    global _command_processor
    _command_processor = processor

def get_command_processor():
    """Retourne le processeur de commandes (créé à la demande si besoin)"""
    global _command_processor
    if _command_processor is None:
        from command_processor import CommandProcessor
        _command_processor = CommandProcessor()
    return _command_processor

# Reprise de l'écoute vocale après un changement de moteur STT : fournie par
# main.py, qui seul connaît le moteur d'écoute en cours.
_redemarrer_ecoute = None

def set_redemarrage_ecoute(fonction):
    """Enregistre la fonction de main.py qui relance l'écoute avec un moteur donné"""
    global _redemarrer_ecoute
    _redemarrer_ecoute = fonction

def _relancer_ecoute(moteur):
    """Relance l'écoute avec `moteur`, par main.py (sous son verrou d'écoute) ; sans
    interfaçage — interface utilisée seule —, repli sur le redémarrage interne du
    module de reconnaissance. True si l'écoute a repris."""
    if _redemarrer_ecoute is not None:
        return bool(_redemarrer_ecoute(moteur))
    try:
        from command_processor import CommandProcessor
        from speech_recognition_module import redemarrer_reconnaissance_vocale
        return bool(redemarrer_reconnaissance_vocale(get_command_processor() or CommandProcessor()))
    except Exception as e:
        add_log(f"Erreur lors du redémarrage de la reconnaissance vocale: {e}", "error")
        return False

def _run_web_command(command):
    """Exécute une commande envoyée depuis l'interface web dans un thread."""
    try:
        # source="web" : la commande ne vient pas du micro, le mot déclencheur ne s'applique pas.
        # Sans source, elle partait pour une phrase entendue et était ignorée en silence.
        get_command_processor().process_command(command, source="web")
    except Exception as e:
        add_log(f"Erreur lors du traitement de la commande web: {e}", "error")

@app.post('/process_command')
def process_command_route():
    """Traite une commande texte envoyée depuis le chat de l'interface web.

    La commande est exécutée en arrière-plan : la commande et sa réponse
    sont publiées via SSE (types "command"/"response"), le client n'a donc
    pas besoin de la réponse HTTP pour afficher le résultat.
    """
    data = request.get_json(silent=True) or {}
    command = (data.get('command') or '').strip()

    if not command:
        return jsonify({"success": False, "error": "Commande vide"}), 400
    if len(command) > 500:
        return jsonify({"success": False, "error": "Commande trop longue (500 caractères maximum)"}), 400

    executor.submit(_run_web_command, command)
    return jsonify({"success": True})

@app.post('/clear_logs')
def clear_logs():
    """Efface l'historique des logs et erreurs : à l'écran, et sa copie conservée en base"""
    from database_manager import clear_web_logs
    from web.state import vider_journal_web
    assistant_state["logs"].clear()
    assistant_state["errors"].clear()
    # Ce qui est en attente est écrit, puis tout le journal est supprimé : rien ne doit réapparaître
    vider_journal_web()
    try:
        clear_web_logs()
    except Exception as e:
        print(f"Erreur lors de la suppression du journal en base: {e}")
    return jsonify({"success": True})

MOTEURS_STT = ("speechrecognition", "whisper", "vosk", "whisper_ct2", "whisper_french")
SAUVEGARDES_GARDEES = 10
# Attente d'un message avant un ping sur le flux /events (une minute entre deux envois
# des métriques sans activité)
DELAI_PING_SSE_S = 15.0

# Préférences gérées par leurs propres panneaux (réglages de la reconnaissance vocale, choix
# du moteur) : elles n'apparaissent pas dans le tableau général des préférences et ne s'y
# modifient pas — une valeur « null » y avait remplacé un réglage numérique.
CLES_PREFRENCES_INTERNES = ("stt_setting_", "stt_engine_confirme")


def _preference_interne(cle):
    return any(str(cle).startswith(precede) for precede in CLES_PREFRENCES_INTERNES)


def _preferences_affichables(preferences):
    return {cle: valeur for cle, valeur in (preferences or {}).items() if not _preference_interne(cle)}


def _reglages_mot_declencheur_changes(cle):
    """Le mot déclencheur garde ses réglages en mémoire (ils étaient relus dans la base
    pour chaque phrase entendue) : une préférence écrite par le tableau général doit
    y être reportée, et une fenêtre d'écoute ouverte avec l'ancien mot refermée."""
    import mot_declencheur
    if str(cle).startswith("mot_declencheur"):
        mot_declencheur.invalider_reglages()
        mot_declencheur.fermer_fenetre()
NOMS_MOTEURS_STT = {
    "speechrecognition": "Google Speech (en ligne, par lot)",
    "whisper": "OpenAI Whisper API (en ligne)",
    "vosk": "Vosk (hors ligne, continu)",
    "whisper_ct2": "Whisper CT2 (hors ligne, continu)",
    "whisper_french": "Whisper French (hors ligne, optimisé pour le français)",
}

def _verifier_moteur_stt(moteur):
    """Message d'erreur si le moteur ne peut pas fonctionner sur cette machine, sinon None.
    Ne télécharge rien : un modèle manquant est signalé, jamais téléchargé dans la requête."""
    import importlib.util
    if moteur != "vosk" and importlib.util.find_spec("pyaudio") is None:
        return ("Ce moteur nécessite PyAudio, qui n'est pas installé (paquet indisponible pour "
                "Python 3.13 et plus). Le moteur Vosk fonctionne sans PyAudio.")
    if moteur == "whisper" and not get_openai_api_key():
        return "Clé API OpenAI non configurée. Configurez-la dans les paramètres."
    if moteur in ("vosk", "whisper_ct2", "whisper_french"):
        try:
            from speech_recognition_module import VOSK_AVAILABLE, WHISPER_CT2_AVAILABLE
        except ImportError as e:
            return f"Composants de reconnaissance vocale indisponibles : {e}"
        if moteur == "vosk":
            if not VOSK_AVAILABLE:
                return "Vosk n'est pas installé (pip install vosk)."
            if not _modele_vosk_disponible():
                return "Modèle Vosk introuvable : lancez « python install_vosk_model.py »."
        elif not WHISPER_CT2_AVAILABLE:
            return "Whisper CT2 n'est pas installé (pip install faster-whisper ctranslate2)."
    return None


def _modele_vosk_disponible():
    try:
        from platform_audio_config import get_vosk_model_path
        return bool(get_vosk_model_path())
    except Exception:
        return False


def _moteur_stt_effectif():
    """Le moteur de reconnaissance réellement écouté (le moteur enregistré, quand c'est un
    choix de l'utilisateur ; « vosk » sinon)."""
    try:
        from speech_recognition_module import moteur_au_demarrage
        return moteur_au_demarrage()
    except Exception:
        return get_stt_engine()


@app.post('/change_stt_engine')
@app.post('/set_stt_engine')  # Route alternative pour compatibilité
def change_stt_engine_route():
    """Change le moteur de reconnaissance vocale.

    Le moteur doit être utilisable sur cette machine (dépendances, modèle, clé) :
    sinon la demande est refusée sans toucher à l'écoute en cours. Si le
    redémarrage échoue, le moteur précédent est rétabli pour que le réglage
    sauvegardé corresponde toujours à l'écoute réelle.
    """
    moteur = (request.get_json(silent=True) or {}).get('engine')
    if moteur not in MOTEURS_STT:
        return jsonify({"success": False, "error": "Moteur STT non valide",
                        "moteurs": list(MOTEURS_STT)})

    probleme = _verifier_moteur_stt(moteur)
    if probleme:
        add_log(f"Moteur STT {moteur} refusé : {probleme}", "warning")
        return jsonify({"success": False, "error": probleme})

    if _moteur_stt_effectif() == moteur:
        add_log(f"Le moteur STT est déjà configuré sur {NOMS_MOTEURS_STT[moteur]}", "info")
        return jsonify({"success": True, "engine": moteur})

    moteur_precedent = get_stt_engine()
    from config import get_preference, save_preference
    choix_confirme_avant = get_preference("stt_engine_confirme", False)
    add_log(f"Changement du moteur STT vers {NOMS_MOTEURS_STT[moteur]}…", "info")
    if not set_stt_engine(moteur):
        return jsonify({"success": False, "error": f"Échec du changement de moteur STT vers {moteur}"})
    # C'est un choix de l'utilisateur : le moteur enregistré sera honoré au prochain démarrage
    save_preference("stt_engine_confirme", True)

    succes = _relancer_ecoute(moteur)

    if not succes:
        set_stt_engine(moteur_precedent)
        save_preference("stt_engine_confirme", choix_confirme_avant is True)
        add_log(f"Échec du redémarrage : retour au moteur {NOMS_MOTEURS_STT[moteur_precedent]}", "error")
        return jsonify({"success": False,
                        "error": "Échec du redémarrage de la reconnaissance vocale. "
                                 f"Le moteur précédent ({NOMS_MOTEURS_STT[moteur_precedent]}) a été rétabli."})

    add_log(f"Moteur STT changé pour: {NOMS_MOTEURS_STT[moteur]}", "info")
    return jsonify({"success": True, "engine": moteur})


@app.get('/get_stt_engines')
def get_stt_engines():
    """Moteurs STT et leur disponibilité sur cette machine"""
    moteurs = []
    for moteur in MOTEURS_STT:
        probleme = _verifier_moteur_stt(moteur)
        moteurs.append({"id": moteur, "nom": NOMS_MOTEURS_STT[moteur],
                        "disponible": probleme is None, "raison": probleme or "",
                        "actif": moteur == _moteur_stt_effectif()})
    return jsonify({"success": True, "moteurs": moteurs})


@app.post('/set_api_key')
def set_api_key():
    """Configure une clé API ({type}, {key}) ; une clé vide la retire"""
    try:
        # Validation des données
        if not request.is_json:
            return jsonify({'error': 'Content-Type doit être application/json'}), 400

        data = request.get_json()
        api_type = data.get('type')
        api_key = data.get('key') or ''
        
        # Valider les entrées si le module est disponible
        if security_available:
            try:
                api_type = _InputValidator.sanitize_string(api_type, max_length=20)
                if api_key:
                    api_key = _InputValidator.validate_api_key(api_key)
            except _ValidationError as e:
                return jsonify({"success": False, "error": str(e)}), 400
        
        if api_type == 'openai':
            # Vérifier le format de la clé API OpenAI
            if api_key and (not api_key.startswith('sk-') or len(api_key) < 30):
                add_log(f"Format de clé API OpenAI invalide. La clé doit commencer par 'sk-'.", "error")
                return jsonify({"success": False, "error": "Format de clé API OpenAI invalide. La clé doit commencer par 'sk-'."})
            
            # set_openai_api_key écrit la clé dans le stockage chiffré, ou la retire si
            # elle est vide (l'écriture était faite deux fois, et une clé vide était
            # stockée telle quelle après une suppression)
            success = set_openai_api_key(api_key)
            if success:
                # La clé vit dans le stockage sécurisé, jamais dans l'environnement du processus
                if api_key:
                    add_log("Clé API OpenAI configurée dans le stockage sécurisé", "info")
                else:
                    add_log("Clé API OpenAI supprimée du stockage sécurisé", "info")
                
                # Whisper lit la clé au démarrage de son écoute : la relancer, par
                # main.py (sous son verrou d'écoute, comme un changement de moteur)
                if _moteur_stt_effectif() == 'whisper':
                    if _relancer_ecoute('whisper'):
                        add_log("Reconnaissance vocale redémarrée avec la nouvelle clé API", "info")
                    else:
                        add_log("Échec du redémarrage de la reconnaissance vocale", "error")
                return jsonify({"success": True})
            else:
                return jsonify({"success": False, "error": "Échec de la configuration de la clé API OpenAI"})
        elif api_type == 'mistral':
            # Vérifier le format de la clé API Mistral
            if api_key and len(api_key) < 20:
                add_log(f"Format de clé API Mistral potentiellement invalide. Veuillez vérifier votre clé.", "warning")
            
            success = set_mistral_api_key(api_key)
            if success:
                # La clé vit dans le stockage sécurisé, jamais dans l'environnement du processus
                if api_key:
                    add_log("Clé API Mistral configurée dans le stockage sécurisé", "info")
                else:
                    add_log("Clé API Mistral supprimée du stockage sécurisé", "info")
                return jsonify({"success": True})
            else:
                return jsonify({"success": False, "error": "Échec de la configuration de la clé API Mistral"})
        else:
            return jsonify({"success": False, "error": "Type d'API non valide"})
    except Exception as e:
        add_log(f"Erreur lors de la configuration de la clé API: {str(e)}", "error")
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_api_keys')
def get_api_keys():
    """Récupère les clés API configurées (masquées)"""
    try:
        openai_key = get_openai_api_key()
        mistral_key = get_mistral_api_key()
        
        # Masquer les clés pour la sécurité
        masked_openai = "•••••••••••••••••••••••" if openai_key else ""
        masked_mistral = "•••••••••••••••••••••••" if mistral_key else ""
        
        return jsonify({
            "success": True,
            "openai": masked_openai,
            "mistral": masked_mistral
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_stt_metrics')
def get_stt_metrics_route():
    """Récupère les métriques de performance STT"""
    try:
        # Vérifier si on demande l'historique
        history = request.args.get('history', 'false').lower() == 'true'
        engine = request.args.get('engine', None)
        
        if history:
            try:
                # Importer le module de base de données
                from database_manager import get_stt_metrics_history
                
                # Récupérer l'historique des métriques
                metrics_history = get_stt_metrics_history(engine=engine, limit=50)
                
                return jsonify({
                    "success": True,
                    "history": metrics_history
                })
            except Exception as e:
                print(f"Erreur lors de la récupération de l'historique des métriques: {e}")
                import traceback
                traceback.print_exc()
                return jsonify({"success": False, "error": str(e)})
        else:
            # Récupérer les métriques actuelles depuis la base de données
            from speech_recognition_module import get_stt_metrics
            metrics = get_stt_metrics(from_db=True)
            return jsonify({
                "success": True,
                "metrics": metrics
            })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_logs')
def get_logs():
    """Récupère les logs de l'assistant"""
    try:
        # Récupérer le nombre de logs demandés (par défaut 50)
        count = request.args.get('count', 50, type=int)
        # Limiter à 100 logs maximum pour des raisons de performance
        count = min(count, 100)
        
        # Vérifier si on demande les logs depuis la base de données
        from_db = request.args.get('from_db', 'false').lower() == 'true'
        
        if from_db:
            # Récupérer les logs depuis la base de données
            try:
                # Importer le module de base de données
                from database_manager import get_web_logs
                
                # Récupérer les logs depuis la base de données
                logs = get_web_logs(limit=count)
                
                return jsonify({
                    "success": True,
                    "logs": logs,
                    "source": "database"
                })
            except Exception as e:
                # En cas d'erreur, revenir aux logs en mémoire
                print(f"Erreur lors de la récupération des logs depuis la base de données: {e}")
                logs = assistant_state["logs"][-count:] if count > 0 else []
                
                return jsonify({
                    "success": True,
                    "logs": logs,
                    "source": "memory",
                    "error": f"Erreur lors de la récupération depuis la base de données: {str(e)}"
                })
        else:
            # Utiliser les logs en mémoire
            logs = assistant_state["logs"][-count:] if count > 0 else []
            
            return jsonify({
                "success": True,
                "logs": logs,
                "source": "memory"
            })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/get_logs"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_errors')
def get_errors():
    """
    Récupère l'historique des erreurs.

    Performance optimized: Uses concurrent execution for parallel error fetching
    """
    try:
        # Récupérer le nombre d'erreurs demandées (par défaut 20)
        count = request.args.get('count', 20, type=int)
        category = request.args.get('category', None)

        # Run error fetching concurrently with web errors retrieval
        future_errors = run_async(
            get_error_handler().get_error_history,
            limit=count,
            category=category
        )

        # Wait for concurrent operation to complete
        errors = future_errors.result(timeout=5)

        # Récupérer aussi les erreurs de l'interface web (already in memory, fast)
        web_errors = assistant_state["errors"]

        return jsonify({
            "success": True,
            "system_errors": errors,
            "web_errors": web_errors
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.post('/reset_stt_metrics')
def reset_metrics():
    """Réinitialise les métriques de performance STT"""
    try:
        from speech_recognition_module import reset_stt_metrics
        reset_stt_metrics()
        add_log("Métriques STT réinitialisées", "info")
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.post('/restart_recognition')
def restart_recognition():
    """Redémarre la reconnaissance vocale avec le moteur configuré"""
    moteur = _moteur_stt_effectif()
    if _relancer_ecoute(moteur):
        add_log("Reconnaissance vocale redémarrée avec succès", "info")
        return jsonify({"success": True})
    add_log("Échec du redémarrage de la reconnaissance vocale", "error")
    return jsonify({"success": False, "error": "Échec du redémarrage de la reconnaissance vocale"})


# ==============================================================================
# SYNTHÈSE VOCALE : moteurs, voix, vitesse, volume
# ==============================================================================

@app.get('/get_coqui_models')
def get_coqui_models_route():
    """Récupère la liste des modèles Coqui TTS disponibles (moteur optionnel)."""
    try:
        from tts_module import get_coqui_models, get_current_coqui_model
        return jsonify({
            "success": True,
            "models": get_coqui_models(),
            "current_model": get_current_coqui_model()
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/change_coqui_model')
def change_coqui_model():
    """Sélectionne le modèle Coqui TTS ; il est chargé en arrière-plan (jamais dans la requête)."""
    try:
        modele = (request.get_json(silent=True) or {}).get('model_id')
        if not modele:
            return jsonify({"success": False, "error": "ID de modèle non spécifié"})

        from tts_module import definir_coqui_model, get_current_coqui_model
        if get_current_coqui_model() == modele:
            return jsonify({"success": True, "model_id": modele})
        if not definir_coqui_model(modele):
            return jsonify({"success": False, "error": f"Modèle Coqui TTS inconnu : {modele}"})
        add_log(f"Modèle Coqui TTS changé pour : {modele}", "info")
        return jsonify({"success": True, "model_id": modele})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.get('/get_tts_engines')
def get_tts_engines_route():
    """Moteurs de synthèse vocale (disponibilité, réglages courants) pour l'interface."""
    try:
        import tts_module
        moteur_courant = tts_module.obtenir_moteur_tts()
        return jsonify({
            "success": True,
            "engines": tts_module.lister_moteurs_tts(),
            "current_engine": moteur_courant,
            "voice": tts_module.obtenir_voix_tts(moteur_courant),
            "rate": tts_module.obtenir_vitesse_tts(moteur_courant),
            "volume": tts_module.obtenir_volume_tts(),
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.get('/get_tts_voices')
def get_tts_voices_route():
    """Voix disponibles pour un moteur TTS (?engine=piper, edge_tts, pyttsx3…)."""
    try:
        import tts_module
        moteur = request.args.get('engine') or tts_module.obtenir_moteur_tts()
        return jsonify({
            "success": True,
            "engine": moteur,
            "voices": tts_module.lister_voix_tts(moteur),
            "current": tts_module.obtenir_voix_tts(moteur),
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/change_tts_engine')
@app.post('/set_tts_engine')  # Route alternative pour compatibilité
def change_tts_engine():
    """Change le moteur de synthèse vocale (tous les moteurs disponibles sont acceptés)."""
    try:
        moteur = (request.get_json(silent=True) or {}).get('engine')
        if not moteur:
            return jsonify({"success": False, "error": "Moteur TTS non spécifié"})

        import tts_module
        if moteur in tts_module.MOTEURS_TTS and tts_module.obtenir_moteur_tts() == moteur:
            add_log(f"Le moteur TTS est déjà configuré sur {moteur}", "info")
            return jsonify({"success": True, "engine": moteur})

        if not tts_module.definir_moteur_tts(moteur):
            disponible, raison = tts_module.moteur_tts_disponible(moteur)
            return jsonify({"success": False,
                            "error": raison or f"Moteur TTS non valide : {moteur}"})

        nom = tts_module.INFOS_MOTEURS[moteur]["nom"]
        add_log(f"Moteur TTS changé pour : {nom}", "info")
        # Annoncer le changement via la file de lecture : la requête ne bloque pas
        tts_module.ajouter_texte_a_lire(f"Voix changée : {nom}.")
        return jsonify({"success": True, "engine": moteur})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/set_tts_voice')
def set_tts_voice_route():
    """Choisit la voix d'un moteur TTS ({engine, voice})."""
    try:
        import tts_module
        data = request.get_json(silent=True) or {}
        moteur = data.get('engine') or tts_module.obtenir_moteur_tts()
        voix = data.get('voice')
        if not tts_module.definir_voix_tts(moteur, voix):
            return jsonify({"success": False, "error": f"Voix invalide pour {moteur} : {voix}"})
        add_log(f"Voix {moteur} : {voix}", "info")
        return jsonify({"success": True, "engine": moteur, "voice": voix})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/set_tts_rate')
def set_tts_rate_route():
    """Définit la vitesse de parole ({rate} : facteur, 1.0 = normale)."""
    try:
        import tts_module
        data = request.get_json(silent=True) or {}
        if not tts_module.definir_vitesse_tts(data.get('rate'), data.get('engine')):
            return jsonify({"success": False, "error": "Vitesse invalide (facteur entre 0.5 et 2.0)"})
        return jsonify({"success": True, "rate": tts_module.obtenir_vitesse_tts(data.get('engine'))})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/set_tts_volume')
def set_tts_volume_route():
    """Définit le volume ({volume} entre 0.0 et 1.0)."""
    try:
        import tts_module
        volume = (request.get_json(silent=True) or {}).get('volume')
        if not tts_module.definir_volume_tts(volume):
            return jsonify({"success": False, "error": "Volume invalide (entre 0 et 1)"})
        return jsonify({"success": True, "volume": tts_module.obtenir_volume_tts()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/test_tts')
def test_tts_route():
    """Prononce une phrase de test avec le moteur courant ({text} facultatif)."""
    try:
        import tts_module
        texte = (request.get_json(silent=True) or {}).get('text')
        if not texte:
            texte = "Bonjour, je suis Whisp. C'est un test de la synthèse vocale."
        if not isinstance(texte, str) or len(texte) > 500:
            return jsonify({"success": False, "error": "Texte de test invalide ou trop long"})
        tts_module.ajouter_texte_a_lire(texte)
        return jsonify({"success": True, "engine": tts_module.obtenir_moteur_tts()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/clear_tts_cache')
def clear_tts_cache_route():
    """Vide le cache des sons générés (ils seront recréés à la demande)."""
    try:
        import tts_module
        supprimes = tts_module.vider_cache_tts()
        add_log(f"Cache de synthèse vocale vidé ({supprimes} fichiers)", "info")
        return jsonify({"success": True, "removed": supprimes})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


# ==============================================================================
# PROJET COURANT (dossier de travail des commandes de développement)
# ==============================================================================

@app.get('/get_project')
def get_project_route():
    """Projet courant, ou None"""
    from project_management_commands import dossier_projet
    return jsonify({"success": True, "projet": dossier_projet()})


@app.post('/set_project')
def set_project_route():
    """Définit le projet courant ({path} : chemin, ou nom d'un dossier de ~/Projets)"""
    from project_management_commands import definir_projet_courant
    chemin = (request.get_json(silent=True) or {}).get('path')
    try:
        return jsonify({"success": True, "projet": definir_projet_courant(chemin)})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)})


@app.post('/clear_project')
def clear_project_route():
    """Ferme le projet courant"""
    from project_management_commands import fermer_projet_courant
    fermer_projet_courant()
    add_log("Projet courant fermé", "info")
    return jsonify({"success": True, "message": "Projet fermé."})


# ==============================================================================
# MOT DÉCLENCHEUR
# ==============================================================================

@app.get('/get_wake_word')
def get_wake_word_route():
    """Réglages du mot déclencheur : activé, mot, durée de la fenêtre d'écoute"""
    import mot_declencheur
    actif, mot = mot_declencheur.reglages()
    return jsonify({"success": True, "enabled": actif, "word": mot,
                    "window": mot_declencheur.DUREE_FENETRE_S})


@app.post('/set_wake_word')
def set_wake_word_route():
    """Règle le mot déclencheur ({enabled}, {word}) ; un champ absent est laissé inchangé"""
    import mot_declencheur
    data = request.get_json(silent=True) or {}
    try:
        actif, mot = mot_declencheur.definir(actif=data.get('enabled'), mot=data.get('word'))
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)})
    mot_declencheur.fermer_fenetre()
    add_log("Mot déclencheur " + (f"activé (« {mot} »)" if actif else "désactivé"), "info")
    return jsonify({"success": True, "enabled": actif, "word": mot})


@app.get('/get_preferences')
def get_preferences_route():
    """Récupère les préférences utilisateur"""
    try:
        from config import get_all_preferences, get_preference
        
        # Récupérer une préférence spécifique si demandée
        key = request.args.get('key', None)
        if key:
            value = get_preference(key)
            return jsonify({
                "success": True,
                "key": key,
                "value": value
            })
        
        # Sinon, récupérer toutes les préférences (hors réglages internes)
        preferences = _preferences_affichables(get_all_preferences())
        return jsonify({
            "success": True,
            "preferences": preferences
        })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/get_preferences"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.post('/set_preference')
def set_preference_route():
    """Définit une préférence utilisateur ; une valeur nulle la supprime"""
    try:
        from config import save_preference
        from database_manager import delete_user_preference

        data = request.get_json()
        key = data.get('key')
        value = data.get('value')
        
        if not key:
            return jsonify({"success": False, "error": "Clé de préférence non spécifiée"})
        if _preference_interne(key):
            return jsonify({"success": False,
                            "error": "Ce réglage se fait dans son propre panneau de configuration."})
        
        if value is None:
            # La suppression enregistrait la chaîne « null » : la préférence disparaît vraiment
            delete_user_preference(key)
            add_log(f"Préférence '{key}' supprimée", "info")
            _reglages_mot_declencheur_changes(key)
            return jsonify({"success": True, "key": key, "value": None})
        
        # Sauvegarder la préférence
        save_preference(key, value)
        add_log(f"Préférence '{key}' définie avec succès", "info")
        _reglages_mot_declencheur_changes(key)
        
        return jsonify({
            "success": True,
            "key": key,
            "value": value
        })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/set_preference"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_stt_settings')
def get_stt_settings_route():
    """Récupère les paramètres de reconnaissance vocale"""
    try:
        # Importer le module de reconnaissance vocale
        from speech_recognition_module import get_stt_settings, DEFAULT_STT_SETTINGS
        
        # Récupérer les paramètres
        settings = get_stt_settings()
        
        return jsonify({
            "success": True,
            "settings": settings,
            "default_settings": DEFAULT_STT_SETTINGS
        })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/get_stt_settings"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.post('/update_stt_setting')
def update_stt_setting_route():
    """Met à jour un paramètre de reconnaissance vocale"""
    try:
        # Importer le module de reconnaissance vocale
        from speech_recognition_module import update_stt_setting

        data = request.get_json()
        key = data.get('key')
        value = data.get('value')
        
        if not key:
            return jsonify({"success": False, "error": "Clé de paramètre non spécifiée"})
        
        # Mettre à jour le paramètre
        success = update_stt_setting(key, value)
        
        if success:
            add_log(f"Paramètre STT '{key}' mis à jour avec succès", "info")
            return jsonify({
                "success": True,
                "key": key,
                "value": value
            })
        else:
            return jsonify({
                "success": False,
                "error": f"Échec de la mise à jour du paramètre STT '{key}'"
            })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/update_stt_setting"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.post('/reset_stt_settings')
def reset_stt_settings_route():
    """Réinitialise les paramètres de reconnaissance vocale aux valeurs par défaut"""
    try:
        # Importer les modules nécessaires
        from speech_recognition_module import DEFAULT_STT_SETTINGS, update_stt_setting
        
        # Réinitialiser chaque paramètre
        for key, value in DEFAULT_STT_SETTINGS.items():
            update_stt_setting(key, value)
        
        add_log("Paramètres STT réinitialisés aux valeurs par défaut", "info")
        
        return jsonify({
            "success": True,
            "settings": DEFAULT_STT_SETTINGS
        })
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/reset_stt_settings"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.get('/get_all_config')
def get_all_config():
    """
    Récupère toutes les configurations de l'application depuis la base de données.

    Performance optimized: Uses concurrent execution for I/O-bound operations
    """
    try:
        ErrorCategory, ErrorSeverity = get_error_types()
        # Importer les modules nécessaires
        from config import get_all_preferences
        from tts_module import obtenir_moteur_tts, get_coqui_models, get_current_coqui_model
        from speech_recognition_module import get_stt_metrics

        # Use concurrent execution for I/O-bound operations
        # These operations can run in parallel since they're independent
        future_preferences = run_async(get_all_preferences)
        future_metrics = run_async(get_stt_metrics)
        future_errors = run_async(get_error_handler().get_error_history, limit=10)

        # Récupérer les logs web
        try:
            from database_manager import get_web_logs
            future_logs = run_async(get_web_logs, limit=20)
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            logs = []
            future_logs = None

        # Get results from concurrent operations
        preferences = _preferences_affichables(future_preferences.result(timeout=5))
        metrics = future_metrics.result(timeout=5)
        errors = future_errors.result(timeout=5)
        if future_logs:
            logs = future_logs.result(timeout=5)
        else:
            logs = []

        # Récupérer les informations sur les moteurs et paramètres STT
        stt_engine = _moteur_stt_effectif()
        tts_engine = obtenir_moteur_tts()

        # Récupérer les paramètres STT
        stt_settings = {}
        try:
            from speech_recognition_module import get_stt_settings
            stt_settings = get_stt_settings()
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les informations sur les modèles Coqui
        coqui_models = []
        current_coqui_model = None
        try:
            coqui_models = get_coqui_models()
            current_coqui_model = get_current_coqui_model()
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les informations sur les clés API
        api_keys = {
            "openai": bool(get_openai_api_key()),
            "mistral": bool(get_mistral_api_key())
        }
        
        # Récupérer les alias de commandes
        command_aliases = {}
        try:
            from command_aliases import command_aliases as aliases_manager
            command_aliases = aliases_manager.aliases
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les tickets de bugs
        bug_tickets = []
        try:
            bug_tickets = get_bug_tracker().get_all_tickets()
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les informations sur les raccourcis clavier
        shortcuts = {}
        try:
            from shortcuts_database import get_all_shortcuts
            shortcuts = get_all_shortcuts()
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les informations sur les tâches
        tasks = []
        try:
            from project_management_commands import load_tasks
            tasks_data = load_tasks()
            if tasks_data and "tasks" in tasks_data:
                tasks = tasks_data["tasks"]
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
        
        # Récupérer les informations sur les rappels
        reminders = []
        try:
            from reminder_commands import load_reminders
            reminders_data = load_reminders()
            if reminders_data and "reminders" in reminders_data:
                reminders = reminders_data["reminders"]
        except (ValueError, KeyError, AttributeError, OSError) as e:
            get_error_handler().log_error(ErrorCategory.WEB_INTERFACE, f"Error: {e}", ErrorSeverity.MEDIUM)
            pass
            
        # Récupérer les informations système
        system_info = {}
        try:
            import platform
            import sys
            
            system_info = {
                "os": platform.system(),
                "os_version": platform.version(),
                "os_release": platform.release(),
                "python_version": sys.version,
                "python_path": sys.executable
            }
            
            # Ajouter des informations sur la mémoire si psutil est disponible
            try:
                import psutil
                system_info.update({
                    "cpu_count": psutil.cpu_count(),
                    "memory_total": psutil.virtual_memory().total,
                    "memory_total_formatted": f"{psutil.virtual_memory().total / (1024*1024*1024):.2f} GB",
                    "memory_available": psutil.virtual_memory().available,
                    "memory_available_formatted": f"{psutil.virtual_memory().available / (1024*1024*1024):.2f} GB"
                })
            except ImportError:
                pass
            
            # Détection GPU : lancée une fois en arrière-plan (voir _info_gpu_cachee),
            # jamais dans la requête : importer torch prend plusieurs secondes.
            system_info["gpu"] = _info_gpu_cachee()

        except Exception as e:
            print(f"Erreur lors de la récupération des informations système: {e}")
            system_info = {"os": platform.system(), "os_version": platform.version(),
                           "python_version": sys.version, "gpu": _info_gpu_cachee()}

        # Récupérer les informations sur la base de données
        db_info = {}
        try:
            from database_manager import get_db_info
            db_info = get_db_info()
        except Exception as e:
            print(f"Erreur lors de la récupération des informations de la base de données: {e}")
            # Informations minimales sur la base de données
            import os
            from database_manager import DB_PATH
            db_path = DB_PATH
            db_info = {
                "path": db_path,
                "exists": os.path.exists(db_path),
                "size": os.path.getsize(db_path) if os.path.exists(db_path) else 0
            }
        
        # Construire la réponse
        response = {
            "success": True,
            "preferences": preferences,
            "metrics": metrics,
            "errors": errors,
            "logs": logs,
            "engines": {
                "stt": stt_engine,
                "tts": tts_engine,
                "stt_settings": stt_settings
            },
            "coqui": {
                "models": coqui_models,
                "current_model": current_coqui_model
            },
            "api_keys": api_keys,
            "command_aliases": command_aliases,
            "bug_tickets": bug_tickets,
            "shortcuts": shortcuts,
            "tasks": tasks,
            "reminders": reminders,
            "running": not get_paused(),
            "paused": get_paused(),
            "system_info": system_info,
            "db_info": db_info
        }
        
        return jsonify(response)
    except Exception as e:
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.LOW,
            context={"route": "/get_all_config"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.post('/optimize_database')
def optimize_database_route():
    """Optimise la base de données SQLite"""
    try:
        # Importer le module de base de données
        from database_manager import ensure_connection
        
        @ensure_connection
        def optimize_db(conn):
            cursor = conn.cursor()
            # Exécuter VACUUM pour optimiser la base de données
            cursor.execute("VACUUM")
            # Exécuter ANALYZE pour mettre à jour les statistiques
            cursor.execute("ANALYZE")
            return True
        
        success = optimize_db()
        
        if success:
            add_log("Base de données optimisée avec succès", "info")
            return jsonify({
                "success": True,
                "message": "Base de données optimisée avec succès"
            })
        else:
            return jsonify({
                "success": False,
                "error": "Échec de l'optimisation de la base de données"
            })
    except Exception as e:
        print(f"Erreur lors de l'optimisation de la base de données: {str(e)}")
        traceback.print_exc()
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.MEDIUM,
            context={"route": "/optimize_database"}
        )
        return jsonify({"success": False, "error": str(e)})

def _purger_anciennes_sauvegardes(dossier, a_garder=SAUVEGARDES_GARDEES):
    """Les sauvegardes contiennent le journal : elles ne s'accumulent pas sans limite.
    Seules les `a_garder` plus récentes sont gardées. Retourne le nombre supprimé."""
    from pathlib import Path
    anciennes = sorted(Path(dossier).glob("whisp_data_backup_*.db"),
                       key=lambda chemin: chemin.stat().st_mtime, reverse=True)[a_garder:]
    for ancienne in anciennes:
        ancienne.unlink(missing_ok=True)
    return len(anciennes)


@app.post('/backup_database')
def backup_database_route():
    """Crée une sauvegarde de la base de données (les 10 plus récentes sont conservées)"""
    try:
        import os
        import datetime
        
        # Importer le module de base de données
        from database_manager import DB_PATH
        
        # Créer un répertoire de sauvegarde s'il n'existe pas
        from core.chemins import chemin_donnees
        backup_dir = chemin_donnees("backups")
        os.makedirs(backup_dir, exist_ok=True)
        
        # Générer un nom de fichier avec la date et l'heure
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"whisp_data_backup_{timestamp}.db"
        backup_path = os.path.join(backup_dir, backup_filename)
        
        # Copie par l'API de sauvegarde de SQLite : un fichier copié en pleine écriture donne
        # une sauvegarde incohérente (et ignorerait le journal WAL)
        import sqlite3
        source = sqlite3.connect(DB_PATH)
        try:
            with sqlite3.connect(backup_path) as destination:
                source.backup(destination)
        finally:
            source.close()
        _purger_anciennes_sauvegardes(backup_dir)
        
        add_log(f"Base de données sauvegardée dans {backup_path}", "info")
        return jsonify({
            "success": True,
            "message": "Base de données sauvegardée avec succès",
            "backup_path": backup_path
        })
    except Exception as e:
        print(f"Erreur lors de la sauvegarde de la base de données: {str(e)}")
        traceback.print_exc()
        get_error_handler().handle_error(
            e, 
            category=ErrorCategory.WEB_INTERFACE,
            severity=ErrorSeverity.MEDIUM,
            context={"route": "/backup_database"}
        )
        return jsonify({"success": False, "error": str(e)})

@app.route('/events')
def events():
    """Flux SSE (Server-Sent Events) pour les mises à jour en temps réel.

    Chaque client reçoit sa propre file via le registre SSE (fan-out à la
    publication dans web.state.publish_web_message) : tous les onglets
    ouverts reçoivent chaque message.
    """
    client_queue = register_sse_client()

    def generate():
        try:
            yield "data: {\"initial\": true}\n\n"

            # Envoyer les métriques STT initiales
            from speech_recognition_module import get_stt_metrics
            metrics_data = get_stt_metrics()
            yield f"data: {json.dumps({'type': 'metrics', 'data': metrics_data})}\n\n"

            # Compteur pour les mises à jour périodiques des métriques
            metrics_counter = 0

            while True:
                try:
                    # Attendre un message : à l'expiration du délai, le ping ci-dessous
                    # confirme la connexion au navigateur et révèle un client parti
                    message = client_queue.get(timeout=DELAI_PING_SSE_S)
                    yield f"data: {message}\n\n"
                    client_queue.task_done()

                    # Incrémenter le compteur
                    metrics_counter += 1

                    # Envoyer les métriques STT toutes les 5 itérations
                    if metrics_counter >= 5:
                        metrics_counter = 0
                        metrics_data = get_stt_metrics()
                        yield f"data: {json.dumps({'type': 'metrics', 'data': metrics_data})}\n\n"

                except queue.Empty:
                    # Envoyer un ping pour maintenir la connexion. Un ping par seconde
                    # réveillait chaque onglet ouvert, pour un message sans contenu
                    yield "data: {\"ping\": true}\n\n"

                    # Envoyer les métriques STT périodiquement même sans activité
                    metrics_counter += 1
                    if metrics_counter >= 4:
                        metrics_counter = 0
                        metrics_data = get_stt_metrics()
                        yield f"data: {json.dumps({'type': 'metrics', 'data': metrics_data})}\n\n"

                except Exception as e:
                    print(f"Erreur dans le flux SSE: {e}")
                    break
        finally:
            unregister_sse_client(client_queue)

    return Response(stream_with_context(generate()),
                   mimetype='text/event-stream',
                   headers={'Cache-Control': 'no-cache'})

# Fonction pour être appelée depuis d'autres modules
def log_to_web(message, type="info"):
    """Ajoute un message au journal des logs depuis d'autres modules"""
    add_log(message, type)

def command_to_web(command):
    """Enregistre une commande utilisateur depuis d'autres modules"""
    add_command(command)

def response_to_web(response):
    """Enregistre une réponse de l'assistant depuis d'autres modules"""
    add_response(response)
