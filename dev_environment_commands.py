"""
Module de commandes pour les environnements de développement (IDE, etc.)
"""

import subprocess
import os
import shutil
import pyautogui
import re
from input_validation import InputValidator, ValidationError
from project_management_commands import est_chemin_du_projet

validator = InputValidator()

# Caractères autorisés pour un nom de package/image (pip, npm, docker) :
# pas de métacaractères de shell, pas de chemins absolus ni de ".."
_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9@/._\-+~=,]*$')
# Caractères autorisés pour un chemin du projet (black, autopep8…), qui réécrivent
# en place ce qu'on leur donne : même règle, un « . » en tête en plus (« . », « ./src »)
_PATH_RE = re.compile(r'^[A-Za-z0-9_.][A-Za-z0-9_@/._\-]*$')

# Délais des sous-processus. Ils tournent sous le verrou des commandes : un pip
# install ou un pytest qui ne rend jamais la main fige la voix et le chat.
TIMEOUT_COMMANDE_S = 300
TIMEOUT_INSTALLATION_S = 900     # pip install, npm install
TIMEOUT_TESTS_S = 900            # pytest, unittest

def _safe_name(name: str) -> bool:
    """Valide un nom de package / image / script passé en argument de subprocess."""
    if not name or '..' in name or name.startswith(('/', '\\')) or os.path.isabs(name):
        return False
    return bool(_NAME_RE.match(name))

def _safe_path(path: str) -> bool:
    """Valide un chemin de fichier ou de dossier du projet, passé en argument de subprocess."""
    if not path or '..' in path or path.startswith(('-', '/', '\\')) or os.path.isabs(path):
        return False
    if not _PATH_RE.match(path):
        return False
    # C'est la cible réelle qui compte : un lien symbolique (ou une jonction) posé dans
    # le projet peut désigner l'extérieur, que l'outil réécrirait alors (black, autopep8)
    return est_chemin_du_projet(path)

def _resoudre(nom: str) -> str:
    """Chemin de l'exécutable, ou le nom seul s'il n'est pas trouvé. Sous Windows,
    CreateProcess ne résout pas les « .cmd » (code.cmd, npm.cmd) : donné seul, le nom
    lève FileNotFoundError."""
    return shutil.which(nom) or nom

def _run(args, timeout=TIMEOUT_COMMANDE_S, capture=False, check=False):
    """Lance un sous-processus : (résultat, None), ou (None, message) quand l'exécutable
    manque, que le délai est dépassé, que le lancement échoue ou — avec check — que la
    commande rend un code de sortie non nul."""
    try:
        options = ({"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
                   if capture or check else {})
        resultat = subprocess.run(args, timeout=timeout, check=check, **options)
    except FileNotFoundError:
        return None, f"« {args[0]} » n'est pas installé ou absent du PATH"
    except subprocess.TimeoutExpired:
        return None, f"« {' '.join(args[:2])} » a dépassé {timeout} secondes et a été abandonnée"
    except subprocess.CalledProcessError as e:
        sortie = (e.stderr or e.stdout or "").strip()
        return None, f"code de sortie {e.returncode}" + (f" : {sortie[:300]}" if sortie else "")
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"Erreur système : {e}"
    return resultat, None

def executer_commande_dev(texte):
    """Exécute des commandes liées aux environnements de développement"""
    # Valider l'entrée avant tout traitement (cohérent avec les autres modules)
    try:
        texte = validator.validate_command(texte)
    except ValidationError as e:
        return f"Commande refusée : {e}"
    texte = texte.lower()
    
    # ===== COMMANDES VS CODE =====
    if "ouvre vs code" in texte or "lance vs code" in texte or "ouvre visual studio code" in texte:
        try:
            subprocess.Popen([_resoudre("code")])
            return "VS Code ouvert"
        except OSError as e:
            return f"Impossible d'ouvrir VS Code : {e}"
    
    elif "ouvre dossier dans vs code" in texte or "ouvre projet dans vs code" in texte:
        # Extraire le chemin du dossier si spécifié (après « vs code » : « dossier »
        # apparaît déjà dans la commande elle-même)
        match = re.search(r"vs code\s+(?:le\s+|un\s+)?(?:dossier|projet)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)\s*\"?$", texte)
        if match:
            folder_path = match.group(1).strip()
            # Sous Windows, code est un « .cmd » : ses arguments sont relus par
            # l'interpréteur de commande, d'où un chemin du projet seulement
            if not _safe_path(folder_path):
                return f"Dossier non autorisé : {folder_path} (chemin relatif du projet, sans « .. »)"
            try:
                subprocess.Popen([_resoudre("code"), folder_path])
                return f"Dossier {folder_path} ouvert dans VS Code"
            except OSError as e:
                return f"Impossible d'ouvrir {folder_path} dans VS Code : {e}"
        else:
            # Ouvrir le dossier courant
            try:
                subprocess.Popen([_resoudre("code"), "."])
                return "Dossier courant ouvert dans VS Code"
            except OSError as e:
                return f"Impossible d'ouvrir le dossier courant dans VS Code : {e}"
    
    # ===== RACCOURCIS VS CODE =====
    elif "vs code" in texte and "palette de commandes" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'p')
        return "Palette de commandes VS Code ouverte"
        
    elif "vs code" in texte and "terminal intégré" in texte:
        pyautogui.hotkey('ctrl', '`')
        return "Terminal intégré VS Code ouvert/fermé"
        
    elif "vs code" in texte and "explorateur de fichiers" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'e')
        return "Explorateur de fichiers VS Code affiché"
        
    elif "vs code" in texte and "recherche globale" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'f')
        return "Recherche globale VS Code ouverte"
        
    elif "vs code" in texte and "aller au fichier" in texte:
        pyautogui.hotkey('ctrl', 'p')
        return "Navigation rapide vers fichier VS Code ouverte"
        
    elif "vs code" in texte and "extensions" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'x')
        return "Gestionnaire d'extensions VS Code ouvert"
        
    elif "vs code" in texte and "débogueur" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'd')
        return "Débogueur VS Code ouvert"
        
    elif "vs code" in texte and "git" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'g')
        return "Panneau Git VS Code ouvert"
    
    # ===== COMMANDES PYCHARM =====
    elif "ouvre pycharm" in texte or "lance pycharm" in texte:
        try:
            subprocess.Popen([_resoudre("pycharm")])
            return "PyCharm ouvert"
        except OSError:
            try:
                # Chemin alternatif pour PyCharm
                subprocess.Popen(["C:\\Program Files\\JetBrains\\PyCharm Community Edition\\bin\\pycharm64.exe"])
                return "PyCharm ouvert"
            except OSError as e:
                return f"Impossible d'ouvrir PyCharm : {e}"
    
    # ===== RACCOURCIS PYCHARM =====
    elif "pycharm" in texte and "recherche partout" in texte:
        pyautogui.hotkey('shift', 'shift')
        return "Recherche partout PyCharm activée"
        
    elif "pycharm" in texte and "action rapide" in texte:
        pyautogui.hotkey('ctrl', 'shift', 'a')
        return "Recherche d'action PyCharm activée"
        
    elif "pycharm" in texte and "terminal" in texte:
        pyautogui.hotkey('alt', 'f12')
        return "Terminal PyCharm ouvert"
        
    elif "pycharm" in texte and "structure du projet" in texte:
        pyautogui.hotkey('alt', '1')
        return "Structure du projet PyCharm affichée"
    
    # ===== COMMANDES DOCKER =====
    elif "docker status" in texte or "état docker" in texte:
        result, erreur = _run(["docker", "ps"], capture=True)
        if erreur:
            return f"Erreur lors de l'exécution de docker ps : {erreur}"
        return f"Conteneurs Docker en cours d'exécution :\n{result.stdout}"
    
    elif "docker images" in texte or "liste des images docker" in texte:
        result, erreur = _run(["docker", "images"], capture=True)
        if erreur:
            return f"Erreur lors de l'exécution de docker images : {erreur}"
        return f"Images Docker disponibles :\n{result.stdout}"
    
    elif "lance conteneur" in texte and "docker" in texte:
        # Extraire le nom de l'image
        match = re.search(r"conteneur\s+(?:avec image|image)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            image_name = match.group(1).strip()
            if not _safe_name(image_name):
                return "Nom d'image invalide"
            _, erreur = _run(["docker", "run", "-d", image_name], check=True)
            if erreur:
                return f"Erreur lors du lancement du conteneur avec l'image {image_name} : {erreur}"
            return f"Conteneur Docker lancé avec l'image {image_name}"
        else:
            return "Nom d'image non spécifié"
    
    # ===== COMMANDES VIRTUALENV =====
    elif "crée environnement virtuel" in texte or "crée venv" in texte:
        # Extraire le nom de l'environnement
        match = re.search(r"(?:environnement virtuel|venv)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            env_name = match.group(1).strip()
            if not _safe_name(env_name):
                return "Nom d'environnement virtuel invalide"
            _, erreur = _run([_resoudre("python"), "-m", "venv", env_name], check=True)
            if erreur:
                return f"Erreur lors de la création de l'environnement virtuel {env_name} : {erreur}"
            return f"Environnement virtuel {env_name} créé"
        else:
            # Nom par défaut
            _, erreur = _run([_resoudre("python"), "-m", "venv", "venv"], check=True)
            if erreur:
                return f"Erreur lors de la création de l'environnement virtuel : {erreur}"
            return "Environnement virtuel 'venv' créé"
    
    elif "active environnement virtuel" in texte or "active venv" in texte:
        # Extraire le nom de l'environnement
        match = re.search(r"(?:environnement virtuel|venv)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        env_name = "venv"
        if match:
            env_name = match.group(1).strip()
        
        # Construire le chemin d'activation
        if os.name == 'nt':  # Windows
            activate_path = os.path.join(env_name, "Scripts", "activate.bat")
            return f"Pour activer l'environnement, exécutez : {activate_path}"
        else:  # Unix/Linux/Mac
            activate_path = os.path.join(env_name, "bin", "activate")
            return f"Pour activer l'environnement, exécutez : source {activate_path}"
    
    # ===== COMMANDES PIP =====
    elif "installe package" in texte or "installe module" in texte or "pip install" in texte:
        # Extraire le nom du package
        match = re.search(r"(?:package|module|pip install)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            package_name = match.group(1).strip()
            if not _safe_name(package_name):
                return "Nom de package invalide"
            _, erreur = _run(["pip", "install", package_name], timeout=TIMEOUT_INSTALLATION_S, check=True)
            if erreur:
                return f"Erreur lors de l'installation du package {package_name} : {erreur}"
            return f"Package {package_name} installé"
        else:
            return "Nom de package non spécifié"
    
    elif "liste des packages" in texte or "pip list" in texte:
        result, erreur = _run(["pip", "list"], capture=True)
        if erreur:
            return f"Erreur lors de l'affichage des packages installés : {erreur}"
        return f"Packages installés :\n{result.stdout[:500]}..."
    
    # ===== COMMANDES NPM =====
    elif "npm install" in texte or "installe package npm" in texte:
        # Extraire le nom du package
        match = re.search(r"(?:npm install|package npm)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            package_name = match.group(1).strip()
            if not _safe_name(package_name):
                return "Nom de package npm invalide"
            _, erreur = _run([_resoudre("npm"), "install", package_name],
                             timeout=TIMEOUT_INSTALLATION_S, check=True)
            if erreur:
                return f"Erreur lors de l'installation du package npm {package_name} : {erreur}"
            return f"Package npm {package_name} installé"
        else:
            # Installation globale des dépendances
            _, erreur = _run([_resoudre("npm"), "install"], timeout=TIMEOUT_INSTALLATION_S, check=True)
            if erreur:
                return f"Erreur lors de l'installation des dépendances npm : {erreur}"
            return "Dépendances npm installées"
    
    elif "npm start" in texte or "démarre application npm" in texte:
        try:
            subprocess.Popen([_resoudre("npm"), "start"])
            return "Application npm démarrée"
        except OSError as e:
            return f"Erreur lors du démarrage de l'application npm : {e}"
    
    # ===== COMMANDES PYTHON =====
    elif "exécute script python" in texte or "lance script python" in texte:
        # Extraire le nom du script
        match = re.search(r"(?:script python|python)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            script_name = match.group(1).strip()
            if not _safe_name(script_name) or not script_name.endswith('.py'):
                return "Nom de script invalide (chemin relatif simple avec extension .py uniquement)"
            try:
                subprocess.Popen([_resoudre("python"), script_name])
                return f"Script Python {script_name} exécuté"
            except OSError as e:
                return f"Erreur lors de l'exécution du script Python {script_name} : {e}"
        else:
            return "Nom de script non spécifié"
    
    # ===== COMMANDES TESTS =====
    elif "lance les tests" in texte or "exécute les tests" in texte:
        if "pytest" in texte:
            result, erreur = _run(["pytest"], timeout=TIMEOUT_TESTS_S, capture=True)
            if erreur:
                return f"Erreur lors de l'exécution des tests pytest : {erreur}"
            return f"Tests pytest exécutés :\n{result.stdout[:500]}..."
        elif "unittest" in texte:
            result, erreur = _run([_resoudre("python"), "-m", "unittest", "discover"],
                                  timeout=TIMEOUT_TESTS_S, capture=True)
            if erreur:
                return f"Erreur lors de l'exécution des tests unittest : {erreur}"
            return f"Tests unittest exécutés :\n{result.stdout[:500]}..."
        else:
            # Par défaut, pytest s'il est installé, sinon unittest
            args = (["pytest"] if shutil.which("pytest")
                    else [_resoudre("python"), "-m", "unittest", "discover"])
            result, erreur = _run(args, timeout=TIMEOUT_TESTS_S, capture=True)
            if erreur:
                return f"Erreur lors de l'exécution des tests : {erreur}"
            return f"Tests exécutés :\n{result.stdout[:500]}..."
    
    # ===== COMMANDES FORMATAGE DE CODE =====
    elif "formate le code" in texte:
        if "black" in texte:
            # Extraire le chemin du fichier ou dossier
            match = re.search(r"(?:fichier|dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
            if match:
                path = match.group(1).strip()
                # Black réécrit les fichiers en place : rien hors du projet
                if not _safe_path(path):
                    return f"Chemin non autorisé pour Black : {path} (chemin relatif du projet, sans « .. »)"
                _, erreur = _run(["black", path], check=True)
                if erreur:
                    return f"Erreur lors du formatage avec Black : {path} : {erreur}"
                return f"Code formaté avec Black : {path}"
            else:
                # Formater le dossier courant
                _, erreur = _run(["black", "."], check=True)
                if erreur:
                    return f"Erreur lors du formatage avec Black : {erreur}"
                return "Code du dossier courant formaté avec Black"
        elif "autopep8" in texte:
            # Extraire le chemin du fichier
            match = re.search(r"(?:fichier|dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
            if match:
                path = match.group(1).strip()
                if not _safe_path(path):
                    return f"Chemin non autorisé pour autopep8 : {path} (chemin relatif du projet, sans « .. »)"
                _, erreur = _run(["autopep8", "--in-place", "--aggressive", "--aggressive", path], check=True)
                if erreur:
                    return f"Erreur lors du formatage avec autopep8 : {path} : {erreur}"
                return f"Code formaté avec autopep8 : {path}"
            else:
                return "Chemin du fichier non spécifié pour autopep8"
        else:
            # Par défaut, essayer black
            _, erreur = _run(["black", "."], check=True)
            if erreur:
                return f"Outil de formatage non disponible ou en échec ({erreur}). Installez Black ou autopep8."
            return "Code du dossier courant formaté avec Black"
    
    # ===== COMMANDES LINTING =====
    elif "vérifie le code" in texte or "lint le code" in texte:
        if "flake8" in texte:
            # Extraire le chemin du fichier ou dossier
            match = re.search(r"(?:fichier|dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
            if match:
                path = match.group(1).strip()
                # Chemin du projet seulement : comme black, flake8 lit ce qu'on lui donne
                # et exécute les réglages et greffons trouvés sur place
                if not _safe_path(path):
                    return f"Chemin non autorisé pour flake8 : {path} (chemin relatif du projet, sans « .. »)"
                result, erreur = _run(["flake8", path], capture=True)
                if erreur:
                    return f"Erreur lors de la vérification avec flake8 : {path} : {erreur}"
                if result.stdout:
                    return f"Problèmes détectés par flake8 :\n{result.stdout[:500]}..."
                else:
                    return "Aucun problème détecté par flake8"
            else:
                # Vérifier le dossier courant
                result, erreur = _run(["flake8"], capture=True)
                if erreur:
                    return f"Erreur lors de la vérification avec flake8 : {erreur}"
                if result.stdout:
                    return f"Problèmes détectés par flake8 :\n{result.stdout[:500]}..."
                else:
                    return "Aucun problème détecté par flake8"
        elif "pylint" in texte:
            # Extraire le chemin du fichier
            match = re.search(r"(?:fichier|dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
            if match:
                path = match.group(1).strip()
                # Chemin du projet seulement : une option en lieu et place du chemin
                # (« --init-hook=… ») fait exécuter du code par pylint
                if not _safe_path(path):
                    return f"Chemin non autorisé pour pylint : {path} (chemin relatif du projet, sans « .. »)"
                result, erreur = _run(["pylint", path], capture=True)
                if erreur:
                    return f"Erreur lors de la vérification avec pylint : {path} : {erreur}"
                return f"Résultats pylint :\n{result.stdout[:500]}..."
            else:
                return "Chemin du fichier non spécifié pour pylint"
        else:
            # Par défaut, essayer flake8
            result, erreur = _run(["flake8"], capture=True)
            if erreur:
                return f"Outil de linting non disponible ou en échec ({erreur}). Installez flake8 ou pylint."
            if result.stdout:
                return f"Problèmes détectés :\n{result.stdout[:500]}..."
            else:
                return "Aucun problème détecté"
    
    return None  # Commande non reconnue
