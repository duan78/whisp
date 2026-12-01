#!/bin/bash

# Script de configuration de l'environnement de développement pour Whisp Assistant
# Usage: bash scripts/setup_dev.sh   (depuis n'importe quel dossier)
#
# La suite de tests est exécutée à la fin : un échec fait échouer le script.

set -e

# Toujours depuis la racine du dépôt
cd "$(dirname "$0")/.."

echo "🚀 Configuration de l'environnement de développement Whisp Assistant..."

# Vérifier Python
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
    if command -v python3 &> /dev/null; then
        PYTHON=python3
    elif command -v python &> /dev/null; then
        PYTHON=python
    else
        echo "❌ Python 3.10 à 3.14 est requis mais n'est pas installé."
        exit 1
    fi
fi

PYTHON_VERSION=$("$PYTHON" -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
echo "✅ Python $PYTHON_VERSION détecté"

# Créer l'environnement virtuel
if [ ! -d "venv" ]; then
    echo "📦 Création de l'environnement virtuel..."
    "$PYTHON" -m venv venv
fi

# Activer l'environnement virtuel
echo "🔧 Activation de l'environnement virtuel..."
# shellcheck disable=SC1091
source venv/bin/activate

# Mettre à jour pip
echo "⬆️  Mise à jour de pip..."
python -m pip install --upgrade pip setuptools wheel

# Installer les dépendances
echo "📚 Installation des dépendances..."
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt

# Installer les hooks pre-commit, seulement si l'outil est présent : il n'est
# installé par aucune dépendance, et un environnement vierge n'en a pas.
if command -v pre-commit &> /dev/null; then
    echo "🔗 Installation des hooks pre-commit (.pre-commit-config.yaml)..."
    pre-commit install
else
    echo "ℹ️  pre-commit n'est pas installé : les hooks ne sont pas activés."
    echo "   Pour les activer : pip install pre-commit && pre-commit install"
fi

# Créer le fichier de configuration s'il n'existe pas (facultatif : les clés API
# se saisissent dans l'interface web, jamais dans un fichier api_keys.json).
if [ ! -f "config.env" ] && [ ! -f ".env" ]; then
    echo "📝 Création du fichier config.env..."
    cp config.example.env config.env
    echo "✅ Fichier config.env créé. Adaptez-le selon vos besoins."
fi

# Vérifier l'installation. Aucun module de Whisp n'est importé : importer la
# reconnaissance vocale ouvre la base et écrit dans ~/.whisp. On regarde
# seulement si les paquets sont là.
echo "🧪 Vérification de l'installation..."
python -I -c "
import importlib.util, sys
attendus = ('vosk', 'sounddevice', 'numpy', 'piper', 'edge_tts', 'pyttsx3', 'gtts',
            'soundfile', 'flask', 'requests', 'cryptography', 'pyautogui', 'keyboard')
manquants = [m for m in attendus if importlib.util.find_spec(m) is None]
if manquants:
    sys.exit('❌ Modules manquants : ' + ', '.join(manquants))
print('✅ Dépendances principales présentes')
"

# Les tests s'isolent eux-mêmes (données et dossier personnel redirigés vers un
# dossier temporaire, aucune action sur le poste) : ils peuvent tourner ici.
# Un échec doit ressortir.
echo "🧪 Exécution de la suite de tests..."
if ! python -m pytest tests/ -q; then
    echo "❌ Des tests ont échoué. L'environnement n'est pas prêt : voir le détail ci-dessus."
    exit 1
fi

echo ""
echo "🎉 Configuration terminée !"
echo ""
echo "Prochaines étapes :"
echo "1. Activez l'environnement : source venv/bin/activate"
echo "2. Installez le modèle vocal (recommandé) : python install_vosk_model.py"
echo "3. Lancez l'assistant : python main.py"
echo "   Les clés API (facultatives) se saisissent dans la page Configuration de l'interface."
echo ""
echo "Documentation: docs/ et README.md"
echo "Support: https://github.com/duan78/whisp/issues"
