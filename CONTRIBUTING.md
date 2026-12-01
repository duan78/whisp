# Contribuer à Whisp Assistant

Merci de votre intérêt pour contribuer à Whisp Assistant ! Ce guide vous aidera à démarrer.

## 🤝 Comment Contribuer

### 1. Fork le Projet

1. Allez sur <https://github.com/duan78/whisp>
2. Cliquez sur le bouton "Fork" en haut à droite
3. Clonez votre fork localement :

```bash
git clone https://github.com/<votre-compte>/whisp.git
cd whisp
git remote add upstream https://github.com/duan78/whisp.git
```

### 2. Configurer votre Environnement

```bash
# Créer un environnement virtuel
python -m venv venv

# Activer l'environnement
# Windows
venv\Scripts\activate
# macOS/Linux
source venv/bin/activate

# Installer les dépendances
pip install -r requirements.txt

# Installer les dépendances de développement
pip install -r requirements-dev.txt
```

Tout se fait aussi en une commande : `bash scripts/setup_dev.sh` (Linux, macOS) ou
`.\scripts\setup_dev.ps1` (Windows). Le script installe les dépendances, vérifie qu'elles
sont importables, exécute la suite de tests — un échec le fait échouer — et installe les
hooks `pre-commit` si l'outil est présent.

### 3. Créer une Branche

```bash
# Mettre à jour la branche master
git checkout master
git pull upstream master

# Créer votre branche de fonctionnalité
git checkout -b feature/nom-de-la-fonctionnalite
```

La branche principale du dépôt est **`master`**.

## 📝 Types de Contributions

### 🐛 Rapports de Bugs

Avant de rapporter un bug :

1. [Vérifiez si le bug existe déjà](https://github.com/duan78/whisp/issues)
2. Assurez-vous d'utiliser la dernière version
3. Essayez de reproduire le bug dans un environnement propre

Pour rapporter un bug :

- Utilisez le [template de bug](.github/ISSUE_TEMPLATE/bug_report.md)
- Incluez votre configuration système (Windows, Linux, macOS ; version de Python ;
  microphone ; moteur de reconnaissance)
- Fournissez les étapes pour reproduire
- Ajoutez les journaux d'erreur pertinents (`~/.whisp/logs/`) et, pour un problème vocal,
  la phrase telle qu'elle apparaît dans le journal de l'interface

Un défaut de commande vocale se distingue par ce que montre le journal : si la phrase
affichée diffère de celle que vous avez dite, c'est la reconnaissance ; si elle est juste
mais que l'action est fausse, c'est la commande.

### ✨ Nouvelles Fonctionnalités

1. Ouvrez une [issue](https://github.com/duan78/whisp/issues) pour discuter de la fonctionnalité
2. Attendre l'approbation avant de commencer le développement
3. Suivez les guidelines ci-dessous

### 🎙️ Essais au microphone

La reconnaissance vocale n'a pas été validée avec un vrai microphone :
[docs/recette-vocale.md](docs/recette-vocale.md) liste les phrases à essayer. Un relevé
d'essai, même s'il n'y a rien à signaler, est une contribution utile.

### 📚 Documentation

Les contributions à la documentation sont toujours appréciées :

- Correction de typos
- Amélioration des explications
- Ajout d'exemples
- Traduction

La documentation décrit le code tel qu'il est : vérifiez dans les sources qu'une commande
est reconnue avant de l'ajouter à `docs/commands.md`.

## 🔧 Guidelines de Code

### Style de Code

Nous suivons [PEP 8](https://www.python.org/dev/peps/pep-0008/) avec quelques spécificités :

```python
# Imports
import os
import sys
from typing import Optional, Dict, List

# Constantes en MAJUSCULES
MAX_RETRIES = 3
DEFAULT_TIMEOUT = 30

# Classes en PascalCase
class SpeechProcessor:
    """Classe pour le traitement vocal"""

    def __init__(self, config: Dict[str, str]) -> None:
        self.config = config

    def process_audio(self, audio_data: bytes) -> Optional[str]:
        """Traite les données audio et retourne le texte reconnu"""
        pass

# Fonctions en snake_case
def setup_microphone() -> Optional[object]:
    """Configure le microphone et retourne l'instance"""
    pass

# Variables en snake_case
user_command = "hello world"
is_processing = True
```

### Documentation du Code

```python
def process_command(self, command: str, context: Dict[str, Any]) -> bool:
    """
    Traite une commande vocale et exécute l'action correspondante.

    Args:
        command: La commande textuelle à traiter
        context: Contexte additionnel (utilisateur, session, etc.)

    Returns:
        True si la commande a été exécutée avec succès, False sinon

    Raises:
        CommandError: Si la commande est invalide ou impossible à exécuter

    Example:
        >>> processor = CommandProcessor()
        >>> success = processor.process_command("ouvre notepad", {})
        >>> print(f"Commande exécutée: {success}")
    """
```

### Sûreté

Whisp agit sur le poste de l'utilisateur (clavier, souris, fichiers, processus). Toute
nouvelle commande doit :

- donner un délai à chaque sous-processus, et ne jamais passer par un shell ;
- demander une confirmation avant de supprimer, d'écraser ou de lancer quelque chose ;
- envoyer des touches à une application seulement si elle est au premier plan ;
- ne rien envoyer en ligne sans un choix explicite de l'utilisateur.

### Tests

```python
import unittest
from input_validation import InputValidator, ValidationError

class TestInputValidator(unittest.TestCase):

    def setUp(self):
        self.validator = InputValidator()

    def test_valid_command(self):
        """Test la validation d'une commande autorisée"""
        result = self.validator.validate_command("ouvre notepad")
        self.assertEqual(result, "ouvre notepad")

    def test_rejects_injection(self):
        """Test le rejet d'un pattern d'injection"""
        with self.assertRaises(ValidationError):
            self.validator.validate_command("notepad; rm -rf /")
```

## 📁 Structure du Projet

```
whisp/
├── main.py                    # Point d'entrée
├── speech_recognition_module.py  # Reconnaissance vocale (STT)
├── tts_module.py              # Synthèse vocale (TTS)
├── command_processor.py       # Traitement des commandes
├── window_manager.py          # Shim → package window/
├── web_interface.py           # App Flask + blueprints
├── core/                      # Config, DB, sécurité (api_security, error_handler), chemins des données
├── window/                    # Gestion des fenêtres (commands, focus, monitors, ...)
├── web/                       # Blueprints Flask + état partagé
├── stt/                       # Modules STT extraits (finetune.py)
├── tests/                     # Tests unitaires et d'intégration
├── scripts/diagnostics/       # Scripts de diagnostic audio/performance
└── docs/                      # Documentation (installation, commandes, sécurité…)
```

## 🧪 Tests

### Lancer les Tests

```bash
# Tous les tests
python -m pytest

# Un fichier, une classe, un test
python -m pytest tests/unit/test_command_routing.py
python -m pytest tests/unit/test_web_security.py -k pause

# Avec couverture
python -m pytest --cov=. tests/

# Tests rapides (exclure les lents)
python -m pytest -m "not slow"
```

La suite peut tourner sur un poste en service sans rien y toucher : `tests/conftest.py`
redirige `WHISP_DATA_DIR` et le dossier personnel vers un dossier temporaire **avant tout
import** d'un module de l'application, et bloque pour chaque test les touches, les clics,
le presse-papiers, les sous-processus, le réseau, le son et les notifications. Un test qui
a réellement besoin d'un de ces effets le déclare par la fixture `effets_exterieurs` ;
sinon, il simule l'effet voulu (`unittest.mock`). `tests/unit/test_isolation.py` protège ce
filet : ne le contournez pas.

### Écrire des Tests

- Chaque nouvelle fonctionnalité doit avoir des tests
- Couvrez les cas limites et les erreurs
- Utilisez des mocks pour les dépendances externes
- N'importez jamais un module de l'application en dehors de pytest : l'import ouvre la
  base et écrit dans `~/.whisp`

## 🔗 Hooks de commit (facultatif)

`.pre-commit-config.yaml` reprend la vérification de la CI : erreurs de syntaxe et noms
indéfinis (`flake8`), fin de fichier et espaces en fin de ligne — sur les seuls fichiers
préparés pour le commit, sans reformatage en masse.

```bash
pre-commit install     # après pip install pre-commit (inclus dans requirements-dev.txt)
```

## 📖 Commit Messages

Nous utilisons [Conventional Commits](https://www.conventionalcommits.org/) :

```
type(scope): description

feat(commands): add voice command for file management
fix(speech): resolve microphone initialization issue
docs(readme): update installation instructions
style(core): improve code formatting
refactor(tts): simplify audio processing logic
test(speech): add tests for speech recognition
chore(deps): update pytest version
```

## 🔄 Pull Request Process

### Avant de Soumettre

1. **Tests** : Assurez-vous que tous les tests passent
2. **Linting** : Vérifiez le style de code
3. **Documentation** : Mettez à jour la documentation pertinente, et ajoutez une entrée
   dans le `CHANGELOG.md`
4. **Commits** : Utilisez des messages de commit clairs

### Processus de PR

1. Créez une Pull Request depuis votre branche vers `master`
2. Utilisez le [template de PR](.github/PULL_REQUEST_TEMPLATE.md)
3. Attendez la review des mainteneurs
4. Corrigez les commentaires demandés
5. Votre PR sera mergée quand prête

### Checklists de PR

#### Code
- [ ] Le code suit les guidelines de style
- [ ] Les tests passent
- [ ] La documentation est mise à jour
- [ ] Les messages de commit sont clairs

#### Fonctionnalité
- [ ] La fonctionnalité fonctionne comme attendu
- [ ] Les cas limites sont gérés
- [ ] Les erreurs sont gérées proprement
- [ ] La performance est acceptable

## 🏷️ Labels et Milestones

### Labels Communs
- `bug` : Rapport de bug
- `enhancement` : Nouvelle fonctionnalité
- `documentation` : Documentation
- `good first issue` : Bon pour débutants
- `help wanted` : Aide demandée
- `priority: high` : Haute priorité

### Milestones
- `v2.4.0` : Version en cours (correctifs après audit, validation vocale)
- `v2.3.0` : Assistant utilisable au quotidien (mot déclencheur, rappels, minuteurs)
- `v3.0.0` : Changements majeurs à venir

## 🚨 Guidelines de Sécurité

Si vous découvrez une vulnérabilité de sécurité :

1. **NE PAS** ouvrir d'issue publique
2. Envoyez un email à : security@whisp-assistant.com
3. Décrivez la vulnérabilité en détail
4. Nous répondrons dans les 48h

L'état des contrôles en place et de ce qui reste à faire : [docs/security.md](docs/security.md).

## 💬 Obtenez de l'Aide

- **Issues** : [github.com/duan78/whisp/issues](https://github.com/duan78/whisp/issues), pour les bugs et les fonctionnalités
- **Documentation** : [docs/](docs/)

## 🎯 Priorités Actuelles

Les issues ouvertes du [dépôt](https://github.com/duan78/whisp/issues) montrent les
priorités actuelles et où vous pouvez aider.

---

Merci encore pour votre contribution à Whisp Assistant ! 🙏
