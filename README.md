# 🎤 Whisp Assistant

<div align="center">

![Whisp Assistant Logo](https://img.shields.io/badge/Whisp-Assistant-blue?style=for-the-badge&logo=python)
![Python Version](https://img.shields.io/badge/python-3.10%20--%203.14-green?style=for-the-badge&logo=python)
![License](https://img.shields.io/badge/license-GPL%20v3-blue?style=for-the-badge)
![Platform](https://img.shields.io/badge/platform-Windows-blue?style=for-the-badge)

**Un assistant vocal personnel en Python : reconnaissance vocale hors ligne, synthèse vocale neurale et interface web locale.**

[🚀 Installation](#-installation-rapide) • [💡 Utilisation](#-utilisation) • [🔧 Configuration](#-configuration) • [🧪 Tests](#-tests) • [🐛 Dépannage](#-dépannage)

</div>

Whisp s'exécute sur votre poste et s'utilise à la voix ou depuis son interface web.
L'écoute vocale repose sur **Vosk** (hors ligne), la voix sur **Piper** (hors ligne) ou
**Edge-TTS** (en ligne). Aucune connexion ni clé API n'est nécessaire pour l'usage de base.

> **Plateforme** : Whisp est développé et testé sous **Windows**. Sous Linux, la suite de
> tests passe en CI (Ubuntu), mais aucun usage réel au microphone n'en a été fait ; les
> adaptations macOS n'ont pas été vérifiées.

> **Reconnaissance vocale** : les versions récentes n'ont **pas été validées avec un vrai
> microphone**. La liste des phrases à essayer, avec le résultat attendu, se trouve dans
> [docs/recette-vocale.md](docs/recette-vocale.md) (dix minutes).

---

## 🆕 Quoi de neuf

### Version 2.4

Correctifs après audit : confidentialité, sûreté du poste, robustesse. Les changements de
comportement à connaître (détail dans le [CHANGELOG](CHANGELOG.md)) :

- **Rien ne sort de la machine sans que vous le décidiez.** Vosk (hors ligne) est le moteur
  de reconnaissance par défaut ; la reconnaissance Google — qui envoie l'audio **en clair** —
  ne s'active que si vous la choisissez dans la configuration, et plus aucun échec ne
  bascule vers elle. Même règle pour la synthèse : Edge-TTS et Google TTS ne servent que
  s'ils sont choisis (ou si l'option `moteurs_tts_en_ligne` est activée).
- **Confirmations** avant une action qui perd ou lance quelque chose : suppression d'un
  fichier, ouverture d'un programme (`.exe`, `.bat`, `.lnk`…), exécution d'un script SQL qui
  écrit, sortie de l'assistant.
- **Refus** : un projet courant dans un dossier système, à la racine de votre dossier
  personnel ou dans le dépôt de Whisp ; un raccourci d'adresse autre que `http(s)://` ;
  un raccourci d'application autre qu'un `.exe` ou `.lnk` local.
- **Le clavier et la souris sont plus prudents** : les touches du navigateur (F5, Ctrl+T,
  Ctrl+W…) ne s'envoient que si un navigateur est au premier plan ; plus de Win+1…9 ; aucun
  clic si l'écran n'a pas pu être lu.
- **Correctifs vocaux** : « monte le volume », « moins fort », « disque dur », « bonne nuit »
  ne sont plus tronqués ; 80 à 99, les centaines et les mille sont reconnus
  (« quatre-vingt-dix minutes » valait 30 minutes) ; « stop », « merci », « ok »…
  n'interrompent qu'une lecture en cours et n'arrêtent plus l'assistant ; le micro ignore la
  voix de l'assistant pendant une lecture et 0,6 s après.
- **Robustesse** : une seule instance à la fois ; arrêt propre (journal écrit, serveurs
  arrêtés) y compris à la sortie vocale, sur Ctrl+C ou en fermant la console ; le modèle Vosk
  n'est pas rechargé à chaque reprise ; sauvegardes de la base par l'API SQLite, les dix
  plus récentes conservées.
- **Dossier des données au choix** (`WHISP_DATA_DIR`), **jeton d'accès** à l'interface
  (`WEB_TOKEN`) : voir [Configuration](#-configuration) et [Sécurité](#-sécurité).
- **Confidentialité** : le texte dicté et le texte à traduire n'entrent pas dans le journal ;
  les clés API saisies dans l'interface ne sont pas recopiées dans l'environnement des
  scripts ; sous Windows, la clé qui chiffre les clés API est scellée par DPAPI pour votre
  compte. Le modèle Vosk complet (1,2 Go) ne se télécharge plus tout seul.
- `install_ffmpeg.py` ne modifie plus le `PATH` : il affiche le dossier à ajouter.

### Depuis la version 2.3

- **Mot déclencheur « Whisp »** : l'assistant ne traite que les phrases qui lui sont
  adressées (« Whisp, ouvre le bloc-notes »). Dit seul, « Whisp » ouvre une courte écoute
  pendant laquelle une commande passe sans le répéter ; le reste de ce qui se dit dans la
  pièce est ignoré. Activé par défaut, réglable dans la page Configuration.
- **Des commandes qui font ce qu'on leur demande** : une phrase qui ressemble à une commande
  ne déclenche plus de raccourci, de clic ou de saisie dans l'application au premier plan.
- **Rappels et minuteurs réels** : « Whisp, rappelle-moi de sortir les poubelles dans
  20 minutes », « rappelle-moi à 15 h 30 d'appeler Paul » — annoncés à voix haute à
  l'heure dite ; « minuteur pour les pâtes de 8 minutes », pomodoro, chronomètre.
- **Dictée** : sous Windows, les accents sont saisis directement au clavier, et le
  presse-papiers n'est pas écrasé.
- **Arrêt d'urgence** : la souris dans un coin de l'écran interrompt la commande en cours.

---

## 🌟 Fonctionnalités

- **Reconnaissance vocale hors ligne** (Vosk + sounddevice), continue, sans PyAudio.
- **Synthèse vocale** : Piper (neurale, hors ligne, par défaut), Edge-TTS (Microsoft, en ligne),
  voix du système, Google TTS ; en cas d'échec d'un moteur, repli sur un moteur disponible —
  hors ligne par défaut.
- **Commandes vocales** : applications, fenêtres, clavier et souris, recherche web, dictée
  continue, traduction, rappels, tâches, fichiers, raccourcis personnalisés.
- **Assistant IA** (facultatif, clé Mistral) : questions ouvertes, traduction, description de l'écran.
- **Interface web locale** : chat, journal, métriques STT, réglages, alias, raccourcis, tickets.
- **Commandes de développement** (git, pip, npm, docker…) exécutées dans un projet de votre choix.

---

## 📋 Prérequis

- **Python 3.10 à 3.14** (3.12 ou 3.14 recommandé)
- **Microphone** (reconnaissance vocale) et **haut-parleurs ou casque** (synthèse vocale)
- **Windows 10 ou plus** (voir la note sur les autres plateformes ci-dessus)
- Sous **Linux** uniquement : la bibliothèque PortAudio, non embarquée par le wheel
  Linux de `sounddevice` (`sudo apt install libportaudio2 xvfb` pour les tests).
- Facultatif :
  - **Tesseract OCR** (<https://github.com/UB-Mannheim/tesseract/wiki>) pour les commandes
    de lecture d'écran ;
  - **ffmpeg** dans le `PATH` (ou `python install_ffmpeg.py`) si `soundfile` ne peut pas être
    installé — sert de repli pour décoder les sons des moteurs en ligne ;
  - **git**, **node/npm**, **docker**… uniquement pour les commandes qui les appellent.

---

## 🚀 Installation Rapide

### 1. Cloner le dépôt

```bash
git clone https://github.com/duan78/whisp.git
cd whisp
```

### 2. Créer un environnement virtuel

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

C'est tout : Vosk, sounddevice, Piper, Edge-TTS, la voix du système, Flask… sont inclus.
Les briques facultatives (Whisper CT2, OpenCV, numba…) sont décrites dans
`requirements_optional.txt` ; elles s'installent aussi par extra, par exemple
`pip install -e ".[whisper]"`.

Les moteurs Google Speech et Whisper utilisent PyAudio, qui n'existe pas pour Python 3.13 et
plus : `pip install -e ".[audio]"` sur les versions antérieures.

### 4. Télécharger le modèle vocal (reconnaissance hors ligne)

```bash
python install_vosk_model.py
```

Le modèle français `vosk-model-small-fr-0.22` (~50 Mo) est installé dans `models/` (le
script propose aussi le modèle complet, ~1,2 Go, plus précis). À lancer depuis la racine du
dépôt. Sans modèle, Whisp démarre quand même et reste utilisable depuis l'interface web ;
par défaut, il ne télécharge aucun modèle de lui-même.

### 5. Lancer l'assistant

Depuis la **racine du dépôt** :

```bash
python main.py
```

L'interface s'ouvre dans votre navigateur à l'adresse **http://localhost:5000** (si le port est
occupé, Whisp utilise le suivant et l'indique dans la console). Pour ne pas ouvrir le
navigateur : `OPEN_BROWSER=0 python main.py`.

Au premier démarrage, la voix Piper par défaut (~60 Mo) est téléchargée une seule fois dans
`~/.whisp/piper_voices`. Sans connexion à ce moment-là, Whisp utilise la voix du système en
attendant.

Une seule instance de Whisp peut tourner à la fois (le micro et la base sont partagés) :
une seconde est refusée. Pour arrêter : « Whisp, quitte l'assistant » (après confirmation)
ou `Ctrl+C` — le journal est écrit et les serveurs lancés à la voix sont arrêtés.

### Vérifier l'installation sans lancer Whisp

Importer les modules de l'application ouvre la base et crée des dossiers dans votre dossier
personnel : ne le faites pas « pour voir ». Les commandes ci-dessous ne les importent pas.

```bash
# Les paquets principaux sont-ils installés ?
python -c "import importlib.util as u; m=[x for x in ('vosk','sounddevice','piper','flask','pyautogui') if u.find_spec(x) is None]; print('manquants :', m or 'aucun')"

# Le micro et le modèle Vosk sont-ils vus ?
python scripts/diagnostics/check_audio_simple.py
```

Le plus simple reste de lancer `python main.py` : chaque manque est signalé dans la console
et le journal de l'interface.

---

## 💡 Utilisation

Parlez après le message « L'assistant vocal est prêt », ou saisissez vos commandes dans
l'onglet **Conversation** de l'interface web (le mot déclencheur n'y est pas nécessaire).

### Adresser l'assistant : « Whisp »

Par défaut, Whisp écoute en continu mais **ne traite que les phrases qui contiennent le mot
déclencheur** :

```
Whisp, ouvre le bloc-notes     # commande précédée du mot
Whisp                          # dit seul : un bip, puis la commande suivante,
quelle heure est-il            # dite dans les dix secondes, passe sans le mot
```

Le mot se change ou se désactive dans **Configuration → Mot déclencheur**. Il n'est pas
requis en mode dictée ni en traduction, pour répondre à une confirmation, pour `stop`, ni
dans le chat web.

### Commandes de base

| À dire (après « Whisp, ») | Effet |
| --- | --- |
| `aide` | Énonce les commandes disponibles (`aide développeur`, `aide productivité` pour le détail) |
| `écris` puis `fin de dictée` | Dictée continue : tout ce que vous dites est saisi dans la fenêtre active |
| `écris <texte>` | Démarre la dictée avec un premier texte |
| `ouvre <application>` | Ouvre ou active une application (`ouvre le bloc-notes`, `ouvre chrome`) |
| `va sur <application>` | Active une fenêtre déjà ouverte |
| `rappelle-moi de sortir les poubelles dans 20 minutes` | Rappel, annoncé à voix haute à l'heure dite (aussi `à 15 h 30`, `demain à 9 h`, `le 12 mars`) |
| `minuteur de 5 minutes`, `annule le minuteur`, `combien de temps reste-t-il` | Minuteurs ; aussi `lance un pomodoro`, `lance le chronomètre` |
| `quelle heure est-il`, `quel jour sommes-nous` | Réponse immédiate, sans IA |
| `stop` | Interrompt une lecture vocale en cours ; sans lecture, ne fait rien |
| `quitte l'assistant` | Ferme Whisp (après confirmation) |

La référence complète (souris, clavier, fenêtres, navigateur, fichiers, développement…) se
trouve dans [docs/commands.md](docs/commands.md).

### Commandes IA (clé Mistral nécessaire)

`explique-moi <sujet>`, `qu'est-ce que <sujet>`, `traduis en <langue> <texte>`,
`décris l'écran`.

### Pour les développeurs

Les commandes `git …`, `installe package …`, `lance les tests`, `crée un dossier …`, etc.
travaillent dans un **projet courant** que vous choisissez d'abord :

```
ouvre le projet mon-site            # un dossier de ~/Projets, ou un chemin complet
git status
git commit avec message Ma modification
git push
```

Sans projet courant, ces commandes répondent comment en choisir un. Elles ne s'exécutent
**jamais** dans le dossier de Whisp lui-même, ni dans un dossier système ou à la racine de
votre dossier personnel : Whisp refuse de s'en servir comme projet. `git reset hard` demande
une confirmation (`confirme git reset hard`). Tous les sous-processus ont un délai ; les
serveurs de développement (`lance serveur flask`, `lance serveur django`…) n'écoutent que sur
`127.0.0.1` et s'arrêtent avec l'assistant (`arrête les serveurs`).

### Comportements à connaître

- **Sans « Whisp », rien ne se passe** : une phrase prononcée dans la pièce sans le mot
  déclencheur est ignorée, sans réponse. Un « Whisp » seul est suivi d'un bip, puis de dix
  secondes pendant lesquelles la prochaine commande passe sans le mot.
- **Pendant que Whisp parle**, le micro ignore ce qu'il entend (pour ne pas se réécouter),
  et pendant 0,6 s après — sauf `stop`. Attendez la fin de la réponse, ou dites `stop`.
- **Une phrase qui n'est pas une commande n'est pas saisie** : Whisp répond qu'il n'a pas
  reconnu la commande. Pour dicter librement, utilisez le mode dictée (`écris`).
- **Souris dans un coin de l'écran** : c'est l'arrêt d'urgence d'une commande qui déplace la
  souris ; ramenez-la au centre pour continuer.
- **Pause** : le bouton de mise en pause de l'interface suspend l'écoute ; Whisp reste ouvert,
  et la reprise ne recharge pas le modèle.
- Les rappels, tâches et notes se créent par la voix (`aide productivité`) ; l'interface web
  les affiche dans la page Configuration. Les minuteurs vivent dans le processus : arrêter
  Whisp les efface.

---

## 🔧 Configuration

Tout se règle dans la page **Configuration** de l'interface web et est enregistré dans la base
locale `whisp_data.db` (dans le dossier des données) :

- moteur de synthèse vocale, voix, vitesse, volume, test d'écoute ;
- moteur de reconnaissance vocale et ses paramètres (seuils, temps de pause) — la page
  indique le moteur réellement écouté ;
- clés API (stockage chiffré), alias de commandes, raccourcis vocaux personnalisés ;
- projet courant, sauvegarde et optimisation de la base.

Les clés API (facultatives) se saisissent dans la page **Configuration → Clés API** ; elles
sont stockées chiffrées dans `~/.whisp/secure`. Le fichier `api_keys.json.example` du dépôt
est volontairement vide (`{}`) : il n'y a rien à y mettre, et rien à copier. Un ancien
`api_keys.json` en clair, s'il en existe un, est migré au démarrage vers le stockage chiffré.

### Variables d'environnement (facultatives)

Copiez `config.example.env` en `.env` (ou `config.env`) ; le fichier est chargé au démarrage
de `python main.py`.

```bash
WEB_PORT=5000                  # port de l'interface (les suivants sont essayés s'il est occupé)
WEB_HOST=127.0.0.1             # 0.0.0.0 expose l'interface sur le réseau : déconseillé, signalé au démarrage
WEB_TOKEN=                     # facultatif : exige un jeton d'accès (voir Sécurité)
WHISP_DATA_DIR=                # facultatif : dossier des données ; racine du dépôt par défaut
WHISP_TELECHARGER_MODELES=     # 1 : autorise le téléchargement du modèle Vosk complet (1,2 Go)
OPEN_BROWSER=1                 # ouvrir l'interface dans le navigateur au démarrage
FLASK_DEBUG=False
OPENAI_API_KEY=                # facultatif : la page Configuration est préférable
MISTRAL_API_KEY=
```

`WHISP_DATA_DIR` déplace la base, les sauvegardes, les échantillons enregistrés, les notes,
les captures d'écran et le verrou d'instance — utile pour un dépôt en lecture seule ou pour
garder les données hors du dossier de code. Les journaux et les clés API restent dans
`~/.whisp`.

### Moteurs pris en charge

**Reconnaissance vocale (STT)**

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| Vosk + sounddevice | ✅ | Moteur par défaut : celui que le démarrage lance tant que vous n'en choisissez pas d'autre. Fonctionne sans PyAudio |
| Google Speech | ❌ | **Envoie l'audio à Google, en clair.** Ne s'active que si vous le choisissez dans la configuration |
| Whisper (API OpenAI) | ❌ | Clé OpenAI nécessaire |
| Whisper CT2, Whisper French | ✅ | `pip install -e ".[whisper]"` |

Google Speech et les trois moteurs Whisper utilisent PyAudio, **indisponible pour
Python 3.13 et plus**. Aucun échec d'un moteur ne bascule vers un moteur en ligne.

**Synthèse vocale (TTS)**

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| Piper | ✅ | Par défaut ; voix neurale, modèle téléchargé au premier usage |
| Voix système (pyttsx3) | ✅ | Voix intégrée à Windows / espeak sous Linux |
| Edge-TTS | ❌ | Voix Microsoft ; le texte est envoyé à Microsoft. Ne sert que s'il est choisi, ou si `moteurs_tts_en_ligne` vaut `true` |
| Google TTS | ❌ | Le texte est envoyé à Google. Même règle |
| Coqui TTS | ✅ | Optionnel et très lourd (`pip install "coqui-tts[cpu]"`) |
| `say`, `espeak` | ✅ | Commandes système de macOS et de Linux |

Si le moteur choisi échoue (coupure réseau, module absent), la phrase est prise en charge
par un moteur disponible, hors ligne (Piper, voix du système). Un moteur en ligne n'est
jamais un repli automatique.

### Où sont stockées les données ?

Par défaut dans la racine du dépôt ; avec `WHISP_DATA_DIR`, dans ce dossier :

- `whisp_data.db` : préférences, alias, raccourcis, rappels, tâches, journal ;
- `backups/` : sauvegardes de la base créées depuis l'interface (les dix plus récentes) ;
- `records/` : les échantillons enregistrés pour le fine-tuning, si l'option est activée
  (désactivée par défaut) ;
- `notes/` : les notes vocales ; `captures/` : les captures d'écran prises par la voix ;
- `whisp.lock` : le verrou qui interdit une seconde instance.

Et dans `~/.whisp/`, quel que soit `WHISP_DATA_DIR` : journaux (`logs/`), clés API chiffrées
(`secure/`), voix Piper (`piper_voices/`), scripts de raccourcis (`scripts/`).

---

## 🏗️ Architecture

```
whisp/
├── 🎙️ Système Audio Universel v2.0
│   ├── universal_audio_backend.py  # Gestionnaire audio unifié
│   ├── platform_audio_config.py    # Configuration par plateforme
│   └── vosk_sounddevice_stt.py     # Moteur Vosk par défaut (sans PyAudio)
├── 🎯 Modules principaux
│   ├── main.py                      # Point d'entrée
│   ├── speech_recognition_module.py # Reconnaissance vocale (STT)
│   ├── tts_module.py                # Synthèse vocale (Edge-TTS, Piper, gTTS, pyttsx3)
│   └── command_processor.py         # Cœur de traitement
├── 🖥️ Interface web v2.0
│   ├── web_interface.py             # App Flask + enregistrement des blueprints
│   ├── web/state.py                 # État partagé (logs, queues, handlers)
│   ├── web/blueprints/              # Routes extraites (bugs, shortcuts, aliases, finetune)
│   ├── templates/                   # Templates HTML
│   └── static/                      # CSS/JS assets, servis depuis le dépôt
├── 🪟 Gestion des fenêtres
│   ├── window_manager.py            # Shim de compatibilité
│   └── window/                      # commands, focus, monitors, enumeration, active_app
├── ⚡ Modules de commande
│   ├── keyboard_commands.py         # Contrôle clavier
│   ├── mouse_commands.py            # Contrôle souris
│   ├── browser_commands.py          # Automatisation web
│   ├── system_commands.py           # Commandes système
│   ├── git_commands.py              # Intégration Git
│   └── ...                          # Autres modules
├── 🗄️ Gestion des données
│   ├── core/
│   │   ├── config.py                # Configuration centralisée
│   │   ├── chemins.py               # Dossier des données (WHISP_DATA_DIR)
│   │   ├── database_manager.py      # Base de données SQLite
│   │   ├── api_security.py          # Sécurité API (chiffrement clés)
│   │   ├── archives.py              # Extraction d'archives sans sortie du dossier cible
│   │   └── error_handler.py         # Gestion d'erreurs
│   ├── stt/finetune.py              # Pipeline fine-tuning HuggingFace
│   └── shortcuts_database.py        # Raccourcis perso (scripts sandboxés)
├── 🧪 Tests
│   ├── tests/unit/                  # Tests unitaires (config, validation, TTS, sécurité)
│   └── tests/integration/           # Tests d'intégration
└── 🔧 Utilitaires
    ├── error_handler.py             # Shim → core/error_handler
    ├── logger_config.py             # Logging centralisé (fichier tournant)
    └── scripts/diagnostics/         # Scripts de diagnostic audio/performance
```

---

## 🧪 Tests

### Tests unitaires et d'intégration

```bash
pytest                                      # toute la suite, sans son ni effet sur la machine
pytest --cov=.                              # avec la couverture
pytest tests/unit/test_command_routing.py   # routage des commandes, projet courant
pytest tests/unit/test_web_security.py      # interface web : Host, XSS, pause, jeton
pytest tests/unit/test_tts_engines.py       # synthèse vocale
```

La suite ne touche à aucune de vos données : avant tout import d'un module de
l'application, `WHISP_DATA_DIR` et le dossier personnel sont redirigés vers un dossier
temporaire. Touches, clics, sous-processus, réseau, son et notifications sont bloqués pour
chaque test : rien n'est joué, saisi ni écrit sur le poste (`pytest tests/unit/test_isolation.py`
protège ce filet).

La CI (GitHub Actions) exécute la suite sous Windows et Linux sur Python 3.10, 3.12 et
3.14, vérifie la syntaxe et les noms indéfinis, construit le paquet et l'installe dans un
environnement vierge, et lance `bandit` (bloquant) et `pip-audit` (informatif).

### Diagnostic audio

```bash
# Détection des backends, micro, modèle Vosk, backend sélectionné
python scripts/diagnostics/check_universal_audio.py
python scripts/diagnostics/check_audio_simple.py
```

---

## 📊 Métriques et Performance

### Ce qui est en place
- **Backend audio universel** : le premier moteur disponible est sélectionné
- **Modules lourds chargés à la demande** (synthèse, moteurs de reconnaissance)
- **Cache des sons** de la synthèse vocale, borné et vidable depuis l'interface
- **Commandes exécutées une à la fois** (voix et web ne se mélangent pas) ; journal et
  métriques écrits en base par lot
- **Validation des entrées** avant traitement
- **faster-whisper** (facultatif) : reconnaissance Whisper accélérée par CTranslate2

### Performance par Backend

Les chiffres dépendent surtout du matériel et du modèle. À titre d'ordre de grandeur, mesurés
sur un poste de bureau (Windows, Python 3.14) : synthèse Piper **60 à 180 ms** par phrase
à chaud, chargement du modèle ~1 à 4 s, synthèse Edge-TTS ~0,85 s (avec connexion).

---

## 🌐 Langues

L'interface, les commandes et les modèles par défaut sont en **français**. Les voix Piper et
Edge-TTS existent dans plusieurs langues (choisissables dans la page Configuration), mais les
commandes vocales, les réponses et le modèle Vosk installé sont français.

---

## 🔒 Sécurité

Whisp exécute des commandes système à partir de ce qu'il entend ou de ce que vous saisissez.
Par défaut, rien ne quitte votre machine :

- **Reconnaissance et synthèse hors ligne** : Vosk et Piper ne nécessitent aucun réseau. La
  reconnaissance Google (audio envoyé en clair) et les voix Edge-TTS ou Google TTS (texte
  envoyé) ne s'activent que si vous les choisissez. Aucun échec ne bascule vers elles.
- **Interface locale uniquement** (`127.0.0.1`), sans authentification :
  - l'en-tête `Host` des requêtes est vérifié (bloque le « DNS rebinding ») et la page ne peut
    pas être encadrée par un autre site (`X-Frame-Options: DENY`) ;
  - une requête de modification venue d'un autre site est refusée ;
  - avec `WEB_TOKEN=<jeton>`, chaque requête doit présenter le jeton : ouvrez
    `http://127.0.0.1:5000/?token=<jeton>` une fois, il est retenu pour la session du
    navigateur (la page ouverte automatiquement au démarrage ne le comporte pas : ajoutez-le
    à son adresse) ;
  - ne pas régler `WEB_HOST` sur `0.0.0.0` sans jeton : tout le réseau aurait accès à
    l'interface. Whisp le signale dans le journal au démarrage.
- **Clés API** : chiffrées dans `~/.whisp/secure` ; sous Windows, la clé qui les chiffre est
  scellée par DPAPI pour votre compte (copiée ailleurs, elle est inutilisable). Celles que
  vous saisissez dans l'interface ne sont pas recopiées dans l'environnement du processus :
  les scripts de raccourcis, pip et npm ne les héritent pas.
- **Téléchargements** : aucun ne part sans que vous le demandiez, hormis la voix Piper
  (~60 Mo) au premier usage. Le modèle Vosk complet (1,2 Go) ne se télécharge que si
  `WHISP_TELECHARGER_MODELES=1`.
- **Confirmations demandées** : suppression d'un fichier ou d'un dossier non vide, ouverture
  d'un programme (`.exe`, `.bat`, `.cmd`, `.lnk`…), exécution d'un script SQL qui écrit,
  `git reset hard`, mode concentration, sortie de l'assistant sous toutes ses formes.
- **Refus** : un dossier système, la racine de votre dossier personnel ou le dépôt de Whisp
  comme projet courant ; une structure de projet créée sur un dossier existant ; un raccourci
  d'adresse autre que `http(s)://` ; un raccourci d'application autre qu'un `.exe` ou `.lnk`
  local ; toute entrée d'archive extraite hors de son dossier cible.
- **Clavier et souris** : les touches du navigateur (F5, Ctrl+T, Ctrl+W…) ne s'envoient que
  si un navigateur est au premier plan ; jamais Win+1…9 ; aucun clic sur un élément que la
  lecture de l'écran n'a pas trouvé ; un élément introuvable est annoncé, sans clic.
- **Commandes de développement** : uniquement dans le projet courant, toutes bornées dans le
  temps ; les serveurs de développement n'écoutent que sur `127.0.0.1`.
- **Scripts de raccourcis** : ils doivent se trouver dans `~/.whisp/scripts` (`.py`, 30 s max)
  et tournent avec l'interpréteur de Whisp, sans bac à sable.
- Le détail des contrôles et de ce qui reste à faire : [docs/security.md](docs/security.md).

---

## ⚠️ Limites connues

- **La reconnaissance vocale n'a pas été validée avec un vrai microphone** dans les versions
  récentes : les correctifs vocaux sont couverts par des tests qui simulent les moteurs. Si
  vous faites l'essai, [docs/recette-vocale.md](docs/recette-vocale.md) donne les phrases à
  dire et le résultat attendu.
- **Plateformes** : développé et testé sous Windows. Sous Linux, les tests passent en CI
  mais l'usage réel n'a pas été vérifié ; macOS n'est pas vérifié.
- **Coqui TTS** n'a pas été testé dans cette version.
- La lecture d'écran nécessite Tesseract OCR ; la description d'écran par l'IA, une clé.
- Les minuteurs ne survivent pas à un arrêt.
- La page Commandes signale « Sans effet » les groupes d'alias qu'aucune commande n'exécute
  encore (déplacer ou redimensionner la fenêtre, glisser-déposer, éteindre ou redémarrer
  l'ordinateur, changer de moteur vocal).
- Les scripts de raccourcis s'exécutent sans bac à sable : n'en installez que des sûrs.

---

## 🐛 Dépannage

### « Microphone non disponible – mode web uniquement »

Whisp reste utilisable depuis l'interface et **réessaie le micro toutes les 20 secondes**
(allumez ou branchez le casque, il sera pris en compte). Vérifiez ensuite :

```bash
python scripts/diagnostics/check_audio_simple.py
```

Sous Windows, un casque Bluetooth éteint défini comme micro par défaut provoque souvent
cette erreur.

### « Aucun modèle Vosk trouvé » ou « Modèle Vosk absent »

```bash
python install_vosk_model.py      # depuis la racine du dépôt
```

Whisp ne télécharge pas le modèle de lui-même. La page Configuration refuse de sélectionner
Vosk tant que le modèle manque, et le dit.

### « Le port 5000 est occupé »

Une autre instance de Whisp ou un autre programme l'utilise. Whisp essaie les ports
suivants et indique dans la console celui qu'il a retenu.

### Le moteur vocal souhaité est grisé dans la page Configuration

La carte indique la raison (module absent, commande manquante). Par exemple pour les moteurs
Google Speech ou Whisper : ils nécessitent PyAudio, qui n'existe pas pour Python 3.13 et
plus — utilisez Vosk.

### Edge-TTS ne produit aucun son

Vérifiez la connexion, puis la version : les versions antérieures à 7.4 sont refusées par le
service Microsoft (`pip install "edge-tts>=7.4.1"`). Sans réseau, la phrase passe sur un
moteur hors ligne (Piper ou la voix du système).

### « Whisp est déjà en cours d'exécution »

Une instance tourne déjà : une seule peut utiliser le micro et la base. Fermez-la (ou
`Ctrl+C` dans sa console) avant d'en relancer une.

### `ffmpeg` n'est pas trouvé

`python install_ffmpeg.py` télécharge les exécutables dans `~/ffmpeg/bin` (Windows) et affiche
le dossier à ajouter au `PATH` utilisateur ; rouvrez ensuite un terminal. Sous macOS, il
passe par Homebrew (qui doit être installé) ; sous Linux, par le gestionnaire de paquets.

### La page de configuration est vide ou une action semble sans effet

Ouvrez la console du navigateur (F12) et créez un ticket depuis la page **Bugs** en recopiant
le message d'erreur.

---

## 🤝 Contribuer

Les contributions sont les bienvenues ! Le guide du contributeur (environnement, style,
tests, messages de commit) est dans [CONTRIBUTING.md](CONTRIBUTING.md).

### 1. Fork le projet
```bash
git clone https://github.com/duan78/whisp.git
```

### 2. Créer une branche
```bash
git checkout -b feature/nouvelle-fonctionnalite
```

### 3. Faire les changements
- Ajouter des tests pour nouvelles fonctionnalités
- Maintenir le style de code existant (PEP 8)
- Documenter les changements dans le `CHANGELOG.md`
- Lancer la suite de tests : `python -m pytest`

### 4. Soumettre une Pull Request
```bash
git push origin feature/nouvelle-fonctionnalite
# Créer une PR vers la branche master
```

---

## 📖 Documentation Complète

- [📘 Guide d'Installation](docs/installation.md)
- [🔧 Configuration Avancée](docs/configuration.md)
- [🎤 Guide d'utilisation](docs/utilisation.md)
- [🎙️ Référence des commandes](docs/commands.md)
- [🎙️ Recette vocale — phrases à essayer au microphone](docs/recette-vocale.md)
- [🔒 Sécurité](docs/security.md)
- [🐛 Dépannage](#-dépannage)
- [📝 Changelog](CHANGELOG.md)

---

## 🗺️ Feuille de Route

### Version 2.4 (en cours)
- ✅ Confidentialité : pas de repli vers un service en ligne, clés API hors de l'environnement
- ✅ Sûreté : confirmations, refus, touches du navigateur et clics encadrés
- ✅ Robustesse : instance unique, arrêt propre, sauvegardes, dossier des données
- ✅ Paquet et CI : licence complète, construction et installation vérifiées
- 🔄 Validation de la reconnaissance vocale avec un vrai microphone

### Version 2.3 - ✅ Terminée
- ✅ Mot déclencheur « Whisp », rappels et minuteurs, dictée, interface web utilisable
- ✅ Référence des commandes remise en accord avec le code

### Version 3.0 (idées, rien de commencé)
- 📋 Intelligence artificielle conversationnelle avancée
- 📋 Support multilingue étendu
- 📋 Interface mobile

---

## 📝 Licence

Ce projet est sous licence **GPL v3.0 ou ultérieure** - voir le fichier [LICENSE](LICENSE)
qui en contient le texte complet.

---

## 🙏 Remerciements

- **OpenAI** : Modèles Whisper et GPT
- **Mistral AI** : Modèles de langage open-source performants
- **Microsoft** : Edge-TTS
- **Piper TTS** : Synthèse vocale rapide
- **Google** : API Speech-to-Text et Text-to-Speech
- **Mozilla** : Projet Common Voice
- **Alpha Cephei** : Moteur Vosk STT

---

## 📞 Contact & Support

- **GitHub Issues** : [Signaler un bug ou proposer une fonctionnalité](https://github.com/duan78/whisp/issues)
- **Email** : support@whisp-assistant.com

---

<div align="center">

**⭐ Si ce projet vous plaît, n'hésitez pas à laisser une étoile !**

Made with ❤️ by the Whisp Team

[![GitHub stars](https://img.shields.io/github/stars/duan78/whisp?style=social)](https://github.com/duan78/whisp/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/duan78/whisp?style=social)](https://github.com/duan78/whisp/network/members)
[![GitHub issues](https://img.shields.io/github/issues/duan78/whisp)](https://github.com/duan78/whisp/issues)

**Reconnaissance vocale hors ligne • Vosk • Edge-TTS • Piper TTS • Python 3.10 à 3.14**

</div>
