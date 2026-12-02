"""
Module de commandes pour les bases de données
"""

import subprocess
import os
import re
import time
import sqlite3
import contextlib
from input_validation import InputValidator, ValidationError
from project_management_commands import est_chemin_du_projet

validator = InputValidator()

# Délais des commandes système et des clients SGBD. Ils s'exécutent sous le verrou
# des commandes : un client qui attend une saisie figeait la voix et le chat.
TIMEOUT_SERVICE_S = 120        # net start / stop, service
TIMEOUT_CLIENT_S = 300         # mysql, psql, mysqldump, pg_dump, mongodump

# Phrase qui autorise l'exécution d'un script qui écrit dans la base
CONFIRMATION_SCRIPT = "confirme l'exécution du script"

# Un client lancé par Whisp ne demande jamais de mot de passe : « -p » sans valeur
# (mysql, mysqldump), l'absence de « -w » (psql, pg_dump) ou l'absence de « -n » (sudo)
# le faisait lire le terminal — CONIN$ sous Windows, /dev/tty ailleurs — et non
# l'entrée standard, fermée. La commande restait suspendue jusqu'à son délai. Le mot
# de passe se donne au client lui-même, dans son fichier de configuration.
_MOTIF_MOT_DE_PASSE = re.compile(
    r"access denied|accès refusé|password authentication failed|no password supplied", re.IGNORECASE)


def validate_table_name(name: str) -> bool:
    """Validate SQL table names to prevent SQL injection"""
    if not name:
        return False
    # Table names must: start with letter or _, contain only letters/numbers/_$, max 128 chars
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name):
        return False
    if len(name) > 128:
        return False
    # Reserved keywords check
    reserved = {'select', 'insert', 'update', 'delete', 'drop', 'create', 'alter', 'truncate'}
    if name.lower() in reserved:
        return False
    return True


def validate_db_name(name: str) -> bool:
    """Validate database file names"""
    if not name:
        return False
    # Allow alphanumeric, underscore, hyphen, and .db extension
    if not re.match(r'^[a-zA-Z0-9_\-\.]+$', name):
        return False
    if '..' in name:  # Prevent path traversal
        return False
    if name.startswith('-'):  # Jamais une option des clients SGBD (mysqldump -u root -p <nom>)
        return False
    return True


def validate_db_user(name: str) -> bool:
    """Valide un nom d'utilisateur de base de données passé à un client SGBD."""
    return bool(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.\-]{0,63}', name or ''))


# La base visée vient après « base », « base de données » ou « sqlite » — ou, seule, en fin
# de phrase après « dans ». Prendre le premier mot après « dans » donnait « la » pour
# « dans la base test » et « dans » pour « sqlite dans test ». Après « sqlite », un mot clé
# SQL est le début de la requête (« exécute requête sqlite SELECT … »), pas un nom de base.
_MOTS_CLES_SQL = r"dans|select|with|pragma|insert|update|delete|drop|create|alter|replace|attach"
_MOTIF_BASE_NOMMEE = re.compile(
    r"(?:base(?:\s+de\s+donn[ée]es)?|sqlite)\s+(?:nomm[ée]e|appel[ée]e)?\s*[\"']?(?!(?:" + _MOTS_CLES_SQL + r")\b)([\w.\-]+)",
    re.IGNORECASE)
_MOTIF_BASE_EN_FIN = re.compile(
    r"\bdans\s+(?:la\s+)?(?:base\s+)?(?:de\s+donn[ée]es\s+)?[\"']?([\w.\-]+)\s*[.!?]?\s*$",
    re.IGNORECASE)
_MOTIF_TABLE = re.compile(r"\btable\s+(?:nomm[ée]e|appel[ée]e)?\s*[\"']?([\w.\-]+)", re.IGNORECASE)
# La requête s'arrête là où commence la mention de la base (« … dans test », « … base test »)
_MOTIF_REQUETE = re.compile(
    r"requ[êe]te\s+(?:sqlite|sql)?\s*[\"':]?(.+?)(?:\s+(?:dans|base|sqlite)\b.*|$)",
    re.IGNORECASE | re.DOTALL)


def _nom_de_base(texte):
    """Nom de la base de données visée par la phrase, ou None."""
    correspondance = _MOTIF_BASE_NOMMEE.search(texte) or _MOTIF_BASE_EN_FIN.search(texte)
    return correspondance.group(1) if correspondance else None


def validate_sql_query(query: str) -> bool:
    """Valide une requête SQL utilisateur (allowlist stricte : SELECT seul).

    Seules les requêtes en lecture seule sont autorisées : elles doivent
    commencer par SELECT (ou WITH pour les CTE), ne contenir aucun mot-clé
    d'écriture, ni instruction multiple, afin d'éviter toute modification
    ou exfiltration de données.
    """
    if not query:
        return False
    # Retirer les commentaires SQL (-- et /* */) pour éviter les contournements
    cleaned = re.sub(r'--[^\n]*', '', query)
    cleaned = re.sub(r'/\*.*?\*/', '', cleaned, flags=re.DOTALL).strip()
    if not cleaned:
        return False
    query_stripped = re.sub(r'\s+', ' ', cleaned).upper()
    # Autoriser uniquement SELECT (et WITH ... SELECT pour les CTE)
    if not (query_stripped.startswith('SELECT') or query_stripped.startswith('WITH')):
        return False
    # Refuser les instructions multiples (séparateur ;)
    if ';' in cleaned.rstrip(';'):
        return False
    # Refuser tout mot-clé de modification : SQLite accepte les CTE en tête
    # d'instruction d'écriture (WITH c AS (SELECT 1) DELETE FROM t), il ne
    # suffit donc pas de vérifier le premier mot. Les littéraux de chaîne sont
    # retirés avant la vérification pour éviter les faux positifs.
    no_literals = re.sub(r"'(?:[^']|'')*'", "''", cleaned)
    if re.search(r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b',
                 no_literals, re.IGNORECASE):
        return False
    return True

def _sql_sans_texte(script: str) -> str:
    """Le script SQL débarrassé de ses commentaires et de ses chaînes et identifiants
    entre guillemets : il n'en reste que des mots-clé, des noms et des opérateurs."""
    sortie, i, n = [], 0, len(script)
    while i < n:
        c = script[i]
        if script.startswith("--", i):                 # commentaire jusqu'en fin de ligne
            i = script.find("\n", i)
            i = n if i < 0 else i
        elif script.startswith("/*", i):               # commentaire encadré
            i = script.find("*/", i + 2)
            i = n if i < 0 else i + 2
        elif c in "'\"`[":                             # chaîne ou identifiant entre guillemets
            fermant = "]" if c == "[" else c
            i += 1
            while i < n and script[i] != fermant:
                i += 2 if c != "[" and script[i] == c else 1     # « '' » est une apostrophe
            i += 1
            sortie.append("''" if c == "'" else " ")
        else:
            sortie.append(c)
            i += 1
    return "".join(sortie)

_MOTS_ECRITURE = re.compile(
    r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX)\b', re.IGNORECASE)

def validate_sql_script(script: str) -> bool:
    """Valide un script SQL de plusieurs instructions (« exécute script sql ») :
    lecture seule. Chaque instruction doit être une consultation (SELECT, WITH…
    SELECT, PRAGMA) et aucun mot-clé d'écriture ne doit apparaître. Un script qui
    écrit ne passe qu'après « confirme l'exécution du script »."""
    sans_texte = _sql_sans_texte(script or "")
    if _MOTS_ECRITURE.search(sans_texte):
        return False
    instructions = [partie.strip() for partie in sans_texte.split(";") if partie.strip()]
    return bool(instructions) and all(
        instruction.upper().startswith(("SELECT", "WITH", "PRAGMA")) for instruction in instructions)

def _run(args, timeout, entree=None):
    """Lance une commande système : (résultat, None), ou (None, message) si elle est
    absente, dépasse le délai, échoue ou rend un code de sortie non nul. Sans entrée
    à lui transmettre, l'entrée standard est fermée : rien n'attend alors une saisie."""
    options = {"input": entree} if entree is not None else {"stdin": subprocess.DEVNULL}
    try:
        resultat = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, **options)
    except FileNotFoundError:
        return None, f"« {args[0]} » n'est pas installé ou absent du PATH"
    except subprocess.TimeoutExpired:
        return None, f"« {' '.join(args[:2])} » a dépassé {timeout} secondes et a été abandonnée"
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"Erreur système : {e}"
    if resultat.returncode != 0:
        message = (resultat.stderr or resultat.stdout or f"code de sortie {resultat.returncode}").strip()[:300]
        return None, message + _aide_mot_de_passe(args[0], message)
    return resultat, None


def _aide_mot_de_passe(client, message):
    """Fin du message d'échec quand un client MySQL ou PostgreSQL réclame un mot de
    passe : Whisp ne le demandera pas à la console, il faut le configurer côté client."""
    if not _MOTIF_MOT_DE_PASSE.search(message or ""):
        return ""
    if client in ("psql", "pg_dump"):
        return (" — Whisp ne demande jamais le mot de passe à la console : inscrivez-le dans "
                "%APPDATA%\\postgresql\\pgpass.conf sous Windows, ~/.pgpass ailleurs")
    return (" — Whisp ne demande jamais le mot de passe à la console : enregistrez-le avec "
            "« mysql_config_editor set --login-path=client --user=<nom> --password »")

def _utilisateur(texte, defaut):
    """Le nom d'utilisateur dit dans la commande (« utilisateur root »), ou None s'il est invalide."""
    user = defaut
    match_user = re.search(r"utilisateur\s+(?:nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
    if match_user:
        user = match_user.group(1).strip()
    return user if validate_db_user(user) else None

def executer_commande_database(texte):
    """Exécute des commandes liées aux bases de données"""
    try:
        # Validate the command before processing
        texte = validator.validate_command(texte)
        texte = texte.lower()
    except ValidationError as e:
        return f"Commande non autorisée: {str(e)}"
    
    # ===== COMMANDES SQLITE =====
    if "crée base de données sqlite" in texte or "nouvelle base sqlite" in texte:
        # Extraire le nom de la base de données
        match = re.search(r"(?:base de données|base|sqlite)\s+(?:nommée|appelée)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            db_name = match.group(1).strip()
            if not db_name.endswith('.db'):
                db_name += '.db'

            # Validate database name
            if not validate_db_name(db_name):
                return "Nom de base de données invalide"

            try:
                # Créer une connexion à la base de données (la crée si elle n'existe pas)
                with sqlite3.connect(db_name) as conn:
                    pass
                return f"Base de données SQLite '{db_name}' créée"
            except (sqlite3.Error, PermissionError) as e:
                return f"Erreur lors de la création de la base de données SQLite : {str(e)}"
        else:
            return "Nom de base de données non spécifié"
    
    elif "crée table" in texte and ("sqlite" in texte or "base" in texte):
        # Extraire le nom de la table et de la base de données
        correspondance_table = _MOTIF_TABLE.search(texte)
        table_name = correspondance_table.group(1) if correspondance_table else None
        db_name = _nom_de_base(texte)

        if table_name and db_name:
            if not db_name.endswith('.db'):
                db_name += '.db'

            # Validate inputs
            if not validate_table_name(table_name):
                return "Nom de table invalide"
            if not validate_db_name(db_name):
                return "Nom de base de données invalide"

            try:
                # Créer une connexion à la base de données avec context manager
                with sqlite3.connect(db_name) as conn:
                    cursor = conn.cursor()

                    # Créer une table simple avec un ID et un nom
                    cursor.execute(f'''
                    CREATE TABLE IF NOT EXISTS {table_name} (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    ''')

                    conn.commit()

                return f"Table '{table_name}' créée dans la base de données '{db_name}'"
            except sqlite3.OperationalError as e:
                return f"Erreur opérationnelle sur la base de données : {str(e)}"
            except sqlite3.Error as e:
                return f"Erreur lors de la création de la table : {str(e)}"
            except PermissionError:
                return "Permission refusée pour accéder à la base de données"
        else:
            return "Nom de table ou de base de données non spécifié"
    
    elif "exécute requête sqlite" in texte:
        # Extraire la requête et la base de données
        correspondance_requete = _MOTIF_REQUETE.search(texte)
        db_name = _nom_de_base(texte)

        if correspondance_requete and db_name:
            query = correspondance_requete.group(1).strip()
            if not db_name.endswith('.db'):
                db_name += '.db'

            # Validate inputs
            if not validate_db_name(db_name):
                return "Nom de base de données invalide"

            # Allowlist stricte : SELECT uniquement (lecture seule)
            if not validate_sql_query(query):
                return "Seules les requêtes SELECT (en lecture seule) sont autorisées"

            try:
                # Créer une connexion à la base de données avec context manager
                with sqlite3.connect(db_name) as conn:
                    cursor = conn.cursor()

                    # Exécuter la requête
                    cursor.execute(query)

                    # Récupérer les résultats (SELECT)
                    results = cursor.fetchall()

                    # Formater les résultats
                    if results:
                        result_str = "\n".join([str(row) for row in results])
                        return f"Résultats de la requête :\n{result_str}"
                    else:
                        return "La requête n'a retourné aucun résultat"
            except sqlite3.OperationalError as e:
                return f"Erreur opérationnelle sur la base de données : {str(e)}"
            except sqlite3.DatabaseError as e:
                return f"Erreur dans la requête SQL : {str(e)}"
            except sqlite3.Error as e:
                return f"Erreur lors de l'exécution de la requête : {str(e)}"
            except PermissionError:
                return "Permission refusée pour accéder à la base de données"
        else:
            return "Requête ou base de données non spécifiée"
    
    # ===== COMMANDES MYSQL =====
    elif "lance mysql" in texte or "démarre mysql" in texte:
        args = ["net", "start", "MySQL"] if os.name == 'nt' else ["sudo", "-n", "service", "mysql", "start"]
        _, erreur = _run(args, TIMEOUT_SERVICE_S)
        if erreur:
            return f"Erreur lors du démarrage du service MySQL : {erreur}"
        return "Service MySQL démarré"
    
    elif "arrête mysql" in texte or "stoppe mysql" in texte:
        args = ["net", "stop", "MySQL"] if os.name == 'nt' else ["sudo", "-n", "service", "mysql", "stop"]
        _, erreur = _run(args, TIMEOUT_SERVICE_S)
        if erreur:
            return f"Erreur lors de l'arrêt du service MySQL : {erreur}"
        return "Service MySQL arrêté"
    
    elif "exécute script sql" in texte or "exécution du script sql" in texte:
        # « exécute script sql f dans base b » ; « confirme l'exécution du script sql f
        # dans base b » exécute aussi un script qui écrit dans la base
        confirme = CONFIRMATION_SCRIPT in texte
        # Extraire le nom du fichier SQL
        match = re.search(r"script\s+(?:sql|nommé|appelé)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte)
        if match:
            sql_file = match.group(1).strip()
            if not sql_file.endswith('.sql'):
                sql_file += '.sql'
            
            # Déterminer le type de base de données
            db_type = "mysql"  # Par défaut
            if "sqlite" in texte:
                db_type = "sqlite"
            elif "postgresql" in texte or "postgres" in texte:
                db_type = "postgresql"

            # Valider le chemin du fichier SQL pour tous les SGBD (anti-traversal) : un
            # chemin du projet courant. Sous Python 3.13+, « \fichier » et « C:fichier »
            # ne sont plus « absolus » pour os.path.isabs et passaient le contrôle
            if not est_chemin_du_projet(sql_file):
                return "Chemin de fichier SQL non autorisé"

            # Lire le script. Sans confirmation, seules les consultations y sont exécutées :
            # il était auparavant exécuté tel quel, DROP TABLE et DELETE compris
            try:
                with open(sql_file, 'r', encoding='utf-8') as f:
                    sql_script = f.read()
            except FileNotFoundError:
                return f"Fichier SQL '{sql_file}' non trouvé"
            except (OSError, UnicodeDecodeError) as e:
                return f"Fichier SQL '{sql_file}' illisible : {e}"
            if not confirme and not validate_sql_script(sql_script):
                return (f"Le script SQL '{sql_file}' n'est pas une simple consultation (SELECT, "
                        f"WITH, PRAGMA) : sans confirmation, il n'est pas exécuté. Dites "
                        f"« {CONFIRMATION_SCRIPT} sql {sql_file} » pour l'exécuter.")

            try:
                if db_type == "sqlite":
                    # Extraire le nom de la base de données
                    db_name = _nom_de_base(texte)
                    if not db_name:
                        return "Nom de base de données SQLite non spécifié"
                    if not db_name.endswith('.db'):
                        db_name += '.db'
                    if not validate_db_name(db_name):
                        return "Nom de base de données invalide"

                    # Exécuter le script avec context manager
                    try:
                        if confirme:
                            with contextlib.closing(sqlite3.connect(db_name)) as conn, conn:
                                conn.executescript(sql_script)
                        else:
                            if not os.path.isfile(db_name):
                                return f"Base de données '{db_name}' non trouvée"
                            # Connexion en lecture seule : SQLite lui-même refuse alors toute écriture
                            with contextlib.closing(
                                    sqlite3.connect(f"file:{db_name}?mode=ro", uri=True)) as conn:
                                conn.executescript(sql_script)
                        return f"Script SQL '{sql_file}' exécuté sur la base SQLite '{db_name}'"
                    except sqlite3.OperationalError as e:
                        return f"Erreur opérationnelle sur la base de données : {str(e)}"
                    except sqlite3.Error as e:
                        return f"Erreur lors de l'exécution du script : {str(e)}"

                elif db_type == "mysql":
                    # Extraire les informations de connexion
                    user = _utilisateur(texte, "root")
                    if user is None:
                        return "Nom d'utilisateur invalide"

                    # Le script est transmis sur l'entrée standard : sans lui, mysql
                    # attendait indéfiniment, et le succès était annoncé quand même.
                    # Sans « -p » : il demanderait le mot de passe dans le terminal
                    _, erreur = _run(["mysql", "-u", user], TIMEOUT_CLIENT_S, entree=sql_script)
                    if erreur:
                        return f"Erreur lors de l'exécution du script MySQL : {erreur}"
                    return f"Script SQL '{sql_file}' exécuté sur MySQL"

                elif db_type == "postgresql":
                    user = _utilisateur(texte, "postgres")
                    if user is None:
                        return "Nom d'utilisateur invalide"

                    # « -w » : jamais de demande de mot de passe dans le terminal
                    _, erreur = _run(["psql", "-w", "-U", user, "-f", sql_file], TIMEOUT_CLIENT_S)
                    if erreur:
                        return f"Erreur lors de l'exécution du script PostgreSQL : {erreur}"
                    return f"Script SQL '{sql_file}' exécuté sur PostgreSQL"
            except Exception as e:
                return f"Erreur lors de l'exécution du script SQL : {str(e)}"
        else:
            return "Nom de fichier SQL non spécifié"
    
    # ===== COMMANDES MONGODB =====
    elif "lance mongodb" in texte or "démarre mongodb" in texte:
        args = ["net", "start", "MongoDB"] if os.name == 'nt' else ["sudo", "-n", "service", "mongod", "start"]
        _, erreur = _run(args, TIMEOUT_SERVICE_S)
        if erreur:
            return f"Erreur lors du démarrage du service MongoDB : {erreur}"
        return "Service MongoDB démarré"
    
    elif "arrête mongodb" in texte or "stoppe mongodb" in texte:
        args = ["net", "stop", "MongoDB"] if os.name == 'nt' else ["sudo", "-n", "service", "mongod", "stop"]
        _, erreur = _run(args, TIMEOUT_SERVICE_S)
        if erreur:
            return f"Erreur lors de l'arrêt du service MongoDB : {erreur}"
        return "Service MongoDB arrêté"
    
    # ===== COMMANDES DE SAUVEGARDE =====
    elif "sauvegarde base de données" in texte or "exporte base de données" in texte:
        # Déterminer le type de base de données
        db_type = "mysql"  # Par défaut
        if "sqlite" in texte:
            db_type = "sqlite"
        elif "postgresql" in texte or "postgres" in texte:
            db_type = "postgresql"
        elif "mongodb" in texte:
            db_type = "mongodb"
        
        # Extraire le nom de la base de données
        db_name = _nom_de_base(texte)
        if db_name:

            # Le nom désigne la base aux clients SGBD et sert à nommer la sauvegarde :
            # il est validé avant tout usage
            if not validate_db_name(db_name):
                return "Nom de base de données invalide"
            
            try:
                # Générer un nom de fichier de sauvegarde avec la date
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                backup_file = f"{db_name}_backup_{timestamp}"

                if db_type == "sqlite":
                    if not db_name.endswith('.db'):
                        db_name += '.db'

                    if not os.path.isfile(db_name):
                        return f"Base de données '{db_name}' non trouvée"
                    backup_file += ".db"

                    # Copie par l'API de sauvegarde de SQLite : cohérente même si la
                    # base est en cours d'écriture, qu'une copie du fichier pouvait surprendre à moitié
                    try:
                        with contextlib.closing(sqlite3.connect(db_name)) as source, \
                             contextlib.closing(sqlite3.connect(backup_file)) as cible:
                            source.backup(cible)
                    except sqlite3.Error as e:
                        with contextlib.suppress(OSError):
                            os.remove(backup_file)
                        return f"Erreur lors de la sauvegarde : {str(e)}"
                    return f"Base de données SQLite '{db_name}' sauvegardée dans '{backup_file}'"

                elif db_type == "mysql":
                    backup_file += ".sql"

                    user = _utilisateur(texte, "root")
                    if user is None:
                        return "Nom d'utilisateur invalide"

                    # Exécuter la sauvegarde avec mysqldump (shell=False : args en liste).
                    # Sans « -p » : il demanderait le mot de passe dans le terminal
                    resultat, erreur = _run(["mysqldump", "-u", user, db_name], TIMEOUT_CLIENT_S)
                    if erreur:
                        return f"Erreur lors de la sauvegarde MySQL : {erreur}"

                    # Write to backup file
                    with open(backup_file, 'w', encoding='utf-8') as f:
                        f.write(resultat.stdout)

                    return f"Base de données MySQL '{db_name}' sauvegardée dans '{backup_file}'"

                elif db_type == "postgresql":
                    backup_file += ".sql"

                    user = _utilisateur(texte, "postgres")
                    if user is None:
                        return "Nom d'utilisateur invalide"

                    _, erreur = _run(["pg_dump", "-w", "-U", user, "-d", db_name, "-f", backup_file],
                                     TIMEOUT_CLIENT_S)
                    if erreur:
                        return f"Erreur lors de la sauvegarde PostgreSQL : {erreur}"
                    return f"Base de données PostgreSQL '{db_name}' sauvegardée dans '{backup_file}'"

                elif db_type == "mongodb":
                    backup_dir = f"{backup_file}_dir"
                    os.makedirs(backup_dir, exist_ok=True)

                    _, erreur = _run(["mongodump", "--db", db_name, "--out", backup_dir], TIMEOUT_CLIENT_S)
                    if erreur:
                        return f"Erreur lors de la sauvegarde MongoDB : {erreur}"
                    return f"Base de données MongoDB '{db_name}' sauvegardée dans '{backup_dir}'"
            except Exception as e:
                return f"Erreur lors de la sauvegarde de la base de données : {str(e)}"
        else:
            return "Nom de base de données non spécifié"
    
    return None  # Commande non reconnue
