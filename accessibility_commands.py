"""
Module de commandes d'accessibilité pour l'assistant Whisp
Conçu pour les personnes ayant des difficultés à utiliser le clavier ou la souris
"""

import re
import time
import platform
import pyautogui
import keyboard
import subprocess
from text_processing import ecrire_texte_avec_accents
from window_manager import basculer_vers_application
from input_validation import InputValidator, ValidationError

validator = InputValidator()

# Configuration de la grille vocale pour la navigation précise
GRID_SIZE = 9  # Grille 9x9 pour la navigation précise

# Constantes pour les types de clic
CLICK_TYPES = {
    "gauche": "left",
    "left": "left",
    "droit": "right",
    "right": "right",
    "double": "double",
    "double-clic": "double"
}
screen_width, screen_height = pyautogui.size()
grid_width = screen_width // GRID_SIZE
grid_height = screen_height // GRID_SIZE

# État de la grille vocale
grid_active = False
current_grid_level = 0  # 0: pas de grille, 1: grille principale, 2: sous-grille
last_grid_position = (0, 0)  # Dernière position sélectionnée dans la grille

# Fonctions d'aide pour la navigation vocale
def activer_grille_vocale():
    """Active la grille de navigation vocale à l'écran"""
    global grid_active, current_grid_level
    grid_active = True
    current_grid_level = 1
    # Ici on pourrait ajouter un affichage visuel de la grille
    return "Grille de navigation vocale activée. Dites un numéro de 1 à 9 pour sélectionner une zone."

def desactiver_grille_vocale():
    """Désactive la grille de navigation vocale"""
    global grid_active, current_grid_level
    grid_active = False
    current_grid_level = 0
    return "Grille de navigation vocale désactivée."

def naviguer_grille(numero):
    """Navigue dans la grille vocale selon le numéro prononcé"""
    global current_grid_level, last_grid_position
    
    if not grid_active:
        return None
    
    try:
        numero = int(numero)
        if numero < 1 or numero > 9:
            return "Veuillez dire un numéro entre 1 et 9."
    except ValueError:
        return "Numéro de grille non valide."
    
    # Calcul de la position dans la grille
    row = (numero - 1) // 3  # 0, 1, ou 2
    col = (numero - 1) % 3   # 0, 1, ou 2
    
    if current_grid_level == 1:
        # Premier niveau: sélection d'une zone
        x_start = col * (screen_width // 3)
        y_start = row * (screen_height // 3)
        
        # Stocker la position actuelle
        last_grid_position = (row, col)
        
        # Passer au niveau 2 (sous-grille)
        current_grid_level = 2
        return f"Zone {numero} sélectionnée. Dites un autre numéro pour préciser."
    
    elif current_grid_level == 2:
        # Deuxième niveau: sélection précise dans la sous-grille
        prev_row, prev_col = last_grid_position
        
        # Calculer la position finale
        x_base = prev_col * (screen_width // 3)
        y_base = prev_row * (screen_height // 3)
        
        x_offset = col * ((screen_width // 3) // 3)
        y_offset = row * ((screen_height // 3) // 3)
        
        x_pos = x_base + x_offset + ((screen_width // 3) // 6)
        y_pos = y_base + y_offset + ((screen_height // 3) // 6)
        
        # Déplacer le curseur à cette position
        pyautogui.moveTo(x_pos, y_pos)
        
        # Revenir au niveau 1
        current_grid_level = 1
        return f"Curseur déplacé à la position précise."

def executer_clic(type_clic="gauche"):
    """
    Exécute un clic de souris à la position actuelle.

    Args:
        type_clic (str): Type de clic ("gauche", "droit", "double")

    Returns:
        str: Message de confirmation du clic effectué
    """
    clic_type = type_clic.lower()
    action = CLICK_TYPES.get(clic_type)

    if action == "left":
        pyautogui.click()
        return "Clic gauche effectué."
    elif action == "right":
        pyautogui.rightClick()
        return "Clic droit effectué."
    elif action == "double":
        pyautogui.doubleClick()
        return "Double-clic effectué."

    return f"Type de clic '{type_clic}' non reconnu."

# Constantes pour les directions de défilement
SCROLL_DIRECTIONS = {
    "haut": 1,
    "up": 1,
    "bas": -1,
    "down": -1
}

def defiler(direction, quantite=3):
    """
    Fait défiler la page dans la direction spécifiée.

    Args:
        direction (str): Direction du défilement ("haut", "bas", "up", "down")
        quantite (int): Nombre d'unités de défilement

    Returns:
        str: Message de confirmation du défilement
    """
    direction_key = direction.lower()
    scroll_multiplier = SCROLL_DIRECTIONS.get(direction_key)

    if scroll_multiplier == 1:
        pyautogui.scroll(quantite * 100)  # Défilement vers le haut
        return "Défilement vers le haut effectué."
    elif scroll_multiplier == -1:
        pyautogui.scroll(-quantite * 100)  # Défilement vers le bas
        return "Défilement vers le bas effectué."

    return f"Direction de défilement '{direction}' non reconnue."

def dicter_texte(texte):
    """Dicte du texte à l'emplacement actuel du curseur"""
    ecrire_texte_avec_accents(texte)
    return f"Texte dicté : {texte}"

def _narrateur_demarre():
    """True si le Narrateur Windows est en cours d'exécution."""
    import psutil
    return any((proc.info["name"] or "").lower() == "narrator.exe" for proc in psutil.process_iter(["name"]))

def basculer_narrateur(allumer=None):
    """Active (allumer=True) ou arrête (allumer=False) le Narrateur Windows ; sans indication,
    le bascule. Le raccourci Windows+Ctrl+Entrée est une bascule : il n'est envoyé que si
    l'état n'est pas déjà celui demandé — sinon « arrête le narrateur » le démarrait."""
    if platform.system() != "Windows":
        return "Le Narrateur n'est disponible que sous Windows."
    deja_actif = _narrateur_demarre()
    if allumer is not None and deja_actif == allumer:
        return ("Le Narrateur Windows est déjà actif." if allumer
                else "Le Narrateur Windows n'est pas démarré.")
    try:
        keyboard.press_and_release('windows+ctrl+enter')
    except Exception as e:
        return f"Erreur lors du lancement du Narrateur : {str(e)}"
    return (f"Narrateur Windows {'arrêté' if deja_actif else 'activé'} "
            "(raccourci Windows+Ctrl+Entrée).")

# Phrases explicites du Narrateur Windows
_NARRATEUR_ON = frozenset((
    "narrateur", "active le narrateur", "activer le narrateur", "lance le narrateur", "lancer le narrateur",
    "démarre le narrateur", "démarrer le narrateur", "ouvre le narrateur", "ouvrir le narrateur",
    "allume le narrateur", "allumer le narrateur",
))
_NARRATEUR_OFF = frozenset((
    "arrête le narrateur", "arrêter le narrateur", "stoppe le narrateur", "stopper le narrateur",
    "coupe le narrateur", "couper le narrateur", "désactive le narrateur", "désactiver le narrateur",
    "ferme le narrateur", "fermer le narrateur", "quitte le narrateur", "quitter le narrateur",
    "éteins le narrateur", "éteindre le narrateur",
))

# Mots par lesquels « tape … » désigne une touche ou un clic, et non du texte à saisir
_TOUCHES_TAPEES = ("entrée", "entrer", "enter", "espace", "échap", "escape", "esc", "tab", "tabulation",
                   "supprimer", "delete", "del", "retour", "backspace", "haut", "bas", "gauche", "droite",
                   "clic", "un clic", "un double clic", "bouton", "deux fois", "ctrl", "control", "alt", "shift", "maj", "windows", "win",
                   "cmd", "commande", "imprime", "page")


def _designe_une_touche(texte):
    """Vrai si « tape … » vise une touche ou un clic (« tape entrée », « tape un clic »)."""
    return texte.strip(" .!?").startswith(_TOUCHES_TAPEES)


def executer_commande_accessibilite(texte):
    """Traite les commandes d'accessibilité"""
    try:
        # Validate the command before processing
        texte = validator.validate_command(texte)
        texte_lower = texte.lower().strip()
    except ValidationError as e:
        return f"Commande non autorisée: {str(e)}"
    
    # Commandes de grille vocale avec de nombreux synonymes
    if any(cmd in texte_lower for cmd in [
        "active grille", "active la grille", "active grill", "active la grill", 
        "activer grille", "activer la grille", "activer grill", "activer la grill",
        "grille vocale", "grill vocale", "grille vocal", "grill vocal",
        "active navigation grille", "active la navigation grille", 
        "active navigation par grille", "active la navigation par grille",
        "démarre grille", "démarre la grille", "démarrer grille", "démarrer la grille",
        "lance grille", "lance la grille", "lancer grille", "lancer la grille",
        "mode grille", "mode grill", "active mode grille", "active mode grill",
        "commence grille", "commence la grille", "commencer grille", "commencer la grille",
        "utilise grille", "utilise la grille", "utiliser grille", "utiliser la grille",
        "navigation grille", "navigation par grille", "navigation grill", "navigation par grill"
    ]):
        return activer_grille_vocale()
    
    if any(cmd in texte_lower for cmd in [
        "désactive grille", "désactive la grille", "désactive grill", "désactive la grill",
        "désactiver grille", "désactiver la grille", "désactiver grill", "désactiver la grill",
        "ferme grille", "ferme la grille", "ferme grill", "ferme la grill",
        "fermer grille", "fermer la grille", "fermer grill", "fermer la grill",
        "arrête grille", "arrête la grille", "arrête grill", "arrête la grill",
        "arrêter grille", "arrêter la grille", "arrêter grill", "arrêter la grill",
        "quitte grille", "quitte la grille", "quitte grill", "quitte la grill",
        "quitter grille", "quitter la grille", "quitter grill", "quitter la grill",
        "stop grille", "stop la grille", "stop grill", "stop la grill",
        "stopper grille", "stopper la grille", "stopper grill", "stopper la grill",
        "termine grille", "termine la grille", "termine grill", "termine la grill",
        "terminer grille", "terminer la grille", "terminer grill", "terminer la grill"
    ]):
        return desactiver_grille_vocale()
    
    # Navigation dans la grille avec de nombreux synonymes
    grid_match = re.match(r"^(grille |grill |zone |position |case |cellule |numéro |emplacement |)([1-9])$", texte_lower)
    if grid_match:
        numero = grid_match.group(2)
        resultat = naviguer_grille(numero)
        if resultat:
            return resultat
    
    # Commandes de clic avec de nombreux synonymes
    if any(cmd == texte_lower for cmd in [
        "clic", "click", "cliquer", "clique", "clicker", "tape", "taper", "appuie", "appuyer",
        "clic gauche", "click gauche", "cliquer gauche", "clique gauche", "clicker gauche",
        "clic à gauche", "click à gauche", "cliquer à gauche", "clique à gauche", "clicker à gauche",
        "bouton gauche", "appuie bouton gauche", "appuyer bouton gauche",
        "presse bouton gauche", "presser bouton gauche", "tape bouton gauche", "taper bouton gauche"
    ]):
        return executer_clic("gauche")
    
    if any(cmd == texte_lower for cmd in [
        "clic droit", "click droit", "cliquer droit", "clique droit", "clicker droit",
        "clic à droite", "click à droite", "cliquer à droite", "clique à droite", "clicker à droite",
        "bouton droit", "appuie bouton droit", "appuyer bouton droit",
        "presse bouton droit", "presser bouton droit", "tape bouton droit", "taper bouton droit",
        "menu contextuel", "ouvre menu contextuel", "ouvrir menu contextuel"
    ]):
        return executer_clic("droit")
    
    if any(cmd == texte_lower for cmd in [
        "double clic", "double click", "double-clic", "double-click", 
        "double clique", "double clicker", "double tape", "double taper",
        "clic double", "click double", "clique double", "clicker double",
        "cliquer deux fois", "clique deux fois", "tape deux fois", "taper deux fois",
        "appuie deux fois", "appuyer deux fois", "presse deux fois", "presser deux fois"
    ]):
        return executer_clic("double")
    
    # Commandes de défilement avec de nombreux synonymes. « page up » et « page down » en
    # sont retirés : ce sont des touches (Page précédente, Page suivante), pas trois crans
    # de molette ; seules ces phrases exactes pressent la touche.
    phrase = texte_lower.strip(" .!?")
    if phrase in ("page up", "page down"):
        pyautogui.press('pageup' if phrase == "page up" else 'pagedown')
        return f"Touche Page {'précédente' if phrase == 'page up' else 'suivante'} pressée."
    
    defiler_haut_cmds = [
        "défiler haut", "défilé haut", "défiler en haut", "défilé en haut", 
        "défiler vers le haut", "défilé vers le haut", "scroll up", "scrolle up",
        "monte la page", "monter la page", "page vers le haut"
    ]
    
    if any(cmd in texte_lower for cmd in defiler_haut_cmds):
        match = re.search(r"(\d+)", texte_lower)
        quantite = int(match.group(1)) if match else 3
        return defiler("haut", quantite)
    
    defiler_bas_cmds = [
        "défiler bas", "défilé bas", "défiler en bas", "défilé en bas", 
        "défiler vers le bas", "défilé vers le bas", "scroll down", "scrolle down",
        "descend la page", "descendre la page", "page vers le bas"
    ]
    
    if any(cmd in texte_lower for cmd in defiler_bas_cmds):
        match = re.search(r"(\d+)", texte_lower)
        quantite = int(match.group(1)) if match else 3
        return defiler("bas", quantite)
    
    # Narrateur Windows, uniquement quand il est nommé. « lis l'écran », « lecture d'écran »,
    # « active la lecture » sont des commandes du lecteur d'écran de l'assistant (handler
    # dédié, plus loin dans la chaîne) : elles démarraient ici le Narrateur, qui parle
    # par-dessus l'assistant. Et sur des phrases explicites seulement : par sous-chaîne,
    # « arrête le narrateur » le démarrait.
    if phrase in _NARRATEUR_OFF:
        return basculer_narrateur(allumer=False)
    if phrase in _NARRATEUR_ON:
        return basculer_narrateur(allumer=True)

    
    # Dictée immédiate : « dicte … », « écris … », « saisir … ». Deux exceptions, pour ne pas
    # saisir littéralement ce qui est une autre commande : une touche (« tape entrée » tapait
    # le mot « entrée ») et une traduction (« écris en anglais bonjour »).
    from analysis_commands import est_commande_traduction, langue_du_mode_traduction
    if est_commande_traduction(texte) or langue_du_mode_traduction(texte):
        return None
    for prefix in ["dicter ", "dicte ", "dicté ", "écrire ", "écris ", "écrit ", "tape ", "taper ", "saisir ", "saisis "]:
        if texte_lower.startswith(prefix):
            texte_a_dicter = texte[len(prefix):]  # Enlever le préfixe
            if prefix in ("tape ", "taper ") and _designe_une_touche(texte_a_dicter):
                return None
            return dicter_texte(texte_a_dicter)
    
    # NB : l'ouverture et le changement d'application (« ouvre X », « va sur X ») sont
    # gérés par window.commands, avec des motifs ancrés en début de phrase.
    
    return None
