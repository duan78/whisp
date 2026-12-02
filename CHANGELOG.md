# Changelog

All notable changes to Whisp Assistant will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.4.0] - 2026-12-03

Correctifs après audit : confidentialité, sûreté du poste, robustesse, emplacement
des données. Plusieurs comportements par défaut changent — voir « Modifié ».

**Limite de cette version : la reconnaissance vocale n'a pas été validée avec un
vrai microphone.** Les correctifs vocaux ci-dessous sont couverts par des tests qui
simulent les moteurs ; la liste des phrases à essayer soi-même, avec le résultat
attendu, se trouve dans [`docs/recette-vocale.md`](docs/recette-vocale.md).

### Sécurité

- **Reconnaissance vocale** : une quarantaine de points du module basculaient vers
  la reconnaissance Google après un échec quelconque — l'audio partait en clair et
  le moteur enregistré était réécrit. Ce moteur ne démarre plus sans un choix
  explicite de l'utilisateur dans la configuration ; plus aucun échec ne bascule
  silencieusement vers un service en ligne.
- **Interface web** : une requête de modification venue d'un autre site (en-têtes
  `Origin`, `Sec-Fetch-Site`) est refusée (403). La variable d'environnement
  `WEB_TOKEN` fait exiger un jeton : ouvrir `http://<hôte>:<port>/?token=<jeton>` une
  fois, il est retenu pour la session du navigateur. Une liaison autre que
  `127.0.0.1` est signalée au démarrage.
- **Clés API** : saisies dans l'interface, elles ne sont plus recopiées dans
  l'environnement du processus, que tous les sous-processus (scripts de raccourcis,
  pip, npm) héritaient. Sous Windows, la clé qui chiffre les clés API est scellée
  par DPAPI pour le compte de l'utilisateur (resscellée au premier démarrage).
- **Archives** : une archive ZIP n'est plus extraite hors de son dossier cible
  (chemin absolu, remontée, lien symbolique vérifiés avant la première écriture) ;
  une archive qui se dilate au-delà de 4 Gio est refusée.
- **Confirmations demandées** : suppression d'un fichier, ouverture d'un programme
  (`.exe`, `.bat`, `.cmd`, `.lnk`…), exécution d'un script SQL qui écrit
  (`confirme l'exécution du script`), sortie de l'assistant sous toutes ses formes.
- **Refus** : un projet courant dans un dossier système, à la racine du dossier
  personnel ou dans un dossier caché de celui-ci, dans le dépôt de l'assistant ou
  son contenu ; une structure de projet créée sur un dossier existant ; un raccourci
  « url » autre que `http(s)://` ; un raccourci « app » autre qu'un `.exe` ou `.lnk`
  local (jamais un chemin réseau), validé à la création comme à l'exécution.
- **Sous-processus** : tous ont un délai ; leur échec n'est plus annoncé comme un
  succès ; les 28 `except` nus du module de développement sont typés.
- `install_ffmpeg.py` ne modifie plus le `PATH` (voir « Modifié ») et n'exécute plus
  de script téléchargé.

### Confidentialité

- Le texte dicté et le texte à traduire n'entrent plus dans le journal de
  l'interface, ni leur compte rendu.
- Le modèle Vosk complet (1,2 Go) ne se télécharge plus tout seul : il s'installe
  par `python install_vosk_model.py`, ou se télécharge avec
  `WHISP_TELECHARGER_MODELES=1`. `huggingface_hub` ne s'installe plus à l'exécution.
- **Synthèse vocale** : Edge-TTS et gTTS envoient le texte à Microsoft et à Google.
  Ils ne sont plus des replis automatiques : ils ne servent que s'ils sont choisis,
  ou si la préférence `moteurs_tts_en_ligne` vaut `true`.
- `api_keys.json.example` ne contient plus de clés fictives (que les scripts
  d'installation recopiaient, l'application croyant alors en avoir) : les clés se
  saisissent dans la page Configuration de l'interface.

### Corrigé — Voix et écoute

- **Mot déclencheur** : les petits mots (« moi », « dis », « bon »…) ne sont retirés
  que comme mots entiers ; « monte le volume », « moins fort », « disque dur »,
  « bonne nuit » étaient tronqués.
- **Nombres** : 80 à 99, les centaines et les mille sont reconnus
  (« quatre-vingt-dix minutes » valait 30 minutes, « quatre-vingts minutes »
  20 secondes).
- **Arrêt de la voix** : « stop », « ok », « merci », « c'est bon »… n'interrompent
  qu'une lecture réellement en cours ; sinon ils confirment une sortie, terminent
  une traduction, sont dictés, ou restent sans réponse — ils n'arrêtent plus
  l'assistant. La ponctuation finale ajoutée par les moteurs est ignorée.
- **Écho** : pendant une lecture et 0,6 s après, le micro ignore la voix de
  l'assistant (le salut de démarrage était retranscrit).
- **Double écoute** : après un changement de moteur, la boucle de surveillance ne
  lance plus un second moteur Vosk en parallèle.
- **Dictée** : les segments sont toujours séparés par une espace ; le texte dit dans
  la même phrase que « fin de dictée » (« bonjour fin de dictée ») en fait partie ;
  « tape espace » est une touche clavier, non le début d'une dictée. Mise en forme :
  mots de ponctuation reconnus comme mots entiers, adresses intactes.
- **Volume** : Edge-TTS n'applique le volume qu'une fois ; Piper relance le
  préchargement quand la voix change, et une voix chargée n'écrase pas un choix
  plus récent.

### Corrigé — Commandes qui ne faisaient pas ce qu'on leur demandait

- **Fenêtres** : la séquence Win+1…9, qui ouvrait jusqu'à neuf applications
  épinglées, est supprimée. Une fenêtre déjà au premier plan ne reçoit aucune
  touche ; une application UWP est ramenée par le menu Démarrer ; le réglage système
  de premier plan est toujours restauré.
- **Touches du navigateur** (F5, Ctrl+T, Ctrl+W…) : elles ne s'envoient que si un
  navigateur est au premier plan — « mets à jour les dépendances » n'appuie plus
  F5 ; « ferme cette page » ferme l'onglet, pas la fenêtre. Les raccourcis d'une
  application nommée ne partent que si elle est au premier plan.
- **Souris et écran** : plus de clic sur une forme quelconque quand la lecture de
  l'écran échoue ; « clique sur le bouton enregistrer » cherche « enregistrer » ;
  « bouton droit » fait un clic droit ; rouge et bleu ne sont plus inversés ; le
  bouton est toujours relâché.
- **Phrases** : « réduis le volume » ne minimise plus la fenêtre, « ouvre le dossier
  bureau » n'affiche pas le bureau, « affiche la date » et « affiche mes notes » ne
  lancent plus d'application, « mets la vidéo en pause » ne démarre pas de minuteur.
- **Mise en veille** : elle ne réagit qu'à sa phrase exacte et refuse une négation
  (« ne mets pas en veille » suspendait le poste).
- **Git** : « git add <fichier> » et « git add . » validés comme chemins et non comme
  noms de branche ; « v1.0 » accepté ; « git branch crée X » garde X ; « git add
  install.py » n'ajoute plus tout le dépôt ; « git merge develop » ne mange plus le
  « de ».
- **Fichiers et tâches** : « crée un fichier X » ne tronque plus un fichier
  existant ; une tâche ajoutée après une suppression ne lève plus `IntegrityError` ;
  un `&` ou un `|` seul entre deux mots est du texte (« R & Émilie » était refusé).
- **Rappels** : un rappel annoncé est marqué terminé par la mise à jour de sa seule
  ligne (la réécriture complète effaçait un rappel ajouté pendant l'annonce).
- **Préférences** : une préférence supprimée disparaît (la suppression enregistrait
  la chaîne « null ») ; les réglages de reconnaissance sont bornés côté serveur et
  une valeur illisible laisse le réglage par défaut au lieu de faire ignorer les
  autres ; les réglages internes (`stt_setting_*`, `stt_engine_confirme`) restent
  hors du tableau général des préférences.
- **Narrateur** : activation et arrêt distincts, phrases explicites seulement.
- « arrête les serveurs » ne dépend plus d'un projet courant.

### Ajouté

- **`WHISP_DATA_DIR`** (variable d'environnement) : dossier des données de
  l'application — base `whisp_data.db`, sauvegardes, échantillons `records/`, notes,
  captures d'écran, verrou d'instance. Par défaut : la racine de l'application.
  Les chemins ne dépendent plus du dossier courant, qu'une commande de
  développement peut changer.
- **Instance unique** : une seconde instance est refusée (verrou `whisp.lock` sur le
  dossier des données) ; elle partageait le micro et la base.
- **Arrêt propre** : le journal est écrit et les serveurs lancés à la voix sont
  arrêtés avant la sortie, y compris à la sortie vocale et sur Ctrl+C, SIGTERM ou
  fermeture de la console.
- Les captures d'écran sont rangées dans `captures/`, dans le dossier des données.
- Les serveurs de développement (HTTP, Flask, Django) peuvent être arrêtés par
  « arrête les serveurs » et s'arrêtent avec l'assistant.
- L'interface affiche le moteur de reconnaissance réellement écouté ; le moteur par
  défaut relève les métriques et enregistre les échantillons de fine-tuning sur
  option, comme les autres moteurs.
- **Développement** : `code` et `npm` sont résolus sous Windows (`.cmd`) ; les
  chemins de black, autopep8, flake8, pylint et sphinx-quickstart sont validés
  (confinement au projet, liens symboliques compris) ; les générateurs de fichiers
  web (composant React, page HTML, CSS, JS, API REST) et de sprint valident leur nom
  et ne réécrivent jamais un fichier existant.
- **Paquet et CI** : `LICENSE` contient le texte complet de la GNU GPL version 3 (le
  paquet distribué n'emportait que l'en-tête) ; `MANIFEST.in` retire réellement les
  dossiers de données (`prune`, les motifs `global-exclude` de répertoires n'avaient
  pas d'effet) ; nouveau job « paquet » (construction, installation de la roue dans
  un environnement vierge, `pip check`, import) ; `flake8`, `bandit` et `pip-audit`
  sont épinglés ; `pip-audit` audite l'environnement installé (les contraintes de
  `requirements.txt` sont toutes en `>=`) et résume son résultat dans le job ;
  `.pre-commit-config.yaml` : syntaxe et noms indéfinis, fin de fichier et espaces
  en fin de ligne, sur les seuls fichiers préparés pour un commit.
- `docs/recette-vocale.md` : liste de phrases à essayer au microphone.

### Modifié

- **Moteur de reconnaissance au démarrage** : « vosk » (hors ligne) est le moteur par
  défaut, et celui que le démarrage lance tant que l'utilisateur n'en choisit pas un
  autre. Un moteur enregistré est honoré ; « speechrecognition » (Google, audio en
  clair), valeur par défaut historique jamais décidée, ne s'applique qu'après un
  choix explicite.
- **Reprise de l'écoute** : le modèle Vosk est conservé ; il n'est plus rechargé
  depuis le disque à chaque sortie de pause, ni toutes les 20 s quand le micro est
  indisponible.
- **Sortie** : « fini », « ciao », « stoppe »… demandent une confirmation avant de
  quitter, comme « quitter » et « au revoir ».
- **Journal de l'interface** : un lot qui n'a pas pu être écrit est remis en attente
  au lieu d'être perdu ; « Effacer le journal » supprime aussi la copie en base.
- **Sauvegardes de la base** : par l'API de sauvegarde de SQLite (un fichier copié en
  pleine écriture donnait une sauvegarde incohérente) ; les dix plus récentes sont
  conservées. Journal WAL et attente de 5 s en cas de concurrence.
- **Scripts SQL** : exécutés en lecture seule par défaut ; le chemin du script est
  confiné au projet courant (y compris `\…` et `C:…` sous Windows / Python 3.13+) ;
  le script MySQL est réellement transmis et borné dans le temps ; `mysql`,
  `mysqldump`, `psql`, `pg_dump` et `sudo` ne demandent plus de mot de passe au
  terminal (ce qui figeait la commande jusqu'au délai).
- **Serveurs de développement** : liaison sur `127.0.0.1` par défaut (un serveur
  distribue le dossier du projet, `.env` compris) ; plus de `cors` dans le
  squelette Express.
- **Scripts de raccourcis** : ils tournent avec l'interpréteur de Whisp, sans les
  clés API dans leur environnement.
- **`install_ffmpeg.py`** : il installe les exécutables dans `~/ffmpeg/bin` (Windows)
  et affiche le dossier à ajouter au `PATH` utilisateur ; il ne le modifie jamais.
  Sous macOS, Homebrew doit déjà être installé.
- **Documentation générée** : elle ne tronque pas un README existant.
- **Dépendances** : `transformers` et `torchaudio` (extra `gpu`, jamais importés)
  ainsi que l'extra `optimization` (`numba`, sans appelant depuis le retrait des
  modules `*_optimization`) sont retirés ; `pygame` (lecteur de repli) et `pyaudio`
  (moteurs hérités, Python < 3.13) sont déclarés dans le nouvel extra `audio` ;
  `GPUtil` dans l'extra `diagnostics` ; `pre-commit` dans l'extra `dev`.
- **Code mort retiré** : huit modules plus importés nulle part (`audio_optimization`,
  `base_command_module`, `cache_manager`, `command_optimization`, `lazy_loader`,
  `math_optimization`, `platform_utils`, `stt_engine_factory`), deux scripts JS non
  inclus (`accessibility-checker.js`, `aria-validator.js`) et `split_dataset()` dans
  `stt/finetune.py` ; `pyproject.toml` ne les liste plus.
- **Interface web et performances** : `/set_api_key` supprime réellement une clé
  vide du fichier chiffré, n'écrit plus deux fois et relance Whisper sous le verrou
  d'écoute ; `get_custom_shortcut_by_command` ne journalise plus de fausse erreur
  `DATABASE` sur les raccourcis texte/url/app ; les réglages du mot déclencheur sont
  mis en cache en mémoire ; ajout/retrait d'un alias ne réécrit plus toute la table ;
  `/records/<fichier>` sert par tranches (requêtes `Range`) ; `/events` espace ses
  pings à 15 s avec `Cache-Control: no-cache`.
- La suite de tests ne touche plus aux données de l'utilisateur ni au poste :
  `WHISP_DATA_DIR` et le dossier personnel sont redirigés vers un dossier temporaire
  avant tout import ; sous-processus, réseau, son et notifications sont bloqués pour
  chaque test (sauf déclaration explicite). Quatre tests à effet réel (« mets en
  veille » lançait rundll32, un vrai `git status`, un vrai bip) sont simulés.

## [2.3.1] - 2026-11-30

Correctifs de la référence des commandes : chaque phrase que l'aide et la page Commandes
annoncent fait ce qu'elle dit.

### Fixed — Raccourcis personnels

- « crée un raccourci mail pour ouvre gmail » ouvrait Gmail au lieu de créer le raccourci
  (le handler du navigateur répondait avant) ; « exécute le raccourci mail » et « lance
  le raccourci mail » répondaient « Format incorrect » (le handler clavier les prenait).
- La gestion se fait par un handler dédié, en tête de la chaîne : création, exécution par
  le nom, suppression, liste. Nouveau type « commande » : la partie « pour … » est une
  phrase Whisp, rejouée quand le raccourci est dit (`coupe le micro dans Teams`). « pour
  le texte … », « pour le site … » et « pour les touches … » donnent les types
  correspondants. Le type figure dans le formulaire de l'interface.
- Les anciennes branches écrivaient un fichier `whisp_shortcuts.json` et exécutaient son
  contenu comme une commande système, sans restriction : retirées.
- Un raccourci de type texte saisit les accents (pyautogui.write les laissait tomber).

### Fixed — Lancement d'une application

- « ouvre X » ne saisit plus le nom dans la recherche Windows ni n'appuie sur Entrée, qui
  ouvrait le premier résultat — souvent sur le web (« ouvre le rapport »). L'application
  est lancée par son entrée du menu Démarrer (Windows), sans toucher au clavier ; un nom
  inconnu est signalé sans rien ouvrir.
- « ouvre le fichier X », « ouvre le dossier X » ne partent plus pour le lancement d'une
  application de ce nom.

### Fixed — Divers

- « mets en veille » ne fonctionnait que sous Windows (appel à rundll32) : sous Linux et
  macOS, la phrase tombait en « commande non reconnue ». Chaque système a sa commande.

### Added

- « ouvre le dossier documents » (et bureau, téléchargements, images, musique, vidéos),
  « ouvre le dossier <nom> » : ouvre le dossier dans l'explorateur.
- « monte le volume », « plus fort », « baisse le volume », « moins fort ».
- Tous les alias de la page Commandes sont reconnus : un alias vaut la phrase de
  référence de sa commande (« copie ça » → « copier », « arrête de parler » → « stop »).
  La page marque « Sans effet » les groupes qu'aucune commande n'exécute pas encore.
- « crée un fichier notes » crée `notes.txt` (« crée un fichier texte notes » créait
  `texte notes.txt`).

### Changed

- « supprime le dossier X » demande une confirmation quand le dossier contient quelque
  chose ; un dossier principal (Documents, Bureau…) n'est jamais supprimé par la voix.
- « monte » et « descends » ne font défiler la page que dits seuls (« monte le volume »
  faisait défiler).

### Tests

- La suite passe sous Windows et sous Linux (CI) ; un test est ignoré sous Windows.

## [2.3.0] - 2026-11-30

Assistant utilisable au quotidien : il ne réagit plus à tout ce qu'il entend, ses rappels
et ses minuteurs fonctionnent réellement, et une commande ne déclenche plus d'action sur
une phrase qui ne la visait pas. Vérifié sur un poste Windows (Python 3.14), dans un
navigateur réel pour l'interface web, et sous Linux par la CI pour Python 3.10, 3.12 et
3.14. Non testé : microphone réel, moteur Coqui, macOS.

### Added — Mot déclencheur « Whisp »

- L'assistant ne traite une phrase vocale que si elle contient le mot déclencheur
  (« Whisp, ouvre le bloc-notes »). Dit seul, « Whisp » ouvre une période de dix secondes,
  signalée par un bip, pendant laquelle les commandes passent sans le répéter. Tout le
  reste est ignoré, sans réponse.
- Activé par défaut ; se désactive ou se change dans Configuration → Mot déclencheur, ou
  par les routes `/get_wake_word` et `/set_wake_word`. Non requis en dictée et en
  traduction, pour répondre à une confirmation, pour `stop`, ni dans le chat web.
- Reconnaissance tolérante : variantes entendues (« wisp », « ouisp »…), mots de
  remplissage (« hey », « s'il te plaît »), mots proches.

### Added — Rappels et minuteurs

- Rappels : « rappelle-moi de prendre le médicament dans 30 minutes », « rappelle-moi à
  15 h de réunion », « demain à 9 h », « le 12 mars », « lundi ». Annoncés à l'heure dite
  par la voix, une sonnerie, une notification de bureau et le journal de l'interface.
- « liste mes rappels », « supprime le rappel 3 », « supprime le rappel de réunion »,
  « supprime tous les rappels ».
- Minuteurs : « minuteur de 5 minutes », « minuteur pour les pâtes de 8 minutes », « annule
  le minuteur », « combien de temps reste-t-il » ; « lance un pomodoro » (25 minutes par
  défaut) ; chronomètre.
- Nouveau module `analyse_temps` : durées en chiffres ou en lettres (« une heure et
  demie », « 1h30 », « trois quarts d'heure »), heures (« à quinze heures trente »,
  « midi »), dates (« demain », « le 25 décembre », « lundi »).
- Page de fine-tuning : actions par lot (split, sauvegarde, suppression), « Unifier le
  split » d'un groupe, export du dataset en archive ZIP.

### Changed

- Rappels et minuteurs sont traités en tête de la chaîne de commandes : « lance un
  pomodoro » était compris comme le lancement d'une application nommée « pomodoro »,
  « définis un rappel » partait en recherche web et « combien de temps reste-t-il » était
  envoyé au modèle de langage.
- Sous Windows, la dictée envoie les caractères directement au clavier (SendInput) : le
  presse-papiers de l'utilisateur n'est plus écrasé. Sous macOS, Cmd+V remplace Ctrl+V ;
  le presse-papiers est rendu après le collage.
- Arrêt d'urgence : la souris dans un coin de l'écran interrompt la commande en cours
  (fail-safe de PyAutoGUI, qui était désactivé) et l'assistant l'annonce.
- Chemins de fichiers : les accents sont acceptés ; guillemets, apostrophe et caractères de
  shell restent refusés.
- « ajoute un événement », qui répondait « ajouté à l'agenda » sans rien faire, est retiré.

### Fixed — Commandes qui se déclenchaient à tort

Avec un micro toujours à l'écoute, chacun de ces détournements envoyait un raccourci, un
clic ou une saisie de texte à l'application au premier plan.

- Souris : « appuie sur entrée » cherchait le mot à l'écran et cliquait dessus ; « double
  clic » tombait sur le clic simple ; le défilement ne bougeait pas sous Windows ; un
  élément introuvable entraînait un clic sur l'élément le plus central de l'écran.
- Clavier : « annuler » pressait Échap ; sans visioconférence détectée, les raccourcis de
  Google Meet partaient à l'application au premier plan ; « muet » coupe le son du système.
- Navigateur : « supprime le rappel précédent » envoyait Alt+Gauche, « continue »
  Alt+Droite ; « recherche … » cherchait la lettre « r » ; « va sur xbox » n'ouvre plus le
  site « x ».
- Traduction : « traduis en anglais bonjour » activait le mode traduction avec « anglais
  bonjour » pour langue, « écris en majuscules » aussi ; sans clé API, le message d'erreur
  était saisi dans l'application active et écrasait le presse-papiers.
- Accessibilité : « lis l'écran » démarrait le Narrateur Windows ; « tape entrée » saisissait
  le mot « entrée ».
- Dictée : « arrête la dictée », « stop la dictée » ne terminaient pas la dictée.
- Les questions qui ont une réponse locale (« quels sont mes rappels ») ne partent plus au
  modèle de langage.
- Fenêtres : retrait de la navigation à l'aveugle dans la barre des tâches (Tab et Entrée
  jusqu'à dix fois).

### Fixed — Page de fine-tuning

- `displaySamples()` plantait à son deuxième appel : plus aucune pagination, vue ni action
  ne réaffichait.
- Suppression d'un échantillon : confirmation par la modale prévue, qui liste les fichiers.
- « Exporter le dataset » affichait un succès sans rien exporter.
- Dates d'enregistrement fausses (nanosecondes lues comme des secondes) ; raccourcis N et
  P annoncés dans l'aide mais absents.

### Fixed — Vérifié sur l'application en fonctionnement

- **Le chat de l'interface web** : une commande saisie dans l'onglet Conversation partait
  pour une phrase entendue au micro et, le mot déclencheur étant actif par défaut, était
  ignorée en silence. La source « web » est désormais transmise ; le test passe par la
  route réelle avec le processeur réel (le processeur factice du test existant masquait
  le défaut).
- **Fenêtres** : « affiche le bureau », « affiche toutes les fenêtres », « montre les
  applications ouvertes » commencent par un verbe d'ouverture et étaient prises pour le
  lancement d'une application de ce nom (touche Windows, saisie du nom, Entrée). La
  navigation entre applications passe en dernier. « bureau suivant » tombait sur
  « bureau ».
- **Sites connus** : la table des sites était vide dans le handler de fenêtres (import
  circulaire au chargement). « ouvre github » ouvre le site, au lieu de chercher à
  lancer une application nommée « github ».
- **Réglages de reconnaissance** : la fonction de notification s'appelait elle-même ;
  aucune des notifications du panneau ne s'affichait. La case « Enregistrer les phrases
  entendues » est ajoutée : sans elle, la page de fine-tuning ne pouvait recevoir
  aucun échantillon.
- **Tâches** : « ajoute une tâche », « liste les tâches », « termine la tâche 3 » (avec
  article) n'étaient pas reconnues.
- **Fichiers** : un nom sans dossier se résout dans `~/Documents` — dans le dossier de
  l'assistant, il y était refusé, ou y créait les fichiers selon l'emplacement de
  l'installation.
- « confirme mode concentration », la phrase que l'assistant conseille, ne correspondait
  à aucune commande.

### Performance

- Journal de l'interface web : écrit en base par lot, depuis un fil dédié — une transaction
  se faisait par ligne, sur le fil de la commande en cours.
- Métriques STT : une transaction par phrase au lieu de treize, hors du fil de la parole.
- Listes de latences et de durées audio bornées aux cent dernières valeurs.

### Documentation

- `docs/commands.md` réécrite à partir des commandes réellement reconnues par le code,
  avec la liste de ce que Whisp ne sait pas faire ; `docs/utilisation.md` réécrite (mot
  déclencheur, dictée, rappels, interface, sûreté, dépannage).
- Aide vocale mise à jour (mot déclencheur, dictée, minuteurs, visioconférence).
- Page Présentation : le formulaire de newsletter, qui affichait une inscription
  simulée, est retiré ; les liens morts mènent au README ou au suivi des problèmes ;
  les scripts de vérification d'accessibilité ne sont plus chargés par les pages.

### Tests

- 462 tests (246 en 2.2.0). Aucun test ne peut plus agir sur le poste où il tourne :
  touches, clics, presse-papiers et lancements sont neutralisés par défaut
  (`tests/conftest.py`).


## [2.2.0] - 2026-11-29

Remise en état générale : audit complet du code, de l'installation, de la sécurité et de
l'interface. Les résultats ci-dessous ont été vérifiés sur un poste Windows (Python 3.14),
dans un navigateur réel, et sous Linux via Docker pour Python 3.10, 3.12 et 3.14.

### Fixed — Synthèse vocale (module réécrit)

- **Piper TTS était un prototype non fonctionnel** : mauvais nom de module importé (`piper_tts`
  au lieu de `piper`) et fonction de synthèse vide (repli systématique sur la voix système).
  Piper est désormais réellement implémenté (voix neurale hors ligne, modèle téléchargé au
  premier usage dans `~/.whisp/piper_voices`) et devient le moteur par défaut
- **La voix système échouait au démarrage** (`CoInitialize n'a pas été appelé`) : COM est
  initialisé dans le thread de lecture ; un moteur est créé par phrase (un moteur réutilisé
  ne parlait plus) et une phrase « avalée » par SAPI est rejouée
- **Le thread de lecture mourait** si le moteur enregistré était `edge_tts`, `piper` ou
  `coqui` : tout ce qui était mis en file était perdu
- **Sans `pygame`, gTTS, Edge-TTS et Coqui ne produisaient aucun son** : la lecture passe
  maintenant par `sounddevice` (déjà requis par Vosk) et `soundfile`, `pygame` n'est plus utilisé
- **Les réponses aux commandes vocales n'étaient jamais prononcées** : `process_command()`
  renvoyait le texte, que tous les appelants se contentaient d'imprimer. La réponse est
  désormais lue (sauf pour la dictée et les comptes rendus silencieux, et sauf si le handler
  l'a déjà annoncée) ; les commandes saisies dans le chat web restent muettes par défaut
- **« stop » n'arrêtait pas Edge-TTS ni Piper** : interruption commune à tous les moteurs
- **L'adieu de fermeture était coupé** par `os._exit` : l'application attend désormais la fin
  de la lecture
- Nouveau : choix du moteur, de la voix, de la vitesse et du volume, conservés en base ;
  routes `/get_tts_engines`, `/get_tts_voices`, `/set_tts_voice`, `/set_tts_rate`,
  `/set_tts_volume`, `/test_tts`, `/clear_tts_cache` ; repli automatique d'un moteur en
  échec vers un moteur disponible ; cache des sons borné
- Coqui TTS devient optionnel (`coqui-tts`) ; modèle `fr/css10/glow-tts` retiré (absent du
  dépôt officiel)

### Fixed — Chaîne de traitement des commandes

- **8 modules de commandes ne s'exécutaient jamais** (git, développement, projet, web, base de
  données, rappels, fichiers, productivité) : le handler système renvoyait toujours
  « Commande non reconnue ». Il rend désormais la main aux handlers suivants
- **Raccourcis clavier cassés** : la table des raccourcis avait des clés en double, seuls ceux
  de Google Meet survivaient — copier, coller, couper, annuler, rétablir, enregistrer,
  imprimer et rechercher ne fonctionnaient plus. Table reconstituée (303 raccourcis) et
  complétée automatiquement dans les bases existantes
- **Déclencheurs de dictée par sous-chaîne** : « Ouvre le bloc-notes » (contient « note ») et
  « Décris l'écran » (contient « écris ») démarraient la dictée. Les déclencheurs sont
  désormais en début de phrase
- **« ouvre … », « lance … », « affiche … » étaient capturés par le handler d'accessibilité**,
  qui tapait la phrase dans la recherche Windows puis appuyait sur Entrée : bloc retiré
- **Navigation entre fenêtres** : les motifs ne capturent plus un seul mot (« ouvre le
  fichier X » donnait « fenêtre le non trouvée ») ; une application n'est lancée que sur
  « ouvre X »
- **Mode concentration** fermait de force navigateurs et messageries (perte du travail non
  enregistré) : confirmation explicite et fermeture polie
- **Confirmation de sortie** par sous-chaîne (« non, pas de token » comptait comme un « oui ») :
  réponses courtes et explicites uniquement
- Commandes exécutées **une à la fois** (voix et web ne se mélangent plus) ; pendant que
  l'assistant parle, le micro l'ignore sauf « stop » (anti-écho) ; délais limite sur les
  appels à l'API Mistral ; modèle vision `pixtral-12b-2409` (retiré) remplacé

### Added — Projet courant

- Les commandes de développement (git, pip, npm, docker, génération de fichiers…) s'exécutent
  dans un **projet courant** choisi par l'utilisateur (`ouvre le projet <nom>` ou page
  Configuration). Sans projet, elles refusent de s'exécuter : auparavant elles agissaient dans
  le dossier de Whisp lui-même (« git push » poussait le dépôt de l'assistant, « génère
  documentation » écrasait son README)
- Module git réécrit : jamais d'éditeur bloquant pour un commit sans message, `git reset hard`
  sur confirmation, refus des noms commençant par `-`, délais limite

### Changed — Comportements par défaut

- **Un texte qui n'est pas une commande n'est plus saisi dans la fenêtre active** (la saisie
  libre s'active avec la préférence `saisie_libre`)
- **L'enregistrement des phrases entendues** dans `records/` (fine-tuning) est désactivé par
  défaut (réglage STT `record_samples`)
- Le bouton de l'interface qui « désactivait » l'assistant **fermait l'application** : il
  suspend maintenant l'écoute ; Whisp reste ouvert et reprend au clic suivant

### Fixed — Reconnaissance vocale

- **Le moteur Vosk ne recevait aucun audio** : le flux était ouvert en `RawInputStream`
  (tampon brut) alors que le rappel attendait un tableau NumPy — le premier bloc levait une
  exception et le flux était abandonné
- `requests` n'était jamais importé sur le chemin actif du moteur Whisper API
- Requêtes Google sans délai limite : une connexion bloquée figeait définitivement le
  traitement (`operation_timeout = 10 s`)
- « stop », « aide », « chut »… étaient écartés comme « fragments trop courts »
- « Écris en anglais hello » démarrait la dictée au lieu de la traduction
- Le micro est réessayé toutes les 20 secondes s'il manquait au démarrage ; le changement de
  moteur STT est refusé avec un message clair si le moteur est inutilisable (PyAudio absent
  pour Python 3.13+), sans lancer de téléchargement dans la requête, avec retour au moteur
  précédent en cas d'échec

### Fixed — Interface web

- **L'onglet Conversation (chat) était inatteignable** : son panneau était imbriqué dans une
  modale masquée
- **Le chat n'affichait jamais les réponses** (il écoutait un événement que rien n'émettait) ;
  les messages arrivent désormais par le flux temps réel, l'historique est reconstitué au
  chargement, les horodatages « Invalid Date » sont corrigés, les erreurs d'envoi sont signalées
- **XSS** : les textes des commandes, réponses, logs, erreurs, alias, raccourcis et tickets
  étaient insérés en HTML — échappement partout ; schémas `javascript:` neutralisés
- **La page des tickets ne fonctionnait pas** : erreur de syntaxe JavaScript dans `bugs.js`
- Journal : historique chargé au démarrage, filtres actifs, entrées en double supprimées,
  effacement partagé avec le serveur
- Page de configuration : les thèmes ne basculaient plus, cinq boutons n'avaient aucun effet,
  la modification d'un raccourci était envoyée deux fois, l'enregistrement d'un réglage STT
  ne donnait aucun retour ; les moteurs Piper et Edge-TTS y sont proposés avec leur
  disponibilité réelle
- La détection GPU (qui importe `torch`, ~5 s) ne bloque plus `/get_all_config` (6,9 s → 15 ms)
- L'interface s'ouvre dans le navigateur au démarrage (`OPEN_BROWSER=0` pour désactiver) ; si
  le port 5000 est occupé, le suivant est utilisé au lieu de démarrer sans interface

### Changed — Sécurité

- En-tête `Host` vérifié (anti DNS rebinding) et `X-Frame-Options: DENY` : l'API exécute des
  commandes système, elle ne doit être joignable que localement
- **Injection de commande** via le repli PowerShell de mise au premier plan (texte dicté
  inséré dans le script) : le titre passe par l'environnement ; idem AppleScript sur macOS
- Plus de fragments de clé API dans les journaux ; la clé Mistral n'est plus lue une seule
  fois à l'import ; SDK `mistralai` (jamais utilisé) retiré
- `shell=True` supprimé des derniers appels (`productivity_commands`, `install_ffmpeg`)
- `.gitignore` : données utilisateur (`notes/`, `records/`, captures), rapports, réglages
  locaux des assistants de code

### Fixed — Installation, dépendances, CI

- `pip install -r requirements.txt` **échouait sur Python 3.12+** (`TTS` de Coqui exige
  Python < 3.12) et sur 3.14 (`pygame` sans wheel) — CI rouge. Dépendances réécrites :
  installables sur 3.10 à 3.14 ; retirés `TTS`, `pygame`, `openai`, `flask-cors`, `scipy`,
  `mistralai` (inutilisés) ; ajoutés `sounddevice`, `soundfile`, `requests` (utilisés mais
  non déclarés) ; `faster-whisper` devient optionnel
- `edge-tts>=7.4.1` : les versions antérieures sont refusées par le service Microsoft (403)
- **L'application ne démarrait pas sans serveur audio** : l'import de `sounddevice` (qui initialise
  PortAudio) échoue sur une machine Linux sans serveur PulseAudio. Toute erreur d'initialisation
  est désormais traitée comme « audio indisponible » et Whisp bascule en mode web uniquement
  (constaté sur les runners CI Ubuntu, corrigé et couvert par 5 tests)
- Job sécurité de la CI : `bandit` (sévérité moyenne et plus) est bloquant, `pip-audit` reste
  informatif ; les 13 constatations de `bandit` sont traitées (dont : modèle Whisper French
  téléchargé à une révision figée, téléchargement du modèle Vosk avec délai limite, champs
  autorisés filtrés à la construction de la requête SQL de mise à jour d'un ticket)
- Workflow CI refait (actions à jour, matrix Windows/Linux × 3.10/3.12/3.14, `xvfb`) ;
  40 noms indéfinis (`error_handler` non importé) corrigés
- Scripts de diagnostic lançables depuis n'importe quel dossier ; 5 scripts de vérification
  ponctuels périmés retirés ; fichiers front-end morts retirés (`script.js`,
  `config-manager.js`, `tts-models.js`, `finetune_v2.*`)
- `pyproject.toml` : `web.blueprints` embarqué, licence au format SPDX, point d'entrée
  `whisp-assistant` retiré (il ne pouvait pas fonctionner installé) ; `api_keys.json.example`
  corrigé (ses clés ne correspondaient pas à la migration)

### Tests

- 231 tests (102 avant) : routage des commandes et projet courant, interface web (Host, XSS,
  pause, réglages vocaux), synthèse vocale comportementale (les anciens tests TTS ne
  vérifiaient que l'existence des fonctions), démarrage sans serveur audio

### Connu, non traité dans cette version

- Nombre de commandes documentées dans `docs/commands.md` et `docs/utilisation.md` ne sont pas
  implémentées ; ces deux documents restent à réécrire à partir de l'aide réelle
- Handlers souris/clavier/navigateur : quelques correspondances par sous-chaîne trop larges
  (« retour », « rechercher », « annuler ») ; `docs/security.md` décrit des contrôles non en place
- Page de fine-tuning : opérations par lot, export et « Unifier » non fonctionnels
- Ressources chargées depuis des CDN (icônes, polices) : l'interface est dégradée hors ligne
- macOS et Linux non vérifiés par la CI

---

## [Non versionné] - 2026-09

### Fixed — Chat web utilisable
- **`/process_command` implémenté** : le chat de l'interface web appelait cet endpoint qui n'existait pas (404) — la saisie de commandes texte était totalement inopérante. La commande est exécutée dans le pool de threads, la réponse arrive via SSE
- **`/clear_logs` implémenté** : le bouton « effacer la conversation » du chat fonctionnait à moitié (404 côté serveur)
- Le processeur de commandes est enregistré auprès de l'interface web au démarrage (`set_command_processor`), avec création à la demande en fallback

### Fixed — Routage des commandes
- « quelle heure est-il », « quel jour sommes-nous »… partaient vers l'API Mistral (échec sans clé API) au lieu d'être résolues localement : `est_commande_analyse` ignore désormais les questions factuelles locales (`est_question_locale`)
- La date était annoncée en anglais (« Thursday 17 September ») : rendu indépendant des locales système

### Fixed — Audio
- `VoskSTTEngine` : sélection explicite d'un périphérique d'entrée avec repli (le défaut PortAudio `-1` échoue quand le micro par défaut est indisponible, ex. casque Bluetooth éteint) ; les périphériques hors WDM-KS sont essayés en premier
- Si l'écoute vocale échoue au démarrage, l'assistant bascule proprement en mode web uniquement au lieu d'afficher « en écoute continue »

### Fixed — Configuration
- **Chargement de `.env` / `config.env`** : documenté depuis toujours (`config.example.env` dit « copiez ce fichier en .env ») mais jamais lu — le chargeur est maintenant implémenté dans `main.py` (les variables d'environnement réelles gardent la priorité)
- `main.py` ne force plus gTTS comme moteur TTS au démarrage : le moteur sauvegardé en base (ou le meilleur défaut plateforme) est respecté ; en cas d'échec d'initialisation, repli pyttsx3 (offline) avant edge-tts/gTTS
- README : suppression de la fausse documentation `STT_ENGINE`/`TTS_ENGINE` (non lus — la config des moteurs passe par l'interface web, persistée en SQLite)

### Fixed — Triggers sortie/aide
- Les mots génériques (« stop », « fin », « au revoir », « arrêter »…) déclenchaient l'arrêt de l'assistant par simple substring : « note fin de semaine » ou « cherche un bouton stop » arrêtaient l'application. Ces mots ne réagissent plus qu'en correspondance exacte ; les phrases explicites (« quitte l'assistant », « ferme le programme »…) restent en substring
- « aide » n'affiche plus l'aide au milieu d'une phrase (« recherche aide juridique ») : correspondance exacte ou préfixe « aide … » uniquement

### Added
- `tests/unit/test_web_chat.py` : 29 tests (endpoints chat, rejet commandes vides/trop longues, routage local vs IA, date en français, triggers sortie/aide) — 102 tests au total

---

## [2.1.0] - 2026-07

### Added
- **Moteurs TTS modernisés**
  - **Edge-TTS** : moteur online Microsoft de haute qualité (prioritaire)
  - **Piper TTS** : synthèse offline rapide et de qualité
  - 27 tests TTS dédiés (`tests/unit/test_tts_engines.py`)
- **Tests de sécurité** : `tests/unit/test_shortcuts_security.py` (validation path traversal, injection, isolation)

### Changed — Sécurité
- Interface web : bind sur `127.0.0.1` par défaut au lieu de `0.0.0.0` (configurable via `WEB_HOST`)
- Correction du path traversal sur la route `/records/<filename>` (vérification `realpath`)
- Suppression de l'exécution de code arbitraire (`exec()`) des raccourcis personnalisés : remplacée par un répertoire de confiance (`~/.whisp/scripts`) avec exécution isolée par subprocess (timeout 30s, `.py` uniquement, path traversal bloqué)
- Suppression des injections shell (`shell=True`) dans `window_manager`, `productivity_commands`, `database_commands`
- Clés API : stockage chiffré via `APIKeyManager` (Fernet/PBKDF2) au lieu du plaintext `api_keys.json`
- SQL utilisateur : allowlist stricte SELECT-only (`validate_sql_query`), anti multi-statement, anti commentaire

### Changed — Architecture (refactor)
- Découpage de `window_manager.py` (1862 lignes) en package `window/` : `commands`, `focus`, `monitors`, `enumeration`, `active_app`
- Découpage de `web_interface.py` (2715 lignes) via Flask Blueprints : `web/blueprints/{bugs, shortcuts, aliases, finetune}` + `web/state.py`
- Extraction de `stt/finetune.py` (pipeline fine-tuning HuggingFace) depuis `speech_recognition_module.py`
- Shims de compatibilité : les imports existants (`from window_manager import ...`, etc.) continuent de fonctionner

### Removed
- Code mort : `command_processor_v2.py`, `audio_backend_manager.py`, `vosk_audio_handler.py`, 4× `migrate_*.py`, `setup.py`, fichier `nul`
- Artefacts de génération : 11 fichiers `.md` de rapports ponctuels
- Imports `whisp_assistant.*` morts (le package n'existait pas) nettoyés dans 7 fichiers
- Outils dev retirés de `requirements.txt` (déplacés vers `requirements-dev.txt`)

### Fixed
- Packaging : suppression du package fantôme `whisp_assistant` de `pyproject.toml` (coverage et `pytest` fonctionnent désormais par défaut)
- Harmonisation de la licence : classifier corrigé MIT → GPL v3 dans `pyproject.toml`

---

## [2.0.0] - 2026-01

### Added
- **Sécurité critique**
  - Validation systématique de toutes les entrées utilisateur
  - Stockage chiffré des clés API avec PBKDF2-HMAC-SHA256 (100k itérations)
  - Whitelist de commandes autorisées
  - Validation des chemins de fichiers avec protection contre traversée
  - Remplacement de tous les `os.system()` par `subprocess.run()`

- **Cross-platform**
  - Module `app_detector.py` pour détection automatique des applications
  - Module `platform_utils.py` pour gestion unifiée des fenêtres (Windows/macOS/Linux)
  - Support natif de Python 3.12
  - Fallbacks pour macOS et Linux

- **Qualité de code**
  - Module `logger_config.py` pour logging structuré avec rotation
  - Classe `WhispConfig` thread-safe pour la configuration
  - Infrastructure de tests complète avec pytest
  - Tests unitaires et d'intégration
  - Couverture de code visée > 60%

- **Documentation**
  - Documentation de sécurité complète (`docs/security.md`)
  - Changelog détaillé
  - Configuration pyproject.toml améliorée

### Changed
- **Mises à jour majeures**
  - Flask 2.2 → 3.0
  - NumPy 1.21 → 1.26
  - Pillow 8.0 → 10.0
  - SpeechRecognition 3.8 → 3.10
  - pyttsx3 2.90 → 2.91
  - gTTS 2.2 → 2.5
  - pygame 2.1 → 2.5
  - TTS 0.17 → 0.22

- **Architecture**
  - Refactorisation de `config.py` avec pattern singleton
  - Élimination des variables globales
  - Injection de dépendances pour les modules de commandes
  - Imports conditionnels pour win32/pyobjc selon l'OS

### Fixed
- **Vulnérabilités de sécurité**
  - Injection de commandes via `os.system()` (CVE-2024-XXXX)
  - Clés API stockées en clair dans `config.py`
  - Traversée de répertoires dans les opérations fichiers
  - Commandes dangereuses non filtrées

- **Bugs critiques**
  - Memory leaks dans les streams audio (Vosk, Whisper)
  - Conversions audio incorrectes (sounddevice compatibility)
  - Seuil de détection vocal inadapté
  - Imports cycliques entre modules

- **Portabilité**
  - Chemins Windows hardcodés (PyCharm, Visual Studio, etc.)
  - Dépendances exclusives à pywin32
  - Fichiers de configuration .only Windows

### Security
- Clés API chiffrées avec PBKDF2 (256-bit)
- Whitelist de 40+ commandes autorisées
- Validation de tous les chemins de fichiers
- Remplacement de 100% des `os.system()`
- Logs sécurisés (pas de données sensibles)

### Removed
- Variables globales dans `config.py` (remplacées par WhispConfig)
- `os.system()` (remplacé par `subprocess.run()`)
- Chemins hardcodés (remplacés par app_detector)
- Clés API en clair (remplacées par stockage chiffré)

### Deprecated
- Anciennes fonctions de configuration (marquées comme deprecated)
- `api_keys.json` (migré automatiquement vers stockage chiffré)

### Performance
- Logging asynchrone pour éviter les blocages
- Cache LRU pour les requêtes répétées
- Context managers pour les connexions DB
- Optimisation des imports

---

## [1.0.0] - 2025-10-22

### Added
- Première version publique de Whisp Assistant
- Reconnaissance vocale en ligne (Google, Whisper)
- Synthèse vocale (gTTS, pyttsx3, Coqui TTS)
- Reconnaissance offline (Vosk)
- Commandes système (lancer applications, fichiers, etc.)
- Interface web avec Flask
- Mode dictée et traduction
- Base de données pour historique et préférences
- Support multi-langues (français, anglais, etc.)

### Known Issues
- Vulnérabilités de sécurité critiques
- Dépendances obsolètes
- Non-portable (Windows-only)
- Memory leaks
- Code avec 49+ except clauses nues

---

## [Future Versions]

Rien de ce qui suit n'est commencé. La feuille de route à jour est celle du
[README](README.md).

### Version 3.0 (idées)
- [ ] Intelligence artificielle conversationnelle avancée
- [ ] Support multilingue étendu
- [ ] Interface mobile

### Autres idées
- [ ] Architecture de plugins
- [ ] Support des intents NLP
- [ ] Mode apprentissage automatique
- [ ] Voix personnalisables avancées

---

## Convention de Versioning

- **MAJOR** : Changements breaking dans l'API ou architecture
- **MINOR** : Nouvelles fonctionnalités rétrocompatibles
- **PATCH** : Corrections de bugs rétrocompatibles

Les versions de sécurité (2.0.X, 2.1.X) sont prioritaires.

---

## Migration depuis 1.0

### Pour les utilisateurs

1. **Mettre à jour les dépendances**
   ```bash
   pip install --upgrade -r requirements.txt
   ```

2. **Migrer les clés API**
   - Automatique au premier démarrage
   - Vérifier : `~/.whisp/secure/api_keys.enc`

3. **Vérifier la configuration**
   ```python
   from config import get_config
   config = get_config()
   print(config.get_stt_engine())
   ```

### Pour les développeurs

1. **Mettre à jour les imports**
   ```python
   # Ancien
   from config import running, set_running

   # Nouveau
   from config import get_config
   config = get_config()
   running = config.get_running()
   ```

2. **Ajouter la validation**
   ```python
   from input_validation import InputValidator, ValidationError

   validator = InputValidator()
   try:
       command = validator.validate_command(user_input)
   except ValidationError as e:
       return f"Erreur: {e}"
   ```

3. **Utiliser le logging**
   ```python
   from logger_config import get_logger
   logger = get_logger(__name__)
   logger.info("Message")
   ```

---

## Support

Pour de l'aide :
- Documentation : `docs/`
- Issues : [GitHub Issues](https://github.com/duan78/whisp/issues)
