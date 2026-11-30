"""
Module de traitement de texte pour l'assistant Whisp
"""

import ctypes
import re
import sys
import threading

import pyautogui
import pyperclip

from os_detection import get_os_type

# ---------------------------------------------------------------- saisie au clavier
# Sous Windows, le texte est envoyé directement au clavier : tous les caractères passent
# (accents, emoji), quelle que soit la disposition clavier, sans toucher au presse-papiers.
# Ailleurs, ou si cet envoi échoue, le texte est collé depuis le presse-papiers, dont le
# contenu précédent est rendu à l'utilisateur.

if sys.platform == "win32":
    class _TOUCHE(ctypes.Structure):
        _fields_ = [("touche", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("drapeaux", ctypes.c_ulong),
                    ("temps", ctypes.c_ulong), ("info", ctypes.c_void_p)]

    class _SOURIS(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("donnees", ctypes.c_ulong),
                    ("drapeaux", ctypes.c_ulong), ("temps", ctypes.c_ulong), ("info", ctypes.c_void_p)]

    class _UNION(ctypes.Union):
        _fields_ = [("clavier", _TOUCHE), ("souris", _SOURIS)]

    class ENTREE(ctypes.Structure):
        """Structure INPUT de l'API Windows."""
        _fields_ = [("type", ctypes.c_ulong), ("valeur", _UNION)]

    _CLAVIER = 1          # INPUT_KEYBOARD
    _UNICODE = 0x0004     # KEYEVENTF_UNICODE
    _RELACHE = 0x0002     # KEYEVENTF_KEYUP


def _send_input(entrees):
    """SendInput de Windows : nombre d'événements acceptés. Les tests le remplacent :
    l'appel réel saisit du texte dans la fenêtre active."""
    return ctypes.windll.user32.SendInput(len(entrees), entrees, ctypes.sizeof(ENTREE))


def _envoyer_clavier(texte):
    """True si tout le texte a été envoyé au clavier de Windows."""
    if sys.platform != "win32":
        return False
    try:
        unites = texte.encode("utf-16-le")
        entrees = (ENTREE * len(unites))()      # un appui et un relâchement par unité
        for i in range(0, len(unites), 2):
            for entree, drapeaux in ((entrees[i], _UNICODE), (entrees[i + 1], _UNICODE | _RELACHE)):
                entree.type = _CLAVIER
                entree.valeur.clavier.scan = int.from_bytes(unites[i:i + 2], "little")
                entree.valeur.clavier.drapeaux = drapeaux
        return _send_input(entrees) == len(entrees)
    except Exception as e:
        print(f"Envoi direct au clavier impossible ({e}) : passage par le presse-papiers")
        return False


_presse_papiers_verrou = threading.Lock()
_presse_papiers = {"original": None, "a_rendre": False}
_restauration = None


def _rendre_presse_papiers():
    global _restauration
    with _presse_papiers_verrou:
        if _presse_papiers["a_rendre"] and _presse_papiers["original"]:
            try:
                pyperclip.copy(_presse_papiers["original"])
            except Exception:
                pass
        _presse_papiers.update(original=None, a_rendre=False)
        _restauration = None


def _planifier_restauration():
    """Rendra le presse-papiers une seconde plus tard (annule la restitution en attente).
    Les tests le remplacent : l'appel réel touche au presse-papiers."""
    global _restauration
    if _restauration is not None:
        _restauration.cancel()
    _restauration = threading.Timer(1.0, _rendre_presse_papiers)
    _restauration.daemon = True
    _restauration.start()


def _memoriser_presse_papiers():
    """Retient le contenu du presse-papiers pour le rendre une seconde après le dernier collage."""
    with _presse_papiers_verrou:
        if not _presse_papiers["a_rendre"]:
            try:
                _presse_papiers["original"] = pyperclip.paste()
            except Exception:
                _presse_papiers["original"] = None
            _presse_papiers["a_rendre"] = True
        _planifier_restauration()


def _coller(texte):
    """Colle le texte depuis le presse-papiers ; le contenu précédent est rendu ensuite."""
    _memoriser_presse_papiers()
    try:
        pyperclip.copy(texte)
    except Exception as e:
        # Sans presse-papiers, seuls les caractères ASCII peuvent être saisis au clavier
        if texte.isascii():
            pyautogui.write(texte, interval=0.02)
            return True
        raise RuntimeError(f"Saisie impossible : aucun presse-papiers disponible ({e})") from e
    pyautogui.hotkey("command" if get_os_type() == "mac" else "ctrl", "v")
    return True


def ecrire_texte_avec_accents(texte):
    """Saisit le texte dans l'application active, accents compris. True si le texte a été saisi.

    Sous Windows, chaque caractère est envoyé directement au clavier : le presse-papiers
    n'est pas utilisé. Ailleurs, le texte est collé depuis le presse-papiers (Cmd+V sous
    macOS, Ctrl+V ailleurs) et le presse-papiers de l'utilisateur lui est rendu une seconde
    après : il n'était pas restauré du tout.
    """
    if not texte:
        return False
    texte = str(texte)
    if get_os_type() == "windows":
        for morceau in re.split(r"(\n|\t)", texte):
            if morceau == "\n":
                pyautogui.press("enter")
            elif morceau == "\t":
                pyautogui.press("tab")
            elif morceau and not _envoyer_clavier(morceau):
                return _coller(morceau)
        return True
    return _coller(texte)

def ameliorer_formatage(texte):
    """Améliore le formatage du texte dicté"""
    if not texte:
        return texte
    
    # Mettre la première lettre en majuscule si c'est une phrase
    if len(texte) > 0 and texte[0].isalpha():
        texte = texte[0].upper() + texte[1:]
    
    # Remplacer les mots dictés pour la ponctuation
    remplacements_ponctuation = {
        " point ": ".",
        " virgule ": ",",
        " point d'interrogation ": "?",
        " point d'exclamation ": "!",
        " deux points ": ":",
        " point-virgule ": ";",
        " à la ligne ": "\n",
        " nouvelle ligne ": "\n",
        " retour à la ligne ": "\n",
        " ouvre parenthèse ": " (",
        " ferme parenthèse ": ") ",
        " ouvre guillemets ": " « ",
        " ferme guillemets ": " » ",
        " ouvre crochet ": " [",
        " ferme crochet ": "] ",
        " ouvre accolade ": " {",
        " ferme accolade ": "} ",
        " tiret ": "-",
        " tiret du bas ": "_",
        " pourcentage ": "%",
        " arobase ": "@",
        " dièse ": "#",
        " esperluette ": "&",
        " et commercial ": "&",
        " astérisque ": "*",
        " plus ": "+",
        " égal ": "=",
        " dollar ": "$",
        " euro ": "€",
        " supérieur ": ">",
        " inférieur ": "<",
        " barre oblique ": "/",
        " barre verticale ": "|",
        " tilde ": "~",
        " accent circonflexe ": "^",
        " point point point ": "...",
        " points de suspension ": "...",
    }
    
    for mot, remplacement in remplacements_ponctuation.items():
        texte = texte.replace(mot, remplacement)
    
    # Améliorer la ponctuation
    # Insérer une espace après la ponctuation collée à une voyelle
    # (artefact fréquent de la reconnaissance vocale : ".a" -> ". a")
    for ponctuation in ['.', ',', ':', ';', '!', '?']:
        texte = texte.replace(ponctuation + 'a', ponctuation + ' a')
        texte = texte.replace(ponctuation + 'à', ponctuation + ' à')
        texte = texte.replace(ponctuation + 'e', ponctuation + ' e')
        texte = texte.replace(ponctuation + 'é', ponctuation + ' é')
        texte = texte.replace(ponctuation + 'i', ponctuation + ' i')
        texte = texte.replace(ponctuation + 'o', ponctuation + ' o')
        texte = texte.replace(ponctuation + 'u', ponctuation + ' u')
        texte = texte.replace(ponctuation + 'y', ponctuation + ' y')
    
    # Supprimer les espaces avant la ponctuation
    for ponctuation in ['.', ',', ':', ';', '!', '?']:
        texte = texte.replace(' ' + ponctuation, ponctuation)
    
    # Ajouter un espace après les guillemets ouvrants et avant les guillemets fermants
    texte = texte.replace('«', '« ')
    texte = texte.replace('»', ' »')
    
    # Corriger les espaces multiples
    while '  ' in texte:
        texte = texte.replace('  ', ' ')
    
    # Corriger les majuscules après les points
    phrases = texte.split('. ')
    for i in range(1, len(phrases)):
        if phrases[i] and phrases[i][0].isalpha() and phrases[i][0].islower():
            phrases[i] = phrases[i][0].upper() + phrases[i][1:]
    texte = '. '.join(phrases)
    
    return texte

def nettoyer_commande(texte):
    """Nettoie une commande vocale pour la normalisation
    - Supprime les points finaux
    - Convertit en minuscules
    - Supprime les espaces en début et fin
    - Normalise les caractères accentués (optionnel)
    """
    if not texte:
        return texte
        
    # Supprimer le point final s'il existe
    if texte.endswith("."):
        texte = texte[:-1]
    
    # Supprimer les points d'exclamation et d'interrogation s'ils existent
    if texte.endswith("!") or texte.endswith("?"):
        texte = texte[:-1]
        
    # Convertir en minuscules et supprimer les espaces en début et fin
    return texte.lower().strip()

def nettoyer_reponse_stt(texte, moteur=None):
    """Nettoie une réponse de reconnaissance vocale pour la rendre utilisable comme commande
    
    Args:
        texte (str): Le texte à nettoyer
        moteur (str, optional): Le moteur de reconnaissance utilisé (whisper, whisper_ct2, vosk, speechrecognition)
        
    Returns:
        str: Le texte nettoyé
    """
    if not texte:
        return texte
    
    # Appliquer le nettoyage de base des commandes (points, etc.)
    texte_nettoye = nettoyer_commande(texte)
    
    # Nettoyages spécifiques par moteur
    if moteur in ["whisper", "whisper_ct2", "vosk"]:
        # Ces moteurs ont tendance à ajouter des majuscules et des points qui perturbent les commandes
        texte_nettoye = texte_nettoye.lower()
        
        # Corrections spécifiques pour les patterns problématiques courants
        corrections = {
            "rechercher": "recherche",
            "recherches": "recherche", 
            "recherché": "recherche",
            "nouvelle longlet": "nouvel onglet",
            "nouveau longlet": "nouvel onglet",
            "nouvelle onglet": "nouvel onglet"
        }
        
        for erreur, correction in corrections.items():
            if texte_nettoye.startswith(erreur):
                texte_nettoye = texte_nettoye.replace(erreur, correction, 1)
    
    return texte_nettoye

def normaliser_commande(texte):
    """Normalise une commande en utilisant le système d'alias
    
    Args:
        texte (str): Le texte de la commande à normaliser
        
    Returns:
        tuple: (commande_normalisée, paramètres) ou (None, None) si non reconnue
    """
    from command_aliases import get_normalized_command, extract_command_parameters
    
    # Nettoyage et normalisation de la commande
    cleaned_text = nettoyer_reponse_stt(texte)
    normalized_command = get_normalized_command(cleaned_text)

    # Extraction des paramètres si commande reconnue
    if normalized_command:
        parameters = extract_command_parameters(cleaned_text, normalized_command)
        return normalized_command, parameters

    return None, None
