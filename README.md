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

> **Plateforme** : Whisp est développé et testé sous **Windows**. Le code contient des
> adaptations macOS et Linux, mais elles ne sont pas vérifiées par la CI ni par les
> mainteneurs actuellement.

---

## 🆕 Nouveautés de la version 2.3

Whisp devient utilisable au quotidien (détail dans le [CHANGELOG](CHANGELOG.md)) :

- **Mot déclencheur « Whisp »** : l'assistant ne traite que les phrases qui lui sont
  adressées (« Whisp, ouvre le bloc-notes »). Dit seul, « Whisp » ouvre une période de dix
  secondes pendant laquelle les commandes passent sans le répéter ; le reste de ce qui se
  dit dans la pièce est ignoré. Activé par défaut, réglable dans la page Configuration.
- **Des commandes qui font ce qu'on leur demande** : une phrase qui ressemble à une commande
  ne déclenche plus de raccourci, de clic ou de saisie dans l'application au premier plan
  (« annuler » pressait Échap, « lis l'écran » démarrait le Narrateur Windows, « lance un
  pomodoro » tentait d'ouvrir une application nommée « pomodoro »…).
- **Rappels et minuteurs réels** : « Whisp, rappelle-moi de sortir les poubelles dans
  20 minutes », « rappelle-moi à 15 h 30 d'appeler Paul » — annoncés à voix haute à
  l'heure dite ; « minuteur pour les pâtes de 8 minutes », pomodoro, chronomètre.
- **Dictée** : sous Windows, les accents sont saisis directement au clavier, et le
  presse-papiers n'est plus écrasé.
- **Interface web** : la page de fine-tuning fonctionne au-delà du premier écran (actions
  par lot, suppression confirmée, export du dataset).
- **Arrêt d'urgence** : la souris dans un coin de l'écran interrompt la commande en cours.
- **Performance** : journal et métriques écrits en base par lot, plus à chaque ligne.

La version 2.2 était une remise en état complète (synthèse vocale, chaîne de commandes,
sûreté et sécurité) : voir le [CHANGELOG](CHANGELOG.md).

---

## 🌟 Fonctionnalités

- **Reconnaissance vocale hors ligne** (Vosk + sounddevice), continue, sans PyAudio.
- **Synthèse vocale** : Piper (neurale, hors ligne, par défaut), Edge-TTS (Microsoft, en ligne),
  voix du système, Google TTS ; repli automatique si un moteur échoue.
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
Les briques facultatives (Whisper CT2, OpenCV, numba) sont décrites dans
`requirements_optional.txt`.

### 4. Télécharger le modèle vocal (reconnaissance hors ligne)

```bash
python install_vosk_model.py
```

Le modèle français `vosk-model-small-fr-0.22` (~50 Mo) est installé dans `models/`.
Sans modèle, Whisp démarre quand même et reste utilisable depuis l'interface web.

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

Les clés API (facultatives) se saisissent dans la page **Configuration** de l'interface ; elles
sont stockées chiffrées dans `~/.whisp/secure`.

---

## 💡 Utilisation

Parlez après le message « L'assistant vocal est prêt », ou saisissez vos commandes dans
l'onglet **Conversation** de l'interface web (le mot déclencheur n'y est pas nécessaire).

### Adresser l'assistant : « Whisp »

Par défaut, Whisp écoute en continu mais **ne traite que les phrases qui contiennent le mot
déclencheur** :

```
Whisp, ouvre le bloc-notes     # commande précédée du mot
Whisp                          # dit seul : un bip, puis dix secondes pendant
quelle heure est-il            # lesquelles les commandes passent sans le mot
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
| `stop` | Interrompt la lecture vocale |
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
**jamais** dans le dossier de Whisp lui-même. `git reset hard` demande une confirmation
(`confirme git reset hard`).

### Comportements à connaître

- **Sans « Whisp », rien ne se passe** : une phrase prononcée dans la pièce sans le mot
  déclencheur est ignorée, sans réponse. Un « Whisp » seul est suivi d'un bip, puis de dix
  secondes pendant lesquelles les commandes passent sans le mot.
- **Pendant que Whisp parle**, le micro ignore ce qu'il entend (pour ne pas se réécouter),
  sauf `stop`. Attendez la fin de la réponse, ou dites `stop`.
- **Une phrase qui n'est pas une commande n'est pas saisie** : Whisp répond qu'il n'a pas
  reconnu la commande. Pour dicter librement, utilisez le mode dictée (`écris`).
- **Souris dans un coin de l'écran** : c'est l'arrêt d'urgence d'une commande qui déplace la
  souris ; ramenez-la au centre pour continuer.
- **Pause** : le bouton de mise en pause de l'interface suspend l'écoute ; Whisp reste ouvert.
- Les rappels, tâches et notes se créent par la voix (`aide productivité`) ; l'interface web
  les affiche dans la page Configuration. Les minuteurs vivent dans le processus : arrêter
  Whisp les efface.

---

## 🔧 Configuration

Tout se règle dans la page **Configuration** de l'interface web et est enregistré dans la base
locale `whisp_data.db` (à la racine du dépôt) :

- moteur de synthèse vocale, voix, vitesse, volume, test d'écoute ;
- moteur de reconnaissance vocale et ses paramètres (seuils, temps de pause) ;
- clés API (stockage chiffré), alias de commandes, raccourcis vocaux personnalisés ;
- projet courant, sauvegarde et optimisation de la base.

### Variables d'environnement (facultatives)

Copiez `config.example.env` en `.env` ; le fichier est chargé au démarrage de `python main.py`.

```bash
WEB_PORT=5000          # port de l'interface (les suivants sont essayés s'il est occupé)
WEB_HOST=127.0.0.1     # 0.0.0.0 expose l'interface sur le réseau : déconseillé
OPEN_BROWSER=1         # ouvrir l'interface dans le navigateur au démarrage
FLASK_DEBUG=False
OPENAI_API_KEY=        # facultatif : la page Configuration est préférable
MISTRAL_API_KEY=
```

### Moteurs pris en charge

**Reconnaissance vocale (STT)**

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| Vosk + sounddevice | ✅ | Moteur par défaut, fonctionne sans PyAudio |
| Google Speech, Whisper (API OpenAI), Whisper CT2, Whisper French | ❌ / ✅ pour CT2 | Nécessitent PyAudio, **indisponible pour Python 3.13+** ; Whisper CT2 : `pip install -r requirements_optional.txt` |

**Synthèse vocale (TTS)**

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| Piper | ✅ | Par défaut ; voix neurale, modèle téléchargé au premier usage |
| Edge-TTS | ❌ | Voix Microsoft les plus naturelles |
| Voix système (pyttsx3) | ✅ | Voix intégrée à Windows / espeak |
| Google TTS | ❌ | Repli en ligne |
| Coqui TTS | ✅ | Optionnel et très lourd (`pip install "coqui-tts[cpu]"`) |

Si le moteur choisi échoue (coupure réseau, module absent), la phrase est automatiquement
prise en charge par un moteur disponible.

### Où sont stockées les données ?

- `whisp_data.db` (racine du dépôt) : préférences, alias, raccourcis, rappels, tâches, journal.
- `~/.whisp/` : journaux (`logs/`), clés API chiffrées (`secure/`), voix Piper (`piper_voices/`),
  scripts de raccourcis (`scripts/`).
- `backups/` (racine du dépôt) : sauvegardes de la base créées depuis l'interface.

---

## 🏗️ Architecture

```
whisp/
├── 🎙️ Système Audio Universel v2.0
│   ├── universal_audio_backend.py  # Gestionnaire audio unifié
│   ├── platform_audio_config.py    # Configuration par plateforme
│   └── stt_engine_factory.py       # Factory pour moteurs STT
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
│   └── static/                      # CSS/JS assets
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
│   │   ├── database_manager.py      # Base de données SQLite
│   │   ├── api_security.py          # Sécurité API (chiffrement clés)
│   │   └── error_handler.py         # Gestion d'erreurs
│   ├── stt/finetune.py              # Pipeline fine-tuning HuggingFace
│   └── shortcuts_database.py        # Raccourcis perso (scripts sandboxés)
├── 🧪 Tests
│   ├── tests/unit/                  # Tests unitaires (config, validation, TTS, sécurité)
│   └── tests/integration/           # Tests d'intégration
└── 🔧 Utilitaires
    ├── error_handler.py             # Shim → core/error_handler
    ├── lazy_loader.py               # Chargement paresseux
    ├── logger_config.py             # Logging centralisé (fichier tournant)
    └── scripts/diagnostics/         # Scripts de diagnostic audio/performance
```

---

## 🧪 Tests

### Tests unitaires et d'intégration

```bash
pytest                      # 231 tests, sans son ni effet sur la machine
pytest --cov=.              # avec la couverture
pytest tests/unit/test_command_routing.py   # routage des commandes, projet courant
pytest tests/unit/test_web_security.py      # interface web : Host, XSS, pause
pytest tests/unit/test_tts_engines.py       # synthèse vocale
```

Les tests simulent les moteurs, le clavier et la souris : rien n'est joué, saisi ni écrit
hors de la base de test.

### Diagnostic audio

```bash
# Détection des backends, micro, modèle Vosk, backend sélectionné
python scripts/diagnostics/check_universal_audio.py
python scripts/diagnostics/check_audio_simple.py
```

---

---

## 📊 Métriques et Performance

### Optimisations Intégrées
- **faster-whisper** : Jusqu'à 4x plus rapide que Whisper standard
- **Backend audio universel** avec sélection automatique
- **Chargement paresseux** des modules lourds
- **Cache intelligent** pour réponses TTS fréquentes
- **Threading async** pour non-bloquant
- **Validation des entrées** pour sécurité

### Performance par Backend

Les chiffres dépendent surtout du matériel et du modèle. À titre d'ordre de grandeur, mesurés
sur un poste de bureau (Windows, Python 3.14) : synthèse Piper **60 à 180 ms** par phrase
à chaud, chargement du modèle ~1 à 4 s, synthèse Edge-TTS ~0,85 s (avec connexion).

---

---

## 🌐 Langues

L'interface, les commandes et les modèles par défaut sont en **français**. Les voix Piper et
Edge-TTS existent dans plusieurs langues (choisissables dans la page Configuration), mais les
commandes vocales, les réponses et le modèle Vosk installé sont français.

---

## 🔒 Sécurité

Whisp exécute des commandes système à partir de ce qu'il entend ou de ce que vous saisissez.
L'interface est donc **locale uniquement** (127.0.0.1) et sans authentification :

- l'en-tête `Host` des requêtes est vérifié (bloque le « DNS rebinding ») et la page ne peut
  pas être encadrée par un autre site (`X-Frame-Options: DENY`) ;
- ne pas régler `WEB_HOST` sur `0.0.0.0` : tout le réseau aurait accès à l'interface ;
- les clés API sont chiffrées dans `~/.whisp/secure` (le fichier de clé est à proximité :
  cela protège d'une lecture distante, pas d'un accès à votre session) ;
- les commandes de développement ne s'exécutent que dans le projet courant ;
- les scripts de raccourcis doivent se trouver dans `~/.whisp/scripts` (`.py`, 30 s max) ;
- « mode concentration », `git reset hard` et la fermeture demandent une confirmation.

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

### « Aucun modèle Vosk trouvé »

```bash
python install_vosk_model.py
```

### Le moteur vocal souhaité est grisé dans la page Configuration

La carte indique la raison (module absent, commande manquante). Par exemple pour les moteurs
Google Speech ou Whisper : ils nécessitent PyAudio, qui n'existe pas pour Python 3.13 et plus —
utilisez Vosk.

### Edge-TTS ne produit aucun son

Vérifiez la connexion, puis la version : les versions antérieures à 7.4 sont refusées par le
service Microsoft (`pip install "edge-tts>=7.4.1"`). Sans réseau, Whisp bascule seul sur Piper
ou la voix du système.

### La page de configuration est vide ou une action semble sans effet

Ouvrez la console du navigateur (F12) et créez un ticket depuis la page **Bugs** en recopiant
le message d'erreur.

---

## 🤝 Contribuer

Les contributions sont les bienvenues ! Voici comment participer :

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
- Documenter les changements
- Exécuter les tests de sécurité
- Vérifier la compatibilité multiplateforme

### 4. Soumettre une Pull Request
```bash
git push origin feature/nouvelle-fonctionnalite
# Créer une PR sur GitHub
```

---

## 📖 Documentation Complète

- [📘 Guide d'Installation](docs/installation.md)
- [🔧 Configuration Avancée](docs/configuration.md)
- [🎤 Commandes Vocales](docs/utilisation.md)
- [🔒 Sécurité](docs/security.md)
- [🐛 Dépannage](#-dépannage)

---

## 🗺️ Feuille de Route

### Version 2.1 (Actuelle) - ✅ TERMINE
- ✅ **Edge-TTS + Piper** : Moteurs TTS modernisés
- ✅ **Sécurité renforcée** : bind Flask sur 127.0.0.1, fix path traversal `/records`, suppression `exec()` des raccourcis (sandbox isolée), suppression des injections `shell=True`, chiffrement des clés API (Fernet/PBKDF2), SQL allowlist SELECT-only
- ✅ **Refactor architectural** : découpage de `window_manager.py` (package `window/`), `web_interface.py` (Flask Blueprints), `speech_recognition_module.py` (extraction `stt/finetune.py`)
- ✅ **Nettoyage** : suppression du code mort, fix du packaging (package fantôme `whisp_assistant`), séparation requirements runtime/dev
- ✅ **27 tests TTS** + tests de sécurité raccourcis (68 tests au total)
- ✅ **Backend audio universel v2.0** avec diagnostics
- ✅ Support multiplateforme (Windows, macOS, Linux)
- ✅ Reconnaissance offline avec Vosk
- ✅ Interface web moderne v2.0

### Version 2.2 (En cours)
- 🔄 Support plugins externes
- 🔄 Mode apprentissage automatique
- 🔄 Voix personnalisables avancées
- 🔄 Performance monitoring

### Version 3.0 (Futur)
- 📋 Intelligence artificielle conversationnelle avancée
- 📋 Support multilingue étendu
- 📋 Interface mobile

---

## 📝 Licence

Ce projet est sous licence **GPL v3.0** - voir le fichier [LICENSE](LICENSE) pour plus de détails.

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

- **GitHub Issues** : Pour bugs et fonctionnalités
- **Discord** : [Serveur communautaire](https://discord.gg/whisp)
- **Email** : support@whisp-assistant.com
- **Documentation** : https://docs.whisp-assistant.com

---

<div align="center">

**⭐ Si ce projet vous plaît, n'hésitez pas à laisser une étoile !**

Made with ❤️ by the Whisp Team

[![GitHub stars](https://img.shields.io/github/stars/duan78/whisp?style=social)](https://github.com/duan78/whisp/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/duan78/whisp?style=social)](https://github.com/duan78/whisp/network/members)
[![GitHub issues](https://img.shields.io/github/issues/duan78/whisp)](https://github.com/duan78/whisp/issues)

**Reconnaissance vocale offline • faster-whisper • Edge-TTS • Piper TTS • Python 3.12**

</div>
