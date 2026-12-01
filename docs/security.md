# Sécurité - Whisp Assistant

> Ce document décrit les contrôles **réellement en place** dans le code de la
> version 2.4.0, et ceux qui restent à faire. Il remplace une version antérieure
> qui décrivait des mécanismes inexistants (liste blanche de commandes appliquée,
> chiffrement PBKDF2 des clés, ACL Windows).
>
> Whisp pilote le clavier et la souris et exécute des commandes système à partir
> de ce qu'il entend. Sa sécurité repose sur des garde-fous, pas sur un bac à
> sable : lisez « Ce qui reste à faire » avant de lui confier un poste.

## Vue d'ensemble

| Domaine | Contrôles en place |
| --- | --- |
| Réseau | Rien ne sort de la machine par défaut : reconnaissance et synthèse hors ligne, interface liée à `127.0.0.1`, serveurs de développement liés à `127.0.0.1`, aucun téléchargement non demandé |
| Interface web | En-tête `Host` vérifié, refus des requêtes de modification venues d'un autre site, jeton facultatif (`WEB_TOKEN`), liaison hors machine signalée |
| Clés API | Chiffrées (Fernet) ; clé scellée par DPAPI sous Windows ; non recopiées dans l'environnement des sous-processus |
| Commandes | Validation des entrées, confirmations explicites, refus des dossiers sensibles comme projet courant, sous-processus sans shell et bornés dans le temps |
| Clavier, souris, écran | Touches du navigateur envoyées seulement à un navigateur au premier plan, aucun clic sans lecture de l'écran, arrêt d'urgence |
| Données | Chemins de fichiers restreints, archives extraites sans sortie du dossier cible, SQL en lecture seule par défaut, journal sans le texte dicté |

## Validation des entrées

Chaque module de commandes valide la phrase reçue avant de l'exécuter
(`InputValidator.validate_command`) :

- **enchaînement de commandes** : `;` suivi d'un mot, `&&`, `||`, `$(…)`, et un
  connecteur suivi d'une commande destructive (`& rm`, `| del`…) sont refusés. Un
  `&` ou un `|` seul entre deux mots est du texte (« R & Émilie ») et passe ;
- **caractères de contrôle** supprimés, longueur bornée (1 000 caractères pour
  une commande, 500 pour un chemin).

Ces motifs sont une défense de plus : les commandes ne passent jamais par un
shell, les processus reçoivent une liste d'arguments.

### Liste blanche de commandes : existante, non appliquée

`ALLOWED_COMMANDS` et `is_command_safe()` sont définis dans `input_validation.py`
mais **ne sont pas appelés par la chaîne de commandes**. Whisp n'a donc pas de
liste blanche : une application est lancée par son entrée du menu Démarrer
(Windows), un programme ou un script demandent une confirmation à l'ouverture.

## Clés API

```python
from api_security import get_secure_api_key, set_secure_api_key

set_secure_api_key("mistral", "…")      # stockée chiffrée
cle = get_secure_api_key("mistral")
```

- **Chiffrement** : Fernet (AES), clés stockées dans `~/.whisp/secure/api_keys.enc`.
- **Clé de chiffrement** : aléatoire, conservée dans `~/.whisp/secure/.key`.
  - sous **Windows**, elle est scellée par **DPAPI** pour le compte de
    l'utilisateur : copiée sur un autre poste ou un autre compte, elle est
    inutilisable. Elle est rescellée automatiquement au premier démarrage ;
  - sous macOS et Linux, le fichier est en `0600` : cela protège d'une fuite du
    seul fichier des clés, pas d'un accès à votre session.
- **Saisie** : de préférence dans la page **Configuration → Clés API** de
  l'interface. Les clés qui y sont saisies ne sont **pas recopiées dans
  l'environnement du processus** : les scripts de raccourcis, pip et npm ne les
  héritent pas. Les variables d'environnement `OPENAI_API_KEY` et
  `MISTRAL_API_KEY` restent lues si vous les posez vous-même.
- **Migration** : un ancien `api_keys.json` en clair est migré au démarrage vers
  le stockage chiffré. C'est pourquoi le fichier d'exemple du dépôt est vide
  (`{}`) : des clés fictives y étaient recopiées par les scripts d'installation.

## Opérations sur les fichiers

```python
from input_validation import InputValidator

validator = InputValidator()
safe_path = validator.validate_file_path("~/Documents/mon_fichier.txt")
```

- **Répertoires autorisés** : `~/Documents`, `~/Desktop`, `~/Downloads`,
  `~/Pictures`, `~/Music`, `~/Videos`, `~/OneDrive` et les dossiers temporaires.
  Le dossier personnel entier n'y est pas : il contient `~/.ssh`, `~/.aws`, les
  profils des navigateurs. Un nom sans dossier se comprend dans `~/Documents`.
- **Refusés** : `..`, les chemins système (`/etc`, `/sys`, `/proc`…), les
  guillemets, parenthèses et caractères de shell. Les liens symboliques sont
  résolus avant la vérification.
- **Confirmations demandées** :
  - `supprime le fichier X` → `confirme la suppression du fichier X` ;
  - `supprime le dossier X` non vide → `confirme la suppression du dossier X`.
    Un dossier principal (Documents, Bureau…) n'est jamais supprimé par la voix ;
  - `ouvre le fichier X` pour un programme ou un script (`.exe`, `.bat`, `.cmd`,
    `.lnk`, `.ps1`, `.py`…) → `confirme l'ouverture de X`.
- `crée un fichier X` ne tronque pas un fichier existant.
- **Archives** (`core/archives.py`) : chaque entrée est vérifiée avant la
  première écriture (chemin absolu, remontée, lien symbolique) ; une archive
  qui se dilate au-delà de 4 Gio est refusée.

## Sécurité de l'interface web

L'API exécute des commandes système : elle ne doit être joignable que depuis
cette machine, par l'interface elle-même.

- **Liaison locale** : `127.0.0.1` par défaut.
  ```bash
  WEB_HOST=127.0.0.1 python main.py   # défaut
  WEB_HOST=0.0.0.0   python main.py   # déconseillé : signalé dans le journal au démarrage
  ```
- **En-tête `Host` vérifié** : bloque le « DNS rebinding » (une page malveillante
  fait pointer son domaine vers `127.0.0.1` et appelle l'API comme si elle était
  de même origine). Un appel direct (curl, script local) passe.
- **Requêtes venues d'un autre site** : tout ce qui modifie (`POST`) et porte
  l'origine d'un autre site (en-têtes `Origin`, `Sec-Fetch-Site`) est refusé
  (403). Une page web quelconque ne peut pas piloter l'assistant.
- **Encadrement** : `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer`.
- **Jeton d'accès** (`WEB_TOKEN`) : chaque requête doit présenter le jeton, sinon
  401. Ouvrir `http://127.0.0.1:5000/?token=<jeton>` une fois : il est retenu
  pour la session du navigateur (cookie `HttpOnly`, `SameSite=Strict`). Un appel
  direct le passe dans l'en-tête `X-Whisp-Token`.
- **Ressources locales** : les styles, scripts, polices et icônes de l'interface
  sont servis depuis le dépôt, sans CDN.
- **Route `/records`** : le chemin demandé est résolu et confiné dans le dossier
  `records/` des échantillons.
- **Journal** : « Effacer le journal » supprime aussi la copie conservée en base.

## Exécution de commandes

- **Pas de shell** : plus aucun `os.system()`, aucun `shell=True` dans le code.
  Les processus reçoivent une liste d'arguments.
- **Délais** : tous les sous-processus sont bornés dans le temps ; un échec n'est
  pas annoncé comme un succès.
- **Projet courant obligatoire** pour git, pip, npm, docker et la génération de
  fichiers. Sans projet, ces commandes expliquent comment en choisir un.
- **Refusés comme projet courant** : un dossier système, un disque ou un dossier
  de premier niveau, la racine du dossier personnel et ses dossiers cachés, le
  dépôt de l'assistant et son contenu.
- **Serveurs de développement** : liaison sur `127.0.0.1` par défaut (un serveur
  distribue le dossier du projet, `.env` compris), arrêtés par « arrête les
  serveurs » et à la sortie de Whisp.
- **Confirmations** : `git reset hard` (`confirme git reset hard`), mode
  concentration, sortie de l'assistant sous toutes ses formes.

## Scripts de raccourcis (sans bac à sable)

Les raccourcis de type `script` ne permettent d'exécuter que des fichiers Python
placés dans `~/.whisp/scripts` :

- **Fichiers autorisés** : uniquement les `.py` présents dans ce répertoire (les
  chemins remontant `..` sont rejetés) ;
- **Sous-processus** : lancé avec l'interpréteur de Whisp, sans interprétation
  shell, **sans les clés API dans son environnement** ;
- **Délai** : 30 secondes ; un script qui boucle est interrompu.

```bash
~/.whisp/scripts/    # emplacement des scripts que Whisp peut exécuter
```

**Il n'y a pas de bac à sable** : un script de ce dossier s'exécute avec vos
droits. N'y placez que des scripts que vous avez lus et compris.

## Raccourcis personnalisés

Créés à la voix (« crée un raccourci mail pour ouvre gmail ») ou depuis
l'interface :

- **`commande`** : la partie « pour … » est une phrase Whisp, rejouée avec les
  mêmes garde-fous que si elle était dite. Elle ne peut pas contenir une commande
  système, et un raccourci ne peut pas se relancer lui-même ;
- **`url`** : une adresse `http://` ou `https://` seulement ;
- **`app`** : un exécutable ou un raccourci local (`.exe`, `.lnk`), jamais un
  chemin réseau ni un autre type de fichier ; validé à la création comme à
  l'exécution ;
- **`script`** : un `.py` de `~/.whisp/scripts` (ci-dessus).

## Clavier, souris et écran

- **Touches du navigateur** (F5, Ctrl+T, Ctrl+W…) : envoyées seulement si un
  navigateur est au premier plan ; sinon Whisp répond qu'il n'y en a pas. Une
  phrase comme « mets à jour les dépendances » n'appuie plus F5.
- **Raccourcis d'une application nommée** (« raccourci word gras ») : envoyés
  seulement si cette application est au premier plan. La nommer ne l'y amène pas.
- **Jamais Win+1…9** (la séquence ouvrait jusqu'à neuf applications épinglées).
- **Clic sur un élément** (« clique sur enregistrer ») : le texte est cherché à
  l'écran par OCR et doit être trouvé entier ; sinon aucun clic n'est fait et Whisp
  le dit. Un clic n'est jamais fait « au plus proche » ni sur une forme
  quelconque quand la lecture de l'écran échoue.
- **Arrêt d'urgence** : la souris dans un coin de l'écran interrompt la commande
  en cours.
- **Mise en veille** : uniquement sur la phrase exacte ; une négation (« ne mets
  pas en veille ») ne fait rien.

## Reconnaissance, synthèse et réseau

- **Reconnaissance** : Vosk, hors ligne, est le moteur par défaut. La
  reconnaissance Google — l'audio part **en clair** — ne s'active que si vous la
  choisissez dans la configuration ; aucun échec d'un moteur ne bascule vers elle.
- **Synthèse** : Piper et la voix du système sont hors ligne. Edge-TTS (texte
  envoyé à Microsoft) et Google TTS ne servent que s'ils sont choisis, ou si la
  préférence `moteurs_tts_en_ligne` vaut `true`.
- **Téléchargements** : la voix Piper (~60 Mo) au premier usage ; les modèles
  d'un moteur que vous sélectionnez. Le modèle Vosk complet (1,2 Go) ne se
  télécharge que si `WHISP_TELECHARGER_MODELES=1`.
- `install_ffmpeg.py` ne modifie pas le `PATH` et n'exécute plus de script
  téléchargé.

## Requêtes SQL

`database_commands.py` (à la racine du dépôt) n'exécute par défaut que des
requêtes en lecture. `validate_sql_query()` applique les règles suivantes :

- **Opérations autorisées** : `SELECT` et `WITH` (CTE) en tête de requête ; tout
  `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`… est rejeté, y compris dans une
  sous-requête ;
- **Multi-requêtes bloquées** : présence d'un point-virgule interdite ;
- **Commentaires retirés** avant l'analyse (`--`, `/* */`), sans pouvoir
  dissimuler une écriture dans du texte.

```python
from database_commands import validate_sql_query

validate_sql_query("SELECT * FROM records WHERE id = 1")   # autorisé
validate_sql_query("DELETE FROM records")                  # rejeté
validate_sql_query("SELECT 1; DROP TABLE records")         # rejeté
```

Un script SQL (`exécute script sql X dans base Y`) s'exécute de même en lecture
seule, dans une connexion que SQLite refuse d'écrire. Un script qui écrit n'est
exécuté qu'après « confirme l'exécution du script ». Les noms de tables et de
bases sont validés avant d'être insérés dans une requête ; les valeurs passent par
requêtes paramétrées. Les sauvegardes de la base passent par l'API de sauvegarde
de SQLite.

## Journal et confidentialité

- Le texte dicté et le texte à traduire n'entrent pas dans le journal de
  l'interface, ni leur compte rendu.
- Aucun fragment de clé API n'est écrit dans les journaux.
- Journaux de l'application : `~/.whisp/logs/` (`whisp_<niveau>.log`,
  `whisp_errors.log`). Les données (base, sauvegardes, échantillons, notes,
  captures) sont dans le dossier des données — la racine de l'application, ou
  `WHISP_DATA_DIR`.

## Menaces atténuées

| Menace | Statut | Mesure |
| --- | --- | --- |
| Injection de commandes | ✅ PROTÉGÉ | Validation, `subprocess` sans shell, délais |
| Commande pilotée depuis un site web | ✅ PROTÉGÉ | En-tête `Host`, `Origin` et `Sec-Fetch-Site`, jeton facultatif |
| Audio ou texte envoyé à un tiers | ✅ PROTÉGÉ par défaut | Moteurs en ligne sur choix explicite, jamais en repli |
| Clés API en clair | ✅ PROTÉGÉ | Fernet, clé scellée par DPAPI sous Windows |
| Injection SQL | ✅ PROTÉGÉ | Lecture seule par défaut, validation, requêtes paramétrées |
| Traversée de répertoires | ✅ PROTÉGÉ | Validation des chemins, extraction d'archives confinée |
| Commandes destructrices | ⚠️ PARTIEL | Validation des entrées, confirmations ; liste blanche non appliquée |
| Actions sur le poste par une phrase entendue | ⚠️ PARTIEL | Mot déclencheur, touches et clics encadrés ; pas de bac à sable |
| Exécution d'un script tiers | ⚠️ PARTIEL | Dossier de confiance, 30 s, sans les clés API ; pas de bac à sable |
| Except nus | ✅ PROTÉGÉ | Plus aucun `except` nu dans le code ; non vérifié par la CI à ce jour |
| Fuite de données personnelles | ✅ PROTÉGÉ | Journal sans le texte dicté, enregistrement des échantillons désactivé |

## Ce qui reste à faire

- Brancher (ou retirer) la liste blanche `ALLOWED_COMMANDS` / `is_command_safe()` :
  elle existe mais n'est pas utilisée par la chaîne de commandes.
- Un bac à sable pour les scripts de raccourcis et pour les commandes de
  développement.
- Élargir le lint de la CI (imports et variables inutilisés, `except` trop
  larges) : le code n'a pas encore été nettoyé de ce point de vue.
- macOS n'est pas vérifié ; Linux passe la suite de tests en CI, sans usage réel.
- La reconnaissance vocale n'a pas été validée avec un vrai microphone
  ([recette-vocale.md](recette-vocale.md)).

## Recommandations pour les utilisateurs

1. **Gardez l'interface sur `127.0.0.1`.** Pour un accès depuis un autre appareil,
   définissez `WEB_TOKEN` et sachez que tout appareil du réseau peut piloter
   l'assistant.
2. **Ne cochez pas « Enregistrer les phrases entendues »** sauf besoin : Whisp
   écrit alors dans `records/` l'audio et la transcription de chaque phrase.
3. **Choisissez un projet courant** qui ne contient rien d'irremplaçable pour
   essayer les commandes de développement.
4. **Ne placez dans `~/.whisp/scripts`** que des scripts que vous avez lus.
5. **Vérifiez les droits du dossier `~/.whisp`** sous macOS et Linux :
   ```bash
   chmod 700 ~/.whisp
   chmod 600 ~/.whisp/secure/*
   ```
6. **Mettez à jour** depuis les sources :
   ```bash
   cd whisp
   git pull
   pip install -r requirements.txt
   ```
   `pip-audit` s'exécute en CI (informatif) ; vous pouvez le lancer vous-même
   (`pip install pip-audit && pip-audit`).
7. **Jetez un œil aux journaux** (`~/.whisp/logs/`) après une session où Whisp a
   agi de façon inattendue, et ouvrez un ticket.

## Signalement de vulnérabilités

Pour signaler une vulnérabilité de sécurité :

1. **Ne pas créer d'issue publique**
2. Envoyer un email à : security@whisp-assistant.com
3. Inclure :
   - Description de la vulnérabilité
   - Étapes pour reproduire
   - Impact potentiel
   - Suggestion de correction

Les vulnérabilités seront traitées dans les 48h.

## Ressources

- [OWASP Python Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Python_Security_Cheat_Sheet.html)
- [Cryptography Documentation](https://cryptography.io/)
- [Bandit Security Linter](https://github.com/PyCQA/bandit)

---

*Pour les réglages : [configuration.md](configuration.md). Pour les commandes : [commands.md](commands.md).*
