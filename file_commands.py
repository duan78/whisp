"""
Module de gestion des fichiers pour l'assistant Whisp
"""

import os
import shutil
import sys
import unicodedata
import re
import glob
import datetime
import zipfile
import pyautogui
import pyperclip
import subprocess
from input_validation import InputValidator, ValidationError
from core.archives import ArchiveRefusee, extraire_archive

validator = InputValidator()

# Dossiers personnels désignés par leur seul nom (« ouvre le dossier documents ») ; clés sans accents
DOSSIERS_PERSONNELS = {
    "documents": "~/Documents", "bureau": "~/Desktop", "desktop": "~/Desktop",
    "telechargements": "~/Downloads", "downloads": "~/Downloads",
    "images": "~/Pictures", "photos": "~/Pictures", "musique": "~/Music",
    "videos": "~/Videos", "onedrive": "~/OneDrive",
}

# Types de fichier dont l'ouverture lance un programme ou exécute un script : ils
# demandent à être confirmés, comme la suppression d'un dossier plein
EXTENSIONS_A_CONFIRMER = {
    ".exe", ".bat", ".cmd", ".msi", ".com", ".scr", ".vbs", ".vbe", ".js", ".jse", ".wsf",
    ".ps1", ".lnk", ".url", ".hta", ".reg", ".msix", ".appx", ".jar", ".py",
}


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def ouvrir_chemin(chemin):
    """Ouvre un fichier ou un dossier avec l'application par défaut du système."""
    if hasattr(os, "startfile"):
        os.startfile(chemin)  # nosec B606 (pas d'interpréteur de commande sous Windows)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", chemin], shell=False)


def _est_dossier_racine(chemin, racines):
    """Vrai si le chemin est un des dossiers autorisés lui-même (Documents, Bureau…)."""
    chemin = os.path.normcase(os.path.realpath(chemin))
    return any(chemin == os.path.normcase(os.path.realpath(racine)) for racine in racines)


def _est_confirmation(texte, action):
    """Vrai si la phrase est la confirmation demandée (« confirme la suppression de X »,
    « confirme l'ouverture de X ») : « confirme » précède l'action. Le mot « confirme »
    dans un nom (« supprime le fichier à confirmer.txt ») ne confirme rien."""
    return re.search(rf"confirm\w*\s+(?:l[ae]?\s+|l['’])?{action}\b", texte) is not None


# « confirme l'ouverture de X » (confirme, confirmé…), apostrophe droite ou typographique
_CONFIRMATION_OUVERTURE = re.compile(r"confirm\w*\s+l['’]ouverture")

def executer_commande_fichier(texte):
    """Exécute des commandes de gestion de fichiers"""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        return f"Erreur de validation: {str(e)}"

    texte = texte.lower()

    # ===== CRÉATION DE FICHIERS ET DOSSIERS =====
    if "crée un dossier" in texte or "nouveau dossier" in texte:
        # Extraire le nom du dossier
        match = re.search(r"dossier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            folder_name = match.group(1).strip()
            try:
                # Valider et sécuriser le chemin
                safe_path = validator.validate_file_path(folder_name)
                # Créer le dossier dans un répertoire autorisé
                os.makedirs(safe_path, exist_ok=True)
                return f"Dossier '{safe_path}' créé"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur lors de la création du dossier: {str(e)}"
        else:
            return "Nom de dossier non spécifié"

    elif any(cmd in texte for cmd in ["crée un fichier", "nouveau fichier"]):
        # Extraire le nom du fichier
        match = re.search(r"(?:fichier texte|fichier|texte)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            file_name = match.group(1).strip()
            if not file_name.endswith('.txt'):
                file_name += '.txt'

            try:
                # Valider et sécuriser le chemin
                safe_path = validator.validate_file_path(file_name)
                # Créer le fichier dans un répertoire autorisé. Le mode « x » refuse un
                # fichier existant, que le mode « w » tronquait sans rien dire.
                with open(safe_path, 'x', encoding='utf-8') as f:
                    f.write("")
                return f"Fichier texte '{safe_path}' créé"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except FileExistsError:
                return (f"Le fichier « {safe_path} » existe déjà et n'a pas été modifié. "
                        f"Dites « ouvre le fichier {file_name} » pour l'ouvrir")
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur lors de la création du fichier: {str(e)}"
        else:
            return "Nom de fichier non spécifié"
    
    # Duplicate section removed - was causing issues
    
    # ===== OPÉRATIONS SUR LES FICHIERS =====
    elif "copie le fichier" in texte:
        # Extraire le nom du fichier source et destination
        match_source = re.search(r"fichier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s+vers|\s+dans)", texte)
        match_dest = re.search(r"(?:vers|dans)\s+(?:le dossier|le fichier)?\s*[:\"]?(.+?)[\"]?$", texte)

        if match_source and match_dest:
            source = match_source.group(1).strip()
            destination = match_dest.group(1).strip()

            try:
                # Valider et sécuriser les chemins
                safe_source = validator.validate_file_path(source)
                safe_dest = validator.validate_file_path(destination)

                # Copier le fichier avec les chemins sécurisés
                shutil.copy2(safe_source, safe_dest)
                return f"Fichier copié de '{safe_source}' vers '{safe_dest}'"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Source ou destination non spécifiée"
    
    elif "déplace le fichier" in texte:
        # Extraire le nom du fichier source et destination
        match_source = re.search(r"fichier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s+vers|\s+dans)", texte)
        match_dest = re.search(r"(?:vers|dans)\s+(?:le dossier|le fichier)?\s*[:\"]?(.+?)[\"]?$", texte)

        if match_source and match_dest:
            source = match_source.group(1).strip()
            destination = match_dest.group(1).strip()

            try:
                # Valider et sécuriser les chemins
                safe_source = validator.validate_file_path(source)
                safe_dest = validator.validate_file_path(destination)

                # Déplacer le fichier avec les chemins sécurisés
                shutil.move(safe_source, safe_dest)
                return f"Fichier déplacé de '{safe_source}' vers '{safe_dest}'"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Source ou destination non spécifiée"
    
    elif "renomme le fichier" in texte:
        # Extraire le nom du fichier source et nouveau nom
        match_source = re.search(r"fichier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s+en)", texte)
        match_new = re.search(r"en\s+[:\"]?(.+?)[\"]?$", texte)

        if match_source and match_new:
            source = match_source.group(1).strip()
            new_name = match_new.group(1).strip()

            try:
                # Valider et sécuriser les chemins
                safe_source = validator.validate_file_path(source)
                safe_dest = validator.validate_file_path(new_name)

                # Renommer le fichier avec les chemins sécurisés
                os.rename(safe_source, safe_dest)
                return f"Fichier renommé de '{safe_source}' en '{safe_dest}'"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Source ou nouveau nom non spécifié"
    
    elif "supprime le fichier" in texte or "suppression du fichier" in texte:
        # Extraire le nom du fichier
        match = re.search(r"fichier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            file_name = match.group(1).strip()

            try:
                # Valider et sécuriser le chemin
                safe_path = validator.validate_file_path(file_name)

                # Supprimer le fichier avec le chemin sécurisé. La suppression est
                # définitive : comme celle d'un dossier plein, elle demande à être confirmée.
                if not os.path.exists(safe_path):
                    return f"Le fichier « {safe_path} » n'existe pas"
                if os.path.isdir(safe_path):
                    return f"« {safe_path} » est un dossier : dites « supprime le dossier {file_name} »"
                if not _est_confirmation(texte, "suppression"):
                    return (f"Le fichier « {safe_path} » va être supprimé définitivement. "
                            f"Dites « confirme la suppression du fichier {file_name} » pour le supprimer.")
                os.remove(safe_path)
                return f"Fichier '{safe_path}' supprimé"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de fichier non spécifié"
    
    elif "supprime le dossier" in texte or "suppression du dossier" in texte:
        # Extraire le nom du dossier
        match = re.search(r"dossier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            folder_name = match.group(1).strip()

            try:
                # Valider et sécuriser le chemin
                safe_path = validator.validate_file_path(folder_name)

                # Supprimer le dossier avec le chemin sécurisé. Un dossier qui contient
                # quelque chose demande à être confirmé ; un dossier principal (Documents,
                # Bureau…) n'est jamais supprimé par la voix.
                if not os.path.isdir(safe_path):
                    return f"Le dossier « {safe_path} » n'existe pas"
                if _est_dossier_racine(safe_path, validator.allowed_directories):
                    return f"« {safe_path} » est un de vos dossiers principaux : il ne peut pas être supprimé par la voix"
                contenu = os.listdir(safe_path)
                if contenu and not _est_confirmation(texte, "suppression"):
                    return (f"Le dossier « {safe_path} » contient {len(contenu)} élément{'s' if len(contenu) > 1 else ''}. "
                            f"Dites « confirme la suppression du dossier {folder_name} » pour le supprimer.")
                shutil.rmtree(safe_path)
                return f"Dossier '{safe_path}' supprimé"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de dossier non spécifié"
    
    # ===== COMPRESSION ET DÉCOMPRESSION =====
    elif "compresse le dossier" in texte or "zip le dossier" in texte:
        # Extraire le nom du dossier
        match = re.search(r"dossier\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            folder_name = match.group(1).strip()
            zip_name = folder_name + ".zip"

            try:
                # Valider et sécuriser les chemins
                safe_folder = validator.validate_file_path(folder_name)
                safe_zip = validator.validate_file_path(zip_name)

                # Compresser le dossier avec les chemins sécurisés
                with zipfile.ZipFile(safe_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
                    for root, dirs, files in os.walk(safe_folder):
                        for file in files:
                            file_path = os.path.join(root, file)
                            zipf.write(file_path, os.path.relpath(file_path, safe_folder))

                return f"Dossier '{safe_folder}' compressé en '{safe_zip}'"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de dossier non spécifié"
    
    elif "décompresse le fichier" in texte or "extrait le zip" in texte:
        # Extraire le nom du fichier
        match = re.search(r"(?:fichier|zip)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            file_name = match.group(1).strip()
            if not file_name.endswith('.zip'):
                file_name += '.zip'

            extract_dir = os.path.splitext(file_name)[0]

            try:
                # Valider et sécuriser les chemins
                safe_file = validator.validate_file_path(file_name)
                safe_extract_dir = validator.validate_file_path(extract_dir)

                # Décompresser le fichier avec les chemins sécurisés. Toute entrée de
                # l'archive qui s'écrirait hors du dossier cible est refusée.
                extraire_archive(safe_file, safe_extract_dir)

                return f"Fichier '{safe_file}' décompressé dans '{safe_extract_dir}'"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except ArchiveRefusee as e:
                return f"Archive non extraite : {e}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de fichier non spécifié"
    
    # ===== OUVERTURE DE DOSSIERS =====
    elif "ouvre le dossier" in texte or "ouvre le répertoire" in texte:
        # Extraire le nom du dossier
        match = re.search(r"(?:dossier|r[ée]pertoire)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            folder_name = match.group(1).strip()

            try:
                # « documents », « bureau », « téléchargements »… : les dossiers personnels
                cible = _sans_accents(folder_name.lower()).strip()
                if cible in DOSSIERS_PERSONNELS:
                    safe_path = os.path.expanduser(DOSSIERS_PERSONNELS[cible])
                else:
                    safe_path = validator.validate_file_path(folder_name)

                if not os.path.isdir(safe_path):
                    return (f"Le dossier « {safe_path} » n'existe pas. "
                            f"Dites « crée un dossier {folder_name} » pour le créer")
                ouvrir_chemin(safe_path)
                return f"Dossier « {safe_path} » ouvert"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except (PermissionError, OSError) as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de dossier non spécifié"

    # ===== OUVERTURE DE FICHIERS =====
    elif "ouvre le fichier" in texte or _CONFIRMATION_OUVERTURE.search(texte):
        # Extraire le nom du fichier (« ouvre le fichier X », « confirme l'ouverture de X »)
        match = re.search(r"(?:fichier\s+(?:nommé|appelé)?|ouverture\s+de\s+(?:(?:le|du)\s+)?(?:fichier\s+)?"
                          r"(?:nommé|appelé)?)\s*[:\"]?(.+?)[\"]?$", texte)
        if match:
            file_name = match.group(1).strip()

            try:
                # Valider et sécuriser le chemin
                safe_path = validator.validate_file_path(file_name)

                # Un programme ou un script lance du code dès qu'il s'ouvre : comme la
                # suppression d'un dossier plein, cette ouverture demande à être confirmée.
                if (os.path.splitext(safe_path)[1].lower() in EXTENSIONS_A_CONFIRMER
                        and not _est_confirmation(texte, "ouverture")):
                    return (f"« {file_name} » est un programme ou un script : son ouverture demande une "
                            f"confirmation. Dites « confirme l'ouverture de {file_name} » pour l'ouvrir.")

                # Ouvrir le fichier avec le chemin sécurisé
                ouvrir_chemin(safe_path)
                return f"Fichier '{safe_path}' ouvert"
            except ValidationError as e:
                return f"Chemin non autorisé: {str(e)}"
            except PermissionError:
                return f"Permission refusée pour cette opération"
            except OSError as e:
                return f"Erreur: {str(e)}"
        else:
            return "Nom de fichier non spécifié"
    
    # ===== LISTE DES FICHIERS =====
    elif "liste les fichiers" in texte or "affiche les fichiers" in texte:
        # Extraire le dossier si spécifié
        match = re.search(r"(?:dans le dossier|du dossier)\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?$", texte)
        folder = "."  # Dossier courant par défaut
        if match:
            folder = match.group(1).strip()

        try:
            # Valider et sécuriser le chemin
            safe_folder = validator.validate_file_path(folder)

            # Lister les fichiers avec le chemin sécurisé
            files = os.listdir(safe_folder)
            if not files:
                return f"Aucun fichier dans le dossier '{safe_folder}'"

            return f"Fichiers dans '{safe_folder}':\n" + "\n".join(files)
        except ValidationError as e:
            return f"Chemin non autorisé: {str(e)}"
        except PermissionError:
            return f"Permission refusée pour cette opération"
        except OSError as e:
            return f"Erreur: {str(e)}"
    
    return None  # Commande non reconnue
