"""Shared module-level state and helpers for the Whisp web interface.

These definitions were extracted verbatim from ``web_interface.py`` so that
Flask Blueprints (and the application module itself) can import the same
mutable singletons and helper functions.
"""

import atexit
import queue
import threading
import time
import json
from concurrent.futures import ThreadPoolExecutor

# Error handler - lazy loaded to avoid circular imports
_error_handler = None
_ErrorCategory = None
_ErrorSeverity = None

def get_error_handler():
    """Lazy load error handler to avoid circular imports"""
    global _error_handler
    if _error_handler is None:
        from error_handler import get_error_handler as _get_handler
        _error_handler = _get_handler()
    return _error_handler

def get_error_types():
    """Lazy load error types to avoid circular imports"""
    global _ErrorCategory, _ErrorSeverity
    if _ErrorCategory is None:
        from error_handler import ErrorCategory, ErrorSeverity
        _ErrorCategory = ErrorCategory
        _ErrorSeverity = ErrorSeverity
    return _ErrorCategory, _ErrorSeverity

# Bug tracker - lazy loaded
_bug_tracker = None

def get_bug_tracker():
    """Lazy load bug tracker"""
    global _bug_tracker
    if _bug_tracker is None:
        from bug_tracker import bug_tracker as _tracker
        _bug_tracker = _tracker
    return _bug_tracker

# File d'attente pour les messages à afficher dans l'interface web
web_message_queue = queue.Queue()

# Registre des clients SSE : chaque client /events reçoit sa propre file.
# Une file unique partagée entre les clients faisait que chaque message
# n'était livré qu'à un seul d'entre eux (round-robin du Queue.get).
_sse_clients = []
_sse_clients_lock = threading.Lock()

def register_sse_client(maxsize=500):
    """Inscrit un nouveau client SSE et retourne sa file dédiée"""
    client_queue = queue.Queue(maxsize=maxsize)
    with _sse_clients_lock:
        _sse_clients.append(client_queue)
    return client_queue

def unregister_sse_client(client_queue):
    """Retire la file d'un client SSE déconnecté"""
    with _sse_clients_lock:
        if client_queue in _sse_clients:
            _sse_clients.remove(client_queue)

def publish_web_message(message):
    """Publie un message vers tous les clients SSE (fan-out).

    Le message est aussi placé dans web_message_queue pour les éventuels
    consommateurs historiques.
    """
    # NB : plus rien n'est écrit dans web_message_queue : aucune file sans
    # consommateur ne doit croître indéfiniment en mémoire. Les clients SSE reçoivent
    # chacun leur copie (fan-out ci-dessous).
    with _sse_clients_lock:
        clients = list(_sse_clients)
    for client_queue in clients:
        try:
            client_queue.put_nowait(message)
        except queue.Full:
            # Client lent : abandonner son message le plus ancien
            try:
                client_queue.get_nowait()
                client_queue.task_done()
                client_queue.put_nowait(message)
            except (queue.Empty, queue.Full):
                pass

# Deux pools de threads distincts :
#  - executor : exécute les commandes envoyées depuis le chat (parfois longues) ;
#  - executor_interne : lectures internes de l'interface (préférences, journal…),
#    pour qu'une pile de commandes ne retarde jamais l'affichage d'une page.
executor = ThreadPoolExecutor(max_workers=4)
executor_interne = ThreadPoolExecutor(max_workers=2)

def run_async(func, *args, **kwargs):
    """
    Run a synchronous function asynchronously in a thread pool.

    This helper function allows blocking I/O operations to run concurrently,
    improving performance for database queries, file operations, etc.

    Args:
        func: The function to run asynchronously
        *args: Positional arguments for the function
        **kwargs: Keyword arguments for the function

    Returns:
        Future object that can be awaited or used with callbacks

    Example:
        >>> future = run_async(db_query, "SELECT * FROM users")
        >>> result = future.result(timeout=5)
    """
    return executor_interne.submit(func, *args, **kwargs)

# Variable pour stocker l'état de l'assistant
assistant_state = {
    "running": True,
    "last_command": "",
    "last_response": "",
    "logs": [],
    "errors": []  # Nouvel attribut pour stocker les erreurs récentes
}

def add_log(message, type="info"):
    """Ajoute un message au journal des logs"""
    timestamp = time.strftime("%H:%M:%S")
    log_entry = {
        "timestamp": timestamp,
        "message": message,
        "type": type  # info, command, response, error, warning
    }
    assistant_state["logs"].append(log_entry)
    # Limiter le nombre de logs à 100 entrées
    if len(assistant_state["logs"]) > 100:
        assistant_state["logs"] = assistant_state["logs"][-100:]

    # Si c'est une erreur, l'ajouter aussi à la liste des erreurs
    if type == "error":
        assistant_state["errors"].append(log_entry)
        # Limiter le nombre d'erreurs à 20 entrées
        if len(assistant_state["errors"]) > 20:
            assistant_state["errors"] = assistant_state["errors"][-20:]

    # Ajouter à la file d'attente pour SSE
    publish_web_message(json.dumps({"type": "log", "data": log_entry}))

    # Si c'est une erreur ou un avertissement, enregistrer également dans le gestionnaire d'erreurs
    if type in ["error", "warning"]:
        from error_handler import ErrorCategory, ErrorSeverity
        severity = ErrorSeverity.MEDIUM if type == "error" else ErrorSeverity.LOW
        error_handler = get_error_handler()
        get_error_handler().handle_error(
            message,
            category=ErrorCategory.WEB_INTERFACE,
            severity=severity,
            notify_user=False,  # Déjà notifié via l'interface web
            context={"source": "web_interface", "function": "add_log"}
        )

    # Écrit en base par lots, depuis un fil dédié : chaque ligne faisait une transaction
    # (avec nettoyage de la table) sur le fil de la commande en cours
    with _journal_verrou:
        _journal_entrees.append((timestamp, message, type))
        presse = len(_journal_entrees) >= _JOURNAL_TAILLE_LOT
    if presse:
        _journal_reveil.put("lot")
    _demarrer_journal()


_JOURNAL_TAILLE_LOT = 50
_journal_entrees = []
_journal_verrou = threading.Lock()
_journal_reveil = queue.Queue()
_journal_verrou_demarrage = threading.Lock()
_journal_thread = None


def vider_journal_web():
    """Écrit en base les lignes de journal en attente ; retourne le nombre écrit."""
    with _journal_verrou:
        entrees = _journal_entrees[:]
        _journal_entrees.clear()
    if not entrees:
        return 0
    try:
        from database_manager import save_web_logs
        save_web_logs(entrees)
        return len(entrees)
    except Exception as e:
        # Ne pas bloquer l'application si l'enregistrement en base échoue. Les lignes sont
        # remises en tête : elles seront écrites au lot suivant, rien n'est perdu.
        with _journal_verrou:
            _journal_entrees[:0] = entrees
        print(f"Erreur lors de l'enregistrement des logs en base de données: {e}")
        return 0


def _boucle_journal():
    """Écrit le journal en base toutes les deux secondes, ou dès qu'un lot est prêt."""
    while True:
        try:
            if _journal_reveil.get(timeout=2.0) is None:
                return
        except queue.Empty:
            pass
        vider_journal_web()


def _demarrer_journal():
    """Lance le fil d'écriture du journal (une seule fois)."""
    global _journal_thread
    with _journal_verrou_demarrage:
        if _journal_thread is None or not _journal_thread.is_alive():
            _journal_thread = threading.Thread(target=_boucle_journal, daemon=True, name="whisp-journal-web")
            _journal_thread.start()


def arreter_journal_web():
    """Arrête le fil d'écriture et écrit ce qui est en attente ; retourne le nombre écrit."""
    global _journal_thread
    with _journal_verrou_demarrage:
        fil, _journal_thread = _journal_thread, None
    if fil is not None:
        _journal_reveil.put(None)
        fil.join(timeout=5)
    return vider_journal_web()


# Les dernières lignes sont écrites à la fermeture de l'application
atexit.register(arreter_journal_web)

def add_command(command):
    """Enregistre une commande utilisateur"""
    assistant_state["last_command"] = command
    add_log(f"Commande: {command}", "command")
    # Envoyer directement la commande pour mise à jour en temps réel
    publish_web_message(json.dumps({"type": "command", "data": command}))

def add_response(response):
    """Enregistre une réponse de l'assistant"""
    if response:
        assistant_state["last_response"] = response
        add_log(f"Réponse: {response}", "response")
        # Envoyer directement la réponse pour mise à jour en temps réel
        publish_web_message(json.dumps({"type": "response", "data": response}))
