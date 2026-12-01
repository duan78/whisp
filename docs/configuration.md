# 🔧 Configuration de Whisp Assistant

La quasi-totalité de la configuration se règle dans la page **Configuration** de
l'interface web (<http://127.0.0.1:5000/config>) et s'enregistre dans la base locale
`whisp_data.db`. Seules quelques variables d'environnement sont lues au démarrage de
`python main.py`.

> Ce document remplace une version antérieure qui décrivait des variables
> d'environnement jamais lues (`STT_ENGINE`, `TTS_ENGINE`, `WHISPER_MODEL`,
> `LOG_LEVEL`, `MAX_AUDIO_LENGTH`…). **Aucun réglage de moteur, de voix ou de seuil ne
> passe par une variable d'environnement.**

## 📋 Sommaire

- [L'interface web](#-linterface-web)
- [Reconnaissance vocale](#-reconnaissance-vocale-stt)
- [Synthèse vocale](#-synthèse-vocale-tts)
- [Clés API](#-clés-api)
- [Variables d'environnement](#-variables-denvironnement)
- [Emplacement des données et journaux](#-emplacement-des-données-et-journaux)
- [Préférences particulières](#-préférences-particulières)
- [Dépannage](#-dépannage)

---

## 🖥️ L'interface web

| Panneau | Contenu |
| --- | --- |
| **Général** | Préférences, statistiques, erreurs, tâches et rappels, activité récente |
| **Reconnaissance vocale** | Moteur, mot déclencheur, réglages avancés, case « Enregistrer les phrases entendues » |
| **Synthèse vocale** | Moteur, voix, vitesse, volume, test d'écoute |
| **Clés API** | OpenAI, Mistral |
| **Commandes** | Alias des commandes vocales |
| **Raccourcis personnalisés** | Phrases associées à une touche, un texte, une adresse, une application ou un script |
| **Base de données** | Tables, optimisation, sauvegarde |
| **Système** | Informations machine, projet courant |
| **Métriques STT** | Requêtes, latence et durée audio par moteur |

La page d'accueil permet de **mettre l'écoute en pause** et de la reprendre sans fermer
Whisp ; « Effacer le journal » vide aussi l'historique conservé en base.

---

## 🎤 Reconnaissance vocale (STT)

### Le moteur

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| **Vosk** + sounddevice | ✅ | Moteur par défaut : celui que le démarrage lance tant que vous n'en choisissez pas d'autre. Fonctionne sans PyAudio |
| Google Speech | ❌ | **Envoie l'audio à Google, en clair.** Ne s'active que si vous le choisissez ici. Nécessite PyAudio (Python < 3.13) |
| Whisper (API OpenAI) | ❌ | Clé OpenAI nécessaire. PyAudio |
| Whisper CT2 | ✅ | `pip install -e ".[whisper]"`. PyAudio |
| Whisper French | ✅ | Idem, optimisé pour le français |

- Le moteur affiché est celui qui **écoute réellement** : un moteur enregistré est honoré
  au démarrage ; « speechrecognition » (Google), l'ancienne valeur par défaut jamais
  décidée, ne s'applique qu'après un choix explicite de votre part.
- **Aucun échec ne bascule vers un moteur en ligne.** Si un moteur ne peut pas
  démarrer (module absent, modèle manquant, clé absente), la page indique la raison et
  l'écoute en cours n'est pas touchée ; en cas d'échec du redémarrage, le moteur précédent
  est rétabli.
- Google Speech et les moteurs Whisper utilisent **PyAudio**, qui n'existe pas pour
  Python 3.13 et plus : sous ces versions, seul Vosk est disponible.
- Sans microphone utilisable, Whisp reste en mode web et réessaie le micro toutes les
  20 secondes. Le changement de moteur relance l'écoute ; revenir à Vosk ne recharge pas
  le modèle.

### Le mot déclencheur

Par défaut « Whisp », activé. Le mot seul ouvre une fenêtre de dix secondes pour la
commande suivante. Il n'est pas requis en dictée, en traduction, pour répondre à une
confirmation, pour `stop`, ni dans le chat. Choisissez un mot que la reconnaissance entend
bien et qui ne se dit pas dans une conversation normale ; les variantes entendues (« wisp »)
et les mots de remplissage (« hey », « s'il te plaît ») sont tolérés.

### Réglages avancés

Les valeurs par défaut conviennent dans la plupart des cas. Les bornes sont appliquées
côté serveur ; « Réinitialiser » ramène les valeurs par défaut.

| Réglage | Rôle | Défaut | Bornes |
| --- | --- | --- | --- |
| `pause_threshold` | Silence (s) qui termine une phrase | 1,5 | 0,1 à 10 |
| `energy_threshold` | Seuil d'énergie pour détecter la parole | 200 | 0 à 4000 |
| `non_speaking_duration` | Durée de silence (s) pour la fin d'une phrase | 0,8 | 0,1 à 5 |
| `phrase_timeout` | Durée maximale d'une phrase (s) | 5,0 | 1 à 60 |
| `speechrecognition_silence_threshold` | Seuil de silence (Google Speech) | 0,04 | 0 à 1 |
| `whisper_silence_threshold`, `whisper_silence_chunks` | Silence de fin d'enregistrement (Whisper) | 0,04 ; 15 | 0 à 1 ; 1 à 200 |
| `vosk_silence_threshold`, `vosk_silence_chunks` | Silence de fin d'enregistrement (moteurs Vosk hérités) | 0,04 ; 15 | 0 à 1 ; 1 à 200 |
| `whisper_ct2_silence_threshold`, `whisper_ct2_silence_chunks` | Silence de fin d'enregistrement (Whisper CT2) | 0,04 ; 4 | 0 à 1 ; 1 à 200 |

Ces seuils servent aux moteurs Google Speech et Whisper. Le moteur Vosk par défaut détermine
lui-même la fin des phrases : de ces réglages, il n'utilise que le suivant.

### « Enregistrer les phrases entendues »

Décochée par défaut. Cochée, Whisp écrit dans `records/` l'audio et la transcription de
chaque phrase entendue, pour la page de fine-tuning (`/finetune`) : n'activez cette case
que le temps de constituer un jeu d'échantillons.

---

## 🔊 Synthèse vocale (TTS)

| Moteur | Hors ligne | Remarque |
| --- | --- | --- |
| **Piper** | ✅ | Par défaut. Voix neurale, modèle (~60 Mo) téléchargé au premier usage dans `~/.whisp/piper_voices` |
| **Voix système** (pyttsx3) | ✅ | SAPI5 sous Windows, espeak sous Linux |
| Edge-TTS | ❌ | Voix Microsoft. **Le texte est envoyé à Microsoft** : ce moteur ne sert que s'il est choisi |
| Google TTS | ❌ | **Le texte est envoyé à Google** : même règle |
| Coqui TTS | ✅ | Optionnel et très lourd (`pip install "coqui-tts[cpu]"`) |
| `say` (macOS), `espeak` (Linux) | ✅ | Commandes du système |

- Moteur, voix, vitesse (facteur 0,5 à 2) et volume se choisissent ici et sont conservés
  d'une session à l'autre. Un bouton de test lit une phrase.
- **Les moteurs en ligne ne sont jamais des replis automatiques.** Si le moteur choisi
  échoue (réseau coupé, module absent), la phrase passe sur un moteur disponible, hors
  ligne (Piper, puis la voix du système). Une case du panneau, « moteurs de voix en ligne
  comme repli », autorise Edge-TTS et Google TTS à servir de replis : le texte part alors
  à Microsoft ou à Google.
- Le son en cache peut être vidé depuis la page.

---

## 🔑 Clés API

Facultatives. Elles se saisissent dans **Configuration → Clés API** (OpenAI pour l'API
Whisper, Mistral pour les questions ouvertes, la traduction et la description de l'écran).

- Stockées chiffrées dans `~/.whisp/secure/api_keys.enc` ; sous Windows, la clé de
  chiffrement est scellée par DPAPI pour votre compte.
- Elles ne sont pas recopiées dans l'environnement du processus : les scripts de
  raccourcis, pip et npm ne les héritent pas.
- Le fichier `api_keys.json.example` du dépôt est vide (`{}`) : il n'y a rien à en faire.
  Un ancien `api_keys.json` en clair est migré au démarrage.

Le modèle vision de Mistral utilisé pour « décris l'écran » se règle par la variable
d'environnement `MISTRAL_VISION_MODEL` (facultative).

---

## 🌐 Variables d'environnement

Seules ces variables sont lues (voir [`config.example.env`](../config.example.env)) :
dans l'environnement, ou dans un fichier `.env` / `config.env` à la racine du dépôt — les
variables déjà présentes dans l'environnement sont prioritaires.

| Variable | Rôle | Valeur par défaut |
| --- | --- | --- |
| `WEB_HOST` | Adresse de l'interface web | `127.0.0.1` |
| `WEB_PORT` | Port de l'interface (le suivant si occupé) | `5000` |
| `WEB_TOKEN` | Jeton exigé sur chaque requête : ouvrir `http://<hôte>:<port>/?token=<jeton>` une fois, il est retenu pour la session | absent (pas de jeton) |
| `WHISP_DATA_DIR` | Dossier des données : base, sauvegardes, `records/`, `notes/`, `captures/`, verrou d'instance | la racine du dépôt |
| `WHISP_TELECHARGER_MODELES` | `1` : autorise le téléchargement du modèle Vosk complet (1,2 Go) par un chemin hérité de la reconnaissance | absent (jamais) |
| `OPEN_BROWSER` | Ouvrir l'interface dans le navigateur au démarrage | `1` |
| `FLASK_DEBUG` | Mode debug de Flask (développement) | `False` |
| `OPENAI_API_KEY`, `MISTRAL_API_KEY` | Clés API — la page Configuration est préférable | vides |
| `MISTRAL_VISION_MODEL` | Modèle vision de « décris l'écran » | `mistral-medium-latest` |

`0.0.0.0` pour `WEB_HOST` expose l'interface sur le réseau : tout appareil du réseau peut
piloter l'assistant. Whisp le signale dans le journal au démarrage et conseille de définir
`WEB_TOKEN`.

---

## 📁 Emplacement des données et journaux

Par défaut dans la racine du dépôt ; avec `WHISP_DATA_DIR`, dans ce dossier :

- `whisp_data.db` : préférences, alias, raccourcis, rappels, tâches, journal ;
- `backups/` : sauvegardes de la base créées depuis la page Base de données (les dix plus
  récentes sont conservées) ;
- `records/` : échantillons enregistrés, si l'option est activée ;
- `notes/` : notes vocales ; `captures/` : captures d'écran ;
- `whisp.lock` : verrou d'instance (une seule instance à la fois).

Dans `~/.whisp/`, quel que soit `WHISP_DATA_DIR` :

- `logs/` : journaux de l'application — `whisp_<niveau>.log`, `whisp_errors.log`. Le
  niveau par défaut est `INFO` ; il n'y a pas de variable d'environnement pour le changer ;
- `secure/` : clés API chiffrées et clé de chiffrement ;
- `piper_voices/` : voix Piper ;
- `scripts/` : scripts exécutables par les raccourcis personnalisés.

Les modèles de reconnaissance (`vosk-model-small-fr-0.22`…) sont dans `models/`, à la
racine du dépôt.

---

## ⚙️ Préférences particulières

| Préférence | Effet | Défaut | Où la régler |
| --- | --- | --- | --- |
| `mot_declencheur`, `mot_declencheur_actif` | Mot déclencheur et activation | `whisp`, activé | Panneau Reconnaissance vocale |
| `moteurs_tts_en_ligne` | `true` : Edge-TTS et Google TTS peuvent servir de repli sans avoir été choisis (texte envoyé à Microsoft ou Google) | `false` | Case du panneau Synthèse vocale |
| `saisie_libre` | `true` : une phrase qui n'est pas une commande est saisie dans la fenêtre active. **Déconseillé** avec un micro toujours à l'écoute | `false` | Sans panneau dédié : tableau des préférences (page Général) |
| `prononcer_reponses_web` | `true` : les réponses aux commandes saisies dans le chat sont prononcées | `false` | Sans panneau dédié : tableau des préférences (page Général) |
| `projet_courant` | Dossier des commandes de développement | aucun | `ouvre le projet X`, ou page Système |

---

## 🛠️ Dépannage

| Symptôme | À vérifier |
| --- | --- |
| Un moteur est grisé ou refusé | La carte indique la raison : PyAudio absent (Python 3.13+), modèle Vosk manquant (`python install_vosk_model.py`), clé absente, module non installé |
| L'interface répond « 401 » | `WEB_TOKEN` est défini : ouvrez `http://127.0.0.1:5000/?token=<votre jeton>` une fois |
| L'interface répond « 403 » | L'en-tête `Host` de la requête ne désigne pas cette machine, ou la requête vient d'un autre site : ouvrez l'interface par `http://localhost:5000` ou `http://127.0.0.1:5000` |
| Le port 5000 est occupé | Whisp essaie les ports suivants et indique dans la console lequel il a retenu |
| « Whisp est déjà en cours d'exécution » | Une instance tourne déjà ; fermez-la avant d'en relancer une |
| Un réglage ne semble pas pris en compte | Ouvrez la console du navigateur (F12) et créez un ticket depuis la page **Bugs** en recopiant le message |

---

*Pour l'installation : [installation.md](installation.md). Pour l'usage :
[utilisation.md](utilisation.md). Pour les contrôles de sécurité : [security.md](security.md).*
