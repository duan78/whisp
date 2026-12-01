"""
Module pour gérer les commandes de sortie de l'application
"""

import re
import threading
import time
from config import set_running
from tts_module import ajouter_texte_a_lire, attendre_fin_lecture, interrompre_lecture, est_commande_arret_tts
from input_validation import InputValidator, ValidationError

validator = InputValidator()

# Variables globales pour gérer l'état de confirmation
confirmation_en_cours = False
confirmation_thread = None
confirmation_reponse = None

# Fonction d'arrêt fournie par main.py (elle écrit le journal et arrête les serveurs avant
# la sortie) ; sans elle, la sortie reste directe
_arret_propre = None


def definir_arret(fonction):
    global _arret_propre
    _arret_propre = fonction

def est_commande_sortie(texte):
    """Vérifie si le texte est une commande pour quitter l'application"""
    from command_aliases import is_command_alias
    from text_processing import nettoyer_commande
    
    texte_nettoye = nettoyer_commande(texte)
    
    # Vérifier si c'est un alias de la commande "exit"
    if is_command_alias(texte_nettoye, "exit"):
        return True

    # NB : les phrases ambiguës ("je dois partir", "stop traduction"...)
    # ne sont volontairement pas traitées comme commandes de sortie : elles
    # sont interceptées plus tôt par les modes traduction/dictée. Tout le
    # reste n'est pas une commande de sortie non plus.
    return False

def _est_reponse_courte(texte, mots_attendus):
    """Vrai si une réponse courte (≤ 8 mots) contient un des mots attendus, en mot entier.

    La confirmation de sortie ne repose que sur des réponses courtes et explicites :
    par simple sous-chaîne, « non, pas de token » comptait comme un « oui » (à
    cause de « oui » dans… et « no » dans « token ») et l'assistant se fermait.
    """
    mots = texte.lower().strip().strip(".,!?")
    if len(mots.split()) > 8:
        return False
    return any(re.search(rf"(?<![\wÀ-ÿ]){re.escape(mot)}(?![\wÀ-ÿ])", mots) for mot in mots_attendus)

CONFIRMATIONS_POSITIVES = [
    "oui", "ouais", "yes", "yep", "ok", "d'accord", "d accord", "bien sûr", "bien sur", "affirmatif",
    "exactement", "tout à fait", "tout a fait", "absolument", "certainement", "correct",
    "c'est ça", "c'est exact", "je confirme", "confirme", "je veux bien",
]

CONFIRMATIONS_NEGATIVES = [
    "non", "no", "nope", "pas du tout", "négatif", "jamais", "pas maintenant",
    "plus tard", "annule", "annuler", "cancel", "reste", "rester", "continue", "continuer",
    "ne quitte pas", "ne pas quitter", "ne ferme pas", "ne pas fermer",
]

def est_confirmation_positive(texte):
    """Vérifie si le texte est une confirmation positive"""
    reponse = _est_reponse_courte(texte, CONFIRMATIONS_POSITIVES)
    if reponse:
        print(f"Confirmation positive détectée: '{texte}'")
    return reponse

def est_confirmation_negative(texte):
    """Vérifie si le texte est une confirmation négative"""
    return _est_reponse_courte(texte, CONFIRMATIONS_NEGATIVES)

def demander_confirmation_sortie():
    """Demande une confirmation vocale avant de quitter l'application"""
    global confirmation_en_cours, confirmation_thread, confirmation_reponse
    
    # Vérifier si une confirmation est déjà en cours
    if confirmation_en_cours:
        return True
    
    # Marquer qu'une confirmation est en cours
    confirmation_en_cours = True
    confirmation_reponse = None
    
    # Interrompre toute lecture TTS en cours
    interrompre_lecture()
    
    # Demander confirmation
    ajouter_texte_a_lire("Voulez-vous vraiment quitter l'assistant? Répondez par oui ou non.")
    
    # Démarrer un thread pour gérer le timeout
    confirmation_thread = threading.Thread(target=_gerer_timeout_confirmation, daemon=True)
    confirmation_thread.start()
    
    return True

def _gerer_timeout_confirmation():
    """Gère le timeout pour la confirmation de sortie"""
    global confirmation_en_cours, confirmation_reponse
    
    # Attendre 15 secondes pour une réponse
    timeout = 15
    start_time = time.time()
    
    while confirmation_en_cours and (time.time() - start_time) < timeout:
        # Vérifier si une réponse a été reçue
        if confirmation_reponse is not None:
            break
        time.sleep(0.1)
    
    # Si aucune réponse n'a été reçue après le timeout
    if confirmation_reponse is None and confirmation_en_cours:
        ajouter_texte_a_lire("Aucune réponse reçue. L'assistant reste actif.")
        confirmation_en_cours = False
    
def traiter_reponse_confirmation(texte):
    """Traite la réponse à la demande de confirmation"""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        print(f"Erreur de validation: {str(e)}")
        return False

    global confirmation_en_cours, confirmation_reponse
    
    # Vérifier si une confirmation est en cours
    if not confirmation_en_cours:
        return False
    
    # « stop », « tais-toi »… : on se tait, la question reste posée. « ok » et « d'accord »
    # sont des confirmations à part entière.
    if est_commande_arret_tts(texte) and not est_confirmation_positive(texte):
        interrompre_lecture()
        return True
    
    # Log pour le débogage
    print(f"Traitement de la réponse de confirmation: '{texte}'")
    
    # Vérifier si c'est une confirmation positive
    if est_confirmation_positive(texte):
        confirmation_reponse = True
        confirmation_en_cours = False
        ajouter_texte_a_lire("D'accord, je vais quitter. Au revoir!")
        # Attendre que l'adieu ait réellement été prononcé avant de quitter
        attendre_fin_lecture(timeout=8)
        # Forcer l'arrêt de l'application
        set_running(False)
        # Ajouter un log pour le débogage
        print("Confirmation positive reçue - Arrêt de l'application demandé")
        # Arrêt par main.py (journal écrit, serveurs arrêtés) ; sortie directe sinon
        if _arret_propre is not None:
            _arret_propre()
            return True
        import os
        os._exit(0)
        return True
    
    # Vérifier si c'est une confirmation négative
    if est_confirmation_negative(texte):
        confirmation_reponse = False
        confirmation_en_cours = False
        ajouter_texte_a_lire("D'accord, je reste à votre disposition.")
        return True
    
    # Si ce n'est ni positif ni négatif, demander une réponse claire
    ajouter_texte_a_lire("Je n'ai pas compris. Veuillez répondre par oui ou non.")
    return True
