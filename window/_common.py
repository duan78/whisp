"""
En-tête partagé du package de gestion des fenêtres pour l'assistant Whisp.

Ce module concentre les imports, globals et imports conditionnels selon l'OS
qui étaient historiquement placés en tête de ``window_manager.py``.
Les modules thématiques du package font ``from window._common import *``
pour en hériter sans modification de logique.
"""

# Imports inutilisés ici mais réexportés aux modules du paquet par ``from window._common import *``
import pyautogui
import subprocess  # noqa: F401
import time  # noqa: F401
import re  # noqa: F401
import os  # noqa: F401
import platform  # noqa: F401
from os_detection import get_os_type, is_windows, is_mac, is_linux  # noqa: F401
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity  # noqa: F401

error_handler = get_error_handler()

# Le fail-safe de PyAutoGUI reste actif : mettre la souris dans un coin de l'écran
# interrompt l'automatisation (FailSafeException). C'est l'arrêt d'urgence dont dispose
# l'utilisateur si une commande vocale déplace la souris de façon inattendue.
# L'exception est interceptée par le processeur de commandes, qui l'annonce.
pyautogui.FAILSAFE = True


# Importations conditionnelles selon l'OS
if is_windows():
    import keyboard  # noqa: F401
    import ctypes  # noqa: F401
    from ctypes import wintypes  # noqa: F401
    try:
        import win32gui  # noqa: F401
        import win32con  # noqa: F401
        import win32api  # noqa: F401
        import win32process  # noqa: F401
    except ImportError:
        print("Modules win32 non disponibles. Certaines fonctionnalités seront limitées.")
elif is_mac():
    try:
        import Quartz  # noqa: F401
        import AppKit  # noqa: F401
    except ImportError:
        print("Modules Quartz et AppKit non disponibles. Certaines fonctionnalités seront limitées.")
elif is_linux():
    try:
        import Xlib.display
        import Xlib.X  # noqa: F401
    except ImportError:
        print("Module python-xlib non disponible. Certaines fonctionnalités seront limitées.")

# Importer le dictionnaire des sites populaires depuis browser_commands
try:
    from browser_commands import SITES_POPULAIRES
except ImportError:
    # Définir un dictionnaire vide si l'import échoue
    SITES_POPULAIRES = {}
