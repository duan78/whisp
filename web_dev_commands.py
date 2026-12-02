"""
Module de commandes pour le développement web
"""

import subprocess
import os
import sys
import atexit
import contextlib
import signal
import re
import webbrowser
import datetime
from input_validation import InputValidator, ValidationError
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity
from project_management_commands import NOM_DE_FICHIER, est_chemin_du_projet, valider_nom_de_fichier

validator = InputValidator()
error_handler = get_error_handler()

# Nom donné à la voix à un composant React : un identifiant JavaScript (lettres,
# chiffres, tiret bas), qui donne aussi les noms des fichiers .js et .css.
NOM_COMPOSANT = re.compile(r"[^\W\d_]\w*", re.UNICODE)


def _nom_du_texte(texte, apres, qualite, motif=NOM_DE_FICHIER):
    """(nom, None) : le nom demandé après les mots « apres » (« composant react »,
    « page html »…), qui est le reste de la phrase ; (None, None) s'il n'est pas
    donné ; (None, message) s'il ne convient pas comme nom de fichier."""
    correspondance = re.search(apres + r"\s+(?:nomm[ée]e?|appel[ée]e?)?\s*[:\"']?(.+)$", texte)
    dit = correspondance.group(1).strip() if correspondance else ""
    if not dit.strip("\"'").strip():
        return None, None
    try:
        return valider_nom_de_fichier(dit, qualite, motif), None
    except ValueError as e:
        return None, str(e)


def _preparer_creation(fichiers, dossiers=()):
    """À appeler avant d'écrire des fichiers dans le projet (chemins relatifs).
    Retourne un message de refus, ou None : aucun fichier ne doit exister déjà — rien
    n'est écrasé — et rien ne doit se trouver hors du projet, un sous-dossier du
    projet pouvant être un lien vers l'extérieur. Les dossiers peuvent exister."""
    for chemin in (*dossiers, *fichiers):
        if not est_chemin_du_projet(chemin):
            return f"« {chemin} » se trouverait hors du projet : rien n'a été créé"
    for chemin in fichiers:
        if os.path.lexists(chemin):
            return f"« {chemin} » existe déjà : rien n'a été modifié. Choisissez un autre nom"
    return None

# Serveurs de développement lancés par Whisp (http.server, Flask, Django). Ils sont
# gardés ici et arrêtés à la sortie : sans cela, un http.server servant le dossier du
# projet, .env compris, survivait à l'assistant.
_serveurs = []

# Formules qui demandent explicitement d'exposer un serveur sur le réseau : par défaut
# il n'est accessible que de ce poste (127.0.0.1)
_FORMULES_EXPOSITION = ("sur le réseau", "0.0.0.0", "toutes les interfaces")  # nosec B104  # formules vocales, pas une liaison

def _expose_sur_reseau(texte):
    return any(formule in texte for formule in _FORMULES_EXPOSITION)

def _lancer_serveur(args):
    """Lance un serveur de développement et le garde dans le registre : (processus, None),
    ou (None, message) si le lancement échoue. Sous macOS et Linux il part dans une
    session à lui, pour être arrêté avec ses enfants."""
    try:
        processus = subprocess.Popen(args, start_new_session=os.name != "nt")
    except (subprocess.SubprocessError, FileNotFoundError, PermissionError, OSError) as e:
        error_handler.log_error(ErrorCategory.COMMAND, f"Subprocess error: {e}", ErrorSeverity.MEDIUM)
        return None, f"{e}"
    _serveurs.append(processus)
    return processus, None

def arreter_serveurs():
    """Termine les serveurs de développement lancés par Whisp. Retourne leur nombre."""
    restants, _serveurs[:] = list(_serveurs), []
    arretes = 0
    for processus in restants:
        if processus.poll() is not None:
            continue    # déjà terminé
        if os.name == 'nt':
            # Un Django ou un Flask en mode débogage relance le serveur dans un processus
            # enfant : l'arbre entier est terminé, un terminate() seul le laissait tourner
            try:
                subprocess.run(["taskkill", "/PID", str(processus.pid), "/T", "/F"],
                               capture_output=True, timeout=30)
            except (OSError, subprocess.SubprocessError):
                processus.terminate()
        else:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(processus.pid, signal.SIGTERM)
        try:
            processus.wait(timeout=10)
        except subprocess.TimeoutExpired:
            processus.kill()
        arretes += 1
    return arretes

FORMULES_ARRET_SERVEURS = ("arrête les serveurs", "arrête le serveur",
                           "stoppe les serveurs", "stoppe le serveur")


def est_arret_des_serveurs(texte):
    """Vrai si le texte demande d'arrêter les serveurs lancés par Whisp."""
    texte = (texte or "").lower()
    return any(formule in texte for formule in FORMULES_ARRET_SERVEURS)


def arreter_les_serveurs():
    """Les arrête tous et rend compte."""
    arretes = arreter_serveurs()
    if not arretes:
        return "Aucun serveur de développement lancé par Whisp n'est en cours"
    pluriel = "s" if arretes > 1 else ""
    return f"{arretes} serveur{pluriel} de développement arrêté{pluriel}"


atexit.register(arreter_serveurs)

def executer_commande_web_dev(texte):
    """Exécute des commandes liées au développement web"""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        return f"Erreur de validation: {str(e)}"

    texte = texte.lower()
    
    # ===== COMMANDES SERVEUR DE DÉVELOPPEMENT =====
    if "lance serveur http" in texte or "démarre serveur http" in texte:
        port = "8000"  # Port par défaut
        
        # Extraire le port si spécifié
        match = re.search(r"port\s+(\d+)", texte)
        if match:
            port = match.group(1)
        if not 1 <= int(port) <= 65535:
            return f"Port invalide : {port} (entre 1 et 65535)"
        
        # Lié à 127.0.0.1 : le serveur distribue le dossier du projet, .env compris.
        # L'exposition sur le réseau reste possible sur demande explicite.
        expose = _expose_sur_reseau(texte)
        _, erreur = _lancer_serveur([sys.executable, "-m", "http.server", port,
                                     "--bind", "0.0.0.0" if expose else "127.0.0.1"])  # nosec B104  # 127.0.0.1 par défaut, exposition sur demande explicite
        if erreur:
            return f"Erreur lors du démarrage du serveur HTTP : {erreur}"
        acces = ("accessible sur le réseau" if expose
                 else f"accessible de ce poste sur http://127.0.0.1:{port}")
        return (f"Serveur HTTP démarré sur le port {port}, {acces}. "
                f"Dites « arrête les serveurs » pour l'arrêter.")
    
    elif "lance serveur flask" in texte or "démarre serveur flask" in texte:
        # Chercher le fichier app.py ou run.py
        for fichier in ("app.py", "run.py"):
            if os.path.exists(fichier):
                _, erreur = _lancer_serveur([sys.executable, fichier])
                if erreur:
                    return f"Erreur lors du démarrage du serveur Flask : {erreur}"
                return f"Serveur Flask démarré avec {fichier}. Dites « arrête les serveurs » pour l'arrêter."
        return "Fichier app.py ou run.py non trouvé"
    
    elif "lance serveur django" in texte or "démarre serveur django" in texte:
        port = "8000"  # Port par défaut
        
        # Extraire le port si spécifié
        match = re.search(r"port\s+(\d+)", texte)
        if match:
            port = match.group(1)
        if not 1 <= int(port) <= 65535:
            return f"Port invalide : {port} (entre 1 et 65535)"
        
        # Lié à 127.0.0.1, sauf demande explicite de l'exposer sur le réseau
        adresse = "0.0.0.0" if _expose_sur_reseau(texte) else "127.0.0.1"  # nosec B104  # sur demande explicite seulement
        _, erreur = _lancer_serveur([sys.executable, "manage.py", "runserver", f"{adresse}:{port}"])
        if erreur:
            return f"Erreur lors du démarrage du serveur Django : {erreur}"
        return (f"Serveur Django démarré sur le port {port} à l'adresse {adresse}. "
                f"Dites « arrête les serveurs » pour l'arrêter.")
    
    elif est_arret_des_serveurs(texte):
        return arreter_les_serveurs()
    
    # ===== COMMANDES FRONTEND =====
    elif "crée composant react" in texte or "nouveau composant react" in texte:
        # Extraire le nom du composant
        component_name, refus = _nom_du_texte(texte, r"composant\s+react", "composant React", NOM_COMPOSANT)
        if refus:
            return refus
        if component_name is None:
            return "Nom de composant non spécifié"
        # Capitaliser la première lettre pour suivre la convention React
        component_name = component_name[0].upper() + component_name[1:]
        fichiers = [f"components/{component_name}.js", f"components/{component_name}.css"]

        refus = _preparer_creation(fichiers, dossiers=["components"])
        if refus:
            return refus
        try:
            # Créer le dossier components s'il n'existe pas
            os.makedirs("components", exist_ok=True)

            # Créer le fichier du composant (mode « x » : jamais par-dessus un existant)
            with open(fichiers[0], 'x', encoding='utf-8') as f:
                f.write(f"""import React from 'react';

function {component_name}() {{
  return (
    <div className="{component_name.lower()}-container">
      <h2>{component_name}</h2>
    </div>
  );
}}

export default {component_name};
""")
                
                # Créer le fichier CSS associé
                with open(fichiers[1], 'x', encoding='utf-8') as f:
                    f.write(f""".{component_name.lower()}-container {{
  padding: 20px;
  margin: 10px;
  border: 1px solid #ddd;
  border-radius: 5px;
}}
""")

            return f"Composant React '{component_name}' créé"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création du composant React"

    elif "crée page html" in texte or "nouvelle page html" in texte:
        # Extraire le nom de la page
        page_name, refus = _nom_du_texte(texte, r"page\s+html", "page")
        if refus:
            return refus
        if page_name is None:
            return "Nom de page non spécifié"
        file_name = f"{page_name.lower().replace(' ', '_')}.html"

        refus = _preparer_creation([file_name])
        if refus:
            return refus
        try:
            with open(file_name, 'x', encoding='utf-8') as f:
                f.write(f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{page_name}</title>
    <link rel="stylesheet" href="css/style.css">
</head>
<body>
    <header>
        <h1>{page_name}</h1>
        <nav>
            <ul>
                <li><a href="index.html">Accueil</a></li>
                <li><a href="#">À propos</a></li>
                <li><a href="#">Contact</a></li>
            </ul>
        </nav>
    </header>
    
    <main>
        <section>
            <h2>Section principale</h2>
            <p>Contenu de la page.</p>
        </section>
    </main>
    
    <footer>
        <p>&copy; {datetime.datetime.now().year} - Tous droits réservés</p>
    </footer>
    
    <script src="js/main.js"></script>
</body>
</html>
""")
                
            return f"Page HTML '{page_name}' créée : {file_name}"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création de la page HTML"

    # ===== COMMANDES CSS =====
    elif "crée style css" in texte or "nouveau fichier css" in texte:
        # Extraire le nom du fichier
        style_name, refus = _nom_du_texte(texte, r"(?:style|fichier)\s+css", "fichier CSS")
        if refus:
            return refus
        if style_name is None:
            return "Nom de fichier CSS non spécifié"
        file_name = f"{style_name.lower().replace(' ', '_')}.css"

        refus = _preparer_creation([f"css/{file_name}"], dossiers=["css"])
        if refus:
            return refus
        try:
            # Créer le dossier css s'il n'existe pas
            os.makedirs("css", exist_ok=True)

            with open(f"css/{file_name}", 'x', encoding='utf-8') as f:
                f.write("""/* Réinitialisation des styles */
* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

body {
    font-family: Arial, sans-serif;
    line-height: 1.6;
    color: #333;
    background-color: #f4f4f4;
}

header {
    background-color: #35424a;
    color: white;
    padding: 20px;
    text-align: center;
}

nav ul {
    list-style: none;
    display: flex;
    justify-content: center;
    margin-top: 10px;
}

nav ul li {
    margin: 0 15px;
}

nav ul li a {
    color: white;
    text-decoration: none;
}

main {
    max-width: 1200px;
    margin: 20px auto;
    padding: 0 20px;
}

section {
    background-color: white;
    padding: 20px;
    margin-bottom: 20px;
    border-radius: 5px;
    box-shadow: 0 2px 5px rgba(0,0,0,0.1);
}

h1, h2, h3 {
    margin-bottom: 15px;
}

p {
    margin-bottom: 10px;
}

footer {
    background-color: #35424a;
    color: white;
    text-align: center;
    padding: 20px;
    margin-top: 20px;
}

/* Media Queries pour la responsivité */
@media (max-width: 768px) {
    nav ul {
        flex-direction: column;
        align-items: center;
    }
    
    nav ul li {
        margin: 5px 0;
    }
}
""")
                
            return f"Fichier CSS '{style_name}' créé : css/{file_name}"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création du fichier CSS"

    # ===== COMMANDES JAVASCRIPT =====
    elif "crée script javascript" in texte or "nouveau fichier javascript" in texte:
        # Extraire le nom du fichier
        script_name, refus = _nom_du_texte(texte, r"(?:script|fichier)\s+javascript", "fichier JavaScript")
        if refus:
            return refus
        if script_name is None:
            return "Nom de fichier JavaScript non spécifié"
        file_name = f"{script_name.lower().replace(' ', '_')}.js"

        refus = _preparer_creation([f"js/{file_name}"], dossiers=["js"])
        if refus:
            return refus
        try:
            # Créer le dossier js s'il n'existe pas
            os.makedirs("js", exist_ok=True)

            with open(f"js/{file_name}", 'x', encoding='utf-8') as f:
                f.write("""// Attendre que le DOM soit chargé
document.addEventListener('DOMContentLoaded', function() {
    console.log('Script chargé');
    
    // Sélectionner des éléments
    const header = document.querySelector('header');
    const sections = document.querySelectorAll('section');
    
    // Exemple d'événement
    if (header) {
        header.addEventListener('click', function() {
            console.log('Header cliqué');
        });
    }
    
    // Exemple de fonction
    function toggleVisibility(element) {
        if (element.style.display === 'none') {
            element.style.display = 'block';
        } else {
            element.style.display = 'none';
        }
    }
    
    // Exemple d'animation
    function fadeIn(element, duration = 1000) {
        element.style.opacity = 0;
        element.style.display = 'block';
        
        let start = null;
        function step(timestamp) {
            if (!start) start = timestamp;
            const progress = timestamp - start;
            element.style.opacity = Math.min(progress / duration, 1);
            if (progress < duration) {
                window.requestAnimationFrame(step);
            }
        }
        window.requestAnimationFrame(step);
    }
    
    // Exemple d'utilisation de fetch pour les API
    function fetchData(url) {
        fetch(url)
            .then(response => {
                if (!response.ok) {
                    throw new Error('Erreur réseau');
                }
                return response.json();
            })
            .then(data => {
                console.log('Données reçues:', data);
            })
            .catch(error => {
                console.error('Erreur:', error);
            });
    }
});
""")
                
            return f"Fichier JavaScript '{script_name}' créé : js/{file_name}"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création du fichier JavaScript"

    # ===== COMMANDES API =====
    elif "crée api rest" in texte or "nouvelle api rest" in texte:
        # Extraire le nom de l'API
        api_name, refus = _nom_du_texte(texte, r"api\s+rest", "API")
        if refus:
            return refus
        if api_name is None:
            return "Nom d'API non spécifié"
        folder_name = f"{api_name.lower().replace(' ', '_')}_api"
        # Tout ce que la commande crée : aucun fichier ne doit exister déjà, ni aucun
        # sous-dossier pointer hors du projet par un lien
        dossiers = [folder_name, os.path.join(folder_name, "routes"),
                    os.path.join(folder_name, "models"), os.path.join(folder_name, "controllers")]
        fichiers = [os.path.join(folder_name, *morceaux) for morceaux in (
            ("server.js",), ("package.json",), ("routes", "api.js"),
            ("models", "Item.js"), ("controllers", "itemController.js"))]

        refus = _preparer_creation(fichiers, dossiers=dossiers)
        if refus:
            return refus
        try:
            # Créer la structure de dossiers
            os.makedirs(os.path.join(folder_name, "routes"), exist_ok=True)
            os.makedirs(os.path.join(folder_name, "models"), exist_ok=True)
            os.makedirs(os.path.join(folder_name, "controllers"), exist_ok=True)

            # Créer le fichier principal
            with open(os.path.join(folder_name, "server.js"), 'x', encoding='utf-8') as f:
                f.write("""const express = require('express');
const bodyParser = require('body-parser');

const app = express();
const PORT = process.env.PORT || 3000;

// Middleware
app.use(bodyParser.json());
app.use(bodyParser.urlencoded({ extended: true }));

// Routes
const apiRoutes = require('./routes/api');
app.use('/api', apiRoutes);

// Route racine
app.get('/', (req, res) => {
    res.json({ message: 'Bienvenue sur l\\'API' });
});

// Démarrage du serveur
app.listen(PORT, () => {
    console.log(`Serveur en cours d'exécution sur le port ${PORT}`);
});
""")
                
            # Créer le fichier de routes
            with open(os.path.join(folder_name, "routes", "api.js"), 'x', encoding='utf-8') as f:
                f.write("""const express = require('express');
const router = express.Router();
const itemController = require('../controllers/itemController');

// Routes pour les items
router.get('/items', itemController.getAllItems);
router.get('/items/:id', itemController.getItemById);
router.post('/items', itemController.createItem);
router.put('/items/:id', itemController.updateItem);
router.delete('/items/:id', itemController.deleteItem);

module.exports = router;
""")
                
            # Créer le fichier de modèle
            with open(os.path.join(folder_name, "models", "Item.js"), 'x', encoding='utf-8') as f:
                f.write("""// Exemple de modèle (à adapter selon votre base de données)
class Item {
    constructor(id, name, description) {
        this.id = id;
        this.name = name;
        this.description = description;
        this.createdAt = new Date();
    }
    
    // Méthodes statiques pour simuler une base de données
    static items = [];
    
    static getAll() {
        return this.items;
    }
    
    static getById(id) {
        return this.items.find(item => item.id === id);
    }
    
    static create(name, description) {
        const id = this.items.length + 1;
        const newItem = new Item(id, name, description);
        this.items.push(newItem);
        return newItem;
    }
    
    static update(id, data) {
        const index = this.items.findIndex(item => item.id === id);
        if (index !== -1) {
            this.items[index] = { ...this.items[index], ...data };
            return this.items[index];
        }
        return null;
    }
    
    static delete(id) {
        const index = this.items.findIndex(item => item.id === id);
        if (index !== -1) {
            const deletedItem = this.items[index];
            this.items.splice(index, 1);
            return deletedItem;
        }
        return null;
    }
}

module.exports = Item;
""")
                
            # Créer le fichier de contrôleur
            with open(os.path.join(folder_name, "controllers", "itemController.js"), 'x', encoding='utf-8') as f:
                f.write("""const Item = require('../models/Item');

// Contrôleur pour les items
exports.getAllItems = (req, res) => {
    try {
        const items = Item.getAll();
        res.status(200).json(items);
    } catch (error) {
        res.status(500).json({ message: error.message });
    }
};

exports.getItemById = (req, res) => {
    try {
        const id = parseInt(req.params.id);
        const item = Item.getById(id);
        
        if (!item) {
            return res.status(404).json({ message: 'Item non trouvé' });
        }
        
        res.status(200).json(item);
    } catch (error) {
        res.status(500).json({ message: error.message });
    }
};

exports.createItem = (req, res) => {
    try {
        const { name, description } = req.body;
        
        if (!name || !description) {
            return res.status(400).json({ message: 'Nom et description requis' });
        }
        
        const newItem = Item.create(name, description);
        res.status(201).json(newItem);
    } catch (error) {
        res.status(500).json({ message: error.message });
    }
};

exports.updateItem = (req, res) => {
    try {
        const id = parseInt(req.params.id);
        const updatedItem = Item.update(id, req.body);
        
        if (!updatedItem) {
            return res.status(404).json({ message: 'Item non trouvé' });
        }
        
        res.status(200).json(updatedItem);
    } catch (error) {
        res.status(500).json({ message: error.message });
    }
};

exports.deleteItem = (req, res) => {
    try {
        const id = parseInt(req.params.id);
        const deletedItem = Item.delete(id);
        
        if (!deletedItem) {
            return res.status(404).json({ message: 'Item non trouvé' });
        }
        
        res.status(200).json({ message: 'Item supprimé avec succès' });
    } catch (error) {
        res.status(500).json({ message: error.message });
    }
};
""")
                
            # Créer le package.json
            with open(os.path.join(folder_name, "package.json"), 'x', encoding='utf-8') as f:
                f.write(f"""{{
  "name": "{api_name.lower().replace(' ', '-')}-api",
  "version": "1.0.0",
  "description": "API REST pour {api_name}",
  "main": "server.js",
  "scripts": {{
    "start": "node server.js",
    "dev": "nodemon server.js",
    "test": "echo \\"Error: no test specified\\" && exit 1"
  }},
  "dependencies": {{
    "express": "^4.17.1",
    "body-parser": "^1.19.0"
  }},
  "devDependencies": {{
    "nodemon": "^2.0.7"
  }}
}}
""")
                
            return f"API REST '{api_name}' créée dans le dossier {folder_name}"
        except (OSError, RuntimeError, ValueError) as e:
            error_handler.log_error(ErrorCategory.GENERAL, f"Error: {e}", ErrorSeverity.MEDIUM)
            return f"Erreur lors de la création de l'API REST"

    # ===== COMMANDES VALIDATION =====
    elif "valide html" in texte or "vérifie html" in texte:
        # Extraire le nom du fichier
        match = re.search(r"(?:fichier|page)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            file_name = match.group(1).strip()
            
            # Ouvrir le validateur W3C
            webbrowser.open(f"https://validator.w3.org/#validate_by_upload")
            return f"Validateur HTML W3C ouvert. Veuillez téléverser le fichier {file_name}"
        else:
            # Ouvrir le validateur W3C
            webbrowser.open(f"https://validator.w3.org/")
            return "Validateur HTML W3C ouvert"
    
    elif "valide css" in texte or "vérifie css" in texte:
        # Extraire le nom du fichier
        match = re.search(r"(?:fichier|style)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            file_name = match.group(1).strip()
            
            # Ouvrir le validateur W3C CSS
            webbrowser.open(f"https://jigsaw.w3.org/css-validator/#validate_by_upload")
            return f"Validateur CSS W3C ouvert. Veuillez téléverser le fichier {file_name}"
        else:
            # Ouvrir le validateur W3C CSS
            webbrowser.open(f"https://jigsaw.w3.org/css-validator/")
            return "Validateur CSS W3C ouvert"
    
    return None  # Commande non reconnue
