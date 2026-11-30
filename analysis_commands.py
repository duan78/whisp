"""
Module pour les commandes d'analyse et de traduction utilisant l'API Mistral
"""

import os
import requests
import json
import re
import unicodedata
from tts_module import ajouter_texte_a_lire
from text_processing import ecrire_texte_avec_accents
from config import (set_translation_mode, get_translation_mode, get_translation_text,
                   get_target_language, append_translation_text, get_mistral_api_key)
from input_validation import InputValidator, ValidationError

validator = InputValidator()

# Constantes API
MISTRAL_API_URL = "https://api.mistral.ai/v1/chat/completions"
MISTRAL_MODEL = "mistral-large-latest"


def appeler_api_mistral(prompt):
    """
    Appelle l'API Mistral avec le prompt donné
    """
    # Récupérer la clé API depuis la configuration
    mistral_api_key = get_mistral_api_key()
    
    # Vérifier si la clé est définie
    if not mistral_api_key:
        # Essayer de forcer la définition des variables d'environnement
        import importlib
        config_module = importlib.import_module("config")
        if hasattr(config_module, "force_set_env_variables"):
            config_module.force_set_env_variables()
            # Récupérer à nouveau la clé
            mistral_api_key = get_mistral_api_key()
    
    # Vérifier à nouveau si la clé est définie
    if not mistral_api_key:
        return "Erreur: Clé API Mistral non configurée. Veuillez la configurer dans les paramètres de l'application."
    
    # Vérifier si la clé est dans l'environnement
    import os
    env_key = os.environ.get("MISTRAL_API_KEY", "")
    if not env_key:
        # Essayer de définir la variable d'environnement
        try:
            os.environ["MISTRAL_API_KEY"] = mistral_api_key
            print(f"Variable d'environnement MISTRAL_API_KEY définie dans appeler_api_mistral")
        except Exception as e:
            print(f"Erreur lors de la définition de la variable d'environnement dans appeler_api_mistral: {e}")
            return f"Erreur: Impossible de définir la variable d'environnement MISTRAL_API_KEY. {str(e)}"
    
    url = MISTRAL_API_URL
    
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {mistral_api_key}"
    }
    
    data = {
        "model": MISTRAL_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "Tu es un assistant personnel extrêmement concis. Réponds en 1-3 phrases maximum, de manière claire et directe. Évite toute introduction ou conclusion inutile. Va droit au but."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "max_tokens": 250,
        "temperature": 0.7
    }
    
    try:
        response = requests.post(url, headers=headers, data=json.dumps(data), timeout=30)
        response.raise_for_status()
        
        result = response.json()
        if "choices" in result and len(result["choices"]) > 0:
            reponse = result["choices"][0]["message"]["content"]
            # Selon la version de l'API, le contenu est une liste de blocs de texte
            if isinstance(reponse, list):
                reponse = " ".join(bloc.get("text", "") for bloc in reponse if isinstance(bloc, dict))
            reponse = reponse.strip()
            # S'assurer que la réponse se termine par un point
            if reponse and not reponse.endswith(('.', '!', '?')):
                reponse += '.'
            return reponse
        else:
            return "Désolé, je n'ai pas pu obtenir de réponse."
    
    except requests.exceptions.RequestException as e:
        # Message commençant par « Erreur: » : il n'est ni répété à voix haute ni collé dans un document
        return (f"Erreur: impossible de joindre l'API Mistral ({type(e).__name__}). "
                "Vérifiez votre connexion Internet et votre clé API.")

# Questions auxquelles l'assistant répond lui-même : elles commencent comme une
# question ouverte (« quelles… », « combien… ») mais ont une commande dédiée. Sans
# cette exclusion, « quelles sont les commandes » ou « combien d'écrans » partaient
# vers l'IA au lieu de la commande correspondante.
QUESTIONS_LOCALES = re.compile(
    r"^(?:"
    r"quel(?:le|les)?\s+(?:"
    r"sont\s+(?:les|tes|vos)\s+commandes"
    r"|est\s+la\s+liste\s+des\s+commandes"
    r"|sont\s+(?:mes|les)\s+(?:rappels|t[âa]ches|fen[êe]tres|applications)"
    r"|sont\s+(?:mes|les)\s+(?:rappels|t[âa]ches|fen[êe]tres|applications)"
    r"|(?:fen[êe]tres|applications)\s+(?:sont\s+)?ouvertes"
    r"|est\s+(?:mon|le)\s+projet"
    r"|jour\s+(?:sommes-nous|on\s+est)"
    r"|(?:heure|date)\b"
    r")"
    r"|quels\s+(?:sont\s+)?(?:mes|les)\s+(?:rappels|t[âa]ches)"
    r"|combien\s+(?:de\s+|d['‘’])?(?:[ée]crans?|fen[êe]tres|applications|onglets|rappels|t[âa]ches|fichiers)\b"
    r"|d[ée]finis\s+(?:un\s+|le\s+|mon\s+|ma\s+|une\s+)?(?:rappel|t[âa]che|projet|minuteur|chrono)\b"
    r"|qu'est-ce\s+que\s+tu\s+sais\s+faire"
    r"|quelles?\s+sont\s+tes\s+capacit[ée]s"
    r"|combien\s+de\s+temps\s+reste"     # minuteurs en cours (module timers)
    r"|o[uù]\s+en\s+est\s+(?:le\s+|mon\s+)?minuteur"
    r")"
)


def est_commande_analyse(texte):
    """
    Détermine si le texte est une commande d'analyse
    """
    # Les questions résolues localement (heure, date) ne doivent pas partir
    # vers l'IA : elles obtiennent une réponse instantanée et offline.
    try:
        from system_commands import est_question_locale
        if est_question_locale(texte):
            return False
    except ImportError:
        pass

    if QUESTIONS_LOCALES.match(texte.lower().strip()):
        return False

    declencheurs = [
        # Commandes directes
        r"^analyse\s+",
        r"^explique[\s-]moi\s+",
        r"^dis[\s-]moi\s+",
        r"^parle[\s-]moi de\s+",
        r"^raconte[\s-]moi\s+",
        r"^informe[\s-]moi sur\s+",
        r"^renseigne[\s-]moi sur\s+",
        r"^donne[\s-]moi des infos sur\s+",
        r"^je veux savoir\s+",
        r"^j'aimerais savoir\s+",
        r"^peux-tu me dire\s+",
        r"^pourrais-tu me dire\s+",
        r"^peux-tu m'expliquer\s+",
        r"^pourrais-tu m'expliquer\s+",
        
        # Pronoms et adverbes interrogatifs
        r"^qu['e]est[\s-]ce que\s+",
        r"^qu['e]est[\s-]ce qu['e]\s+",
        r"^qui est\s+",
        r"^qui sont\s+",
        r"^comment\s+",
        r"^pourquoi\s+",
        r"^quand\s+",
        r"^où\s+",
        r"^d'où\s+",
        r"^lequel\s+",
        r"^laquelle\s+",
        r"^lesquels\s+",
        r"^lesquelles\s+",
        r"^quel\s+",
        r"^quelle\s+",
        r"^quels\s+",
        r"^quelles\s+",
        r"^combien\s+",
        
        # Questions indirectes
        r"^je me demande\s+",
        r"^je voudrais savoir\s+",
        r"^j'aimerais comprendre\s+",
        r"^peux-tu m'aider à comprendre\s+",
        r"^aide-moi à comprendre\s+",
        
        # Demandes d'information spécifiques
        r"^définis\s+",
        r"^défini\s+",
        r"^définition de\s+",
        r"^qu'est-ce qu'un\s+",
        r"^qu'est-ce qu'une\s+",
        r"^c'est quoi\s+",
        r"^signification de\s+",
        r"^sens de\s+",
        r"^explique le concept de\s+",
        r"^explique la notion de\s+"
    ]
    
    for pattern in declencheurs:
        if re.search(pattern, texte.lower()):
            return True
    
    return False

def executer_commande_analyse(texte):
    """
    Exécute une commande d'analyse en utilisant l'API Mistral
    """
    try:
        # Validate the command before processing
        texte = validator.validate_command(texte)
    except ValidationError as e:
        return f"Commande non autorisée: {str(e)}"

    if est_commande_analyse(texte):
        print(f"Analyse en cours: {texte}")
        reponse = appeler_api_mistral(texte)
        
        # Lire la réponse à haute voix
        if reponse and not reponse.startswith("Erreur:"):
            ajouter_texte_a_lire(reponse)
        
        return reponse
    
    return None

# ---------------------------------------------------------------- traduction : langues reconnues
# Nom affiché → variantes acceptées, sans tenir compte des accents ni de la casse.
# « écris en … » ne démarre une traduction que pour une langue de cette liste : « écris en
# majuscules », « écris en gras » sont des commandes de mise en forme et activaient le mode
# traduction avec « majuscules » pour langue.
LANGUES_TRADUCTION = {
    "allemand": "allemand;german;deutsch",
    "anglais": "anglais;english;anglais britannique;anglais américain",
    "arabe": "arabe;arab",
    "bangla": "bangla;bengali",
    "breton": "breton",
    "bulgare": "bulgare;bulgarian",
    "catalan": "catalan;catalan",
    "chinois": "chinois;chinese;mandarin;chinois simplifié;chinois traditionnel",
    "coréen": "coréen;korean",
    "créole": "créole;kreyol;créole haïtien;créole mauricien;créole réunionnais",
    "croate": "croate;croatian",
    "danois": "danois;danish",
    "espagnol": "espagnol;spanish;espagnol mexicain",
    "espéranto": "espéranto;esperanto",
    "estonien": "estonien;estonian",
    "finnois": "finnois;finnish",
    "français": "français;french",
    "galicien": "galicien;galician",
    "grec": "grec;greek",
    "hébreu": "hébreu;hebrew",
    "hindi": "hindi",
    "hongrois": "hongrois;hungarian",
    "indonésien": "indonésien;indonesian",
    "islandais": "islandais;icelandic",
    "italien": "italien;italian",
    "japonais": "japonais;japanese",
    "letton": "letton;latvian",
    "lituanien": "lituanien;lithuanian",
    "malais": "malais;malay",
    "néerlandais": "néerlandais;hollandais;dutch",
    "norvégien": "norvégien;norwegian",
    "polonais": "polonais;polish",
    "portugais": "portugais;portuguese;portugais du brésil;portugais brésilien",
    "roumain": "roumain;romanian",
    "russe": "russe;russian",
    "serbe": "serbe;serbian",
    "slovaque": "slovaque;slovak",
    "slovène": "slovène;slovenian",
    "suédois": "suédois;swedish",
    "tchèque": "tchèque;czech",
    "thaï": "thaï;thai",
    "turc": "turc;turkish",
    "ukrainien": "ukrainien;ukrainian",
    "vietnamien": "vietnamien;vietnamese",
}


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


# Une lettre accentuable devient une classe : « francais » et « français » se reconnaissent
_CLASSES_ACCENTS = {"a": "aàáâãäå", "e": "eéèêë", "i": "iíìîï", "o": "oóòôõö", "u": "uúùûü",
                    "c": "cç", "n": "nñ", "y": "yÿ"}


def _motif(mot):
    """Mot en expression rationnelle, insensible aux accents ; l'espace accepte plusieurs espaces."""
    return "".join(r"\s+" if c == " " else
                   f"[{_CLASSES_ACCENTS[c]}]" if c in _CLASSES_ACCENTS else re.escape(c)
                   for c in _sans_accents(mot.lower()))


_NOMS_LANGUE = {}   # variante sans accents → nom à afficher (la variante même si elle a plusieurs mots)
for _nom, _variantes in LANGUES_TRADUCTION.items():
    for _variante in _variantes.split(";"):
        _NOMS_LANGUE[_sans_accents(_variante)] = _variante if " " in _variante else _nom

# Les plus longues d'abord : « chinois simplifié » ne doit pas être coupé à « chinois »
_ALTERNANCE_LANGUES = "|".join(_motif(v) for v in sorted(_NOMS_LANGUE, key=len, reverse=True))

_VERBES_TRADUCTION = ("traduis", "traduit", "traduire", "traduction", "tradui", "traduc",
                      "convertis", "convertit", "convertir")
_VERBES_ÉCRITURE = ("écris", "écrit", "écrire", "écriture", "dis", "dit", "dire",
                    "mets", "met", "mettre")
_AMORCES = "|".join(_motif(v) for v in _VERBES_TRADUCTION + _VERBES_ÉCRITURE)
_AMORCES_TRADUCTION = "|".join(_motif(v) for v in _VERBES_TRADUCTION)
_COMMENT = "|".join(_motif(v) for v in ("dit-on", "on dit", "écrire", "écrit-on"))

# « comment dit-on <texte> en <langue> »
_RE_COMMENT = re.compile(
    rf"^comment (?:{_COMMENT}) (?P<texte>.+?) en (?P<langue>{_ALTERNANCE_LANGUES})\s*[.!?]*$")
# « traduis en <langue> : <texte> » — la langue est suivie d'une espace ou d'un séparateur
_RE_DIRECTE = re.compile(
    rf"^(?:{_AMORCES}) en (?P<langue>{_ALTERNANCE_LANGUES})(?=\s|[—:-])\s*[—:-]?\s*(?P<texte>\S.*)$")
# « traduis en <langue> » seul, ou « mode traduction en <langue> », « je veux traduire en <langue> »
_RE_MODE = re.compile(
    rf"^(?:(?:{_AMORCES}) en (?P<langue>{_ALTERNANCE_LANGUES})"
    rf"|(?:commence|commencer|{_motif('débute')}|{_motif('débuter')}) (?:une |la )?traduction en (?P<langue2>{_ALTERNANCE_LANGUES})"
    rf"|(?:mode traduction|(?:activer|active) (?:le )?mode traduction) en (?P<langue3>{_ALTERNANCE_LANGUES})"
    rf"|(?:je (?:veux|voudrais|aimerais)|j[’']aimerais) (?:traduire|{_motif('écrire')}) en (?P<langue4>{_ALTERNANCE_LANGUES})"
    rf")\s*[.!?]*$")
# Langue hors liste, en un seul mot : le modèle de traduction la connaît peut-être
_RE_DIRECTE_INCONNUE = re.compile(
    rf"^(?:{_AMORCES_TRADUCTION}) en (?P<langue>\S+)(?:\s*[—:-]\s*|\s+)(?P<texte>\S.*)$")
_RE_MODE_INCONNUE = re.compile(rf"^(?:{_AMORCES_TRADUCTION}) en (?P<langue>\S+?)\s*[.!?]*$")


def _nom_langue(variante):
    return _NOMS_LANGUE[_sans_accents(variante)]


def _extrait(texte, match, groupe):
    """Portion du texte d'origine (casse conservée) ; le texte minuscule si les longueurs diffèrent."""
    debut, fin = match.span(groupe)
    brut = texte[debut:fin]
    return brut if brut.lower() == match.group(groupe) else match.group(groupe)


def langue_du_mode_traduction(texte):
    """Langue demandée par « traduis en anglais », « écris en anglais », « mode traduction en
    espagnol »… ou None si le texte n'est pas une de ces commandes."""
    texte_lower = texte.strip().lower()
    match = _RE_MODE.match(texte_lower)
    if match:
        for groupe in ("langue", "langue2", "langue3", "langue4"):
            if match.group(groupe):
                return _nom_langue(match.group(groupe))
    match = _RE_MODE_INCONNUE.match(texte_lower)
    return match.group("langue") if match else None


def est_commande_traduction(texte):
    """(langue, texte à traduire) pour une traduction immédiate — « traduis en anglais bonjour »,
    « comment dit-on au revoir en allemand » — ou None."""
    texte = texte.strip()
    texte_lower = texte.lower()
    match = _RE_COMMENT.match(texte_lower) or _RE_DIRECTE.match(texte_lower)
    if match:
        return _nom_langue(match.group("langue")), _extrait(texte, match, "texte").strip(" .!?")
    match = _RE_DIRECTE_INCONNUE.match(texte_lower)
    if match:
        return (match.group("langue").strip(" .!:;?,-"),
                _extrait(texte, match, "texte").strip(" .!?"))
    return None


def est_commande_fin_traduction(texte):
    """Vrai si le texte termine le mode traduction. Les phrases génériques (« c'est tout »,
    « ok ») ne comptent que seules : « … après tout c'est tout à fait normal » est à traduire."""
    phrases_arret = [
        # Variations avec "fin"
        "fin de traduction", "fin de la traduction", "fin traduction",
        "fin de cette traduction", "fin de ma traduction", "fini de traduire",
        "fini la traduction", "finis la traduction", "finir traduction",
        "finir la traduction", "finir cette traduction",

        # Variations avec "terminer"
        "terminer traduction", "terminer la traduction", "termine traduction",
        "termine la traduction", "terminé la traduction", "terminé de traduire",
        "terminer cette traduction", "termine cette traduction",

        # Variations avec "arrêter"
        "arrêter traduction", "arrêter la traduction", "arrête traduction",
        "arrête la traduction", "arrêté de traduire", "arrêté la traduction",
        "arrêter cette traduction", "arrête cette traduction",

        # Variations avec "stop"
        "stop traduction", "stop la traduction", "stopper traduction",
        "stopper la traduction", "stop cette traduction",

        # Commandes pour traduire
        "traduire maintenant", "traduire tout", "traduire le texte",
        "traduis maintenant", "traduis tout", "traduis le texte",
        "traduit maintenant", "traduit tout", "traduit le texte",
        "j'ai fini de dicter", "j'ai terminé de dicter",
    ]
    phrases_exactes = [
        "c'est bon", "voilà", "terminé", "fini", "ok", "d'accord",
        "c'est tout", "c'est fini", "c'est terminé", "j'ai fini", "j'ai terminé",
        "voilà c'est tout", "voilà, c'est tout", "ça sera tout",
    ]
    texte_lower = texte.lower().strip().rstrip(".!?")
    if any(phrase in texte_lower for phrase in phrases_arret):
        return True
    return texte_lower in phrases_exactes


def traduire_texte(langue, texte_a_traduire):
    """
    Traduit le texte dans la langue spécifiée en utilisant l'API Mistral
    """
    prompt = f"Traduis le texte suivant en {langue}. Donne uniquement la traduction, sans explications ni commentaires : \"{texte_a_traduire}\""
    
    print(f"Traduction en cours vers {langue}: {texte_a_traduire}")
    traduction = appeler_api_mistral(prompt)
    
    # Nettoyer la traduction (enlever les guillemets si présents).
    # La traduction n'est pas copiée dans le presse-papiers : elle est saisie dans
    # l'application active, et la copie écrasait le presse-papiers de l'utilisateur.
    return traduction.strip('"\'')

def activer_mode_traduction(langue):
    """
    Active le mode traduction pour la langue spécifiée
    """
    set_translation_mode(True, langue)
    message = f"Mode traduction activé en {langue}. Dictez votre texte. Dites 'fin de traduction' quand vous avez terminé."
    # Ne pas lire le message à haute voix pour éviter de perturber l'utilisateur
    # ajouter_texte_a_lire(message)
    return message

def traiter_texte_traduction(texte):
    """
    Traite le texte en mode traduction
    """
    append_translation_text(texte)
    return f"Ajouté au texte à traduire : {texte}"

def terminer_traduction():
    """
    Termine le mode traduction et traduit le texte accumulé
    """
    texte_a_traduire = get_translation_text()
    langue = get_target_language()
    
    if not texte_a_traduire:
        set_translation_mode(False)
        message = "Traduction annulée : aucun texte à traduire."
        # Ne pas lire le message à haute voix
        # ajouter_texte_a_lire(message)
        return message
    
    # Traduire le texte accumulé
    traduction = traduire_texte(langue, texte_a_traduire)

    if traduction.startswith("Erreur"):
        # Le message est annoncé, jamais saisi dans l'application active. Le mode reste
        # actif : le texte dicté est conservé, « traduis maintenant » suffira une fois la
        # clé API configurée.
        return f"{traduction} Votre texte dicté est conservé."

    # Écrire la traduction
    ecrire_texte_avec_accents(traduction)

    # Désactiver le mode traduction
    set_translation_mode(False)

    # Préparer le message de réponse
    reponse = f"Traduit en {langue} : {traduction}"
    
    # Ne pas lire la réponse à haute voix pour éviter de perturber l'utilisateur
    # if traduction and not traduction.startswith("Erreur:"):
    #     ajouter_texte_a_lire(reponse)
    
    return reponse

def executer_commande_traduction(texte):
    """
    Exécute une commande de traduction en utilisant l'API Mistral
    """
    try:
        # Validate the command before processing
        texte = validator.validate_command(texte)
    except ValidationError as e:
        return f"Commande non autorisée: {str(e)}"

    # Nettoyer le texte pour éviter les problèmes de reconnaissance
    texte = texte.strip()
    
    # En mode traduction, tout ce qui est dit est à traduire, sauf la phrase de fin
    if get_translation_mode():
        if est_commande_fin_traduction(texte):
            print(f"Commande de fin de traduction détectée: {texte}")
            return terminer_traduction()
        return traiter_texte_traduction(texte)

    # Traduction immédiate (« traduis en anglais bonjour ») avant l'activation du mode :
    # l'activation passait avant et prenait « anglais bonjour » pour une langue.
    resultat = est_commande_traduction(texte)
    if resultat:
        langue, texte_a_traduire = resultat
        traduction = traduire_texte(langue, texte_a_traduire)

        if traduction.startswith("Erreur"):
            # Le message est annoncé, jamais saisi dans l'application active
            return traduction

        # Écrire la traduction
        ecrire_texte_avec_accents(traduction)
        return f"Traduit en {langue} : {traduction}"

    langue = langue_du_mode_traduction(texte)
    if langue:
        print(f"Commande de début de traduction détectée pour la langue: {langue}")
        return activer_mode_traduction(langue)

        # Si aucune commande de traduction n'est reconnue, retourner None
    # pour indiquer que ce n'est pas une commande de traduction
    return None
