"""
Script d'installation de ffmpeg pour l'assistant vocal Whisp
"""

import os
import platform
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

from core.archives import extraire_archive, ArchiveRefusee

def get_ffmpeg_url():
    """Retourne l'URL de téléchargement de ffmpeg en fonction du système d'exploitation"""
    system = platform.system()
    if system == "Windows":
        return "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    elif system == "Darwin":  # macOS
        return "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip"
    else:  # Linux
        return None  # Installation via le gestionnaire de paquets

def instructions_path(dest_dir):
    """Ce qu'il reste à faire une fois les exécutables copiés : ajouter leur dossier au
    PATH utilisateur. Le script ne le modifie jamais — setx, appelé sans shell, y
    inscrivait la chaîne « %PATH% » à la place du PATH."""
    return (
        "Pour que ffmpeg soit trouvé, ajoutez ce dossier au PATH utilisateur,\n"
        "puis rouvrez un terminal :\n"
        f"    {dest_dir}\n"
        "  Paramètres > Système > Informations système > Paramètres avancés du système\n"
        "  > Variables d'environnement > Path (utilisateur) > Nouveau\n"
        "ou, dans PowerShell :\n"
        f'    [Environment]::SetEnvironmentVariable("Path", '
        f'[Environment]::GetEnvironmentVariable("Path", "User") + ";{dest_dir}", "User")'
    )

def install_ffmpeg_windows(download_url):
    """Installe ffmpeg sur Windows"""
    print("Téléchargement de ffmpeg...")
    
    # Dossier temporaire créé pour l'occasion et retiré quoi qu'il arrive : c'était
    # ~/ffmpeg_temp, un dossier fixe du domicile, que shutil.rmtree vidait entièrement
    temp_dir = tempfile.mkdtemp(prefix="whisp_ffmpeg_")
    
    # Créer le dossier de destination
    dest_dir = os.path.join(os.path.expanduser("~"), "ffmpeg", "bin")
    
    try:
        # Télécharger le fichier zip
        zip_path = os.path.join(temp_dir, "ffmpeg.zip")
        urllib.request.urlretrieve(download_url, zip_path)  # nosec B310
        
        print("Extraction des fichiers...")
        try:
            extraire_archive(zip_path, temp_dir)
        except (ArchiveRefusee, zipfile.BadZipFile) as e:
            print(f"Archive ffmpeg inutilisable : {e}")
            return False
        
        # Trouver le dossier bin contenant les exécutables
        bin_dir = None
        for root, dirs, files in os.walk(temp_dir):
            if "ffmpeg.exe" in files:
                bin_dir = root
                break
        
        if not bin_dir:
            print("Impossible de trouver ffmpeg.exe dans l'archive téléchargée.")
            return False
        
        os.makedirs(dest_dir, exist_ok=True)
        
        # Copier les fichiers exécutables
        for file in ["ffmpeg.exe", "ffplay.exe", "ffprobe.exe"]:
            if os.path.exists(os.path.join(bin_dir, file)):
                shutil.copy2(os.path.join(bin_dir, file), os.path.join(dest_dir, file))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    
    print(instructions_path(dest_dir))
    
    print("ffmpeg a été installé avec succès!")
    return True

def install_ffmpeg_macos():
    """Installe ffmpeg sur macOS avec Homebrew, qui doit déjà être installé. Le script
    d'installation de Homebrew, téléchargé et exécuté en une commande, n'est plus lancé."""
    try:
        subprocess.run(["brew", "--version"], check=True, stdout=subprocess.PIPE,
                       stdin=subprocess.DEVNULL, timeout=60)
    except (subprocess.SubprocessError, OSError):
        print("Homebrew n'est pas installé. Installez-le en suivant https://brew.sh,")
        print("puis exécutez : brew install ffmpeg")
        return False
    
    try:
        # Installer ffmpeg via Homebrew
        print("Installation de ffmpeg via Homebrew...")
        subprocess.run(["brew", "install", "ffmpeg"], check=True, stdin=subprocess.DEVNULL)
        
        print("ffmpeg a été installé avec succès!")
        return True
    except (subprocess.SubprocessError, OSError) as e:
        print(f"Erreur lors de l'installation: {e}")
        return False

def install_ffmpeg_linux():
    """Installe ffmpeg sur Linux"""
    try:
        # Détecter la distribution
        if os.path.exists("/etc/debian_version"):
            # Debian/Ubuntu
            print("Installation de ffmpeg via apt...")
            subprocess.run(["sudo", "apt", "update"], check=True)
            subprocess.run(["sudo", "apt", "install", "-y", "ffmpeg"], check=True)
        elif os.path.exists("/etc/fedora-release"):
            # Fedora
            print("Installation de ffmpeg via dnf...")
            subprocess.run(["sudo", "dnf", "install", "-y", "ffmpeg"], check=True)
        elif os.path.exists("/etc/arch-release"):
            # Arch Linux
            print("Installation de ffmpeg via pacman...")
            subprocess.run(["sudo", "pacman", "-S", "--noconfirm", "ffmpeg"], check=True)
        else:
            print("Distribution Linux non reconnue. Veuillez installer ffmpeg manuellement.")
            return False
        
        print("ffmpeg a été installé avec succès!")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Erreur lors de l'installation: {e}")
        return False

def main():
    """Fonction principale"""
    print("=== Installation de ffmpeg pour Whisp Assistant ===")
    
    system = platform.system()
    
    # Vérifier si ffmpeg est déjà installé
    try:
        subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        print("ffmpeg est déjà installé sur votre système.")
        return
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("ffmpeg n'est pas installé ou n'est pas dans le PATH.")
    
    if system == "Windows":
        url = get_ffmpeg_url()
        if url:
            install_ffmpeg_windows(url)
        else:
            print("Impossible de déterminer l'URL de téléchargement pour votre système.")
    elif system == "Darwin":  # macOS
        install_ffmpeg_macos()
    elif system == "Linux":
        install_ffmpeg_linux()
    else:
        print(f"Système d'exploitation non pris en charge: {system}")
        print("Veuillez installer ffmpeg manuellement.")

if __name__ == "__main__":
    main()
