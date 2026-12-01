"""
Minuteurs, pomodoros et chronomètre.

Un minuteur est un compte à rebours annoncé à son terme par tous les canaux disponibles :
sonnerie, voix (« Le minuteur pâtes est terminé »), notification de bureau et journal de
l'interface web. Les minuteurs vivent dans le processus : arrêter l'assistant les efface.

Commandes reconnues par executer_commande : « minuteur de 5 minutes », « minuteur pour
les pâtes de 8 minutes », « annule le minuteur », « combien de temps reste-t-il »,
« lance un pomodoro (de 45 minutes) », « lance le chronomètre », « arrête le
chronomètre », « temps du chronomètre », « lance une pause de 5 minutes », « stoppe
la pause ».
"""

import datetime
import itertools
import re
import threading

from analyse_temps import decrire_duree, decrire_heure, parse_duree

_verrou = threading.Lock()
_minuteurs = {}                 # identifiant → fiche
_compteur = itertools.count(1)
_chrono = {"depart": None, "cumul": datetime.timedelta(0)}

_RE_MINUTEUR = re.compile(r"\bminuteurs?\b", re.IGNORECASE)
# Une pause ne lance un minuteur que si elle est demandée : « pause », « pause de 5 minutes »,
# « lance une pause ». Reconnue par son seul mot, « mets la vidéo en pause » répondait
# « Quelle durée ? » et « stoppe la pause » annulait tous les minuteurs.
_RE_PAUSE_DEMANDEE = re.compile(
    r"^(?:(?:lance[r]?|d[ée]marre[r]?|commence[r]?|mets|mettre|programme[r]?|fais|faire|prends|prendre"
    r"|une?|la)\s+)*pauses?\b", re.IGNORECASE)
_RE_ARRET_PAUSE = re.compile(
    r"^(?:annul\w*|arr[eê]t\w*|stop\w*|supprim\w*|abandonn\w*)\s+(?:la\s+|le\s+|mon\s+|ma\s+|une?\s+)?pauses?\b",
    re.IGNORECASE)
_RE_ANNULATION = re.compile(r"\b(?:annul\w*|arr[eê]t\w*|stop\w*|supprim\w*|abandonn\w*)\b", re.IGNORECASE)
_RE_ETAT = re.compile(
    r"temps\s+restant|combien\s+de\s+temps\s+(?:reste|il\s+reste|encore|pour\s+le)"
    r"|\breste[-t\s]+(?:il|t-il)|\bminuteur\b[^.]*\breste\b|\bpomodoro\b[^.]*\breste\b",
    re.IGNORECASE)
# « où en est … » ne questionne les minuteurs que si l'un d'eux est nommé : seul, tout
# « où en est la réunion » répondait « Aucun minuteur en cours ».
_RE_OU_EN_EST = re.compile(r"\bo[uù]\s+en\s+est", re.IGNORECASE)
# Prépositions qui relient le nom du minuteur à sa durée ; les articles restent (« les pâtes »)
_RE_MOTS_DE_LIAISON = re.compile(
    r"^(?:pour|de|du|des|d['’]|à)(?:\s+|$)|^(?:d['’])|\s+(?:de|du|des|d['’]|à|pour)$")


def _publique(fiche):
    """Fiche sans l'objet Timer, pour l'affichage."""
    return {cle: valeur for cle, valeur in fiche.items() if cle != "minuteur"}


def _annoncer(texte, titre="Whisp"):
    """Fait connaître la fin d'un minuteur par tous les canaux disponibles. Aucun n'est
    garanti : chacun est essayé, un échec n'empêche pas les suivants."""
    try:
        from tts_module import ajouter_texte_a_lire, jouer_bip
        threading.Thread(target=jouer_bip, daemon=True, name="whisp-bip-minuteur").start()
        ajouter_texte_a_lire(texte)
    except Exception as e:
        print(f"Minuteur : voix indisponible ({e})")
    try:
        from web_interface import log_to_web
        log_to_web(f"⏱ {texte}", "info")
    except Exception:
        pass
    try:
        from plyer import notification
        notification.notify(title=titre, message=texte, timeout=10)
    except Exception as e:
        print(f"Minuteur : notification de bureau indisponible ({e})")


def _termine(identifiant):
    with _verrou:
        fiche = _minuteurs.pop(identifiant, None)
    if not fiche:
        return
    if fiche["genre"] == "pomodoro":
        _annoncer("Votre pomodoro est terminé. Prenez une pause de cinq minutes.", "Pomodoro terminé")
    elif fiche["nom"]:
        _annoncer(f"Le minuteur « {fiche['nom']} » est terminé.", "Minuteur terminé")
    else:
        _annoncer(f"Le minuteur de {decrire_duree(fiche['duree'])} est terminé.", "Minuteur terminé")


def programmer(duree, nom="", genre="minuteur"):
    """Démarre un compte à rebours et retourne sa fiche (id, nom, genre, duree, fin)."""
    if duree <= datetime.timedelta(0):
        raise ValueError("La durée doit être positive")
    with _verrou:
        identifiant = next(_compteur)
        fiche = {"id": identifiant, "nom": nom, "genre": genre, "duree": duree,
                 "fin": datetime.datetime.now() + duree}
        minuteur = threading.Timer(duree.total_seconds(), _termine, args=(identifiant,))
        minuteur.daemon = True
        minuteur.name = f"whisp-minuteur-{identifiant}"
        fiche["minuteur"] = minuteur
        _minuteurs[identifiant] = fiche
        minuteur.start()
    return _publique(fiche)


def annuler(identifiant=None, genre=None):
    """Annule un minuteur (par son id), ceux d'un genre, ou tous ; retourne les fiches annulées."""
    with _verrou:
        cibles = [fiche for cle, fiche in _minuteurs.items()
                  if (identifiant is None or cle == identifiant) and (genre is None or fiche["genre"] == genre)]
        for fiche in cibles:
            del _minuteurs[fiche["id"]]
            fiche["minuteur"].cancel()
    return [_publique(fiche) for fiche in cibles]


def en_cours(genre=None):
    """Fiches des minuteurs en cours, du plus proche au plus lointain."""
    with _verrou:
        fiches = [_publique(f) for f in _minuteurs.values() if genre is None or f["genre"] == genre]
    return sorted(fiches, key=lambda f: f["fin"])


def temps_restant(fiche):
    return max(datetime.timedelta(0), fiche["fin"] - datetime.datetime.now())


def _nettoyer_nom(texte):
    """« pour les pâtes » → « les pâtes » ; « de réunion » → « réunion »."""
    texte = texte.strip(" .,;:!?\"'«»-")
    precedent = None
    while precedent != texte:
        precedent = texte
        texte = _RE_MOTS_DE_LIAISON.sub("", texte).strip(" .,;:!?\"'«»-")
    return texte


def _message_etat():
    fiches = en_cours()
    if not fiches:
        return "Aucun minuteur en cours."
    morceaux = []
    for fiche in fiches:
        nom = (f"« {fiche['nom']} »" if fiche["nom"]
               else "pomodoro" if fiche["genre"] == "pomodoro" else f"de {decrire_duree(fiche['duree'])}")
        morceaux.append(f"{decrire_duree(temps_restant(fiche))} pour le minuteur {nom}")
    return "Il reste " + " ; ".join(morceaux) + "."


def executer_commande(texte):
    """Commande de minuteur, de pomodoro ou de chronomètre ; None si le texte n'en est pas
    une (la phrase est alors à examiner par les autres handlers)."""
    texte = texte.strip(" .!?")
    texte_l = texte.lower()
    chrono = "chronom" in texte_l
    pomodoro = "pomodoro" in texte_l
    pause = _RE_PAUSE_DEMANDEE.match(texte_l) or _RE_ARRET_PAUSE.match(texte_l)
    minuteur = _RE_MINUTEUR.search(texte_l) or pause
    annulation = _RE_ANNULATION.search(texte_l)
    etat = _RE_ETAT.search(texte_l) or (minuteur and _RE_OU_EN_EST.search(texte_l))
    if not (chrono or pomodoro or minuteur):
        # « combien de temps reste-t-il ? » : question de minuteur, même sans le mot
        return _message_etat() if etat else None

    # ---------------------------------------------------------- chronomètre
    if chrono:
        if annulation:
            ecoule = arreter_chrono()
            return (f"Chronomètre arrêté : {decrire_duree(ecoule)}." if ecoule is not None
                    else "Le chronomètre n'est pas démarré.")
        if etat or "temps" in texte_l or "écoul" in texte_l or "ecoul" in texte_l:
            ecoule = ecoule_chrono()
            return (f"Le chronomètre affiche {decrire_duree(ecoule)}." if ecoule is not None
                    else "Le chronomètre n'est pas démarré.")
        if any(verbe in texte_l for verbe in ("lance", "démarre", "demarre", "commence")):
            demarrer_chrono()
            return "Chronomètre démarré. Dites « arrête le chronomètre » pour le stopper."
        return None

    # ---------------------------------------------------------- pomodoro
    if pomodoro:
        if annulation:
            annules = annuler(genre="pomodoro")
            if not annules:
                return "Aucun pomodoro en cours."
            return "Pomodoro annulé." if len(annules) == 1 else f"{len(annules)} pomodoros annulés."
        if etat:
            en_cours_pomodoro = en_cours("pomodoro")
            if not en_cours_pomodoro:
                return "Aucun pomodoro en cours."
            return f"Il reste {decrire_duree(temps_restant(en_cours_pomodoro[0]))} pour le pomodoro."
        duree, _, _ = parse_duree(texte_l)
        duree = duree or datetime.timedelta(minutes=25)
        fiche = programmer(duree, genre="pomodoro")
        return (f"Pomodoro de {decrire_duree(duree)} démarré. "
                f"Il se terminera à {decrire_heure(fiche['fin'])}.")

    # ---------------------------------------------------------- minuteur et pause
    de_pause = bool(pause) and not _RE_MINUTEUR.search(texte_l)
    if annulation:
        if de_pause:
            # « stoppe la pause » : le minuteur de pause seulement, jamais les autres
            annules = annuler(genre="pause")
            if not annules:
                return "Aucune pause en cours."
            return "Pause annulée." if len(annules) == 1 else f"{len(annules)} pauses annulées."
        annules = annuler()
        if not annules:
            return "Aucun minuteur en cours."
        return "Minuteur annulé." if len(annules) == 1 else f"{len(annules)} minuteurs annulés."
    if etat and not parse_duree(texte_l)[0]:
        return _message_etat()

    duree, debut, fin = parse_duree(texte)
    if not duree:
        return "Quelle durée ? Dites par exemple « minuteur de 5 minutes »."
    if de_pause:
        fiche = programmer(duree, nom="pause", genre="pause")
        return f"Minuteur « pause » démarré. Il sonnera à {decrire_heure(fiche['fin'])}."
    nom = _nettoyer_nom(texte[minuteur.end():debut])
    fiche = programmer(duree, nom=nom)
    sujet = f"« {nom} »" if nom else f"de {decrire_duree(duree)}"
    return f"Minuteur {sujet} démarré. Il sonnera à {decrire_heure(fiche['fin'])}."


# ---------------------------------------------------------- chronomètre
def demarrer_chrono():
    """Démarre (ou redémarre) le chronomètre."""
    with _verrou:
        _chrono.update(depart=datetime.datetime.now(), cumul=datetime.timedelta(0))


def ecoule_chrono():
    """Temps écoulé depuis le départ du chronomètre, ou None s'il n'est pas démarré."""
    with _verrou:
        if _chrono["depart"] is None:
            return None
        return _chrono["cumul"] + (datetime.datetime.now() - _chrono["depart"])


def arreter_chrono():
    """Arrête le chronomètre et retourne le temps écoulé, ou None s'il n'était pas démarré."""
    ecoule = ecoule_chrono()
    with _verrou:
        _chrono.update(depart=None, cumul=datetime.timedelta(0))
    return ecoule
