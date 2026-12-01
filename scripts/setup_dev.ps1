# Script de configuration de l'environnement de développement pour Whisp Assistant (Windows)
# Usage: .\scripts\setup_dev.ps1   (depuis la racine du dépôt)
#
# La suite de tests est exécutée à la fin : un échec fait échouer le script.

$ErrorActionPreference = "Stop"

Write-Host "🚀 Configuration de l'environnement de développement Whisp Assistant..." -ForegroundColor Green

# Vérifier Python
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "❌ Python 3.10 à 3.14 est requis mais n'est pas installé." -ForegroundColor Red
    exit 1
}
$pythonVersion = python -c "import sys; print('.'.join(map(str, sys.version_info[:2])))"
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Python ne démarre pas." -ForegroundColor Red
    exit 1
}
Write-Host "✅ Python $pythonVersion détecté" -ForegroundColor Green

# Créer l'environnement virtuel
if (-not (Test-Path "venv")) {
    Write-Host "📦 Création de l'environnement virtuel..." -ForegroundColor Yellow
    python -m venv venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# Activer l'environnement virtuel
Write-Host "🔧 Activation de l'environnement virtuel..." -ForegroundColor Yellow
& venv\Scripts\Activate.ps1

# Mettre à jour pip
Write-Host "⬆️  Mise à jour de pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip setuptools wheel
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ La mise à jour de pip a échoué." -ForegroundColor Red
    exit $LASTEXITCODE
}

# Installer les dépendances
Write-Host "📚 Installation des dépendances..." -ForegroundColor Yellow
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ L'installation des dépendances de base a échoué." -ForegroundColor Red
    exit $LASTEXITCODE
}
python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ L'installation des dépendances de développement a échoué." -ForegroundColor Red
    exit $LASTEXITCODE
}

# Installer les hooks pre-commit, seulement si l'outil est présent : il n'est
# installé par aucune dépendance, et un environnement vierge n'en a pas.
if (Get-Command pre-commit -ErrorAction SilentlyContinue) {
    Write-Host "🔗 Installation des hooks pre-commit (.pre-commit-config.yaml)..." -ForegroundColor Yellow
    pre-commit install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "ℹ️  pre-commit n'est pas installé : les hooks ne sont pas activés." -ForegroundColor Yellow
    Write-Host "   Pour les activer : pip install pre-commit ; pre-commit install"
}

# Créer le fichier de configuration s'il n'existe pas (facultatif : les clés API
# se saisissent dans l'interface web, jamais dans un fichier api_keys.json).
if (-not (Test-Path "config.env") -and -not (Test-Path ".env")) {
    Write-Host "📝 Création du fichier config.env..." -ForegroundColor Yellow
    Copy-Item config.example.env config.env
    Write-Host "✅ Fichier config.env créé. Adaptez-le selon vos besoins." -ForegroundColor Green
}

# Vérifier l'installation. Aucun module de Whisp n'est importé : importer la
# reconnaissance vocale ouvre la base et écrit dans ~/.whisp. On regarde
# seulement si les paquets sont là.
Write-Host "🧪 Vérification de l'installation..." -ForegroundColor Yellow
python -I -c @"
import importlib.util, sys
attendus = ('vosk', 'sounddevice', 'numpy', 'piper', 'edge_tts', 'pyttsx3', 'gtts',
            'soundfile', 'flask', 'requests', 'cryptography', 'pyautogui', 'keyboard')
manquants = [m for m in attendus if importlib.util.find_spec(m) is None]
if manquants:
    sys.exit('Modules manquants : ' + ', '.join(manquants))
print('Dépendances principales présentes')
"@
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Des modules manquent : voir la liste ci-dessus." -ForegroundColor Red
    exit $LASTEXITCODE
}
Write-Host "✅ Dépendances principales présentes" -ForegroundColor Green

# Les tests s'isolent eux-mêmes (données et dossier personnel redirigés vers un
# dossier temporaire, aucune action sur le poste) : ils peuvent tourner ici.
# Un échec doit ressortir.
Write-Host "🧪 Exécution de la suite de tests..." -ForegroundColor Yellow
python -m pytest tests/ -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Des tests ont échoué. L'environnement n'est pas prêt : voir le détail ci-dessus." -ForegroundColor Red
    exit $LASTEXITCODE
}
Write-Host "✅ La suite de tests passe." -ForegroundColor Green

Write-Host "" -ForegroundColor White
Write-Host "🎉 Configuration terminée !" -ForegroundColor Green
Write-Host "" -ForegroundColor White
Write-Host "Prochaines étapes :" -ForegroundColor Cyan
Write-Host "1. Activez l'environnement : venv\Scripts\Activate.ps1" -ForegroundColor White
Write-Host "2. Installez le modèle vocal (recommandé) : python install_vosk_model.py" -ForegroundColor White
Write-Host "3. Lancez l'assistant : python main.py" -ForegroundColor White
Write-Host "   Les clés API (facultatives) se saisissent dans la page Configuration de l'interface." -ForegroundColor White
Write-Host "" -ForegroundColor White
Write-Host "Documentation : docs\ et README.md" -ForegroundColor Cyan
Write-Host "Support : https://github.com/duan78/whisp/issues" -ForegroundColor Cyan
