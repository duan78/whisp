"""
Mot déclencheur (« Whisp ») de l'assistant.

L'écoute vocale est continue. Sans mot déclencheur, toute phrase entendue dans la
pièce était traitée comme une commande : réponse parlée « commande non reconnue »
pour chaque bruit, et une question entendue à la télévision pouvait partir vers l'IA.

Avec le mot déclencheur :
  - « Whisp, quelle heure est-il » : la commande est traitée (le mot est retiré) ;
  - « Whisp » seul : un bref bip, puis une fenêtre d'écoute de quelques secondes
    pendant laquelle la phrase suivante est traitée ;
  - tout le reste est ignoré en silence.

Réglages (préférences de l'utilisateur) :
  - « mot_declencheur » : le mot (par défaut « whisp ») ;
  - « mot_declencheur_actif » : activé par défaut.
"""

import difflib
import re
import threading
import time

MOT_PAR_DEFAUT = "whisp"
DUREE_FENETRE_S = 10.0
SEUIL_RESEMBLANCE = 0.8

# Transcriptions probables du mot par les moteurs de reconnaissance français
# (« wh » muet, s final plus ou moins prononcé).
VARIANTES = {
    "whisp": {
        "wisp", "ouisp", "wispe", "whispe", "hwisp", "houisp", "wissp", "wisspe",
        "wips", "whips", "ouips", "ouisphe", "houisse", "wiche", "whispé", "wispp",
    },
}

# Un mot : lettres (accentuées comprises), avec traits d'union et apostrophes internes
_MOT_RE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", re.UNICODE)

# Petits mots souvent placés autour du mot déclencheur (« Salut Whisp, s'il te plaît… »).
# Chacun ne compte que comme mot entier : sans cette frontière, « moins fort », « monte le
# volume », « disque dur » ou « bonne nuit » perdaient leur première syllabe.
_REMPLISSAGE_RE = re.compile(
    r"^(?:(?:hey|salut|bonjour|ok|okay|alors|bon|ben|euh|stp|svp|dis[- ]moi|dis|moi|"
    r"s'il (?:te|vous) pla[îi]t)(?!\w)[\s,;:.!?-]*)+",
    re.IGNORECASE,
)
_PONCTUATION_BORD = " \t\r\n,;:.!?-"

_fenetre = {"jusqu_a": 0.0}
_fenetre_verrou = threading.Lock()

# Réglages lus dans la base une fois, puis gardés en mémoire : ils étaient relus
# (quatre ouvertures de la base) pour chaque phrase entendue dans la pièce.
_reglages = {"charges": False, "actif": True, "mot": MOT_PAR_DEFAUT}
_reglages_verrou = threading.Lock()


def _lire_reglages():
    """(actif, mot) tels que la base les garde ; None si elle est indisponible (les
    réglages par défaut valent alors pour cette lecture, et elle sera retentée)."""
    actif, mot = True, MOT_PAR_DEFAUT
    try:
        from config import get_preference
        valeur = get_preference("mot_declencheur_actif")
        if isinstance(valeur, bool):
            actif = valeur
        valeur = get_preference("mot_declencheur")
        if isinstance(valeur, str) and valeur.strip():
            mot = normaliser_mot(valeur)
    except Exception:
        return None
    return actif, mot


def reglages():
    """Retourne (actif, mot) selon les préférences de l'utilisateur."""
    with _reglages_verrou:
        if not _reglages["charges"]:
            lus = _lire_reglages()
            if lus is None:
                return True, MOT_PAR_DEFAUT    # base indisponible : réglages par défaut
            _reglages.update(charges=True, actif=lus[0], mot=lus[1])
        return _reglages["actif"], _reglages["mot"]


def invalider_reglages():
    """Les préférences du mot déclencheur ont pu changer hors de definir() : la
    prochaine lecture repart de la base."""
    with _reglages_verrou:
        _reglages["charges"] = False


def definir(actif=None, mot=None):
    """Enregistre les réglages du mot déclencheur. Retourne (actif, mot)."""
    from config import save_preference
    actif_courant, mot_courant = reglages()
    if actif is None:
        actif = actif_courant
    else:
        actif = bool(actif)
        save_preference("mot_declencheur_actif", actif)
    if mot is None:
        mot = mot_courant
    else:
        mot = normaliser_mot(mot)
        if not mot:
            raise ValueError("Le mot déclencheur ne peut pas être vide")
        save_preference("mot_declencheur", mot)
    # Ces valeurs viennent d'être écrites (ou lues juste au-dessus) : ce sont elles
    # qui font foi en mémoire, sans nouvelle lecture de la base
    with _reglages_verrou:
        _reglages.update(charges=True, actif=actif, mot=mot)
    return actif, mot


def normaliser_mot(mot):
    return " ".join(m.lower() for m in _MOT_RE.findall(mot or ""))


def est_actif():
    return reglages()[0]


def _jetons(texte):
    """Mots du texte avec leur position : [(mot, début, fin), …]"""
    return [(m.group(0), m.start(), m.end()) for m in _MOT_RE.finditer(texte or "")]


def _indice_mot(jetons, mot):
    """Indice du premier mot du texte qui correspond au mot déclencheur, ou None."""
    cible = _MOT_RE.findall(mot.lower())
    if not cible or not jetons:
        return None
    if len(cible) > 1:
        # Mot déclencheur en plusieurs mots : la suite exacte est recherchée
        for i in range(len(jetons) - len(cible) + 1):
            if [j[0].lower() for j in jetons[i:i + len(cible)]] == cible:
                return i
        return None
    variantes = VARIANTES.get(mot.lower(), set())
    cible = cible[0]
    for i, (mot_texte, _, _) in enumerate(jetons):
        minuscule = mot_texte.lower()
        if minuscule == cible or minuscule in variantes:
            return i
        # Reconnaissance approximative : une lettre manquante ou ajoutée reste acceptée
        if len(minuscule) >= 3 and difflib.SequenceMatcher(None, minuscule, cible).ratio() >= SEUIL_RESEMBLANCE:
            return i
    return None


def _retirer_remplissage(partie):
    """Retire les petits mots (« OK », « s'il te plaît »…) en tête d'une partie de phrase."""
    partie = partie.strip(_PONCTUATION_BORD)
    while True:
        allgee = _REMPLISSAGE_RE.sub("", partie).strip(_PONCTUATION_BORD)
        if allgee == partie:
            return partie
        partie = allgee


def extraire(texte, mot=None):
    """Retourne (trouvé, reste).

    trouvé : le texte contient le mot déclencheur ;
    reste : le texte d'origine sans le mot déclencheur ni les petits mots qui
            l'entourent (vide si le mot était seul).
    """
    texte = texte or ""
    if mot is None:
        mot = reglages()[1]
    jetons = _jetons(texte)
    indice = _indice_mot(jetons, mot)
    if indice is None:
        return False, ""
    longueur = len(_MOT_RE.findall(mot.lower()))
    debut, fin = jetons[indice][1], jetons[indice + longueur - 1][2]
    avant = _retirer_remplissage(texte[:debut])
    apres = _retirer_remplissage(texte[fin:])
    return True, " ".join(partie for partie in (avant, apres) if partie)


def ouvrir_fenetre(duree=DUREE_FENETRE_S):
    """Ouvre la fenêtre d'écoute qui suit le mot déclencheur prononcé seul."""
    with _fenetre_verrou:
        _fenetre["jusqu_a"] = time.time() + duree


def dans_fenetre(consommer=True):
    """Vrai si la fenêtre d'écoute est ouverte. Par défaut, la fenêtre se referme
    après la première phrase traitée."""
    with _fenetre_verrou:
        ouverte = time.time() < _fenetre["jusqu_a"]
        if ouverte and consommer:
            _fenetre["jusqu_a"] = 0.0
        return ouverte


def fermer_fenetre():
    with _fenetre_verrou:
        _fenetre["jusqu_a"] = 0.0
