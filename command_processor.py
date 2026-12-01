"""
Module de traitement central des commandes pour l'assistant Whisp
"""

import logging
import os
import re
import threading
import time
import sys
import traceback

# Importer les fonctions de l'interface web
try:
    from web_interface import command_to_web, response_to_web, log_to_web
    web_interface_available = True
except ImportError:
    web_interface_available = False
    print("Interface web non disponible")
from config import get_dictation_mode, get_dictated_text, get_translation_mode
from text_processing import ecrire_texte_avec_accents, nettoyer_commande, normaliser_commande
import pyautogui

# Import des optimisations Numba
try:
    from math_optimization import calculate_text_similarity, fuzzy_search, math_optimizer
    NUMBA_MATH_AVAILABLE = True
except ImportError as e:
    print(f"Numba math non disponible, utilisation des fonctions standards: {e}")
    NUMBA_MATH_AVAILABLE = False
from command_aliases import is_command_alias, phrase_de_reference

# Helper functions pour l'interface web
def _log_command_to_web(command_text):
    """Enregistre une commande dans l'interface web si disponible"""
    if web_interface_available:
        command_to_web(command_text)

def _log_response_to_web(response_text):
    """Enregistre une réponse dans l'interface web si disponible"""
    if web_interface_available:
        response_to_web(response_text)

# Imports des modules de commandes
from exit_commands import est_commande_sortie, demander_confirmation_sortie, traiter_reponse_confirmation
from dictation_mode import traiter_dictee, traiter_commande_ecriture
from keyboard_commands import executer_commande_clavier
from mouse_commands import executer_commande_souris
from system_commands import executer_commande_systeme
from browser_commands import executer_commande_navigateur
from productivity_commands import executer_commande_productivite
from window_manager import executer_commande_fenetre
from git_commands import executer_commande_git
from dev_environment_commands import executer_commande_dev
from project_management_commands import (
    executer_commande_projet,
    executer_commande_projet_courant,
    commande_de_developpement,
    dossier_projet,
    MESSAGE_PAS_DE_PROJET,
)
from web_dev_commands import executer_commande_web_dev
from database_commands import executer_commande_database
from reminder_commands import executer_commande_rappel, start_reminder_checker
from timers import executer_commande as executer_commande_minuteur
from shortcuts_database import executer_commande_raccourci
from search_commands import executer_commande_recherche
from file_commands import executer_commande_fichier
from screen_context import decrire_contexte_ecran
from accessibility_commands import executer_commande_accessibilite
from analysis_commands import executer_commande_analyse, executer_commande_traduction
from tts_module import (
    est_commande_arret_tts, interrompre_lecture, ajouter_texte_a_lire,
    compteur_file_attente, lecture_en_cours, attendre_fin_lecture, jouer_bip,
)
import mot_declencheur
from screen_reader import lire_ecran_intelligemment
from screen_reader_commands import est_commande_lecture_ecran, executer_commande_lecture_ecran
from shortcuts_database import executer_raccourci_personnalise
from error_handler import get_error_handler, ErrorCategory, ErrorSeverity, catch_errors

# Obtenir l'instance du gestionnaire d'erreurs
error_handler = get_error_handler()

# Réponses à ne pas prononcer : la dictée et la saisie de texte ne doivent pas être
# répétées à voix haute, phrase après phrase.
REPONSES_SILENCIEUSES = (
    "Dictée en cours",          # compte rendu de dictée
    "Texte écrit :",             # texte saisi dans l'application active
    "Raccourci personnalisé",    # déjà annoncé par le handler
    "Traitement de la confirmation",
    "Ajouté au texte à traduire",   # texte dicté pour la traduction : ni répété, ni montré
)

COMMANDE_NON_RECONNUE = ("Commande non reconnue. Dites « aide » pour voir les commandes, "
                         "ou « écris » pour dicter du texte.")


def _compte_rendu_confidentiel(resultat):
    """Version d'une réponse de dictée ou de traduction sans le texte dicté : ce texte est
    personnel, il n'a pas à rester dans le journal de l'interface."""
    if resultat.startswith("Mode dictée terminé"):
        return "Mode dictée terminé."
    if resultat.startswith("Ajouté au texte à traduire"):
        return "Texte ajouté à la traduction."
    if resultat.startswith("Traduit en "):
        return "Traduction écrite dans l'application active."
    return resultat


def _arreter_serveurs_developpement(texte):
    """« arrête les serveurs » arrête les serveurs que Whisp a lancés : cela ne dépend
    d'aucun projet courant."""
    from web_dev_commands import arreter_les_serveurs, est_arret_des_serveurs
    if not est_arret_des_serveurs(texte):
        return None
    return arreter_les_serveurs()

# Les commandes sont exécutées une à la fois : deux commandes simultanées
# (voix + web) taperaient leur texte en même temps dans la même fenêtre.
_verrou_commandes = threading.RLock()
logger = logging.getLogger("whisp.commandes")


def filtrer_mot_declencheur(texte):
    """Applique le mot déclencheur à une phrase entendue au micro.

    Retourne le texte à traiter, ou None s'il faut ignorer la phrase :
      - sans mot déclencheur (et hors fenêtre d'écoute), la phrase est ignorée
        en silence — l'assistant n'écoute que ce qui lui est adressé ;
      - le mot déclencheur seul ouvre une fenêtre d'écoute (bip) ;
      - avec le mot déclencheur, la suite de la phrase est traitée.

    Le mot déclencheur n'est pas requis quand on parle librement à l'assistant
    (dictée, traduction), pour répondre à une de ses questions, ni pour « stop ».
    """
    try:
        if not mot_declencheur.est_actif():
            return texte
        if get_dictation_mode() or get_translation_mode():
            return texte
        from exit_commands import confirmation_en_cours
        if confirmation_en_cours or est_commande_arret_tts(texte):
            return texte
        trouve, reste = mot_declencheur.extraire(texte)
        if trouve:
            if reste:
                return reste
            mot_declencheur.ouvrir_fenetre()
            if web_interface_available:
                log_to_web("Mot déclencheur détecté — je vous écoute.", "info")
            # Le bip se joue hors du thread de commande : il ne retarde pas la prise en
            # compte de la phrase suivante
            threading.Thread(target=jouer_bip, daemon=True, name="whisp-bip").start()
            return None
        if mot_declencheur.dans_fenetre():
            return texte
        logger.debug("Phrase sans mot déclencheur, ignorée : %s", texte[:80])
        return None
    except Exception as e:
        # Par prudence : un défaut du filtre ne doit jamais bloquer les commandes
        logger.debug(f"Mot déclencheur non appliqué : {e}")
        return texte

class CommandProcessor:
    """Classe de traitement des commandes vocales"""
    
    def __init__(self):
        """Initialisation du processeur de commandes"""
        # Démarrer le vérificateur de rappels
        start_reminder_checker()
    
    @catch_errors(category=ErrorCategory.COMMAND_PROCESSING, severity=ErrorSeverity.HIGH)
    def process_command(self, texte, source="voice"):
        """
        Traite une commande (vocale ou saisie dans l'interface web) et retourne le résultat.

        Args:
            texte (str): Commande à traiter
            source (str): "voice" (micro) ou "web" (chat de l'interface)

        Returns:
            str or None: Résultat du traitement ou None si aucune réponse
        """
        if not texte or not str(texte).strip():
            return None
        with _verrou_commandes:
            texte = str(texte).strip()
            if source == "voice" and lecture_en_cours() and not est_commande_arret_tts(texte):
                # L'assistant parle : le micro risque de retranscrire sa propre voix.
                if web_interface_available:
                    log_to_web("Commande ignorée : l'assistant était en train de parler "
                               "(dites « stop » pour l'interrompre).", "warning")
                return None
            if source == "voice":
                texte = filtrer_mot_declencheur(texte)
                if not texte:
                    return None
            texte_avant = compteur_file_attente()
            resultat = self._executer(texte, source)
            self._prononcer(resultat, source, texte_avant)
            return resultat

    @staticmethod
    def _prononcer(resultat, source, compteur_avant):
        """Prononce la réponse d'une commande vocale, sauf si le handler l'a déjà
        mise dans la file de lecture, ou si elle n'est qu'un compte rendu silencieux."""
        if not isinstance(resultat, str) or not resultat.strip():
            return
        if compteur_file_attente() != compteur_avant:
            return   # le handler a déjà annoncé sa réponse
        if source != "voice":
            try:
                from config import get_preference
                if not get_preference("prononcer_reponses_web", False):
                    return
            except Exception:
                return
        if resultat.startswith("Mode dictée terminé"):
            ajouter_texte_a_lire("Mode dictée terminé.")
            return
        if resultat.startswith(REPONSES_SILENCIEUSES):
            return
        ajouter_texte_a_lire(resultat)

    @staticmethod
    def _dans_projet(handler):
        """Exécute un handler de développement dans le dossier du projet courant.

        Git, pip, npm, la génération de fichiers… ne s'exécutent jamais dans le
        dossier de l'assistant : sans projet courant, seules les commandes qui
        ressemblent à du développement reçoivent un message d'aide ; les autres
        textes passent au handler suivant. Le dossier courant est rétabli ensuite
        (les commandes étant sérialisées, aucune autre commande n'est affectée)."""
        def enveloppe(texte):
            projet = dossier_projet()
            if projet is None:
                return MESSAGE_PAS_DE_PROJET if commande_de_developpement(texte) else None
            dossier_avant = os.getcwd()
            try:
                os.chdir(projet)
                return handler(texte)
            finally:
                os.chdir(dossier_avant)
        enveloppe.__name__ = getattr(handler, "__name__", "handler_dans_projet")
        return enveloppe

    def _executer(self, texte, source="voice"):
        """Chaîne de traitement d'une commande (appelée sous le verrou, une à la fois)."""
        # Enregistrement de la commande dans l'interface web. Le texte dicté, ou dicté pour
        # être traduit, est personnel : il n'entre pas dans le journal.
        if not (get_dictation_mode() or get_translation_mode()):
            _log_command_to_web(texte)

        try:
            # Un alias de la page Commandes vaut la phrase de référence de sa commande
            # (« arrête de parler » → « stop »)
            reference = phrase_de_reference(texte)

            # Vérification des réponses de confirmation en cours
            from exit_commands import confirmation_en_cours
            if confirmation_en_cours:
                if traiter_reponse_confirmation(texte):
                    return "Traitement de la confirmation de sortie"

            # Une commande d'arrêt n'interrompt la lecture que si une lecture est réellement
            # en cours. Sinon « ok », « merci » ou « pause » doivent pouvoir confirmer une
            # sortie, terminer une traduction ou être dictés.
            if lecture_en_cours() and est_commande_arret_tts(reference or texte):
                interrompre_lecture()
                # Retourner None pour que l'assistant continue d'écouter
                # sans donner de réponse qui serait lue par le TTS
                return None
            
            # Si en mode traduction, traiter en priorité
            if get_translation_mode():
                try:
                    resultat = executer_commande_traduction(texte)
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(_compte_rendu_confidentiel(resultat))
                    return resultat
                except Exception as e:
                    error_msg = f"Erreur lors de l'exécution de la commande de traduction: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"mode": "traduction", "texte": texte}
                    )
                    if web_interface_available:
                        log_to_web("Erreur lors de la traduction. Veuillez réessayer.", "error")
                    return "Erreur lors de la traduction. Veuillez réessayer."
            
            # Vérifier si c'est une commande pour quitter l'assistant
            if est_commande_sortie(texte):
                print(f"Commande de sortie détectée: '{texte}'")
                demander_confirmation_sortie()
                return "Demande de confirmation pour quitter l'assistant..."
                
            # Vérifier si c'est une commande de sélection (prioritaire)
            try:
                commande_normalisee, parametres = normaliser_commande(texte)
                
                if commande_normalisee == "select_all":
                    resultat = executer_commande_clavier("sélectionner tout")
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(resultat)
                    return resultat
            except Exception as e:
                error_msg = f"Erreur lors de la normalisation de la commande: {str(e)}"
                print(error_msg)
                error_handler.handle_error(
                    e,
                    category=ErrorCategory.COMMAND_PROCESSING,
                    severity=ErrorSeverity.LOW,
                    context={"action": "normalisation", "texte": texte}
                )
                # Continuer malgré l'erreur
                
            # Si en mode dictée, tout ce qui est dit passe par la dictée : le texte dit dans
            # la même phrase que « fin de dictée » en fait partie
            if get_dictation_mode():
                try:
                    resultat = traiter_dictee(texte)
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(_compte_rendu_confidentiel(resultat))
                    return resultat
                except Exception as e:
                    error_msg = f"Erreur lors du traitement de la dictée: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"mode": "dictée", "texte": texte}
                    )
                    if web_interface_available:
                        log_to_web("Erreur lors de la dictée. Veuillez réessayer.", "error")
                    return "Erreur lors de la dictée. Veuillez réessayer."

            # Sans lecture à interrompre, « stop », « merci », « tais-toi »… ne sont pas des
            # commandes : ils ne doivent ni arrêter l'assistant ni être prononcés.
            if est_commande_arret_tts(reference or texte):
                return None

            # Commandes d'écriture (hors dictée)
            try:
                resultat_ecriture = traiter_commande_ecriture(texte)
                if resultat_ecriture:
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(resultat_ecriture)
                    return resultat_ecriture
            except Exception as e:
                error_msg = f"Erreur lors du traitement de la commande d'écriture: {str(e)}"
                print(error_msg)
                error_handler.handle_error(
                    e,
                    category=ErrorCategory.COMMAND_PROCESSING,
                    severity=ErrorSeverity.MEDIUM,
                    context={"action": "écriture", "texte": texte}
                )
                # Continuer avec les autres types de commandes
            
            # Vérifier si c'est une commande de contexte d'écran
            try:
                commande_normalisee, _ = normaliser_commande(texte)
                if commande_normalisee == "screen_context":
                    resultat = decrire_contexte_ecran()
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(resultat)
                    return resultat
            except Exception as e:
                error_msg = f"Erreur lors de l'analyse du contexte d'écran: {str(e)}"
                print(error_msg)
                error_handler.handle_error(
                    e,
                    category=ErrorCategory.COMMAND_PROCESSING,
                    severity=ErrorSeverity.MEDIUM,
                    context={"action": "contexte d'écran"}
                )
                if web_interface_available:
                    log_to_web("Erreur lors de l'analyse du contexte d'écran. Veuillez réessayer.", "error")
                return "Erreur lors de l'analyse du contexte d'écran. Veuillez réessayer."
                
            # Vérifier si c'est une commande de lecture d'écran
            if est_commande_lecture_ecran(texte):
                try:
                    resultat = executer_commande_lecture_ecran(texte)
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(resultat)
                    return resultat
                except Exception as e:
                    error_msg = f"Erreur lors de la lecture d'écran: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"action": "lecture d'écran", "texte": texte}
                    )
                    if web_interface_available:
                        log_to_web("Erreur lors de la lecture d'écran. Veuillez réessayer.", "error")
                    return "Erreur lors de la lecture d'écran. Veuillez réessayer."
            
            # Vérification rapide pour les commandes de traduction avec "écris/écrit en"
            if texte.lower().startswith(("écris en ", "écrit en ", "écrire en ", "écriture en ")):
                try:
                    resultat = executer_commande_traduction(texte)
                    if resultat:
                        if web_interface_available:
                            response_to_web(resultat)
                        return resultat
                except Exception as e:
                    error_msg = f"Erreur lors de la traduction: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"action": "traduction", "texte": texte}
                    )
                    # Continuer avec les autres types de commandes
            
            # Vérification spéciale pour "va sur amazon"
            if "va sur amazon" in texte.lower() or "aller sur amazon" in texte.lower():
                print("Commande spéciale 'va sur amazon' détectée")
                try:
                    resultat = executer_commande_navigateur(texte)
                    if resultat:
                        if web_interface_available:
                            response_to_web(resultat)
                        return resultat
                except Exception as e:
                    error_msg = f"Erreur lors de la navigation vers Amazon: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"action": "navigation", "site": "amazon"}
                    )
                    if web_interface_available:
                        log_to_web("Erreur lors de la navigation vers Amazon. Veuillez réessayer.", "error")
                    return "Erreur lors de la navigation vers Amazon. Veuillez réessayer."
            
            # Vérifier d'abord si c'est un raccourci personnalisé
            try:
                # Utiliser le texte nettoyé pour la recherche de raccourcis
                texte_nettoye = nettoyer_commande(texte)
                if executer_raccourci_personnalise(texte_nettoye):
                    resultat = f"Raccourci personnalisé exécuté : {texte_nettoye}"
                    if web_interface_available:
                        response_to_web(resultat)
                        log_to_web(f"Raccourci personnalisé exécuté : {texte_nettoye}", "info")
                    return resultat
            except Exception as e:
                error_msg = f"Erreur lors de l'exécution du raccourci personnalisé: {str(e)}"
                print(error_msg)
                error_handler.handle_error(
                    e,
                    category=ErrorCategory.COMMAND_PROCESSING,
                    severity=ErrorSeverity.MEDIUM,
                    notify_user=False,
                    context={"action": "raccourci personnalisé", "texte": texte}
                )
                # Continuer avec les autres types de commandes
            
            # Un alias de la page Commandes vaut la phrase de référence de sa commande
            # (« copie ça » → « copier »)
            if reference:
                texte = reference

            # Essayer les différents types de commandes dans l'ordre
            commandes = [
                # Projet courant (« ouvre le projet X ») en premier : commence par « ouvre »
                executer_commande_projet_courant,
                # Priorité aux commandes d'accessibilité pour les personnes à mobilité réduite
                executer_commande_accessibilite,
                # Commandes de traduction (prioritaires pour éviter les conflits)
                executer_commande_traduction,
                # Rappels (« rappelle-moi … », « supprime le rappel … ») : en tête, sinon
                # « définis un rappel … » partait en recherche web et « affiche les
                # rappels » en navigation entre applications
                executer_commande_rappel,
                # Minuteurs, pomodoro, chronomètre : avant la navigation, qui lisait
                # « lance un pomodoro » comme le lancement d'une application
                executer_commande_minuteur,
                # Raccourcis personnels (« crée un raccourci … pour ouvre gmail ») : avant le
                # navigateur, qui ouvrait le site au lieu de créer le raccourci
                executer_commande_raccourci,
                # Commandes d'analyse (prioritaires pour éviter les conflits)
                executer_commande_analyse,
                # Commandes de navigateur (prioritaires pour les opérations sur les onglets et sites web)
                executer_commande_navigateur,
                # Commandes de fenêtre (pour la navigation entre applications)
                self.executer_commande_fenetre_wrapper,
                # Commandes de souris (prioritaires pour les clics)
                executer_commande_souris,
                # Commandes de recherche (prioritaires pour une meilleure expérience utilisateur)
                executer_commande_recherche,
                # Commandes de lecture d'écran (après les autres commandes prioritaires)
                executer_commande_lecture_ecran,
                executer_commande_clavier,
                executer_commande_systeme,
                executer_commande_productivite,
                # Serveurs que Whisp a lancés : sans condition de projet courant
                _arreter_serveurs_developpement,
                # Commandes de développement : uniquement dans le dossier du projet courant
                self._dans_projet(executer_commande_git),
                self._dans_projet(executer_commande_dev),
                self._dans_projet(executer_commande_projet),
                self._dans_projet(executer_commande_web_dev),
                self._dans_projet(executer_commande_database),
                executer_commande_fichier
            ]
            
            # Liste pour suivre les erreurs rencontrées
            erreurs_commandes = []
            
            for commande_handler in commandes:
                try:
                    resultat = commande_handler(texte)
                    if resultat:
                        # Enregistrer la réponse dans l'interface web si disponible
                        if web_interface_available:
                            response_to_web(resultat)
                        return resultat
                except pyautogui.FailSafeException:
                    # Arrêt d'urgence de l'utilisateur : souris placée dans un coin de l'écran.
                    # Les handlers suivants ne sont pas essayés.
                    return ("Automatisation interrompue : la souris était dans un coin de l'écran "
                            "(arrêt d'urgence). Ramenez-la au centre de l'écran pour continuer.")
                except Exception as e:
                    # Récupérer le nom de la fonction pour le diagnostic
                    handler_name = commande_handler.__name__ if hasattr(commande_handler, "__name__") else str(commande_handler)
                    error_msg = f"Erreur lors de l'exécution de {handler_name}: {str(e)}"
                    print(error_msg)
                    
                    # Enregistrer l'erreur mais continuer avec les autres handlers
                    erreurs_commandes.append((handler_name, str(e)))
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        notify_user=False,  # Ne pas notifier l'utilisateur pour chaque erreur de handler
                        context={"handler": handler_name, "texte": texte}
                    )
                    # Continuer avec le prochain handler
            
            # Si des erreurs ont été rencontrées mais qu'aucun handler n'a réussi, les signaler
            if erreurs_commandes:
                error_summary = f"Plusieurs erreurs rencontrées lors du traitement de la commande: {texte}"
                print(error_summary)
                print(f"Détails des erreurs: {erreurs_commandes}")
                
                # Enregistrer un résumé des erreurs
                error_handler.handle_error(
                    error_summary,
                    category=ErrorCategory.COMMAND_PROCESSING,
                    severity=ErrorSeverity.MEDIUM,
                    context={"erreurs": erreurs_commandes, "texte": texte}
                )
            
            # Si aucune commande n'a été reconnue : saisie libre (facultative) ou message d'aide.
            # Par défaut, un texte inconnu n'est PAS saisi dans la fenêtre active : avec un micro
            # toujours à l'écoute, une phrase entendue dans la pièce se retrouverait tapée
            # n'importe où. La saisie libre s'active avec la préférence « saisie_libre ».
            saisie_libre = False
            if source == "voice":
                try:
                    from config import get_preference
                    saisie_libre = get_preference("saisie_libre", False) is True
                except Exception:
                    saisie_libre = False
            if saisie_libre:
                try:
                    ecrire_texte_avec_accents(texte)
                    resultat = f"Texte écrit : {texte}"
                    # Enregistrer la réponse dans l'interface web si disponible
                    if web_interface_available:
                        response_to_web(resultat)
                    return resultat
                except Exception as e:
                    error_msg = f"Erreur lors de l'écriture du texte: {str(e)}"
                    print(error_msg)
                    error_handler.handle_error(
                        e,
                        category=ErrorCategory.COMMAND_PROCESSING,
                        severity=ErrorSeverity.MEDIUM,
                        context={"action": "écriture directe", "texte": texte}
                    )

            if web_interface_available:
                response_to_web(COMMANDE_NON_RECONNUE)
            return COMMANDE_NON_RECONNUE
                
        except Exception as e:
            # Capture des erreurs non gérées
            error_msg = f"Erreur non gérée lors du traitement de la commande: {str(e)}"
            print(error_msg)
            traceback.print_exc()
            
            error_handler.handle_error(
                e,
                category=ErrorCategory.COMMAND_PROCESSING,
                severity=ErrorSeverity.HIGH,
                context={"texte": texte, "trace": traceback.format_exc()}
            )
            
            # Message d'erreur pour l'utilisateur
            error_response = "Une erreur s'est produite lors du traitement de votre commande. Veuillez réessayer."
            if web_interface_available:
                response_to_web(error_response)
                log_to_web("Erreur lors du traitement de la commande. L'erreur a été enregistrée.", "error")
            
            return error_response
            
    def executer_commande_fenetre_wrapper(self, texte):
        """Wrapper pour executer_commande_fenetre qui gère le cas spécial des sites web"""
        # Vérification préalable pour les sites web courants
        commande_normalisee, parametres = normaliser_commande(texte)
        
        if commande_normalisee == "go_to_website" and "website" in parametres:
            site_name = parametres["website"].lower()
            
            # Vérification directe pour Amazon (cas prioritaire)
            if site_name and "amazon" in site_name:
                print(f"Amazon détecté dans command_processor: {site_name}")
                from browser_commands import executer_commande_navigateur
                return executer_commande_navigateur(texte)
            
            # Liste des sites web courants à vérifier en priorité
            common_sites = ["google", "facebook", "youtube", "twitter", "instagram", "linkedin"]
            if site_name and any(site in site_name for site in common_sites):
                print(f"Site web courant détecté dans command_processor: {site_name}")
                from browser_commands import executer_commande_navigateur
                return executer_commande_navigateur(texte)
        
        # Si ce n'est pas un site web courant, continuer avec la vérification normale
        from window_manager import executer_commande_fenetre
        
        resultat = executer_commande_fenetre(texte)
        
        # Si le résultat est "SITE_WEB_CONNU", cela signifie que c'est un site web
        # et que nous devons laisser browser_commands le gérer
        if resultat == "SITE_WEB_CONNU":
            from browser_commands import executer_commande_navigateur
            return executer_commande_navigateur(texte)
        
        return resultat
        
