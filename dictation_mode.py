"""
Module de gestion du mode dictée pour l'assistant Whisp
"""

import re

from config import set_dictation_mode, get_dictation_mode, get_dictated_text, append_dictated_text
from text_processing import ameliorer_formatage, ecrire_texte_avec_accents

def activer_mode_dictee(texte_initial=""):
    """Active le mode dictée continue"""
    set_dictation_mode(True, texte_initial)
    return "Mode dictée activé. Parlez maintenant, dites 'fin de dictée' pour terminer."

def traiter_dictee(texte):
    """Traite le texte en mode dictée continue"""
    from command_aliases import is_command_alias
    from text_processing import nettoyer_commande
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
    
    # Vérification stricte pour les commandes de fin
    if is_command_alias(texte_nettoye, "end_dictation"):
        # Si le texte est exactement une commande de fin
        texte_dicte = get_dictated_text()
        return terminer_dictee(texte_dicte)
    
    # Vérification plus souple si la commande est incluse dans un texte plus long
    texte_lower = texte.lower()
    # Formes avec et sans article : « arrête la dictée », « stop la dictée » ne terminaient pas la dictée
    phrases_arret = ["fin de dictée", "fin de la dictée", "fin de ma dictée",
                     "terminer dictée", "terminer la dictée", "arrêter dictée", "arrêter la dictée",
                     "finir dictée", "finir la dictée", "fin dictée",
                     "stop dictée", "stop la dictée", "stoppe la dictée", "stopper la dictée",
                     "arrête dictée", "arrête la dictée", "termine dictée", "termine la dictée"]
    
    for phrase in phrases_arret:
        if phrase in texte_lower:
            # On enlève la phrase d'arrêt du texte final si elle s'y trouve
            texte_dicte = get_dictated_text()
            for p in phrases_arret:
                texte_dicte = texte_dicte.replace(p, "").strip()
            
            return terminer_dictee(texte_dicte)
    
    # Sinon, on ajoute le texte à la dictée en cours
    # Ignorer les textes trop courts qui sont probablement des fragments
    if len(texte.strip()) < 2:
        return f"Dictée en cours... ({len(get_dictated_text())} caractères)"
        
    # Vérifier si le texte commence par une minuscule et si le texte dicté ne se termine pas par une ponctuation
    # pour déterminer s'il s'agit probablement d'une continuation de phrase
    texte_dicte = get_dictated_text()
    
    # Logique améliorée pour la détection de continuation de phrase
    if texte_dicte and texte:
        dernier_mot_dicte = texte_dicte.split()[-1] if texte_dicte.split() else ""
        premier_mot_texte = texte.split()[0] if texte.split() else ""
        
        # Si le dernier mot dicté semble être le début du premier mot du nouveau texte
        # ou si le texte commence par une minuscule et le texte dicté ne se termine pas par une ponctuation
        if (dernier_mot_dicte and premier_mot_texte and 
            (dernier_mot_dicte in premier_mot_texte or 
             (texte[0].islower() and not texte_dicte[-1] in ".!?"))):
            # C'est probablement une continuation, on ajoute sans espace supplémentaire
            # et on supprime le dernier mot du texte dicté pour éviter les doublons
            if dernier_mot_dicte in premier_mot_texte:
                texte_dicte = texte_dicte[:-len(dernier_mot_dicte)].rstrip()
                set_dictation_mode(True, texte_dicte)
            append_dictated_text(texte, False)
        else:
            # Sinon, on ajoute normalement avec un espace
            append_dictated_text(texte)
    else:
        # Premier texte de la dictée
        append_dictated_text(texte)
    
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
    if texte_clean in ("note", "prends une note", "dictée", "mode dictée"):
        return ""
    correspondance = re.match(
        r"^(?:[ée]cris|[ée]crit|[ée]crire|tape|taper|saisis|saisir|dict[ée]e?|note que)\b\s*(.*)$",
        texte_clean,
    )
    if not correspondance:
        return None
    # Retirer les tournures naturelles qui précèdent le texte à dicter
    texte_initial = correspondance.group(1).strip()
    while True:
        prefixe = next((p for p in ("s'il te plait", "s'il vous plait", "pour moi", "le texte", "le message",
                                    "ce qui suit", "ceci", "ça", ":") if texte_initial.startswith(p)), None)
        if prefixe is None:
            break
        texte_initial = texte_initial[len(prefixe):].strip()
    # « tape entrée » est une commande clavier, pas le début d'une dictée
    if texte_initial in ("entrée", "entrer", "enter", "return"):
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
