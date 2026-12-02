"""
Module de gestion de projets et de tâches pour l'assistant Whisp
"""

import ntpath
import os
import datetime
import re
import stat
import subprocess
from input_validation import InputValidator, ValidationError
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity

validator = InputValidator()
error_handler = get_error_handler()

from database_manager import ensure_connection
from config import get_preference, save_preference

# ==============================================================================
# PROJET COURANT
# Dossier dans lequel travaillent les commandes de développement (git, pip,
# npm, génération de fichiers…). Sans projet courant, ces commandes refusent de
# s'exécuter : jamais dans le dossier de l'assistant lui-même.
# ==============================================================================

MESSAGE_PAS_DE_PROJET = ("Aucun projet de travail défini. Dites « ouvre le projet <nom> » "
                         "pour choisir le dossier dans lequel travailler.")

# Délai accordé aux outils qui installent ou génèrent un projet (django-admin,
# sphinx-quickstart) : un outil qui ne répond pas ne bloque pas l'assistant
TIMEOUT_OUTILS_PROJET_S = 120


class ProjetRefuse(ValueError):
    """Le dossier existe, mais ne peut pas être le projet courant (système, caché, assistant…)."""


def dossier_projets_par_defaut():
    """Dossier où sont cherchés les projets désignés par leur simple nom."""
    return os.path.join(os.path.expanduser("~"), "Projets")


def dossier_assistant():
    """Dossier qui abrite cet assistant : celui de main.py, cherché en remontant depuis
    ce fichier (et non depuis le dossier courant, qui change avec les commandes)."""
    depart = os.path.realpath(os.path.dirname(__file__))
    dossier = depart
    while not os.path.isfile(os.path.join(dossier, "main.py")) and os.path.dirname(dossier) != dossier:
        dossier = os.path.dirname(dossier)
    return dossier if os.path.isfile(os.path.join(dossier, "main.py")) else depart


def _contient(dossier, chemin):
    """Vrai si `chemin` est `dossier` lui-même ou se trouve à l'intérieur."""
    dossier, chemin = os.path.normcase(dossier), os.path.normcase(chemin)
    return chemin == dossier or chemin.startswith(dossier.rstrip(os.sep) + os.sep)


def est_chemin_du_projet(chemin, projet=None):
    """Vrai si `chemin` est un chemin relatif qui reste dans le projet courant (par
    défaut le dossier courant, où s'exécutent les commandes de développement).

    Refusés : chemin vide ou absolu — y compris « \\fichier » et « C:fichier », que
    os.path.isabs ne considère plus comme absolu sous Windows depuis Python 3.13 —,
    composante « .. », lettre de lecteur, caractère de contrôle, et nom commençant
    par « - » (une option de l'outil plutôt qu'un chemin). La cible réelle est
    comparée : un lien symbolique ou une jonction posé dans le projet peut désigner
    l'extérieur.
    """
    chemin = (chemin or "").strip()
    if not chemin or chemin.startswith("-") or re.search(r"[\x00-\x1f]", chemin):
        return False
    if chemin.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", chemin):
        return False
    if ntpath.splitdrive(chemin)[0]:
        return False
    projet = os.path.realpath(projet or os.getcwd())
    return _contient(projet, os.path.realpath(os.path.join(projet, chemin)))


def _dossiers_systeme():
    """Dossiers du système d'exploitation et des logiciels installés (et leur contenu)."""
    if os.name == "nt":
        return [os.environ[nom] for nom in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
                                            "ProgramData") if os.environ.get(nom)]
    return ["/bin", "/boot", "/dev", "/etc", "/lib", "/opt", "/proc", "/root", "/sbin", "/srv", "/sys", "/usr", "/var"]


def _est_dossier_cache(chemin):
    """Dossier caché du profil : nom commençant par un point (« .ssh ») ou, sous Windows,
    dossier marqué caché (« AppData »). Un dossier illisible n'en est pas un de projet."""
    if os.path.basename(chemin).startswith("."):
        return True
    try:
        attributs = getattr(os.stat(chemin, follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attributs & stat.FILE_ATTRIBUTE_HIDDEN)


def raison_refus_projet(chemin):
    """Pourquoi un dossier ne peut pas être le projet courant, ou None s'il le peut.
    Les commandes de développement y écrivent : jamais dans un dossier système, un
    disque ou un dossier de premier niveau, un dossier caché du profil, ni le dossier
    de l'assistant."""
    reel = os.path.realpath(chemin)
    if _contient(dossier_assistant(), reel):
        return f"« {chemin} » est le dossier de l'assistant : il ne peut pas être le projet courant"
    if any(_contient(racine, reel) for racine in _dossiers_systeme()):
        return f"« {chemin} » est un dossier système : il ne peut pas être le projet courant"
    parent = os.path.dirname(reel)
    if os.path.dirname(parent) == parent:
        return f"« {chemin} » est un disque ou un dossier de premier niveau : choisissez un dossier de projet"
    accueil = os.path.realpath(os.path.expanduser("~"))
    if reel == accueil:
        return f"« {chemin} » est votre dossier personnel : choisissez un dossier de projet à l'intérieur"
    if _contient(accueil, reel):
        dossier = accueil
        for morceau in os.path.relpath(reel, accueil).split(os.sep):
            dossier = os.path.join(dossier, morceau)
            if _est_dossier_cache(dossier):
                return f"« {chemin} » est un dossier caché de votre profil : il ne peut pas être le projet courant"
    return None


def dossier_projet():
    """Chemin absolu du projet courant, ou None s'il n'est pas défini (ou plus valide)."""
    chemin = get_preference("projet_courant")
    if not isinstance(chemin, str) or not chemin.strip():
        return None
    chemin = os.path.abspath(os.path.expanduser(chemin))
    if not os.path.isdir(chemin):
        return None
    # Mémorisé avant ce contrôle, ou devenu interdit entre-temps : plus un projet
    return None if raison_refus_projet(chemin) else chemin


def resoudre_chemin_projet(nom):
    """Interprète un nom de projet : un chemin (absolu, ou relatif au dossier
    des projets), ou le nom d'un sous-dossier de ce dernier."""
    nom = (nom or "").strip().strip("\"'")
    if not nom:
        raise ValueError("Nom de projet non spécifié")
    candidat = os.path.expanduser(nom)
    if not os.path.isabs(candidat) and not os.path.isdir(candidat):
        candidat = os.path.join(dossier_projets_par_defaut(), nom)
    if not os.path.isdir(candidat):
        raise ValueError(f"Le dossier « {nom} » est introuvable")
    candidat = os.path.abspath(candidat)
    raison = raison_refus_projet(candidat)
    if raison:
        raise ProjetRefuse(raison)
    return candidat


def definir_projet_courant(chemin):
    """Choisit et mémorise le projet courant."""
    chemin = resoudre_chemin_projet(chemin)
    save_preference("projet_courant", chemin)
    return chemin


def fermer_projet_courant():
    """Oublie le projet courant (la préférence est retirée de la base)."""
    from database_manager import delete_user_preference
    delete_user_preference("projet_courant")


# Mots qui indiquent qu'une commande relève du développement et a donc besoin
# d'un projet courant pour s'exécuter.
_MOTIFS_DEVELOPPEMENT = re.compile(
    r"\bgit\b|\bdocker\b|\bnpm\b|\bpip\b|\bvenv\b|package|environnement virtuel|\bflask\b|\bdjango\b|"
    r"\breact\b|\bhtml\b|\bcss\b|\bjavascript\b|\bapi rest\b|\bsprint\b|\bt[âa]che\b|documentation|"
    r"structure de projet|\bsqlite\b|\bmysql\b|\bmongodb\b|\bpsql\b|base de donn[ée]es|les tests|"
    r"\bblack\b|\bflake8\b|\bpylint\b|\bvs ?code\b|\bpycharm\b|script python",
    re.IGNORECASE,
)


def commande_de_developpement(texte):
    """Vrai si le texte ressemble à une commande de développement (git, npm…)."""
    return bool(_MOTIFS_DEVELOPPEMENT.search(texte or ""))


def executer_commande_projet_courant(texte):
    """« ouvre le projet <nom> », « ferme le projet », « quel est le projet courant ».
    Retourne None si le texte ne concerne pas le projet courant."""
    # La casse du texte est conservée : un chemin est sensible à la casse sous
    # Linux et macOS. Les phrases fixes sont comparées sans tenir compte de la casse.
    texte_nettoye = (texte or "").strip().strip(".!?")
    texte_minuscule = texte_nettoye.lower()
    if not texte_minuscule:
        return None

    if texte_minuscule in ("ferme le projet", "fermer le projet", "quitte le projet", "quitter le projet",
                           "clôture le projet", "plus de projet", "termine le projet"):
        if dossier_projet() is None:
            return "Aucun projet n'était ouvert."
        fermer_projet_courant()
        return "Projet fermé."

    if texte_minuscule in ("quel est le projet", "quel est mon projet", "quel projet", "projet courant",
                           "mon projet", "sur quel projet je travaille", "quel est le projet courant"):
        projet = dossier_projet()
        return f"Projet courant : {projet}" if projet else MESSAGE_PAS_DE_PROJET

    match = re.match(
        r"(?:ouvre(?:r)?|change(?:r)?\s+(?:de|pour)|travaille(?:r)?\s+(?:dans|sur)|va\s+(?:dans|sur)|"
        r"d[ée]finis|choisis|s[ée]lectionne)\s+(?:le|mon|dans\s+le)?\s*projet\s+(.+)$",
        texte_nettoye,
        re.IGNORECASE,
    )
    if match:
        try:
            return f"Projet courant : {definir_projet_courant(match.group(1))}"
        except ProjetRefuse as e:
            return str(e)
        except ValueError as e:
            return f"{e}. Dites par exemple « ouvre le projet mon-site » ou donnez un chemin complet."
    return None


@ensure_connection
def load_tasks(conn):
    """Charge les tâches depuis la base de données"""
    cursor = conn.cursor()
    
    # Créer la table si elle n'existe pas
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        completed_at TEXT
    )
    ''')
    conn.commit()
    
    # Charger les tâches
    cursor.execute("SELECT * FROM tasks")
    rows = cursor.fetchall()
    
    tasks_data = {"tasks": []}
    for row in rows:
        tasks_data["tasks"].append({
            "id": row["id"],
            "description": row["description"],
            "status": row["status"],
            "created_at": row["created_at"],
            "completed_at": row["completed_at"]
        })
    
    return tasks_data

@ensure_connection
def save_tasks(conn, tasks_data):
    """Enregistre les tâches dans la base de données"""
    cursor = conn.cursor()
    
    # Créer la table si elle n'existe pas
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        completed_at TEXT
    )
    ''')
    
    # Supprimer toutes les tâches existantes
    cursor.execute("DELETE FROM tasks")
    
    # Insérer les nouvelles tâches
    for task in tasks_data["tasks"]:
        cursor.execute(
            "INSERT INTO tasks (id, description, status, created_at, completed_at) VALUES (?, ?, ?, ?, ?)",
            (
                task["id"],
                task["description"],
                task["status"],
                task["created_at"],
                task["completed_at"]
            )
        )
    
    conn.commit()

# Nom d'un nouveau projet : lettres, chiffres, espaces, points, tirets et tirets bas.
# Le nom devient un sous-dossier du dossier courant : ni séparateur de chemin, ni
# « . » ou « .. », ni nom caché.
NOM_DE_PROJET = re.compile(r"[\w .-]+")


def valider_nom_projet(nom):
    """Valide le nom d'un nouveau projet, ou lève ValueError. Le dossier « nom » du dossier
    courant doit pouvoir recevoir les fichiers générés sans rien écraser : il n'existe
    pas encore, ou il est vide."""
    nom = (nom or "").strip()
    if not NOM_DE_PROJET.fullmatch(nom) or nom.startswith("."):
        raise ValueError(f"« {nom} » n'est pas un nom de projet valide : utilisez des lettres, des chiffres, "
                         f"des espaces, des points ou des tirets, sans séparateur de chemin")
    try:
        occupe = os.path.exists(nom) and (not os.path.isdir(nom) or os.listdir(nom))
    except OSError:
        occupe = True
    if occupe:
        raise ValueError(f"« {nom} » existe déjà : rien n'a été modifié. Choisissez un autre nom de projet")
    return nom


# Nom donné à la voix à un fichier ou à un dossier que l'assistant crée dans le projet
# (une page, un composant, un sprint…) : lettres, chiffres, espaces, points et tirets.
# Il devient un nom dans le projet : rien qui serve de chemin ne passe — ni
# séparateur, ni « .. », ni nom caché, ni guillemet.
NOM_DE_FICHIER = re.compile(r"[\w][\w .-]*", re.UNICODE)
LONGUEUR_NOM_DE_FICHIER = 64


def valider_nom_de_fichier(nom, qualite="fichier", motif=NOM_DE_FICHIER):
    """Valide un nom donné à la voix à un fichier ou à un dossier créé dans le projet,
    et le rend tel quel (guillemets retirés). Lève ValueError s'il manque ou ne convient
    pas ; `motif` est la règle des caractères autorisés."""
    nom = (nom or "").strip().strip("\"'").strip()
    if not nom:
        raise ValueError(f"Nom de {qualite} non spécifié")
    if len(nom) > LONGUEUR_NOM_DE_FICHIER or not motif.fullmatch(nom):
        raise ValueError(f"« {nom} » n'est pas un nom de {qualite} valide : utilisez des lettres, "
                         f"des chiffres, des espaces, des points ou des tirets, sans séparateur de chemin")
    return nom


def executer_commande_projet(texte):
    """Exécute des commandes de gestion de projet en fonction du texte transcrit"""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        return f"Erreur de validation: {str(e)}"

    texte = texte.lower()
    
    # ===== GESTION DES TÂCHES =====
    # Avec ou sans article (« ajoute une tâche », « liste les tâches », « termine la tâche 3 »)
    ARTICLE = r"(?:une\s+|un\s+|la\s+|le\s+|les\s+|ma\s+|mes\s+)?"
    TACHE = r"t[âa]che"
    if re.search(rf"\b(?:ajoute[rz]?|cr[ée]e?r?|creer?|nouvel(?:le)?)\s+{ARTICLE}{TACHE}\b", texte):
        # Extraire la description de la tâche
        match = re.search(rf"(?:{TACHE}|todo)\s+(?:nomm[ée]e|appel[ée]e|:)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            task_desc = match.group(1).strip()
            
            # Charger les tâches existantes
            tasks_data = load_tasks()
            
            # Créer une nouvelle tâche. Son numéro est libre : le plus grand identifiant
            # existant + 1 (le nombre de tâches pouvait être celui d'une tâche restée
            # après une suppression, et l'insertion échouait)
            new_task = {
                "id": max((task["id"] for task in tasks_data["tasks"]), default=0) + 1,
                "description": task_desc,
                "status": "à faire",
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "completed_at": None
            }
            
            # Ajouter la tâche
            tasks_data["tasks"].append(new_task)
            
            # Enregistrer les tâches
            save_tasks(tasks_data)
            
            return f"Tâche ajoutée : {task_desc}"
        else:
            return "Description de tâche non spécifiée"
    
    elif re.search(rf"\b(?:liste[rz]?|affiche[rz]?|montre[rz]?)\s+(?:des\s+|les\s+|mes\s+)?{TACHE}s\b"
                   rf"|\bquell?es?\s+(?:sont\s+)?(?:les\s+|mes\s+)?{TACHE}s\b|\bmes\s+{TACHE}s\b", texte):
        # Charger les tâches
        tasks_data = load_tasks()
        
        if not tasks_data["tasks"]:
            return "Aucune tâche enregistrée"
        
        # Filtrer par statut si spécifié
        status_filter = None
        if "à faire" in texte:
            status_filter = "à faire"
        elif "terminées" in texte or "complétées" in texte:
            status_filter = "terminée"
        
        # Construire la liste des tâches
        tasks_list = []
        for task in tasks_data["tasks"]:
            if status_filter is None or task["status"] == status_filter:
                status_icon = "✓" if task["status"] == "terminée" else "□"
                tasks_list.append(f"{status_icon} {task['id']}. {task['description']}")
        
        if not tasks_list:
            return f"Aucune tâche avec le statut '{status_filter}'"
        
        return "Liste des tâches :\n" + "\n".join(tasks_list)
    
    elif re.search(rf"\b(?:termine[rz]?|compl[èe]te[rz]?)\s+{ARTICLE}{TACHE}\b"
                   rf"|\bmarque[rz]?\s+{ARTICLE}{TACHE}\s+comme\s+termin[ée]e", texte):
        # Extraire l'ID de la tâche
        match = re.search(rf"{TACHE}\s+(?:(?:num[ée]ro|id|identifiant)\s+)?[:\"]?(\d+)", texte)
        if match:
            task_id = int(match.group(1))
            
            # Charger les tâches
            tasks_data = load_tasks()
            
            # Rechercher la tâche par ID
            for task in tasks_data["tasks"]:
                if task["id"] == task_id:
                    task["status"] = "terminée"
                    task["completed_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    
                    # Enregistrer les tâches
                    save_tasks(tasks_data)
                    
                    return f"Tâche {task_id} marquée comme terminée : {task['description']}"
            
            return f"Tâche {task_id} non trouvée"
        else:
            return "ID de tâche non spécifié"
    
    elif re.search(rf"\b(?:supprime[rz]?|efface[rz]?)\s+{ARTICLE}{TACHE}\b", texte):
        # Extraire l'ID de la tâche
        match = re.search(rf"{TACHE}\s+(?:(?:num[ée]ro|id|identifiant)\s+)?[:\"]?(\d+)", texte)
        if match:
            task_id = int(match.group(1))
            
            # Charger les tâches
            tasks_data = load_tasks()
            
            # Rechercher la tâche par ID
            for i, task in enumerate(tasks_data["tasks"]):
                if task["id"] == task_id:
                    # Supprimer la tâche
                    deleted_task = tasks_data["tasks"].pop(i)
                    
                    # Enregistrer les tâches
                    save_tasks(tasks_data)
                    
                    return f"Tâche {task_id} supprimée : {deleted_task['description']}"
            
            return f"Tâche {task_id} non trouvée"
        else:
            return "ID de tâche non spécifié"
    
    # ===== GESTION DE PROJET =====
    elif "crée structure de projet" in texte or "initialise projet" in texte:
        # Extraire le type de projet
        project_type = "python"  # Par défaut
        if "python" in texte:
            project_type = "python"
        elif "web" in texte or "html" in texte:
            project_type = "web"
        elif "node" in texte or "javascript" in texte or "js" in texte:
            project_type = "node"
        elif "django" in texte:
            project_type = "django"
        elif "flask" in texte:
            project_type = "flask"
        
        # Extraire le nom du projet
        match = re.search(r"projet\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        project_name = "nouveau_projet"
        if match:
            project_name = match.group(1).strip()

        # Le nom vient de la phrase : il ne désigne ni un chemin, ni un dossier déjà
        # rempli, dont les fichiers générés écraseraient les fichiers existants
        try:
            project_name = valider_nom_projet(project_name)
        except ValueError as e:
            return str(e)
        
        # Créer la structure de dossiers selon le type de projet
        try:
            os.makedirs(project_name, exist_ok=True)
            
            if project_type == "python":
                os.makedirs(os.path.join(project_name, "src"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "tests"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "docs"), exist_ok=True)
                
                # Créer des fichiers de base
                with open(os.path.join(project_name, "README.md"), 'w', encoding='utf-8') as f:
                    f.write(f"# {project_name}\n\nDescription du projet\n")
                
                with open(os.path.join(project_name, "requirements.txt"), 'w', encoding='utf-8') as f:
                    f.write("# Dépendances du projet\n")
                
                with open(os.path.join(project_name, "setup.py"), 'w', encoding='utf-8') as f:
                    f.write(f"""from setuptools import setup, find_packages

setup(
    name="{project_name}",
    version="0.1.0",
    packages=find_packages(),
)
""")
                
                with open(os.path.join(project_name, "src", "__init__.py"), 'w', encoding='utf-8') as f:
                    f.write("# Package principal\n")
                
                with open(os.path.join(project_name, "src", "main.py"), 'w', encoding='utf-8') as f:
                    f.write("""def main():
    print("Hello, world!")

if __name__ == "__main__":
    main()
""")
                
                with open(os.path.join(project_name, "tests", "__init__.py"), 'w', encoding='utf-8') as f:
                    f.write("# Tests\n")
                
                with open(os.path.join(project_name, "tests", "test_main.py"), 'w', encoding='utf-8') as f:
                    f.write("""import unittest
from src.main import main

class TestMain(unittest.TestCase):
    def test_main(self):
        # Test basique de la fonction main
        self.assertTrue(callable(main))

if __name__ == "__main__":
    unittest.main()
""")
                
                return f"Structure de projet Python créée : {project_name}"
                
            elif project_type == "web":
                os.makedirs(os.path.join(project_name, "css"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "js"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "images"), exist_ok=True)
                
                # Créer des fichiers de base
                with open(os.path.join(project_name, "index.html"), 'w', encoding='utf-8') as f:
                    f.write(f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{project_name}</title>
    <link rel="stylesheet" href="css/style.css">
</head>
<body>
    <h1>{project_name}</h1>
    <p>Bienvenue sur mon site web.</p>
    
    <script src="js/main.js"></script>
</body>
</html>
""")
                
                with open(os.path.join(project_name, "css", "style.css"), 'w', encoding='utf-8') as f:
                    f.write("""/* Styles principaux */
body {
    font-family: Arial, sans-serif;
    margin: 0;
    padding: 20px;
    line-height: 1.6;
}

h1 {
    color: #333;
}
""")
                
                with open(os.path.join(project_name, "js", "main.js"), 'w', encoding='utf-8') as f:
                    f.write("""// Script principal
document.addEventListener('DOMContentLoaded', function() {
    console.log('Page chargée');
});
""")
                
                return f"Structure de projet Web créée : {project_name}"
                
            elif project_type == "node":
                os.makedirs(os.path.join(project_name, "src"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "tests"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "public"), exist_ok=True)
                
                # Créer des fichiers de base
                with open(os.path.join(project_name, "package.json"), 'w', encoding='utf-8') as f:
                    f.write(f"""{{
  "name": "{project_name}",
  "version": "1.0.0",
  "description": "",
  "main": "src/index.js",
  "scripts": {{
    "start": "node src/index.js",
    "test": "echo \\"Error: no test specified\\" && exit 1"
  }},
  "keywords": [],
  "author": "",
  "license": "ISC"
}}
""")
                
                with open(os.path.join(project_name, "src", "index.js"), 'w', encoding='utf-8') as f:
                    f.write("""console.log('Hello, world!');
""")
                
                with open(os.path.join(project_name, "README.md"), 'w', encoding='utf-8') as f:
                    f.write(f"# {project_name}\n\nDescription du projet Node.js\n")
                
                return f"Structure de projet Node.js créée : {project_name}"
                
            elif project_type == "django":
                # Utiliser django-admin pour créer le projet
                try:
                    subprocess.run(["django-admin", "startproject", project_name], timeout=TIMEOUT_OUTILS_PROJET_S)
                    return f"Projet Django créé : {project_name}"
                except subprocess.TimeoutExpired:
                    error_handler.log_error(ErrorCategory.COMMAND, "django-admin : délai dépassé", ErrorSeverity.MEDIUM)
                    return (f"La création du projet Django a dépassé {TIMEOUT_OUTILS_PROJET_S} secondes "
                            f"et a été abandonnée")
                except (subprocess.SubprocessError, FileNotFoundError, PermissionError, OSError) as e:
                    error_handler.log_error(ErrorCategory.COMMAND, f"Subprocess error: {e}", ErrorSeverity.MEDIUM)
                    return "Erreur lors de la création du projet Django. Django est-il installé ?"
                
            elif project_type == "flask":
                os.makedirs(os.path.join(project_name, "app"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "app", "templates"), exist_ok=True)
                os.makedirs(os.path.join(project_name, "app", "static"), exist_ok=True)
                
                # Créer des fichiers de base
                with open(os.path.join(project_name, "app", "__init__.py"), 'w', encoding='utf-8') as f:
                    f.write("""from flask import Flask

app = Flask(__name__)

from app import routes
""")
                
                with open(os.path.join(project_name, "app", "routes.py"), 'w', encoding='utf-8') as f:
                    f.write("""from app import app
from flask import render_template

@app.route('/')
@app.route('/index')
def index():
    return render_template('index.html', title='Accueil')
""")
                
                with open(os.path.join(project_name, "app", "templates", "index.html"), 'w', encoding='utf-8') as f:
                    f.write("""<!DOCTYPE html>
<html>
    <head>
        <title>{{ title }}</title>
    </head>
    <body>
        <h1>Bienvenue sur {{ title }}</h1>
    </body>
</html>
""")
                
                with open(os.path.join(project_name, "run.py"), 'w', encoding='utf-8') as f:
                    f.write("""from app import app

if __name__ == '__main__':
    app.run(debug=True)
""")
                
                return f"Structure de projet Flask créée : {project_name}"
        
        except Exception as e:
            return f"Erreur lors de la création de la structure de projet : {str(e)}"
    
    # ===== COMMANDES DE DOCUMENTATION =====
    elif "génère documentation" in texte or "crée documentation" in texte:
        if "sphinx" in texte:
            # Extraire le chemin du projet
            match = re.search(r"(?:projet|dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
            project_path = "."
            if match:
                project_path = match.group(1).strip()
            # La documentation est initialisée dans ce dossier : il reste dans le projet
            if not est_chemin_du_projet(project_path):
                return (f"Dossier non autorisé : {project_path} (un sous-dossier du projet "
                        f"courant, sans « .. »)")
            
            try:
                # Créer le dossier docs s'il n'existe pas
                os.makedirs(os.path.join(project_path, "docs"), exist_ok=True)
                
                # Initialiser Sphinx
                subprocess.run(["sphinx-quickstart", "--quiet", "--sep",
                                "--project=" + os.path.basename(project_path),
                                "--author=Auteur", os.path.join(project_path, "docs")],
                               timeout=TIMEOUT_OUTILS_PROJET_S)
                
                return f"Documentation Sphinx initialisée dans {project_path}/docs"
            except subprocess.TimeoutExpired:
                error_handler.log_error(ErrorCategory.COMMAND, "sphinx-quickstart : délai dépassé", ErrorSeverity.MEDIUM)
                return (f"L'initialisation de Sphinx a dépassé {TIMEOUT_OUTILS_PROJET_S} secondes "
                        f"et a été abandonnée")
            except (subprocess.SubprocessError, FileNotFoundError, PermissionError, OSError) as e:
                error_handler.log_error(ErrorCategory.COMMAND, f"Subprocess error: {e}", ErrorSeverity.MEDIUM)
                return "Erreur lors de l'initialisation de Sphinx. Sphinx est-il installé ?"
        else:
            # Par défaut, créer un fichier README.md. Mode « x » : un README existant
            # n'est pas tronqué.
            try:
                with open("README.md", 'x', encoding='utf-8') as f:
                    f.write(f"""# Projet

## Description
Description du projet

## Installation
Instructions d'installation

## Utilisation
Instructions d'utilisation

## Licence
Licence du projet
""")
                return "Fichier README.md créé"
            except FileExistsError:
                return "Le fichier README.md existe déjà : il n'a pas été modifié"
            except (OSError, RuntimeError, ValueError) as e:
                error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
                return "Erreur lors de la création du fichier README.md"
    
    # ===== COMMANDES DE PLANIFICATION =====
    elif "planifie sprint" in texte or "crée sprint" in texte:
        # Extraire le nom du sprint : le reste de la phrase
        match = re.search(r"sprint\s+(?:nomm[ée]e?|appel[ée]e?)?\s*[:\"']?(.+)$", texte)
        sprint_name = ""
        if match:
            nom_dit = match.group(1).strip().strip("\"'").strip().rstrip(".")
            # Le nom devient « <nom>.md » : une extension déjà dite n'est pas doublée
            sprint_name = nom_dit[:-3] if nom_dit.lower().endswith(".md") else nom_dit
        if not sprint_name:
            sprint_name = f"Sprint {datetime.datetime.now().strftime('%Y-%m-%d')}"
        else:
            try:
                sprint_name = valider_nom_de_fichier(sprint_name, "sprint")
            except ValueError as e:
                return str(e)
        
        # Créer un fichier de planification de sprint. Mode « x » : un sprint du même
        # nom n'est pas réécrit
        try:
            with open(f"{sprint_name}.md", 'x', encoding='utf-8') as f:
                f.write(f"""# {sprint_name}

## Objectifs
- Objectif 1
- Objectif 2
- Objectif 3

## Tâches
- [ ] Tâche 1
- [ ] Tâche 2
- [ ] Tâche 3

## Rétrospective
À compléter à la fin du sprint
""")
            return f"Planification de sprint créée : {sprint_name}.md"
        except FileExistsError:
            return f"Le fichier {sprint_name}.md existe déjà : il n'a pas été modifié"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création de la planification de sprint"
    
    return None  # Commande non reconnue
