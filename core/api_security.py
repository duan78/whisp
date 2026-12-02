"""
Module de sécurité pour la gestion des clés API

Les clés API sont chiffrées (Fernet) dans ~/.whisp/secure/api_keys.enc. La clé qui les
déchiffre vit dans ~/.whisp/secure/.key et n'y est jamais stockée en clair : sous Windows,
elle est scellée par DPAPI pour le compte de l'utilisateur (copiée ailleurs, elle est
illisible) ; ailleurs, elle est protégée par les droits du fichier (lecture par le
propriétaire seul).
"""

import os
import sys
import json
import ctypes
import ctypes.wintypes
from pathlib import Path

from cryptography.fernet import Fernet

# En-tête du fichier .key : clé scellée (DPAPI) ou clé claire (autres systèmes)
_MAGIE_SCELLEE = b"WHISPKEY1\n"
_MAGIE_CLAIRE = b"WHISPKEY0\n"


class _BLOB(ctypes.Structure):
    _fields_ = [("taille", ctypes.wintypes.DWORD), ("donnees", ctypes.POINTER(ctypes.c_char))]


def _dpapi(donnees: bytes, proteger: bool) -> bytes:
    """Scelle ou déscelle des octets avec DPAPI, pour l'utilisateur Windows en cours."""
    crypt32, kernel32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_BLOB), ctypes.c_wchar_p, ctypes.POINTER(_BLOB),
                                         ctypes.c_void_p, ctypes.c_void_p, ctypes.wintypes.DWORD, ctypes.POINTER(_BLOB)]
    crypt32.CryptUnprotectData.argtypes = crypt32.CryptProtectData.argtypes
    crypt32.CryptProtectData.restype = crypt32.CryptUnprotectData.restype = ctypes.wintypes.BOOL
    kernel32.LocalFree.argtypes, kernel32.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p

    tampon = ctypes.create_string_buffer(donnees, len(donnees))
    entree = _BLOB(len(donnees), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char)))
    sortie = _BLOB()
    sceller = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
    if not sceller(ctypes.byref(entree), None, None, None, None, 0, ctypes.byref(sortie)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(sortie.donnees, sortie.taille)
    finally:
        kernel32.LocalFree(sortie.donnees)


def _scellement_disponible():
    return sys.platform == "win32"


def _sceller(cle: bytes) -> bytes:
    if _scellement_disponible():
        return _MAGIE_SCELLEE + _dpapi(cle, proteger=True)
    return _MAGIE_CLAIRE + cle


def _desceller(contenu: bytes) -> bytes:
    if contenu.startswith(_MAGIE_SCELLEE):
        return _dpapi(contenu[len(_MAGIE_SCELLEE):], proteger=False)
    if contenu.startswith(_MAGIE_CLAIRE):
        return contenu[len(_MAGIE_CLAIRE):]
    return contenu       # ancienne forme : la clé en clair


def _ecrire_cle(chemin: Path, contenu: bytes):
    """Écrit la clé scellée, lisible par le propriétaire seul."""
    with open(chemin, "wb") as f:
        f.write(contenu)
    os.chmod(chemin, 0o600)


class APIKeyManager:
    """Gestionnaire sécurisé pour les clés API"""

    def __init__(self, dossier=None):
        self.config_dir = Path(dossier) if dossier else Path.home() / ".whisp" / "secure"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.key_file = self.config_dir / "api_keys.enc"
        self.master_key = self._get_or_create_master_key()
        self.cipher = Fernet(self.master_key)

    def _get_or_create_master_key(self):
        """Clé de chiffrement des clés API, lue depuis .key (resscelée si elle y était en
        clair) ou créée. Une clé illisible — profil copié depuis un autre compte — est
        remplacée : les clés API enregistrées devront alors être saisies à nouveau."""
        chemin_cle = self.config_dir / ".key"
        if chemin_cle.exists():
            with open(chemin_cle, "rb") as f:
                contenu = f.read()
            try:
                cle = _desceller(contenu)
                if not contenu.startswith((_MAGIE_SCELLEE, _MAGIE_CLAIRE)):
                    _ecrire_cle(chemin_cle, _sceller(cle))
                return cle
            except Exception as e:
                print(f"Clé de chiffrement des clés API illisible ({e}) : une nouvelle clé est créée ; "
                      "les clés API enregistrées devront être saisies à nouveau.")

        cle = Fernet.generate_key()
        _ecrire_cle(chemin_cle, _sceller(cle))
        return cle

    def store_api_key(self, service: str, api_key: str):
        """Stocke une clé API de manière sécurisée"""
        # Charger les clés existantes
        keys = self._load_keys()

        # Ajouter/mettre à jour la clé
        keys[service] = api_key

        # Chiffrer et sauvegarder
        encrypted_data = self.cipher.encrypt(json.dumps(keys).encode())
        with open(self.key_file, 'wb') as f:
            f.write(encrypted_data)

        # Protéger le fichier
        os.chmod(self.key_file, 0o600)

    def get_api_key(self, service: str) -> str:
        """Récupère une clé API de manière sécurisée"""
        # D'abord vérifier les variables d'environnement
        env_var_name = f"{service.upper()}_API_KEY"
        env_key = os.environ.get(env_var_name)
        if env_key:
            return env_key

        # Sinon, charger depuis le stockage sécurisé
        keys = self._load_keys()
        return keys.get(service, "")

    def _load_keys(self) -> dict:
        """Charge les clés depuis le fichier chiffré"""
        if not self.key_file.exists():
            return {}

        try:
            with open(self.key_file, 'rb') as f:
                encrypted_data = f.read()

            decrypted_data = self.cipher.decrypt(encrypted_data)
            return json.loads(decrypted_data.decode())
        except Exception:
            return {}

    def remove_api_key(self, service: str):
        """Supprime une clé API"""
        keys = self._load_keys()
        if service in keys:
            del keys[service]

            if keys:
                # Sauvegarder les clés restantes
                encrypted_data = self.cipher.encrypt(json.dumps(keys).encode())
                with open(self.key_file, 'wb') as f:
                    f.write(encrypted_data)
            else:
                # Supprimer le fichier s'il n'y a plus de clés
                self.key_file.unlink(missing_ok=True)

    def migrate_from_plaintext(self, plaintext_file: str):
        """Migre les clés depuis un fichier en clair"""
        if not os.path.exists(plaintext_file):
            return False

        try:
            with open(plaintext_file, 'r') as f:
                keys = json.load(f)

            # Stocker chaque clé de manière sécurisée
            for service, api_key in keys.items():
                if api_key:
                    self.store_api_key(service, api_key)

            # Supprimer le fichier en clair après migration
            os.remove(plaintext_file)
            print(f"Migration réussie: {plaintext_file} -> stockage sécurisé")
            return True

        except Exception as e:
            print(f"Erreur lors de la migration: {e}")
            return False

# Instance globale du gestionnaire
api_key_manager = APIKeyManager()

def get_secure_api_key(service: str) -> str:
    """Interface simple pour obtenir une clé API"""
    return api_key_manager.get_api_key(service)

def set_secure_api_key(service: str, api_key: str):
    """Interface simple pour définir une clé API"""
    api_key_manager.store_api_key(service, api_key)

def remove_secure_api_key(service: str):
    """Interface simple pour supprimer une clé API"""
    api_key_manager.remove_api_key(service)

def migrate_api_keys():
    """Migre les clés API depuis l'ancien système"""
    # Le repli plaintext (set_mistral_api_key.py) écrit api_keys.json à la
    # racine du projet ; l'ancien emplacement core/ est aussi vérifié.
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(project_root, "api_keys.json"),
        os.path.join(os.path.dirname(__file__), "api_keys.json"),
    ]
    for old_api_keys_file in candidates:
        if os.path.exists(old_api_keys_file):
            api_key_manager.migrate_from_plaintext(old_api_keys_file)
