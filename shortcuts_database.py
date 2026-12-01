"""
Base de données des raccourcis clavier pour l'assistant Whisp
"""

import json
import os
import subprocess
import sys
import re
import threading
import unicodedata
import urllib.parse
from pathlib import Path
from os_detection import get_os_type, adapt_shortcut

from database_manager import ensure_connection

# Types d'actions autorisés pour les raccourcis personnalisés.
# 'script' est sécurisé : exécution isolée par subprocess d'un fichier .py
# situé dans un répertoire de confiance (SCRIPTS_DIR), avec path traversal
# bloqué et timeout de 30s.
ALLOWED_ACTION_TYPES = frozenset({"keyboard", "text", "url", "app", "script", "command"})

# Répertoire de confiance pour les scripts utilisateurs
# Seuls les scripts dans ce répertoire peuvent être exécutés
SCRIPTS_DIR = Path.home() / '.whisp' / 'scripts'

# Dictionnaire des raccourcis clavier courants par application et par OS
# Ce dictionnaire sert de valeurs par défaut et sera stocké en base de données
# Dictionnaire des raccourcis clavier courants, par système puis par application.
# Structure : {os: {application: {commande: (touche, touche, …)}}}.
# Les touches sont les noms pyautogui (« space », « enter »), pas leur nom français.
# Ce dictionnaire sert de valeurs par défaut et sera stocké en base de données.
DEFAULT_RACCOURCIS = {'windows': {'global': {'copier': ('ctrl', 'c'),
                            'coller': ('ctrl', 'v'),
                            'couper': ('ctrl', 'x'),
                            'annuler': ('ctrl', 'z'),
                            'rétablir': ('ctrl', 'y'),
                            'sélectionner tout': ('ctrl', 'a'),
                            'enregistrer': ('ctrl', 's'),
                            'imprimer': ('ctrl', 'p'),
                            'rechercher': ('ctrl', 'f'),
                            'remplacer': ('ctrl', 'h'),
                            'nouveau': ('ctrl', 'n'),
                            'ouvrir': ('ctrl', 'o'),
                            'fermer': ('ctrl', 'w'),
                            'quitter': ('alt', 'f4'),
                            'rafraîchir': ('f5',),
                            'aide': ('f1',)},
                 'word': {'gras': ('ctrl', 'b'),
                          'italique': ('ctrl', 'i'),
                          'souligné': ('ctrl', 'u'),
                          'aligné à gauche': ('ctrl', 'l'),
                          'centré': ('ctrl', 'e'),
                          'aligné à droite': ('ctrl', 'r'),
                          'justifié': ('ctrl', 'j'),
                          'style normal': ('ctrl', 'space'),
                          'augmenter taille police': ('ctrl', 'shift', '>'),
                          'diminuer taille police': ('ctrl', 'shift', '<'),
                          'insérer tableau': ('alt', 'n', 't'),
                          'insérer image': ('alt', 'n', 'p'),
                          'insérer commentaire': ('alt', 'r', 'c'),
                          'vérifier orthographe': ('f7',),
                          'mode révision': ('ctrl', 'shift', 'e'),
                          'accepter modification': ('alt', 'r', 'a'),
                          'rejeter modification': ('alt', 'r', 'j')},
                 'excel': {'insérer fonction': ('shift', 'f3'),
                           'somme automatique': ('alt', '='),
                           'insérer ligne': ('ctrl', '+'),
                           'supprimer ligne': ('ctrl', '-'),
                           'sélectionner colonne': ('ctrl', 'space'),
                           'sélectionner ligne': ('shift', 'space'),
                           'formater cellule': ('ctrl', '1'),
                           'filtrer': ('ctrl', 'shift', 'l'),
                           'créer graphique': ('f11',),
                           'aller à cellule': ('ctrl', 'g'),
                           'éditer cellule': ('f2',),
                           'figer les volets': ('alt', 'w', 'f'),
                           'afficher formules': ('ctrl', '`')},
                 'powerpoint': {'nouvelle diapositive': ('ctrl', 'm'),
                                'démarrer présentation': ('f5',),
                                'présentation depuis diapo actuelle': ('shift', 'f5'),
                                'diapositive suivante': ('n',),
                                'diapositive précédente': ('p',),
                                'aller à diapositive': ('g',),
                                'écran noir': ('b',),
                                'écran blanc': ('w',),
                                'terminer présentation': ('escape',),
                                'mode plan': ('alt', 'shift', 'tab'),
                                'dupliquer diapositive': ('ctrl', 'd'),
                                'grouper objets': ('ctrl', 'g'),
                                'dégrouper objets': ('ctrl', 'shift', 'g')},
                 'navigateur': {'nouvel onglet': ('ctrl', 't'),
                                'fermer onglet': ('ctrl', 'w'),
                                'onglet suivant': ('ctrl', 'tab'),
                                'onglet précédent': ('ctrl', 'shift', 'tab'),
                                'historique': ('ctrl', 'h'),
                                'favoris': ('ctrl', 'd'),
                                'téléchargements': ('ctrl', 'j'),
                                "page d'accueil": ('alt', 'home'),
                                'recharger page': ('f5',),
                                'recharger sans cache': ('ctrl', 'f5'),
                                'zoom avant': ('ctrl', '+'),
                                'zoom arrière': ('ctrl', '-'),
                                'zoom normal': ('ctrl', '0'),
                                'plein écran': ('f11',)},
                 'teams': {'activer/désactiver micro': ('ctrl', 'shift', 'm'),
                           'activer/désactiver caméra': ('ctrl', 'shift', 'o'),
                           'partager écran': ('ctrl', 'shift', 'e'),
                           'lever la main': ('ctrl', 'shift', 'k'),
                           'afficher participants': ('ctrl', 'shift', 'p'),
                           'afficher conversation': ('ctrl', 'shift', 'c'),
                           'accepter appel': ('ctrl', 'shift', 'a'),
                           'refuser appel': ('ctrl', 'shift', 'd'),
                           'raccrocher': ('ctrl', 'shift', 'h')},
                 'zoom': {'activer/désactiver micro': ('alt', 'a'),
                          'activer/désactiver caméra': ('alt', 'v'),
                          'partager écran': ('alt', 's'),
                          'lever la main': ('alt', 'y'),
                          'afficher participants': ('alt', 'u'),
                          'afficher conversation': ('alt', 'h'),
                          'quitter réunion': ('alt', 'q')},
                 'google meet': {'activer/désactiver micro': ('ctrl', 'd'),
                                 'activer/désactiver caméra': ('ctrl', 'e'),
                                 'lever la main': ('ctrl', 'alt', 'h'),
                                 'afficher participants': ('ctrl', 'alt', 'p'),
                                 'afficher conversation': ('ctrl', 'alt', 'c'),
                                 'partager écran': ('ctrl', 'alt', 's'),
                                 'quitter réunion': ('ctrl', 'w'),
                                 'afficher options': ('ctrl', 'alt', 'o'),
                                 'activer sous-titres': ('ctrl', 'alt', 't'),
                                 'plein écran': ('f11',),
                                 'épingler/détacher': ('ctrl', 'alt', 'f'),
                                 'masquer/afficher vidéo': ('ctrl', 'alt', 'v')}},
     'mac': {'global': {'copier': ('cmd', 'c'),
                        'coller': ('cmd', 'v'),
                        'couper': ('cmd', 'x'),
                        'annuler': ('cmd', 'z'),
                        'rétablir': ('cmd', 'shift', 'z'),
                        'sélectionner tout': ('cmd', 'a'),
                        'enregistrer': ('cmd', 's'),
                        'imprimer': ('cmd', 'p'),
                        'rechercher': ('cmd', 'f'),
                        'remplacer': ('cmd', 'option', 'f'),
                        'nouveau': ('cmd', 'n'),
                        'ouvrir': ('cmd', 'o'),
                        'fermer': ('cmd', 'w'),
                        'quitter': ('cmd', 'q'),
                        'rafraîchir': ('cmd', 'r'),
                        'aide': ('cmd', '?')},
             'word': {'gras': ('cmd', 'b'),
                      'italique': ('cmd', 'i'),
                      'souligné': ('cmd', 'u'),
                      'aligné à gauche': ('cmd', 'l'),
                      'centré': ('cmd', 'e'),
                      'aligné à droite': ('cmd', 'r'),
                      'justifié': ('cmd', 'j'),
                      'style normal': ('cmd', 'space'),
                      'augmenter taille police': ('cmd', 'shift', '>'),
                      'diminuer taille police': ('cmd', 'shift', '<'),
                      'insérer tableau': ('option', 'cmd', 't'),
                      'insérer image': ('option', 'cmd', 'p'),
                      'insérer commentaire': ('option', 'cmd', 'c'),
                      'vérifier orthographe': ('cmd', ';'),
                      'mode révision': ('cmd', 'shift', 'e'),
                      'accepter modification': ('option', 'cmd', 'a'),
                      'rejeter modification': ('option', 'cmd', 'r')},
             'excel': {'insérer fonction': ('shift', 'fn', 'f3'),
                       'somme automatique': ('cmd', 'shift', 't'),
                       'insérer ligne': ('cmd', 'shift', '+'),
                       'supprimer ligne': ('cmd', '-'),
                       'sélectionner colonne': ('ctrl', 'space'),
                       'sélectionner ligne': ('shift', 'space'),
                       'formater cellule': ('cmd', '1'),
                       'filtrer': ('cmd', 'shift', 'f'),
                       'créer graphique': ('fn', 'f11'),
                       'aller à cellule': ('cmd', 'g'),
                       'éditer cellule': ('ctrl', 'u'),
                       'figer les volets': ('cmd', 'option', 'f'),
                       'afficher formules': ('cmd', '`')},
             'powerpoint': {'nouvelle diapositive': ('cmd', 'shift', 'n'),
                            'démarrer présentation': ('cmd', 'shift', 'return'),
                            'présentation depuis diapo actuelle': ('option', 'cmd', 'return'),
                            'diapositive suivante': ('n',),
                            'diapositive précédente': ('p',),
                            'aller à diapositive': ('g',),
                            'écran noir': ('b',),
                            'écran blanc': ('w',),
                            'terminer présentation': ('escape',),
                            'mode plan': ('cmd', 'option', 'tab'),
                            'dupliquer diapositive': ('cmd', 'd'),
                            'grouper objets': ('cmd', 'g'),
                            'dégrouper objets': ('cmd', 'shift', 'g')},
             'navigateur': {'nouvel onglet': ('cmd', 't'),
                            'fermer onglet': ('cmd', 'w'),
                            'onglet suivant': ('cmd', 'option', 'right'),
                            'onglet précédent': ('cmd', 'option', 'left'),
                            'historique': ('cmd', 'y'),
                            'favoris': ('cmd', 'd'),
                            'téléchargements': ('cmd', 'shift', 'j'),
                            "page d'accueil": ('cmd', 'shift', 'h'),
                            'recharger page': ('cmd', 'r'),
                            'recharger sans cache': ('cmd', 'shift', 'r'),
                            'zoom avant': ('cmd', '+'),
                            'zoom arrière': ('cmd', '-'),
                            'zoom normal': ('cmd', '0'),
                            'plein écran': ('cmd', 'ctrl', 'f')},
             'teams': {'activer/désactiver micro': ('cmd', 'shift', 'm'),
                       'activer/désactiver caméra': ('cmd', 'shift', 'o'),
                       'partager écran': ('cmd', 'shift', 'e'),
                       'lever la main': ('cmd', 'shift', 'k'),
                       'afficher participants': ('cmd', 'shift', 'p'),
                       'afficher conversation': ('cmd', 'shift', 'c'),
                       'accepter appel': ('cmd', 'shift', 'a'),
                       'refuser appel': ('cmd', 'shift', 'd'),
                       'raccrocher': ('cmd', 'shift', 'h')},
             'zoom': {'activer/désactiver micro': ('cmd', 'shift', 'a'),
                      'activer/désactiver caméra': ('cmd', 'shift', 'v'),
                      'partager écran': ('cmd', 'shift', 's'),
                      'lever la main': ('option', 'y'),
                      'afficher participants': ('cmd', 'u'),
                      'afficher conversation': ('cmd', 'shift', 'h'),
                      'quitter réunion': ('cmd', 'w')},
             'google meet': {'activer/désactiver micro': ('cmd', 'd'),
                             'activer/désactiver caméra': ('cmd', 'e'),
                             'lever la main': ('cmd', 'option', 'h'),
                             'afficher participants': ('cmd', 'option', 'p'),
                             'afficher conversation': ('cmd', 'option', 'c'),
                             'partager écran': ('cmd', 'option', 's'),
                             'quitter réunion': ('cmd', 'w'),
                             'afficher options': ('cmd', 'option', 'o'),
                             'activer sous-titres': ('cmd', 'option', 't'),
                             'plein écran': ('cmd', 'ctrl', 'f'),
                             'épingler/détacher': ('cmd', 'option', 'f'),
                             'masquer/afficher vidéo': ('cmd', 'option', 'v')}},
     'linux': {'global': {'copier': ('ctrl', 'c'),
                          'coller': ('ctrl', 'v'),
                          'couper': ('ctrl', 'x'),
                          'annuler': ('ctrl', 'z'),
                          'rétablir': ('ctrl', 'shift', 'z'),
                          'sélectionner tout': ('ctrl', 'a'),
                          'enregistrer': ('ctrl', 's'),
                          'imprimer': ('ctrl', 'p'),
                          'rechercher': ('ctrl', 'f'),
                          'remplacer': ('ctrl', 'h'),
                          'nouveau': ('ctrl', 'n'),
                          'ouvrir': ('ctrl', 'o'),
                          'fermer': ('ctrl', 'w'),
                          'quitter': ('ctrl', 'q'),
                          'rafraîchir': ('f5',),
                          'aide': ('f1',)},
               'word': {'gras': ('ctrl', 'b'),
                        'italique': ('ctrl', 'i'),
                        'souligné': ('ctrl', 'u'),
                        'aligné à gauche': ('ctrl', 'l'),
                        'centré': ('ctrl', 'e'),
                        'aligné à droite': ('ctrl', 'r'),
                        'justifié': ('ctrl', 'j'),
                        'style normal': ('ctrl', 'space'),
                        'augmenter taille police': ('ctrl', 'shift', '>'),
                        'diminuer taille police': ('ctrl', 'shift', '<'),
                        'insérer tableau': ('alt', 'n', 't'),
                        'insérer image': ('alt', 'n', 'p'),
                        'insérer commentaire': ('alt', 'r', 'c'),
                        'vérifier orthographe': ('f7',),
                        'mode révision': ('ctrl', 'shift', 'e'),
                        'accepter modification': ('alt', 'r', 'a'),
                        'rejeter modification': ('alt', 'r', 'j')},
               'excel': {'insérer fonction': ('shift', 'f3'),
                         'somme automatique': ('alt', '='),
                         'insérer ligne': ('ctrl', '+'),
                         'supprimer ligne': ('ctrl', '-'),
                         'sélectionner colonne': ('ctrl', 'space'),
                         'sélectionner ligne': ('shift', 'space'),
                         'formater cellule': ('ctrl', '1'),
                         'filtrer': ('ctrl', 'shift', 'l'),
                         'créer graphique': ('f11',),
                         'aller à cellule': ('ctrl', 'g'),
                         'éditer cellule': ('f2',),
                         'figer les volets': ('alt', 'w', 'f'),
                         'afficher formules': ('ctrl', '`')},
               'powerpoint': {'nouvelle diapositive': ('ctrl', 'm'),
                              'démarrer présentation': ('f5',),
                              'présentation depuis diapo actuelle': ('shift', 'f5'),
                              'diapositive suivante': ('n',),
                              'diapositive précédente': ('p',),
                              'aller à diapositive': ('g',),
                              'écran noir': ('b',),
                              'écran blanc': ('w',),
                              'terminer présentation': ('escape',),
                              'mode plan': ('alt', 'shift', 'tab'),
                              'dupliquer diapositive': ('ctrl', 'd'),
                              'grouper objets': ('ctrl', 'g'),
                              'dégrouper objets': ('ctrl', 'shift', 'g')},
               'navigateur': {'nouvel onglet': ('ctrl', 't'),
                              'fermer onglet': ('ctrl', 'w'),
                              'onglet suivant': ('ctrl', 'tab'),
                              'onglet précédent': ('ctrl', 'shift', 'tab'),
                              'historique': ('ctrl', 'h'),
                              'favoris': ('ctrl', 'd'),
                              'téléchargements': ('ctrl', 'j'),
                              "page d'accueil": ('alt', 'home'),
                              'recharger page': ('f5',),
                              'recharger sans cache': ('ctrl', 'f5'),
                              'zoom avant': ('ctrl', '+'),
                              'zoom arrière': ('ctrl', '-'),
                              'zoom normal': ('ctrl', '0'),
                              'plein écran': ('f11',)},
               'teams': {'activer/désactiver micro': ('ctrl', 'shift', 'm'),
                         'activer/désactiver caméra': ('ctrl', 'shift', 'o'),
                         'partager écran': ('ctrl', 'shift', 'e'),
                         'lever la main': ('ctrl', 'shift', 'k'),
                         'afficher participants': ('ctrl', 'shift', 'p'),
                         'afficher conversation': ('ctrl', 'shift', 'c'),
                         'accepter appel': ('ctrl', 'shift', 'a'),
                         'refuser appel': ('ctrl', 'shift', 'd'),
                         'raccrocher': ('ctrl', 'shift', 'h')},
               'zoom': {'activer/désactiver micro': ('alt', 'a'),
                        'activer/désactiver caméra': ('alt', 'v'),
                        'partager écran': ('alt', 's'),
                        'lever la main': ('alt', 'y'),
                        'afficher participants': ('alt', 'u'),
                        'afficher conversation': ('alt', 'h'),
                        'quitter réunion': ('alt', 'q')},
               'google meet': {'activer/désactiver micro': ('ctrl', 'd'),
                               'activer/désactiver caméra': ('ctrl', 'e'),
                               'lever la main': ('ctrl', 'alt', 'h'),
                               'afficher participants': ('ctrl', 'alt', 'p'),
                               'afficher conversation': ('ctrl', 'alt', 'c'),
                               'partager écran': ('ctrl', 'alt', 's'),
                               'quitter réunion': ('ctrl', 'w'),
                               'afficher options': ('ctrl', 'alt', 'o'),
                               'activer sous-titres': ('ctrl', 'alt', 't'),
                               'plein écran': ('f11',),
                               'épingler/détacher': ('ctrl', 'alt', 'f'),
                               'masquer/afficher vidéo': ('ctrl', 'alt', 'v')}}}

# Fonction pour initialiser la base de données des raccourcis
@ensure_connection
def initialize_shortcuts_database(conn):
    """Initialise la table des raccourcis clavier dans la base de données"""
    cursor = conn.cursor()
    
    # Créer la table si elle n'existe pas
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS shortcuts (
        id INTEGER PRIMARY KEY,
        os_type TEXT NOT NULL,
        application TEXT NOT NULL,
        command TEXT NOT NULL,
        shortcut TEXT NOT NULL,
        UNIQUE(os_type, application, command)
    )
    ''')
    
    # Vérifier si la table est vide
    cursor.execute("SELECT COUNT(*) FROM shortcuts")
    count = cursor.fetchone()[0]
    
    # Ajouter les raccourcis par défaut manquants (base vide, ou base antérieure à
    # un correctif de la table : ils ne remplacent jamais une ligne existante)
    ajoutes = 0
    for os_type in DEFAULT_RACCOURCIS:
        for app, commandes in DEFAULT_RACCOURCIS[os_type].items():
            for cmd, shortcut in commandes.items():
                cursor.execute(
                    "INSERT OR IGNORE INTO shortcuts (os_type, application, command, shortcut) VALUES (?, ?, ?, ?)",
                    (os_type, app, cmd, json.dumps(list(shortcut)))
                )
                ajoutes += cursor.rowcount

    # Une seule ligne existante est corrigée : « espace », que pyautogui ne connaît
    # pas (la touche est « space »), inscrit dans les bases antérieures au correctif
    cursor.execute(
        "UPDATE shortcuts SET shortcut = REPLACE(shortcut, '\"espace\"', '\"space\"') "
        "WHERE shortcut LIKE '%\"espace\"%'")
    ajoutes += cursor.rowcount

    if ajoutes:
        conn.commit()
        print(f"{ajoutes} raccourcis clavier ajoutés ou corrigés dans la base de données")

    return True

# Fonction pour obtenir tous les raccourcis de la base de données
@ensure_connection
def get_all_shortcuts(conn):
    """Récupère tous les raccourcis de la base de données"""
    cursor = conn.cursor()
    
    # Créer la table si elle n'existe pas
    initialize_shortcuts_database()
    
    # Récupérer tous les raccourcis
    cursor.execute("SELECT os_type, application, command, shortcut FROM shortcuts")
    rows = cursor.fetchall()
    
    # Convertir les résultats en dictionnaire
    shortcuts = {}
    for row in rows:
        os_type, app, cmd, shortcut_json = row
        
        # Créer les niveaux du dictionnaire s'ils n'existent pas
        if os_type not in shortcuts:
            shortcuts[os_type] = {}
        if app not in shortcuts[os_type]:
            shortcuts[os_type][app] = {}
        
        # Ajouter le raccourci au dictionnaire
        shortcuts[os_type][app][cmd] = json.loads(shortcut_json)
    
    return shortcuts

# Fonction pour ajouter ou mettre à jour un raccourci
@ensure_connection
def add_or_update_shortcut(conn, os_type, application, command, shortcut):
    """Ajoute ou met à jour un raccourci dans la base de données"""
    cursor = conn.cursor()
    
    # Créer la table si elle n'existe pas
    initialize_shortcuts_database()
    
    # Convertir le raccourci en JSON pour le stockage
    shortcut_json = json.dumps(shortcut)
    
    # Insérer ou mettre à jour le raccourci
    cursor.execute(
        "INSERT OR REPLACE INTO shortcuts (os_type, application, command, shortcut) VALUES (?, ?, ?, ?)",
        (os_type, application, command, shortcut_json)
    )
    
    conn.commit()
    return True

# Fonction pour supprimer un raccourci
@ensure_connection
def delete_shortcut(conn, os_type, application, command):
    """Supprime un raccourci de la base de données"""
    cursor = conn.cursor()
    
    # Supprimer le raccourci
    cursor.execute(
        "DELETE FROM shortcuts WHERE os_type = ? AND application = ? AND command = ?",
        (os_type, application, command)
    )
    
    conn.commit()
    return cursor.rowcount > 0

# Variable pour stocker les raccourcis en cache
_shortcuts_cache = None

def obtenir_raccourci(application, commande):
    """Obtient un raccourci clavier pour une application et une commande données"""
    global _shortcuts_cache
    
    # Charger les raccourcis depuis la base de données si le cache est vide
    if _shortcuts_cache is None:
        _shortcuts_cache = get_all_shortcuts()
        
        # Si la base de données est vide, utiliser les raccourcis par défaut
        if not _shortcuts_cache:
            _shortcuts_cache = DEFAULT_RACCOURCIS
    
    app = application.lower()
    cmd = commande.lower()
    os_type = get_os_type()
    
    # Gérer les alias d'applications
    app_aliases = {
        "chrome": "navigateur",
        "firefox": "navigateur",
        "safari": "navigateur",
        "edge": "navigateur",
        "brave": "navigateur",
        "opera": "navigateur",
        "meet": "google meet",
        "google": "google meet",
        "visio": "google meet",
        "visioconférence": "google meet",
        "conférence": "google meet",
        "réunion": "google meet",
        "appel": "google meet",
        "appel vidéo": "google meet",
        "vidéoconférence": "google meet",
    }
    
    # Remplacer l'application par son alias si nécessaire
    if app in app_aliases:
        app = app_aliases[app]
    
    # Si l'OS n'est pas reconnu, utiliser Windows par défaut
    if os_type not in _shortcuts_cache:
        os_type = "windows"
    
    # Vérifier d'abord dans les raccourcis spécifiques à l'application pour l'OS actuel
    if app in _shortcuts_cache[os_type] and cmd in _shortcuts_cache[os_type][app]:
        return adapt_shortcut(_shortcuts_cache[os_type][app][cmd])
    
    # Sinon, chercher dans les raccourcis globaux pour l'OS actuel
    if "global" in _shortcuts_cache[os_type] and cmd in _shortcuts_cache[os_type]["global"]:
        return adapt_shortcut(_shortcuts_cache[os_type]["global"][cmd])
    
    # Si toujours pas trouvé, essayer avec les raccourcis Windows (plus courants)
    if os_type != "windows" and "windows" in _shortcuts_cache:
        if app in _shortcuts_cache["windows"] and cmd in _shortcuts_cache["windows"][app]:
            return adapt_shortcut(_shortcuts_cache["windows"][app][cmd])
        
        if "global" in _shortcuts_cache["windows"] and cmd in _shortcuts_cache["windows"]["global"]:
            return adapt_shortcut(_shortcuts_cache["windows"]["global"][cmd])
    
    return None

# Fonction pour rafraîchir le cache des raccourcis
def refresh_shortcuts_cache():
    """Rafraîchit le cache des raccourcis depuis la base de données"""
    global _shortcuts_cache
    _shortcuts_cache = get_all_shortcuts()
    return _shortcuts_cache is not None

# Fonction pour exécuter un raccourci personnalisé
def executer_raccourci_personnalise(voice_command):
    """
    Exécute un raccourci personnalisé en fonction de la commande vocale

    Args:
        voice_command: Commande vocale à exécuter

    Returns:
        bool: True si un raccourci a été exécuté, False sinon
    """
    return _executer_raccourci_personnalise_impl(voice_command)

# Alias pour la compatibilité avec les tests (backward compatibility)
execute_custom_shortcut = executer_raccourci_personnalise

def _executer_raccourci_personnalise_impl(voice_command):
    """Exécute le raccourci dont la commande vocale est celle dite. True s'il a été exécuté."""
    try:
        from database_manager import get_custom_shortcut_by_command, update_custom_shortcut_usage, get_custom_shortcuts

        voice_command = voice_command.lower().strip()
        if voice_command.endswith((".", "!", "?")):
            voice_command = voice_command[:-1].strip()

        print(f"Recherche de raccourci personnalisé pour: '{voice_command}'")

        shortcut = get_custom_shortcut_by_command(voice_command)
        if not shortcut:
            # Correspondance exacte sur la commande vocale, accents et casse compris
            cible = _sans_accents(voice_command)
            shortcut = next((s for s in get_custom_shortcuts()
                             if _sans_accents(s["voice_command"].lower()) == cible), None)
        if not shortcut:
            return False

        # Mettre à jour les statistiques d'utilisation
        update_custom_shortcut_usage(shortcut['id'])
        return executer_action_raccourci(shortcut)

    except Exception as e:
        print(f"Erreur lors de l'exécution du raccourci personnalisé: {e}")
        return False


_pile_raccourcis = threading.local()


def _url_valide(url):
    """Une adresse http:// ou https:// seulement. Sous Windows, webbrowser.open passe par
    os.startfile, qui ouvre aussi bien un fichier local (file://), un chemin réseau
    (\\\\hôte\\partage) qu'un exécutable."""
    if not isinstance(url, str) or re.search(r"[\s\x00-\x1f\x7f]", url):
        return False
    try:
        partie = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return partie.scheme in ("http", "https") and bool(partie.netloc)


def _app_valide(chemin):
    """La cible d'un raccourci « app » : un exécutable ou un raccourci (.exe, .lnk)
    existant du disque local, ou une application du Store (« shell:AppsFolder\\<AppID> »).
    Jamais un chemin réseau : os.startfile lance n'importe quel fichier, y compris
    depuis un partage."""
    if not isinstance(chemin, str) or re.search(r"[\x00-\x1f]", chemin):
        return False
    if chemin.startswith(("\\\\", "//")):        # partage réseau
        return False
    if chemin.lower().startswith("shell:appsfolder\\"):
        return (sys.platform == "win32"
                and re.fullmatch(r"shell:AppsFolder\\[A-Za-z0-9._\-!]+", chemin, re.IGNORECASE) is not None)
    if sys.platform == "win32":
        return chemin.lower().endswith((".exe", ".lnk")) and os.path.isfile(chemin)
    if sys.platform == "darwin":
        return chemin.lower().endswith(".app") and os.path.exists(chemin)
    return os.path.isfile(chemin) and os.access(chemin, os.X_OK)


def valider_action_raccourci(action_type, action_data):
    """None si les données conviennent au type d'action, sinon la raison du refus.
    Même règle à la création (voix, interface web, base) et à l'exécution : un raccourci
    inscrit avant ces règles y est soumis quand même."""
    if action_type == 'url' and not _url_valide(action_data):
        return "une adresse http:// ou https:// seulement"
    if action_type == 'app' and not _app_valide(action_data):
        return ("une application locale seulement : sous Windows un fichier .exe ou .lnk "
                "existant, ou « shell:AppsFolder\\<AppID> »")
    return None


# Variables que core/config.py pose dans l'environnement au démarrage : un script de
# raccourci, lancé avec l'environnement de Whisp, en héritait
_MARQUEURS_CLE_API = ("API_KEY", "MISTRAL", "OPENAI")


def _environnement_sans_cles():
    """L'environnement du processus, sans les variables dont le nom évoque une clé API."""
    return {nom: valeur for nom, valeur in os.environ.items()
            if not any(marqueur in nom.upper() for marqueur in _MARQUEURS_CLE_API)}


def executer_action_raccourci(shortcut):
    """Exécute l'action d'un raccourci personnel. True si elle a été exécutée."""
    action_type = shortcut['action_type']
    action_data = shortcut['action_data']

    if action_type == 'keyboard':
        # Simuler un raccourci clavier
        import pyautogui
        touches = [touche.strip() for touche in action_data.split('+') if touche.strip()]
        if not touches:
            return False
        pyautogui.hotkey(*touches)
        return True

    elif action_type == 'text':
        # Saisir du texte, accents compris (pyautogui.write les laissait tomber)
        from text_processing import ecrire_texte_avec_accents
        ecrire_texte_avec_accents(action_data)
        return True

    elif action_type == 'url':
        # Ouvrir une adresse http(s) seulement
        import webbrowser
        if not _url_valide(action_data):
            print(f"URL non autorisée pour le raccourci « {shortcut.get('name', '')} » : {action_data!r}")
            return False
        webbrowser.open(action_data)
        return True

    elif action_type == 'command':
        # Rejouer une phrase Whisp
        return _rejouer_commande(shortcut)

    elif action_type == 'app':
        # Lancer une application : exécutable ou raccourci local seulement
        if not _app_valide(action_data):
            print(f"Application non autorisée pour le raccourci « {shortcut.get('name', '')} » : {action_data!r}")
            return False

        # Lancer l'application sans interpréteur de commande (shell=False)
        # pour éviter l'injection de commandes via action_data.
        if os.name == 'nt':  # Windows : os.startfile évite le shell
            try:
                os.startfile(action_data)  # pylint: disable=no-member
            except (OSError, AttributeError):
                subprocess.Popen([action_data], shell=False)
        else:  # Linux/Mac
            opener = 'open' if sys.platform == 'darwin' else 'xdg-open'
            subprocess.Popen([opener, action_data], shell=False)

        return True

    elif action_type == 'script':
        # Exécuter un script Python de manière sécurisée
        try:
            # Valider et normaliser le chemin du script
            script_name = Path(action_data).name  # Uniquement le nom de fichier, pas le chemin

            # Empêcher les attaques par path traversal
            if '/' in action_data or '\\' in action_data or '..' in action_data:
                print(f"Erreur: chemin de script non autorisé (path traversal détecté)")
                return False

            # Construire le chemin complet dans le répertoire de confiance
            script_path = SCRIPTS_DIR / script_name

            # Vérifier que le fichier est dans le répertoire de confiance
            if not script_path.resolve().is_relative_to(SCRIPTS_DIR.resolve()):
                print(f"Erreur: tentative de sortir du répertoire de confiance")
                return False

            # Vérifier que le script existe
            if not script_path.exists():
                print(f"Script introuvable: {script_name}")
                print(f"Les scripts doivent être placés dans: {SCRIPTS_DIR}")
                return False

            # Vérifier que c'est bien un fichier .py
            if not script_path.suffix == '.py':
                print(f"Erreur: seuls les scripts .py sont autorisés")
                return False

            # Exécuter le script dans un subprocess séparé (isolation), avec le Python
            # de Whisp et sans les clés API de son environnement
            result = subprocess.run(
                [sys.executable, str(script_path)],
                capture_output=True,
                text=True,
                env=_environnement_sans_cles(),
                timeout=30  # Timeout de 30 secondes pour éviter les scripts qui bloquent
            )

            if result.returncode != 0:
                print(f"Erreur lors de l'exécution du script: {result.stderr}")
                return False

            # Afficher la sortie si nécessaire
            if result.stdout:
                print(result.stdout)

            return True

        except subprocess.TimeoutExpired:
            print(f"Erreur: le script a dépassé le temps limite (30s)")
            return False
        except Exception as e:
            print(f"Erreur lors de l'exécution du script: {e}")
            return False

    # Type d'action non reconnu
    return False


def _rejouer_commande(shortcut):
    """Rejoue la phrase Whisp d'un raccourci « commande », comme si elle était dite
    (sans le mot déclencheur). Un raccourci ne peut pas se relancer lui-même, ni s'imbriquer
    au-delà de cinq niveaux."""
    en_cours = getattr(_pile_raccourcis, "ids", None)
    if en_cours is None:
        en_cours = _pile_raccourcis.ids = set()
    if shortcut['id'] in en_cours or len(en_cours) >= 5:
        print("Raccourci récursif : non exécuté")
        return False
    phrase = str(shortcut['action_data'] or "").strip()
    if not phrase:
        return False
    en_cours.add(shortcut['id'])
    try:
        from web_interface import get_command_processor
        get_command_processor().process_command(phrase, source="raccourci")
        return True
    except Exception as e:
        print(f"Erreur lors du raccourci « {shortcut['name']} » : {e}")
        return False
    finally:
        en_cours.discard(shortcut['id'])


# ---------------------------------------------------------------- gestion à la voix
# Les phrases de gestion commencent par un verbe : « raccourci word gras », qui demande un
# raccourci clavier d'application, n'est pas concerné.
_RE_CREATION_RACCOURCI = re.compile(
    r"(?:cr[ée]e?r?|nouveau|nouvelle|ajoute[rz]?)\s+(?:un\s+|une\s+|le\s+|la\s+)?raccourci\s+"
    r"(?:nomm[ée]|appel[ée])?\s*[\"'«]?(?P<nom>.+?)[\"'»]?\s+(?:pour|qui|avec)\s+(?P<action>.+)$")
_RE_EXECUTION_RACCOURCI = re.compile(
    r"(?:ex[ée]cute[rz]?|lance[rz]?|joue[rz]?)\s+(?:le\s+|mon\s+|ma\s+)?raccourci\s+"
    r"(?:nomm[ée]|appel[ée])?\s*[\"'«]?(?P<nom>.+?)\s*[\"'»]?$")
_RE_SUPPRESSION_RACCOURCI = re.compile(
    r"(?:supprime[rz]?|efface[rz]?|enl[èe]ve[rz]?)\s+(?:le\s+|mon\s+|ma\s+)?raccourci\s+"
    r"(?:nomm[ée]|appel[ée])?\s*[\"'«]?(?P<nom>.+?)\s*[\"'»]?$")
_RE_LISTE_RACCOURCIS = re.compile(
    r"(?:(?:liste[rz]?|affiche[rz]?|montre[rz]?|vois)\s+(?:les\s+|mes\s+)?raccourcis"
    r"|quels?\s+sont\s+(?:mes\s+|les\s+)?raccourcis)$")

_TOUCHES_PARLEES = {
    "ctrl": "ctrl", "control": "ctrl", "contrôle": "ctrl", "maj": "shift", "majuscule": "shift",
    "shift": "shift", "alt": "alt", "option": "alt", "win": "win", "windows": "win",
    "super": "win", "cmd": "command", "commande": "command", "entrée": "enter", "enter": "enter",
    "espace": "space", "tab": "tab", "échap": "escape", "escape": "escape", "supprimer": "delete",
    "delete": "delete", "flèche haut": "up", "flèche bas": "down", "flèche gauche": "left",
    "flèche droite": "right", "haut": "up", "bas": "down", "gauche": "left", "droite": "right",
}


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", str(texte)) if not unicodedata.combining(c))


def _touches(texte):
    """« ctrl majuscule f », « ctrl plus v » → « ctrl+shift+f », « ctrl+v » ; vide si une
    touche n'est pas reconnue."""
    mots = texte.lower().replace("+", " plus ").replace(",", " puis ").split()
    touches = []
    i = 0
    while i < len(mots):
        if mots[i] in ("plus", "puis", "et"):
            i += 1
            continue
        deux_mots = " ".join(mots[i:i + 2])
        if deux_mots in _TOUCHES_PARLEES:
            touches.append(_TOUCHES_PARLEES[deux_mots])
            i += 2
        elif mots[i] in _TOUCHES_PARLEES:
            touches.append(_TOUCHES_PARLEES[mots[i]])
            i += 1
        elif re.fullmatch(r"[a-z0-9]{1,2}|f\d{1,2}", mots[i]):
            touches.append(mots[i])
            i += 1
        else:
            return ""
    return "+".join(touches)


def _url_du_site(nom):
    """L'adresse d'un site connu (« github ») ou d'une adresse (« exemple.com/page »)."""
    from browser_commands import SITES_POPULAIRES
    nom = nom.strip()
    if nom.lower().startswith(("http://", "https://")):
        return nom
    cible = _sans_accents(nom.lower())
    for cle, url in SITES_POPULAIRES.items():
        if _sans_accents(cle.lower()) == cible:
            return url
    if re.fullmatch(r"[\w.-]+\.[a-z]{2,}(?:/[\w\-./?=&%+#]*)?", nom):
        return "https://" + nom
    return None


def _analyser_action(action):
    """(type, données, erreur) pour la partie « pour … » d'une création de raccourci."""
    action = action.strip().strip("\"'“”«»").strip()
    faible = action.lower()
    for prefixe in ("le texte ", "du texte ", "un texte ", "texte ", "le message "):
        if faible.startswith(prefixe):
            donnees = action[len(prefixe):].strip()
            return "text", donnees, None if donnees else "texte vide"
    for prefixe in ("le site web ", "le site ", "l'adresse ", "l'url ", "le lien ", "site "):
        if faible.startswith(prefixe):
            url = _url_du_site(action[len(prefixe):])
            return "url", url, None if _url_valide(url) else \
                "site inconnu (donnez une adresse complète, comme exemple.com)"
    for prefixe in ("le raccourci clavier ", "les touches ", "la combinaison "):
        if faible.startswith(prefixe):
            touches = _touches(action[len(prefixe):])
            return "keyboard", touches, None if touches else "touches non reconnues"
    for prefixe in ("l'application ", "l'appli ", "le programme "):
        if faible.startswith(prefixe):
            action = "ouvre " + action[len(prefixe):].strip()
            break
    if len(action) > 300:
        return None, None, "commande trop longue"
    # Tout le reste est une phrase Whisp, rejouée telle quelle quand le raccourci est dit
    return "command", action, None if len(action) >= 2 else "commande vide"


def _description_action(type_action, donnees):
    return {
        "keyboard": f"les touches {donnees}",
        "text": "la saisie d'un texte",
        "url": f"l'ouverture de {donnees}",
        "app": "le lancement d'une application",
        "script": "l'exécution d'un script",
        "command": f"la commande « {donnees} »",
    }.get(type_action, str(donnees))


def _trouver_par_nom(nom, raccourcis):
    cible = _sans_accents(nom.lower().strip())
    for raccourci in raccourcis:
        if cible in (_sans_accents(raccourci["voice_command"].lower()),
                     _sans_accents(str(raccourci.get("name", "")).lower())):
            return raccourci
    return None


_EXEMPLES = ("Exemples : « crée un raccourci mail pour ouvre gmail », « crée un raccourci signature "
             "pour le texte cordialement », « crée un raccourci git pour git status ».")


def executer_commande_raccourci(texte):
    """Gestion des raccourcis personnels : « crée un raccourci <nom> pour <action> »,
    « exécute le raccourci <nom> », « supprime le raccourci <nom> », « liste les raccourcis ».
    None si le texte n'est pas une de ces commandes."""
    from database_manager import (delete_custom_shortcut, get_custom_shortcut_by_command,
                                  get_custom_shortcuts, save_custom_shortcut, update_custom_shortcut,
                                  update_custom_shortcut_usage)

    texte_min = texte.lower().strip(" .!?")
    texte_net = texte.strip(" .!?")

    match = _RE_CREATION_RACCOURCI.match(texte_min)
    if match:
        nom = " ".join(match.group("nom").split()).strip("\"'«»").strip()
        if not nom or len(nom) > 60:
            return f"Donnez un nom court au raccourci. {_EXEMPLES}"
        # La partie « pour … » garde sa casse : c'est un texte à saisir ou une commande
        action = (texte_net[match.start("action"):match.end("action")]
                  if len(texte_net) == len(texte_min) else match.group("action"))
        type_action, donnees, erreur = _analyser_action(action)
        if erreur:
            return f"Raccourci non créé : {erreur}. {_EXEMPLES}"
        existant = get_custom_shortcut_by_command(nom)
        if existant:
            if not update_custom_shortcut(existant["id"], name=nom, action_type=type_action, action_data=donnees):
                return f"Le raccourci « {nom} » n'a pas pu être mis à jour."
            return f"Raccourci « {nom} » mis à jour : {_description_action(type_action, donnees)}."
        if save_custom_shortcut(nom, nom, type_action, donnees) is None:
            return f"Le raccourci « {nom} » n'a pas pu être enregistré."
        return (f"Raccourci « {nom} » créé : {_description_action(type_action, donnees)}. "
                f"Dites « {nom} » pour l'utiliser.")

    match = _RE_EXECUTION_RACCOURCI.match(texte_min)
    if match:
        raccourci = _trouver_par_nom(match.group("nom"), get_custom_shortcuts())
        if not raccourci:
            return f"Aucun raccourci nommé « {match.group('nom').strip()} ». Dites « liste les raccourcis »."
        update_custom_shortcut_usage(raccourci["id"])
        if executer_action_raccourci(raccourci):
            return (f"Raccourci « {raccourci['name']} » exécuté : "
                    f"{_description_action(raccourci['action_type'], raccourci['action_data'])}.")
        return f"Le raccourci « {raccourci['name']} » n'a pas pu être exécuté."

    match = _RE_SUPPRESSION_RACCOURCI.match(texte_min)
    if match:
        raccourci = _trouver_par_nom(match.group("nom"), get_custom_shortcuts())
        if not raccourci:
            return f"Aucun raccourci nommé « {match.group('nom').strip()} »."
        delete_custom_shortcut(raccourci["id"])
        return f"Raccourci « {raccourci['name']} » supprimé."

    if _RE_LISTE_RACCOURCIS.search(texte_min):
        raccourcis = get_custom_shortcuts()
        if not raccourcis:
            return "Vous n'avez aucun raccourci personnel. " + _EXEMPLES
        return ("Vos raccourcis : "
                + " ; ".join(f"{r['voice_command']} ({_description_action(r['action_type'], r['action_data'])})"
                             for r in raccourcis[:15])
                + ("…" if len(raccourcis) > 15 else "") + ".")

    return None


def initialize_scripts_directory():
    """Initialise le répertoire de confiance pour les scripts utilisateurs"""
    try:
        SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

        # Créer un fichier README avec des instructions
        readme_path = SCRIPTS_DIR / 'README.txt'
        if not readme_path.exists():
            readme_content = """=== Répertoire de Scripts Whisp ===

Ce répertoire contient les scripts Python personnalisés que Whisp peut exécuter en toute sécurité.

Sécurité:
- Seuls les scripts .py dans ce répertoire peuvent être exécutés
- Les scripts sont exécutés avec un timeout de 30 secondes
- Les attaques par path traversal sont bloquées

Pour ajouter un script:
1. Créez un fichier .py dans ce répertoire
2. Ajoutez un raccourci personnalisé dans Whisp avec le type 'script'
3. Utilisez uniquement le nom du fichier (ex: 'mon_script.py')

Exemple de script simple:
---
#!/usr/bin/env python3
import pyautogui
import time

# Exemple: prendre une capture d'écran
pyautogui.screenshot('capture.png')
print('Capture d\\'écran enregistrée!')
---

Sécurité: Ne placez PAS de scripts malveillants dans ce répertoire!
"""
            with open(readme_path, 'w', encoding='utf-8') as f:
                f.write(readme_content)

        print(f"Répertoire de scripts initialisé: {SCRIPTS_DIR}")
    except Exception as e:
        print(f"Erreur lors de l'initialisation du répertoire de scripts: {e}")


# Initialiser la base de données des raccourcis au démarrage
initialize_shortcuts_database()
initialize_scripts_directory()
