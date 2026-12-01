# Guide d'installation de Whisp Assistant

La procédure de référence, courte, est la section **Installation Rapide** du
[README](../README.md). Ce guide donne le détail, par plateforme, et la vérification de
l'installation.

Whisp n'est pas publié sur PyPI : il s'installe depuis les sources du dépôt
<https://github.com/duan78/whisp> et se lance depuis la racine du dépôt.

## Prérequis

- **Python 3.10 à 3.14** (3.12 ou 3.14 recommandé). Python 3.13 et plus ne peuvent pas
  installer PyAudio, donc les moteurs Google Speech et Whisper : le moteur par défaut,
  Vosk, fonctionne sans.
- **Windows 10 ou plus** : plateforme de développement et de test. Sous Linux, la suite
  de tests passe en CI (Ubuntu) ; les adaptations macOS n'ont pas été vérifiées.
- Un **microphone** (reconnaissance vocale) et des **haut-parleurs ou un casque**
  (synthèse vocale).
- Environ 2 Go d'espace libre avec le modèle vocal et la voix.
- Facultatif : **Tesseract OCR** (<https://github.com/UB-Mannheim/tesseract/wiki>) pour
  la lecture d'écran ; **git**, **node/npm**, **docker**… pour les commandes qui les
  appellent.

## 1. Cloner le dépôt

```bash
git clone https://github.com/duan78/whisp.git
cd whisp
```

## 2. Créer un environnement virtuel et installer les dépendances

```bash
python -m venv venv

# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
```

Tout le nécessaire est dans `requirements.txt` : Vosk, sounddevice, Piper, Edge-TTS, la
voix du système, Flask… Rien d'autre n'est requis pour démarrer.

Sous **Linux** uniquement : le wheel de `sounddevice` n'embarque pas PortAudio.

```bash
sudo apt install libportaudio2
```

### Dépendances facultatives

Les briques lourdes ou facultatives sont dans `requirements_optional.txt` et dans les
extras de `pyproject.toml` :

| Besoin | Commande |
| --- | --- |
| Moteurs Whisper CT2 et Whisper French (hors ligne) | `pip install -e ".[whisper]"` |
| PyAudio (moteurs Google Speech et Whisper, Python < 3.13) et lecteur de repli | `pip install -e ".[audio]"` |
| « clique sur <texte> » par détection d'éléments | `pip install -e ".[vision]"` |
| Accélération des calculs audio (repli automatique si absent) | `pip install -e ".[optimization]"` |
| Outils de développement (pytest, black, flake8, pre-commit…) | `pip install -r requirements-dev.txt` |

## 3. Installer le modèle vocal (reconnaissance hors ligne)

```bash
python install_vosk_model.py
```

À lancer depuis la racine du dépôt. Le script propose le modèle français léger
`vosk-model-small-fr-0.22` (~50 Mo, choix par défaut) et le modèle complet
`vosk-model-fr-0.22` (~1,2 Go, plus précis), et les installe dans `models/`.

Whisp ne télécharge aucun modèle de lui-même. Sans modèle, il démarre quand même et reste
utilisable depuis l'interface web.

## 4. Vérifier l'installation

Importer les modules de Whisp (`speech_recognition_module`, `tts_module`,
`web_interface`…) **ouvre la base de données et crée des dossiers dans votre dossier
personnel** : ne le faites pas « pour voir ». Les commandes ci-dessous n'importent aucun
module de Whisp.

```bash
# Les paquets principaux sont-ils installés ?
python -I -c "import importlib.util as u; manquants = [m for m in ('vosk', 'sounddevice', 'numpy', 'piper', 'flask', 'pyautogui') if u.find_spec(m) is None]; print('manquants :', manquants or 'aucun')"

# Le micro, le modèle Vosk et le backend audio sont-ils vus ?
python scripts/diagnostics/check_audio_simple.py
python scripts/diagnostics/check_universal_audio.py
```

Le plus simple reste de lancer Whisp (étape suivante) : chaque élément manquant est
signalé dans la console et dans le journal de l'interface.

## 5. Lancer Whisp

Depuis la **racine du dépôt** :

```bash
python main.py
```

L'interface s'ouvre sur <http://localhost:5000> (le port suivant si celui-ci est occupé ;
Whisp l'indique dans la console). Au premier démarrage, la voix Piper (~60 Mo) est
téléchargée une seule fois ; sans connexion, la voix du système prend le relais.

Une seule instance peut tourner à la fois. Pour arrêter : `Ctrl+C`, ou « Whisp, quitte
l'assistant » après confirmation.

## Configuration initiale

Tout se règle dans la page **Configuration** de l'interface web et s'enregistre dans la
base `whisp_data.db` : moteurs, voix, seuils de reconnaissance, clés API, alias,
raccourcis, projet courant. Il n'y a **pas de variable d'environnement** pour les moteurs
`STT_ENGINE`, `TTS_ENGINE`, `WHISPER_MODEL`… : elles ne sont pas lues.

Quelques variables d'environnement sont lues au démarrage — copiez
[`config.example.env`](../config.example.env) en `.env` ou `config.env` pour les régler :

| Variable | Rôle | Valeur par défaut |
| --- | --- | --- |
| `WEB_HOST` | Adresse de l'interface web | `127.0.0.1` |
| `WEB_PORT` | Port de l'interface web | `5000` |
| `WEB_TOKEN` | Jeton d'accès exigé sur chaque requête | absent (pas de jeton) |
| `WHISP_DATA_DIR` | Dossier des données (base, sauvegardes, échantillons, notes, captures, verrou) | la racine du dépôt |
| `WHISP_TELECHARGER_MODELES` | `1` : autorise le téléchargement du modèle Vosk complet (1,2 Go) | absent (jamais) |
| `OPEN_BROWSER` | Ouvrir l'interface dans le navigateur au démarrage | `1` |
| `FLASK_DEBUG` | Mode debug de Flask | `False` |
| `OPENAI_API_KEY`, `MISTRAL_API_KEY` | Clés API — la page Configuration est préférable | vides |

### Clés API (facultatif)

Les clés OpenAI et Mistral se saisissent dans la page **Configuration → Clés API** de
l'interface. Elles sont chiffrées dans `~/.whisp/secure` ; sous Windows, la clé de
chiffrement est scellée par DPAPI pour votre compte.

Le fichier `api_keys.json.example` du dépôt est vide (`{}`) : il n'y a rien à en faire.

## ffmpeg (facultatif)

`soundfile` décode les sons des moteurs en ligne. S'il ne peut pas être installé, ffmpeg
sert de repli.

```bash
python install_ffmpeg.py
```

- **Windows** : les exécutables sont placés dans `~/ffmpeg/bin`. Le script **ne modifie pas
  le `PATH`** : il affiche le dossier à ajouter au `PATH` utilisateur ; rouvrez ensuite un
  terminal.
- **macOS** : le script utilise Homebrew, qui doit déjà être installé (`brew install ffmpeg`).
- **Linux** : le script passe par `apt`, `dnf` ou `pacman`.

## Dépannage

| Symptôme | À vérifier |
| --- | --- |
| `ModuleNotFoundError` | Réinstallez : `pip install -r requirements.txt`, dans l'environnement virtuel activé |
| `PyAudio` ne s'installe pas | Aucun paquet n'existe pour Python 3.13 et plus : utilisez Vosk, qui n'en a pas besoin |
| « Microphone indisponible – mode web uniquement » | `python scripts/diagnostics/check_audio_simple.py`. Sous Windows, un casque Bluetooth éteint défini comme micro par défaut provoque souvent cette erreur |
| « Aucun modèle Vosk trouvé » | `python install_vosk_model.py`, depuis la racine du dépôt |
| `ffmpeg` n'est pas trouvé | Voir ci-dessus, ou installez-le par votre gestionnaire de paquets |
| Le port 5000 est occupé | Whisp essaie les ports suivants et indique lequel il a retenu |
| « Whisp est déjà en cours d'exécution » | Fermez l'instance en cours : une seule peut utiliser le micro et la base |

## Mettre à jour

```bash
cd whisp
git pull
pip install -r requirements.txt
```

## Suite

- [Guide d'utilisation](utilisation.md)
- [Référence des commandes](commands.md)
- [Configuration](configuration.md)
- [Recette vocale — phrases à essayer au microphone](recette-vocale.md)
- [Sécurité](security.md)
