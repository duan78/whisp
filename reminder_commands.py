"""
Module de gestion des rappels pour l'assistant Whisp.

Un rappel est une phrase et un moment (« rappelle-moi de sortir les poubelles dans
20 minutes », « rappelle-moi à 15 h 30 d'appeler Paul »). À l'heure dite, il est annoncé
par tous les canaux disponibles : voix, sonnerie, notification de bureau et journal de
l'interface web.
"""

import datetime
import re
import threading

from plyer import notification

from analyse_temps import decrire_duree, decrire_heure, decrire_moment, normaliser, parse_moment
from database_manager import ensure_connection
from input_validation import InputValidator, ValidationError

validator = InputValidator()

# Sur le texte sans accents ni majuscules (« cree », « definit »…)
_RE_CREATION = re.compile(
    r"rappell?e?[ -]?moi"
    r"|\b(?:cree|creer|ajoute|ajouter|nouveau|nouvelle|definis|definir|programme|programmer"
    r"|note|noter|pose|poser|mets|mettre)\s+(?:un|une|le|la|mon|ma|du)\s+rappel\b",
    re.IGNORECASE)
_RE_LISTE = re.compile(
    r"\b(?:liste[rz]?\s+(?:des\s+|les\s+|mes\s+)?rappels|affiche[rz]?\s+(?:les\s+|mes\s+)?rappels"
    r"|montre[rz]?\s+(?:les\s+|mes\s+)?rappels|voi[srz]?\s+(?:les\s+|mes\s+)?rappels"
    r"|quels?\s+(?:sont\s+)?(?:mes\s+|les\s+)?rappels|mes\s+rappels)\b",
    re.IGNORECASE)
_RE_SUPPRESSION = re.compile(
    r"\b(?:supprime[rz]?|efface[rz]?|enleve[rz]?)\s+(?:(?:les?|la|un|une|mon|ma|mes|tous|toutes|ce|cette)\s+){0,2}rappels?\b",
    re.IGNORECASE)
# Mots qui relient la description au moment (« de », « d' », « pour »…)
_RE_LIAISON_DEBUT = re.compile(r"^(?:(?:de|des|du|pour|à|que|au|et|donc)\s+|(?:d'|l'|qu'))", re.IGNORECASE)
_RE_LIAISON_FIN = re.compile(r"\s+(?:de|d'|à|pour|le|la|les)$", re.IGNORECASE)


CREATE_REMINDERS = '''
    CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        time TEXT NOT NULL,
        created_at TEXT NOT NULL,
        completed INTEGER NOT NULL
    )
    '''


@ensure_connection
def load_reminders(conn):
    """Charge les rappels depuis la base de données (sans rien y écrire : cette lecture
    revient toutes les vingt secondes)."""
    cursor = conn.cursor()

    # Créer la table à la première utilisation
    cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'reminders'")
    if cursor.fetchone() is None:
        cursor.execute(CREATE_REMINDERS)
        conn.commit()

    # Charger les rappels
    cursor.execute("SELECT * FROM reminders")
    rows = cursor.fetchall()

    reminders_data = {"reminders": []}
    for row in rows:
        reminders_data["reminders"].append({
            "id": row["id"],
            "description": row["description"],
            "time": row["time"],
            "created_at": row["created_at"],
            "completed": bool(row["completed"])
        })

    return reminders_data


@ensure_connection
def save_reminders(conn, reminders_data):
    """Enregistre les rappels dans la base de données"""
    cursor = conn.cursor()

    # Créer la table si elle n'existe pas
    cursor.execute(CREATE_REMINDERS)

    # Supprimer tous les rappels existants
    cursor.execute("DELETE FROM reminders")

    # Insérer les nouveaux rappels
    for reminder in reminders_data["reminders"]:
        cursor.execute(
            "INSERT INTO reminders (id, description, time, created_at, completed) VALUES (?, ?, ?, ?, ?)",
            (
                reminder["id"],
                reminder["description"],
                reminder["time"],
                reminder["created_at"],
                1 if reminder["completed"] else 0
            )
        )

    conn.commit()


@ensure_connection
def marquer_rappels_termines(conn, identifiants):
    """Marque des rappels comme annoncés, sans toucher aux autres : la réécriture complète
    effaçait un rappel ajouté pendant l'annonce."""
    cursor = conn.cursor()
    cursor.executemany("UPDATE reminders SET completed = 1 WHERE id = ?",
                       [(identifiant,) for identifiant in identifiants])
    conn.commit()


# ---------------------------------------------------------------- annonces

def _annoncer(rappel):
    """Annonce un rappel dû par tous les canaux disponibles ; True si au moins un a
    fonctionné. Le rappel n'est marqué comme donné que dans ce cas : sinon il sera
    réessayé à la vérification suivante."""
    texte = f"Rappel : {rappel['description']}"
    canaux = 0
    try:
        from tts_module import ajouter_texte_a_lire, jouer_bip
        threading.Thread(target=jouer_bip, daemon=True, name="whisp-bip-rappel").start()
        if ajouter_texte_a_lire(texte):
            canaux += 1
    except Exception as e:
        print(f"Rappel : voix indisponible ({e})")
    try:
        from web_interface import log_to_web
        log_to_web(f"⏰ {texte}", "info")
        canaux += 1
    except Exception:
        pass
    try:
        notification.notify(title="Rappel Whisp", message=rappel["description"], timeout=10)
        canaux += 1
    except Exception as e:
        print(f"Rappel : notification de bureau indisponible ({e})")
    return canaux > 0


def verifier_rappels():
    """Annonce les rappels dont l'heure est venue ; retourne ceux qui ont été annoncés."""
    maintenant = datetime.datetime.now()
    rappels_data = load_reminders()
    annonces = []
    for rappel in rappels_data["reminders"]:
        if rappel["completed"]:
            continue
        try:
            du = maintenant >= datetime.datetime.fromisoformat(rappel["time"])
        except ValueError:
            print(f"Rappel {rappel['id']} : date illisible ({rappel['time']!r}), il est ignoré")
            du = False
        if du and _annoncer(rappel):
            rappel["completed"] = True
            annonces.append(rappel)
    if annonces:
        marquer_rappels_termines([rappel["id"] for rappel in annonces])
    return annonces


_arret = threading.Event()
_thread = None


def boucle_rappels(intervalle=20):
    """Vérifie les rappels jusqu'à l'arrêt de l'assistant. La première vérification est
    immédiate : un rappel manqué pendant un arrêt est annoncé au démarrage."""
    while True:
        try:
            verifier_rappels()
        except Exception as e:
            print(f"Erreur lors de la vérification des rappels: {e}")
        if _arret.wait(intervalle):
            return


def start_reminder_checker():
    """Démarre la vérification des rappels en arrière-plan (une seule fois).

    CommandProcessor est recréé à chaque redémarrage de la reconnaissance vocale :
    sans ce garde-fou, chaque redémarrage lancerait une boucle de plus."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _arret.clear()
    _thread = threading.Thread(target=boucle_rappels, daemon=True, name="whisp-rappels")
    _thread.start()


def stop_reminder_checker():
    """Arrête la boucle de vérification (tests, arrêt de l'assistant)."""
    _arret.set()


# ---------------------------------------------------------------- commandes

def _description(avant, apres):
    """Ce qui reste autour du moment, sans les mots de liaison : « de prendre le
    médicament » donne « prendre le médicament » ; « de réunion » donne « réunion »."""
    texte = " ".join(morceau.strip(" ,;:!?\"'«»-") for morceau in (avant, apres)
                     if morceau.strip(" ,;:!?\"'«»-"))
    precedent = None
    while precedent != texte:
        precedent = texte
        texte = _RE_LIAISON_FIN.sub("", _RE_LIAISON_DEBUT.sub("", texte)).strip()
    return texte


def creer_rappel(texte, position, texte_d_origine=None):
    """« rappelle-moi <description> <moment> » : le texte commence au déclencheur,
    « position » est sa fin. « texte_d_origine » est la même phrase avec sa casse."""
    reste = texte[position:]
    moment, debut, fin, libelle = parse_moment(reste)
    if moment is None:
        if libelle:
            return f"Impossible de programmer ce rappel : {libelle}."
        return ("Quand ? Dites par exemple « rappelle-moi de sortir les poubelles dans 20 minutes » "
                "ou « rappelle-moi à 15 h 30 d'appeler Paul ».")

    if texte_d_origine is not None and len(texte_d_origine) == len(texte):
        avant, apres = texte_d_origine[position:position + debut], texte_d_origine[position + fin:]
    else:
        avant, apres = reste[:debut], reste[fin:]
    description = _description(avant, apres)

    # NB : max()+1 et non len()+1 — après des suppressions, len()+1
    # produirait un id déjà utilisé (IntegrityError à l'insertion)
    rappels_data = load_reminders()
    rappels_data["reminders"].append({
        "id": max((r["id"] for r in rappels_data["reminders"]), default=0) + 1,
        "description": description or "c'est l'heure",
        "time": moment.isoformat(),
        "created_at": datetime.datetime.now().isoformat(),
        "completed": False
    })
    save_reminders(rappels_data)
    return f"C'est noté : {rappels_data['reminders'][-1]['description']}, {libelle}."


def lister_rappels():
    maintenant = datetime.datetime.now()
    en_attente = [r for r in load_reminders()["reminders"] if not r["completed"]]
    if not en_attente:
        return "Vous n'avez aucun rappel en attente."
    morceaux = []
    for rappel in sorted(en_attente, key=lambda r: r["time"]):
        moment = datetime.datetime.fromisoformat(rappel["time"])
        reste = moment - maintenant
        quand = f"dans {decrire_duree(reste)} (à {decrire_heure(moment)})" if reste < datetime.timedelta(hours=2) \
            else decrire_moment(moment, maintenant)
        morceaux.append(f"numéro {rappel['id']}, {rappel['description']}, {quand}")
    return ("Votre rappel : " if len(morceaux) == 1 else "Vos rappels : ") + " ; ".join(morceaux) + "."


def supprimer_rappel(texte, position, commande):
    """Supprime un rappel par son numéro, par des mots de sa description, ou tous
    (« supprime tous les rappels », « supprime les rappels »). « commande » est la partie
    de la phrase qui a déclenché la suppression."""
    reste = texte[position:].strip(" .!?")
    rappels_data = load_reminders()
    rappels = rappels_data["reminders"]
    if not rappels:
        return "Vous n'avez aucun rappel."

    numero = re.match(r"(\d+)", reste)
    tout = re.search(r"\b(?:tous|toutes)\b", commande) or ("rappels" in commande and not reste)
    if numero:
        cibles = [r for r in rappels if r["id"] == int(numero.group(1))]
        if not cibles:
            return f"Aucun rappel numéro {numero.group(1)}. Dites « liste mes rappels » pour les voir."
    elif tout:
        cibles = list(rappels)
    else:
        # « le rappel de Paul » : on cherche « Paul », pas « de »
        mots = _RE_LIAISON_DEBUT.sub("", reste).split()
        if not mots:
            return "Quel rappel ? Donnez son numéro (« supprime le rappel 3 ») ou des mots de sa description."
        cibles = [r for r in rappels if all(mot in normaliser(r["description"]) for mot in mots)]
        if not cibles:
            return f"Aucun rappel ne correspond à « {reste} »."

    for rappel in cibles:
        rappels.remove(rappel)
    save_reminders(rappels_data)
    if len(cibles) == 1:
        return f"Rappel supprimé : {cibles[0]['description']}."
    return f"{len(cibles)} rappels supprimés."


def executer_commande_rappel(texte):
    """Exécute une commande de rappel ; None si le texte n'en est pas une."""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        return f"Erreur de validation: {str(e)}"

    texte_min = texte.lower().strip(" .!?")
    reperes = normaliser(texte_min)
    if len(reperes) != len(texte_min):
        texte_min = reperes   # longueurs différentes (ligatures) : on travaille sur ce texte

    declencheur = _RE_CREATION.search(reperes)
    if declencheur:
        return creer_rappel(texte_min, declencheur.end(), texte.strip(" .!?"))
    if _RE_LISTE.search(reperes):
        return lister_rappels()
    declencheur = _RE_SUPPRESSION.search(reperes)
    if declencheur:
        return supprimer_rappel(texte_min, declencheur.end(), normaliser(declencheur.group(0)))
    return None
