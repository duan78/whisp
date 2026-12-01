"""
Module de gestion des commandes système pour l'assistant Whisp
"""

import os
import re
import datetime
import platform
import subprocess
import pyautogui
from exit_commands import demander_confirmation_sortie
from input_validation import InputValidator, ValidationError
from core.chemins import chemin_donnees

# Initialize validator
validator = InputValidator()

# Questions factuelles résolues localement (sans IA). Exportées pour que
# est_question_locale() puisse être utilisée par d'autres modules — notamment
# analysis_commands, qui sinon envoie « quelle heure est-il » à l'IA.
PHRASES_HEURE = [
    "quelle heure est-il", "quelle heure est il", "quelle est l'heure",
    "donne-moi l'heure", "donne moi l'heure", "dis-moi l'heure",
    "dis moi l'heure", "heure actuelle", "heure courante",
    "affiche l'heure", "afficher l'heure", "montre l'heure",
    "montrer l'heure", "il est quelle heure", "c'est quelle heure",
    "l'heure s'il te plaît", "l'heure s'il vous plaît",
]

PHRASES_DATE = [
    "quel jour sommes-nous", "quel jour sommes nous", "quelle est la date",
    "quelle date sommes-nous", "quelle date sommes nous",
    "donne-moi la date", "donne moi la date", "dis-moi la date",
    "dis moi la date", "date actuelle", "date courante", "date du jour",
    "affiche la date", "afficher la date", "montre la date",
    "montrer la date", "on est quel jour", "c'est quel jour",
    "la date s'il te plaît", "la date s'il vous plaît",
    "quel jour on est", "quel jour est-on",
]

def _date_en_francais():
    """Date du jour en français, indépendante des locales système"""
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
            "août", "septembre", "octobre", "novembre", "décembre"]
    aujourdhui = datetime.date.today()
    return f"{jours[aujourdhui.weekday()]} {aujourdhui.day} {mois[aujourdhui.month - 1]} {aujourdhui.year}"

def est_question_locale(texte):
    """Vrai si la question est résolue localement (heure, date) sans IA"""
    t = texte.lower()
    return any(p in t for p in PHRASES_HEURE) or any(p in t for p in PHRASES_DATE)

# Mise en veille : phrases entières uniquement. Par sous-chaîne, « ne mets pas en veille »
# et « mets en veille sans fermer les applications » suspendaient le poste.
PHRASES_VEILLE = (
    "mets en veille", "mettre en veille", "mets l'ordinateur en veille", "mets le pc en veille",
    "mets en veille l'ordinateur", "mets en veille le pc", "mets l'ordi en veille",
    "passe en mode veille", "passer en mode veille",
)
_NEGATION = re.compile(r"\bne\b|\bn['’]|\bsans\b|\bpas\b")

def _demande_mise_en_veille(texte):
    """True pour une demande de mise en veille, un message de refus pour sa négation,
    None si la phrase n'en parle pas."""
    phrase = texte.strip(" .!?")
    if "veille" in phrase and _NEGATION.search(phrase):
        return "Je ne mets pas l'ordinateur en veille."
    return True if phrase in PHRASES_VEILLE else None

def _lancer_programme(nom, message):
    """Lance un programme de Windows (notepad, calc, explorer) ; sous les autres systèmes,
    ou si le lancement échoue, rien n'est lancé et le message le dit."""
    if platform.system() != "Windows":
        return f"« {nom} » n'est disponible que sous Windows."
    try:
        subprocess.Popen(nom, shell=False)
    except (OSError, subprocess.SubprocessError) as e:
        return f"Impossible de lancer {nom} : {e}"
    return message

def executer_commande_systeme(texte):
    """Exécute des commandes système en fonction du texte transcrit"""
    try:
        # Validate the command before processing
        texte = validator.validate_command(texte)
        texte = texte.lower()
    except ValidationError as e:
        return f"Commande non autorisée: {str(e)}"

    # ===== GESTION DU SYSTÈME =====
    veille = _demande_mise_en_veille(texte)
    if any(cmd in texte for cmd in PHRASES_HEURE):
        heure = datetime.datetime.now().strftime("%H:%M")
        return f"Il est {heure}"

    elif any(cmd in texte for cmd in PHRASES_DATE):
        return f"Nous sommes le {_date_en_francais()}"
    
    elif veille is not None:
        if veille is not True:
            return veille                                  # négation : rien n'est lancé
        # Chaque système a sa commande ; sous Linux et macOS, l'appel à rundll32
        # levait une erreur et la phrase tombait en « commande non reconnue ».
        systeme = platform.system()
        if systeme == "Windows":
            commande = ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]
        elif systeme == "Darwin":
            commande = ["pmset", "sleepnow"]
        else:
            commande = ["systemctl", "suspend"]
        try:
            subprocess.run(commande, shell=False, check=False, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as e:
            return f"Mise en veille impossible sur ce système : {e}"
        return "Mise en veille de l'ordinateur"
    
    elif "infos système" in texte or "informations système" in texte:
        cpu = platform.processor()
        os_info = platform.platform()
        return f"CPU: {cpu}, OS: {os_info}"
    
    elif "prends une capture d'écran" in texte:
        # Les captures sont rangées avec les autres données de l'assistant, et non plus
        # dans le dossier courant (celui d'où l'assistant a été lancé).
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            dossier = chemin_donnees("captures")
            os.makedirs(dossier, exist_ok=True)
            chemin = os.path.join(dossier, f"capture_{timestamp}.png")
            pyautogui.screenshot(chemin)
        except OSError as e:
            return f"Capture d'écran impossible : {e}"
        return f"Capture d'écran enregistrée sous {chemin}"
    
    elif any(cmd in texte for cmd in ["ouvre le bloc-notes", "ouvrir le bloc-notes", "lance le bloc-notes", 
                                     "lancer le bloc-notes", "démarre le bloc-notes", "démarrer le bloc-notes",
                                     "ouvre bloc-notes", "ouvrir bloc-notes", "lance bloc-notes", 
                                     "lancer bloc-notes", "démarre bloc-notes", "démarrer bloc-notes",
                                     "ouvre notepad", "ouvrir notepad", "lance notepad", "lancer notepad",
                                     "démarre notepad", "démarrer notepad", "éditeur de texte",
                                     "ouvre l'éditeur de texte", "ouvrir l'éditeur de texte"]):
        return _lancer_programme('notepad', "Bloc-notes ouvert")
        
    elif any(cmd in texte for cmd in ["ouvre la calculatrice", "ouvrir la calculatrice", "lance la calculatrice", 
                                     "lancer la calculatrice", "démarre la calculatrice", "démarrer la calculatrice",
                                     "ouvre calculatrice", "ouvrir calculatrice", "lance calculatrice", 
                                     "lancer calculatrice", "démarre calculatrice", "démarrer calculatrice",
                                     "ouvre calc", "ouvrir calc", "lance calc", "lancer calc",
                                     "démarre calc", "démarrer calc", "fais un calcul", "faire un calcul"]):
        return _lancer_programme('calc', "Calculatrice ouverte")
    
    elif any(cmd in texte for cmd in ["lance l'explorateur", "lancer l'explorateur", "ouvre l'explorateur", 
                                     "ouvrir l'explorateur", "démarre l'explorateur", "démarrer l'explorateur",
                                     "ouvre mes documents", "ouvrir mes documents", "lance mes documents", 
                                     "lancer mes documents", "démarre mes documents", "démarrer mes documents",
                                     "ouvre explorateur", "ouvrir explorateur", "lance explorateur", 
                                     "lancer explorateur", "démarre explorateur", "démarrer explorateur",
                                     "ouvre fichiers", "ouvrir fichiers", "lance fichiers", "lancer fichiers",
                                     "démarre fichiers", "démarrer fichiers", "gestionnaire de fichiers",
                                     "ouvre le gestionnaire de fichiers", "ouvrir le gestionnaire de fichiers"]):
        return _lancer_programme('explorer', "Explorateur de fichiers ouvert")
    
    # Comme « quitter » et les autres alias de sortie : une confirmation est demandée.
    # Les mots ci-dessous arrêtaient l'assistant sans confirmation.
    elif any(cmd in texte for cmd in ["quitte l'assistant", "quitter l'assistant", "arrête toi", "arrête-toi",
                                     "ferme l'assistant", "fermer l'assistant",
                                     "ferme le programme", "fermer le programme", "termine l'assistant",
                                     "terminer l'assistant", "termine le programme", "terminer le programme",
                                     "éteins-toi", "désactive-toi"]):
        demander_confirmation_sortie()
        return "Demande de confirmation pour quitter l'assistant..."

    elif texte.strip() in ("stop", "stoppe", "stopper", "arrêter", "arrête", "fin", "fini", "finir",
                           "bye", "ciao", "au revoir", "à bientôt", "à plus tard", "à la prochaine",
                           "quitte", "quitter", "éteindre", "éteins", "désactiver", "désactive"):
        # Mots génériques : correspondance exacte uniquement, sinon
        # « note fin de semaine » ou « bouton stop » arrêteraient l'assistant.
        demander_confirmation_sortie()
        return "Demande de confirmation pour quitter l'assistant..."
    
    elif (texte.strip() in ("aide", "à l'aide", "besoin d'aide", "aux commandes")
          or texte.strip().startswith("aide ")
          or "quelles sont les commandes" in texte):
        if "développeur" in texte or "dev" in texte:
            return """Commandes de développement disponibles :
            
            - Git : 
              'git status', 'git init', 'git clone [url]', 'git add [fichier/tout]', 
              'git commit avec message [message]', 'git pull', 'git push', 
              'git branch [nom]', 'git checkout [branche]', 'git diff', 'git log', 
              'git stash', 'git reset', 'git merge [branche]', 'crée commit conventionnel'
              
            - Environnements de développement :
              'ouvre vs code', 'ouvre dossier dans vs code', 'vs code palette de commandes',
              'vs code terminal intégré', 'vs code explorateur de fichiers', 'vs code recherche globale',
              'ouvre pycharm', 'pycharm recherche partout', 'pycharm action rapide',
              'docker status', 'docker images', 'lance conteneur docker [image]',
              'crée environnement virtuel [nom]', 'active environnement virtuel [nom]'
              
            - Packages et dépendances :
              'installe package [nom]', 'liste des packages', 'npm install [package]',
              'npm start', 'exécute script python [nom]', 'lance les tests'
              
            - Formatage et vérification de code :
              'formate le code avec black', 'vérifie le code avec flake8'
              
            - Gestion de projet :
              'crée structure de projet [type] [nom]', 'génère documentation',
              'ajoute tâche [description]', 'liste des tâches', 'termine tâche [id]',
              'planifie sprint [nom]'
              
            - Développement web :
              'lance serveur http', 'lance serveur flask', 'lance serveur django',
              'crée composant react [nom]', 'crée page html [nom]', 'crée style css [nom]',
              'crée script javascript [nom]', 'crée api rest [nom]', 'valide html/css'
              
            - Bases de données :
              'crée base de données sqlite [nom]', 'crée table [nom] dans [base]',
              'exécute requête sqlite [requête] dans [base]', 'lance/arrête mysql/mongodb',
              'exécute script sql [fichier]', 'sauvegarde base de données [nom]'"""
        elif "productivité" in texte:
            return """Commandes de productivité disponibles :
            
            - Rappels (annoncés à voix haute à l'heure choisie) :
              'rappelle-moi de [faire quelque chose] dans [durée]' (dans 20 minutes, dans une heure et demie),
              'rappelle-moi de [faire quelque chose] à [heure]' (à 15 h 30, demain à 9 h, le 12 mars),
              'liste mes rappels', 'supprime le rappel [numéro ou mots de sa description]'
              
            - Prise de notes :
              'note rapide: [contenu]', 'ajoute à mes notes: [contenu]', 'affiche mes notes',
              'affiche mes notes d'aujourd'hui'
              
            - Recherche rapide :
              'recherche sur google [termes]', 'recherche sur youtube [termes]', 'recherche sur wikipedia [termes]',
              'recherche sur amazon [termes]', 'recherche sur stackoverflow [termes]', 'recherche sur github [termes]',
              'recherche fichier [nom]', 'traduis en [langue] suivi du texte' (traduis en anglais bonjour), 'définis [mot]'
              
            - Gestion des fichiers :
              'crée un dossier [nom]', 'crée un fichier texte [nom]', 'copie le fichier [source] vers [destination]',
              'déplace le fichier [source] vers [destination]', 'renomme le fichier [source] en [nouveau nom]',
              'supprime le fichier/dossier [nom]', 'compresse le dossier [nom]', 'décompresse le fichier [nom]',
              'ouvre le fichier [nom]', 'liste les fichiers [dossier]'
              
            - Gestion du temps :
              'minuteur de [durée]' ou 'minuteur pour [nom] de [durée]', 'annule le minuteur',
              'combien de temps reste-t-il', 'lance un pomodoro (de [X] minutes)', 'annule le pomodoro',
              'lance le chronomètre', 'arrête le chronomètre', 'quelle est la date'
              
            - Raccourcis personnalisés (une phrase courte pour une commande plus longue) :
              'crée un raccourci [nom] pour [commande]' (ou 'pour le texte …', 'pour le site …',
              'pour les touches …'), 'exécute le raccourci [nom]', 'liste les raccourcis',
              'supprime le raccourci [nom]'
              
            - Focus et concentration :
              'active le mode concentration', 'désactive le mode concentration'"""
        else:
            return """Commandes disponibles :
            - Pour me parler : dites « Whisp » avant la commande, par exemple « Whisp, ouvre le bloc-notes ».
              Dit seul, « Whisp » ouvre une période de dix secondes pendant laquelle les commandes passent sans le répéter
            - Dictée : 'écris' seul, 'note' ou 'dictée' démarrent la dictée continue, 'écris <texte>' la démarre avec un premier texte,
              'fin de dictée' la termine
            - Navigation : souris en haut à gauche/droite/centre, etc.
            - Déplacements relatifs : souris vers la gauche/droite/haut/bas
            - Clics : clic gauche/droit, double clic, maintiens/relâche clic
            - Navigateur : nouvel onglet, ferme l'onglet, onglet suivant/précédent
            - Défilement : défile vers le haut/bas
            - Applications : ouvre le navigateur/bloc-notes/calculatrice/explorateur
            - Système : capture d'écran, copier/coller, sélectionne tout
            - Clavier : entrer, espace, retour, flèches, etc.
            - Productivité : ouvre word/excel/powerpoint, formatage de texte, gestion de documents
            - Fenêtres : change de fenêtre, minimise/maximise, arrange les fenêtres
            - Rappels et minuteurs : 'rappelle-moi de sortir dans 20 minutes', 'minuteur de 5 minutes', 'combien de temps reste-t-il'
            - Réunions : 'coupe le micro dans Teams', 'lève la main dans Zoom' (l'application doit être nommée, ou déjà au premier plan)
            
            Pour plus d'informations, dites :
            - 'aide développeur' pour les commandes de développement
            - 'aide productivité' pour les rappels, les notes, les fichiers et les minuteurs
            - 'ouvre le projet <nom>' pour choisir le dossier de travail des commandes de développement"""
    
    # None : la commande n'est pas une commande système, les handlers suivants
    # (git, rappels, fichiers…) doivent pouvoir l'examiner.
    return None
