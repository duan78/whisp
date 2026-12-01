"""
Module de gestion du mode dictée pour l'assistant Whisp
"""

import re

from config import set_dictation_mode, get_dictation_mode, get_dictated_text, append_dictated_text
from text_processing import ameliorer_formatage, ecrire_texte_avec_accents

# Formes avec et sans article : « arrête la dictée », « stop la dictée » ne terminaient pas la dictée
PHRASES_FIN_DICTEE = ["fin de dictée", "fin de la dictée", "fin de ma dictée",
                      "terminer dictée", "terminer la dictée", "arrêter dictée", "arrêter la dictée",
                      "finir dictée", "finir la dictée", "fin dictée",
                      "stop dictée", "stop la dictée", "stoppe la dictée", "stopper la dictée",
                      "arrête dictée", "arrête la dictée", "termine dictée", "termine la dictée"]

# Un segment dicté ne colle pas au précédent quand celui-ci s'arrête sur une ponctuation
# ouvrante, ou que lui-même commence par une ponctuation fermante
_FINS_COLLEES = ("'", "’", "-", "(", "[", "{", "«", "/", "@")
_DEBUTS_COLLES = (")", "]", "}", "»", ",", ";", ":", ".", "!", "?")

# « tape espace », « tape échap »… sont des commandes clavier, « tape une adresse » une
# commande du navigateur : rien de tout cela ne démarre une dictée
_PAS_UNE_DICTEE = {"entrée", "entrer", "enter", "return", "espace", "tab", "tabulation", "échap",
                   "échappe", "escape", "suppr", "supprimer", "suppression", "retour", "backspace",
                   "haut", "bas", "gauche", "droite", "page up", "page down", "page suivante",
                   "page précédente", "début", "fin", "insérer", "maj", "majuscule", "shift", "ctrl",
                   "control", "alt", "alt gr", "win", "windows", "cmd", "commande", "une adresse",
                   "l'adresse", "la touche"}


def activer_mode_dictee(texte_initial=""):
    """Active le mode dictée continue"""
    set_dictation_mode(True, texte_initial)
    return "Mode dictée activé. Parlez maintenant, dites 'fin de dictée' pour terminer."


def _ajouter_segment(texte):
    """Ajoute un segment à la dictée.

    Les moteurs de reconnaissance renvoient des segments en minuscules, sans ponctuation :
    on n'en déduit jamais une fin de phrase. Les segments sont donc séparés par une espace,
    sauf s'ils forment un seul mot (« l' » + « avion », « rendez- » + « vous ») ou une seule
    énumération (« bonjour » + « , comment ça va »).
    """
    texte_dicte = get_dictated_text().rstrip()
    colle = bool(texte_dicte) and (texte_dicte.endswith(_FINS_COLLEES) or texte[:1] in _DEBUTS_COLLES)
    append_dictated_text(texte, add_space=not colle)


def _position_fin(texte_lower):
    """Position de la première commande de fin de dictée dite dans le texte, ou None."""
    positions = [texte_lower.find(phrase) for phrase in PHRASES_FIN_DICTEE if phrase in texte_lower]
    return min(positions) if positions else None


def traiter_dictee(texte):
    """Traite le texte en mode dictée continue"""
    from command_aliases import is_command_alias
    from text_processing import nettoyer_commande, normaliser_commande
    from shortcuts_database import executer_raccourci_personnalise

    # Vérifier si c'est une commande de fin de dictée
    texte_nettoye = nettoyer_commande(texte)

    # Vérifier d'abord si c'est un raccourci personnalisé
    try:
        if executer_raccourci_personnalise(texte_nettoye):
            return f"Raccourci personnalisé exécuté : {texte_nettoye}"
    except Exception as e:
        print(f"Erreur lors de l'exécution du raccourci personnalisé en mode dictée: {str(e)}")
        # Continuer avec le traitement normal

    # Commande de fin : seule (« c'est tout », « arrête la dictée »…), ou dite dans la même
    # phrase que du texte à dicter (« bonjour fin de dictée »), qui en fait alors partie
    position_fin = _position_fin(texte.lower())
    if position_fin is not None:
        if len(texte[:position_fin].strip()) >= 2:
            _ajouter_segment(texte[:position_fin].strip())
        return terminer_dictee(get_dictated_text())
    if is_command_alias(texte_nettoye, "end_dictation") or normaliser_commande(texte)[0] == "end_dictation":
        return terminer_dictee(get_dictated_text())

    # Sinon, on ajoute le texte à la dictée en cours
    # Ignorer les textes trop courts qui sont probablement des fragments
    if len(texte.strip()) < 2:
        return f"Dictée en cours... ({len(get_dictated_text())} caractères)"

    _ajouter_segment(texte.strip())

    return f"Dictée en cours... ({len(get_dictated_text())} caractères)"


def terminer_dictee(texte_dicte):
    """Termine la dictée et écrit le texte final"""
    texte_final = ameliorer_formatage(texte_dicte)
    # Utiliser la fonction spéciale pour écrire avec accents
    ecrire_texte_avec_accents(texte_final)

    # Désactiver le mode dictée
    set_dictation_mode(False)

    return f"Mode dictée terminé. Texte écrit : {texte_final}"


def declencheur_dictation(texte_clean):
    """Retourne le texte initial à écrire si la commande démarre la dictée, sinon None.

    Le déclencheur doit être le premier mot de la phrase (« note », « écris bonjour ») :
    par simple sous-chaîne, « Ouvre le bloc-notes » (contient « note ») et
    « Décris l'écran » (contient « écris ») démarraient la dictée à la place de
    la commande demandée.
    """
    if texte_clean in ("note", "prends une note", "dictée", "mode dictation"):
        return ""
    correspondance = re.match(
        r"^(?P<verbe>[ée]cris|[ée]crit|[ée]crire|tape|taper|saisis|saisir|dict[ée]e?|note que)\b\s*(.*)$",
        texte_clean,
    )
    if not correspondance:
        return None
    # Retirer les tournures naturelles qui précèdent le texte à dicter (accent de « plaît »
    # ou non : Vosk ne le restitue pas, Whisper si)
    texte_initial = correspondance.group(2).strip()
    texte_initial = re.sub(
        r"^(?:(?:s'il (?:te|vous) pla[îi]t|pour moi|le texte|le message|ce qui suit|ceci|ça|:)\s*)+", "",
        texte_initial)
    # « tape entrée », « tape espace »… sont des commandes clavier, « tape une adresse » une
    # commande du navigateur : pas le début d'une dictée
    if correspondance.group("verbe") in ("tape", "taper") and texte_initial in _PAS_UNE_DICTEE:
        return None
    return texte_initial


def traiter_commande_ecriture(texte):
    """Détecte si une commande d'écriture a été demandée"""
    from command_aliases import is_command_alias, extract_command_parameters
    from text_processing import nettoyer_commande
    from shortcuts_database import executer_raccourci_personnalise

    # Vérifier d'abord si nous sommes déjà en mode dictée
    # Si c'est le cas, ne pas interpréter de nouvelles commandes
    if get_dictation_mode():
        return None

    # Nettoyer le texte
    texte_nettoye = nettoyer_commande(texte)

    # Vérifier si c'est un raccourci personnalisé
    try:
        if executer_raccourci_personnalise(texte_nettoye):
            return f"Raccourci personnalisé exécuté : {texte_nettoye}"
    except Exception as e:
        print(f"Erreur lors de l'exécution du raccourci personnalisé dans traiter_commande_ecriture: {str(e)}")
        # Continuer avec le traitement normal

    # Vérifier si c'est un alias de la commande "start_dictation"
    if is_command_alias(texte_nettoye, "start_dictation"):
        # Extraire le texte initial à écrire (s'il y en a)
        params = extract_command_parameters(texte_nettoye, "start_dictation")
        texte_initial = params.get("initial_text", "")

        # Activer le mode dictée avec le texte initial
        return activer_mode_dictee(texte_initial)

    # Ignorer les commandes qui ressemblent à des commandes de traduction
    # (« écris en anglais hello ») : elles sont traitées par le handler de traduction
    if re.search(r"\b[ée]cris?\s+en\s+|[ée]criture\s+en\s+", texte.lower()):
        return None

    # Nettoyer le texte en enlevant le point final s'il existe
    texte_clean = texte.lower().strip()
    if texte_clean.endswith("."):
        texte_clean = texte_clean[:-1].strip()

    texte_initial = declencheur_dictation(texte_clean)
    if texte_initial is not None:
        return activer_mode_dictee(texte_initial)

    return None  # Aucun déclencheur trouvé
