"""
Module de validation des entrées utilisateur
"""

import os
import re
from typing import Any, Dict, List, Optional, Union
from functools import wraps
from flask import request, jsonify

class ValidationError(Exception):
    """Exception pour les erreurs de validation"""
    pass

# Whitelist of allowed commands for security
ALLOWED_COMMANDS = {
    # Windows system commands
    'notepad', 'calc', 'calculator', 'explorer', 'cmd', 'powershell', 'taskmgr',
    # Development tools
    'code', 'vscode', 'pycharm', 'intellij', 'studio', 'eclipse', 'vim', 'nano',
    # Microsoft Office
    'winword', 'excel', 'powerpnt', 'outlook', 'mspub', 'access', 'teams',
    # Web browsers
    'chrome', 'firefox', 'msedge', 'safari', 'opera', 'brave',
    # Media
    'spotify', 'vlc', 'itunes', 'wmplayer',
    # Communication
    'discord', 'slack', 'zoom', 'teams', 'skype',
    # Utilities
    'taskmgr', 'services.msc', 'gpedit.msc', 'regedit', 'mspaint',
    # Linux/macOS equivalents
    'gedit', 'kate', 'nautilus', 'dolphin', 'finder', 'terminal', 'TextEdit',
    'Preview', 'System Preferences', 'Activity Monitor',
}

# Allowed directories for file operations
# NB : '~' (home entier) est volontairement absent — il autoriserait aussi
# ~/.ssh, ~/.aws, les profils navigateur, etc.
ALLOWED_DIRECTORIES = [
    '~/Documents',
    '~/Desktop',
    '~/Downloads',
    '~/Pictures',
    '~/Music',
    '~/Videos',
    '~/OneDrive',
]

class InputValidator:
    """Classe pour valider les entrées utilisateur"""

    def __init__(self):
        """Initialize validator with default settings"""
        self.allowed_commands = ALLOWED_COMMANDS
        self.allowed_directories = [os.path.expanduser(d) for d in ALLOWED_DIRECTORIES]

    @staticmethod
    def sanitize_string(value: str, max_length: int = 500) -> str:
        """Nettoie et valide une chaîne de caractères"""
        if not isinstance(value, str):
            raise ValidationError("La valeur doit être une chaîne de caractères")
        
        # Supprimer les espaces au début et à la fin
        value = value.strip()
        
        # Limiter la longueur
        if len(value) > max_length:
            raise ValidationError(f"La chaîne ne doit pas dépasser {max_length} caractères")
        
        # Supprimer les caractères de contrôle dangereux
        value = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', value)
        
        return value
    
    @staticmethod
    def validate_api_key(key: str) -> str:
        """Valide une clé API"""
        # Nettoyer la chaîne
        key = InputValidator.sanitize_string(key, max_length=200)
        
        # Vérifier le format (alphanumérique avec tirets et underscores)
        if not re.match(r'^[a-zA-Z0-9_\-\.]+$', key):
            raise ValidationError("Format de clé API invalide")
        
        # Vérifier la longueur minimale
        if len(key) < 10:
            raise ValidationError("La clé API est trop courte")
        
        return key
    
    @staticmethod
    def validate_command(command: str) -> str:
        """Valide une commande vocale"""
        command = InputValidator.sanitize_string(command, max_length=1000)

        # Supprimer les commandes potentiellement dangereuses. Les commandes ne passent
        # jamais par un shell (les processus reçoivent une liste d'arguments) : ces motifs
        # sont une défense de plus. Un « & » ou un « | » seul entre deux mots est du texte
        # courant (« R & Émilie », « x | y ») et n'est pas refusé.
        dangerous_patterns = [
            r';\s*\S',          # « ; » suivi d'un mot : deux commandes enchaînées
            r'>\s*/dev/null',
            r'&&',              # « && » et « || » : deux commandes enchaînées
            r'\|\|',
            r'wget\s+.*\|',
            r'\$\(',
            r'`.*`',
            r'&\s*rm\s+',       # « & rm », « | del »… : un connecteur suivi d'une commande
            r'&\s*del\s+',
            r'\|\s*rm\s+',
            r'\|\s*del\s+',
        ]

        for pattern in dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                raise ValidationError("Commande potentiellement dangereuse détectée")

        return command
    
    def validate_file_path(self, path: str) -> str:
        """Valide un chemin de fichier"""
        path = self.sanitize_string(path, max_length=500)

        # Empêcher les traversées de répertoire
        if '..' in path:
            raise ValidationError("Traversée de répertoire détectée")

        # Sur Linux/macOS, empêcher l'accès aux systèmes sensibles
        if path.startswith(('/etc', '/sys', '/proc', '/root', '/boot')):
            raise ValidationError("Chemin de fichier non autorisé")

        # Lettres (accents compris : « Été », « année »), chiffres, et les caractères d'un
        # chemin. Restent refusés : guillemets, parenthèses et autres caractères de shell,
        # qui permettraient d'injecter une commande si le chemin en compose une.
        if not re.match(r'^[~\w\-\./\\: ]+$', path):
            raise ValidationError("Caractères non autorisés dans le chemin")

        # Normaliser le chemin
        expanded_path = os.path.expanduser(path)
        # Un chemin relatif (« toto », « projets/site ») se comprend dans ~/Documents :
        # dans le dossier de l'assistant, il y était refusé, ou y créait les fichiers.
        if not os.path.isabs(expanded_path) and expanded_path == path.strip():
            expanded_path = os.path.join(os.path.expanduser("~/Documents"), expanded_path)
        normalized_path = os.path.normpath(expanded_path)
        abs_path = os.path.abspath(normalized_path)

        # Vérifier que le chemin est dans les répertoires autorisés
        if not self.is_path_allowed(abs_path):
            raise ValidationError("Chemin en dehors des répertoires autorisés")

        return abs_path

    def is_path_allowed(self, path: str) -> bool:
        """Vérifie si un chemin est dans les répertoires autorisés"""
        # realpath, pas abspath : un lien symbolique ou une jonction posé dans un dossier
        # autorisé est comparé par sa cible, qui peut être hors de la zone
        abs_path = os.path.realpath(path)

        def _contained_in(base, candidate):
            # commonpath + normcase : confinement réel, insensible à la casse
            # sous Windows (un simple startswith laisserait passer
            # ~/Documents-secret pour ~/Documents)
            base_norm = os.path.normcase(os.path.realpath(base))
            cand_norm = os.path.normcase(candidate)
            try:
                return os.path.commonpath((base_norm, cand_norm)) == base_norm
            except ValueError:
                return False  # lecteurs différents sous Windows

        for allowed_dir in self.allowed_directories:
            if _contained_in(allowed_dir, abs_path):
                return True

        # Autoriser aussi les fichiers temporaires
        temp_dirs = [
            os.path.expanduser('~/AppData/Local/Temp'),
            '/tmp',  # nosec B108
            '/var/tmp',  # nosec B108
        ]
        if any(_contained_in(t, abs_path) for t in temp_dirs):
            return True

        return False

    def extract_app_name(self, command: str) -> str:
        """Extrait le nom d'une application d'une commande"""
        # Patterns courants: "ouvre notepad", "lance chrome", etc.
        patterns = [
            r'(?:ouvre|lance|ouvir|démarrer|start|open)\s+([a-zA-Z0-9_\-\.]+)',
            r'(?:ouvre|lance)\s+(?:l\'application|l\'app)?\s*([a-zA-Z0-9_\-\.]+)',
        ]

        for pattern in patterns:
            match = re.search(pattern, command, re.IGNORECASE)
            if match:
                app_name = match.group(1).lower()
                # Vérifier si c'est dans la whitelist
                if app_name in self.allowed_commands:
                    return app_name

        return ""

    def is_command_safe(self, command: str) -> bool:
        """Vérifie si une commande est sûre à exécuter"""
        try:
            # D'abord valider la commande pour détecter les patterns dangereux
            validated_cmd = self.validate_command(command)

            # Vérifier s'il y a des opérateurs de chaînage de commandes
            # Ces opérateurs sont toujours dangereux dans notre contexte
            dangerous_operators = ['&&', '||', '|', ';', '`', '$(']
            for operator in dangerous_operators:
                if operator in command:
                    return False

            app_name = self.extract_app_name(command)

            # Si on trouve un nom d'application, vérifier la whitelist
            if app_name:
                return app_name in self.allowed_commands

            # Sinon, vérifier qu'il n'y a pas de commandes dangereuses
            return validated_cmd == command

        except ValidationError:
            return False
    
    @staticmethod
    def validate_stt_engine(engine: str) -> str:
        """Valide le choix du moteur STT"""
        valid_engines = ["speechrecognition", "nemo", "whisper", "vosk", "whisper_ct2"]
        
        engine = InputValidator.sanitize_string(engine, max_length=50).lower()
        
        if engine not in valid_engines:
            raise ValidationError(f"Moteur STT invalide. Choix possibles: {', '.join(valid_engines)}")
        
        return engine
    
    @staticmethod
    def validate_tts_engine(engine: str) -> str:
        """Valide le choix du moteur TTS"""
        valid_engines = ["pyttsx3", "gtts", "coqui", "piper"]
        
        engine = InputValidator.sanitize_string(engine, max_length=50).lower()
        
        if engine not in valid_engines:
            raise ValidationError(f"Moteur TTS invalide. Choix possibles: {', '.join(valid_engines)}")
        
        return engine
    
    @staticmethod
    def validate_alias(alias_data: Dict[str, str]) -> Dict[str, str]:
        """Valide les données d'un alias"""
        if not isinstance(alias_data, dict):
            raise ValidationError("Les données d'alias doivent être un dictionnaire")
        
        required_fields = ['alias', 'command']
        for field in required_fields:
            if field not in alias_data:
                raise ValidationError(f"Champ requis manquant: {field}")
        
        # Valider l'alias
        alias = InputValidator.sanitize_string(alias_data['alias'], max_length=100)
        if not re.match(r'^[a-zA-Z0-9_\- ]+$', alias):
            raise ValidationError("L'alias contient des caractères non autorisés")
        
        # Valider la commande
        command = InputValidator.validate_command(alias_data['command'])
        
        return {
            'alias': alias,
            'command': command,
            'description': InputValidator.sanitize_string(
                alias_data.get('description', ''), 
                max_length=500
            )
        }
    
    @staticmethod
    def validate_json_input(schema: Dict[str, Any]) -> callable:
        """Décorateur pour valider les entrées JSON selon un schéma"""
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                if not request.is_json:
                    return jsonify({'error': 'Content-Type doit être application/json'}), 400
                
                data = request.get_json()
                
                # Valider selon le schéma
                validated_data = {}
                for field, validator in schema.items():
                    if field not in data and validator.get('required', False):
                        return jsonify({'error': f'Champ requis manquant: {field}'}), 400
                    
                    if field in data:
                        try:
                            # Appliquer le validateur
                            if 'validator' in validator:
                                validated_data[field] = validator['validator'](data[field])
                            else:
                                validated_data[field] = data[field]
                        except ValidationError as e:
                            return jsonify({'error': f'Erreur de validation pour {field}: {str(e)}'}), 400
                
                # Passer les données validées à la fonction
                request.validated_data = validated_data
                return func(*args, **kwargs)
            
            return wrapper
        return decorator

# Validateurs pour les routes Flask
def validate_api_key_request():
    """Valide une requête de mise à jour de clé API"""
    return InputValidator.validate_json_input({
        'type': {
            'required': True,
            'validator': lambda x: InputValidator.sanitize_string(x, 20)
        },
        'key': {
            'required': True,
            'validator': InputValidator.validate_api_key
        }
    })

def validate_command_request():
    """Valide une requête de commande"""
    return InputValidator.validate_json_input({
        'command': {
            'required': True,
            'validator': InputValidator.validate_command
        }
    })

def validate_config_request():
    """Valide une requête de configuration"""
    return InputValidator.validate_json_input({
        'stt_engine': {
            'required': False,
            'validator': InputValidator.validate_stt_engine
        },
        'tts_engine': {
            'required': False,
            'validator': InputValidator.validate_tts_engine
        }
    })