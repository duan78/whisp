"""
Module de commandes Git pour l'assistant Whisp.

Toutes les commandes s'exécutent dans le dossier du « projet courant »
(préférence `projet_courant`, voir project_management_commands) et jamais dans
le dossier de l'assistant lui-même. Sans projet courant, la commande est refusée
avec un message qui explique comment en choisir un.
"""

import ntpath
import posixpath
import re
import subprocess

from input_validation import InputValidator, ValidationError
from project_management_commands import (
    MESSAGE_PAS_DE_PROJET,
    dossier_projet,
    dossier_projets_par_defaut,
)

validator = InputValidator()

TIMEOUT_GIT_S = 120
TIMEOUT_RESEAU_S = 300


def validate_git_url(url):
    """Valide qu'une URL de dépôt Git est légitime et sûre"""
    motifs = [
        r'^https?://[\w\-\.]+(:\d+)?/[\w\-/\.]+\.git$',   # HTTP(S)
        r'^https?://[\w\-\.]+(:\d+)?/[\w\-/\.]+$',        # HTTP(S) sans .git
        r'^git@[\w\-\.]+:[\w\-/\.]+\.git$',               # SSH
        r'^git@[\w\-\.]+:[\w\-/\.]+$',                    # SSH sans .git
    ]
    url = url.strip()
    return any(re.match(motif, url) for motif in motifs)


def validate_branch_name(name):
    """Valide un nom de branche, d'étiquette ou de révision Git (jamais d'option
    commençant par '-'). Un point y est permis (« v1.3 ») : seuls « .. » sont refusés."""
    if not name or len(name) > 255:
        return False
    # Règles Git : pas de .., ~, ^, :, ?, *, [, espace, « @{ », ni / en début ou fin
    if re.search(r"\.\.|[~^:?*\[ \x00-\x1f]|^/|/$|//|@\{|\\\\", name) or name.startswith("-"):
        return False
    return True


def validate_git_path(path):
    """Valide un chemin d'indexation (« git add … ») : relatif au projet, sans option."""
    if not path or len(path) > 4096 or path.startswith("-"):
        return False
    # Sous Python 3.13+ Windows, ntpath.isabs("\\x") et ntpath.isabs("C:x") valent False
    if (re.search(r"[\x00-\x1f]", path) or path.startswith(("/", "\\"))
            or ntpath.splitdrive(path)[0] or ntpath.isabs(path) or posixpath.isabs(path)):
        return False
    # Ni remontée hors du projet, ni composante « .. »
    if any(morceau == ".." for morceau in re.split(r"[\\/]", path)):
        return False
    return True


def _git(*args, dossier=None, timeout=TIMEOUT_GIT_S):
    """Lance `git <args>` dans le projet courant. Retourne (réussite, sortie)."""
    dossier = dossier or dossier_projet()
    if dossier is None:
        return False, MESSAGE_PAS_DE_PROJET
    try:
        resultat = subprocess.run(
            ["git", *args], cwd=dossier, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except FileNotFoundError:
        return False, "Git n'est pas installé sur ce système"
    except subprocess.TimeoutExpired:
        return False, f"La commande git {' '.join(args[:2])} a dépassé {timeout} secondes et a été abandonnée"
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"Erreur système : {e}"
    return resultat.returncode == 0, (resultat.stdout + resultat.stderr).strip()


def _courte(sortie, limite=500):
    sortie = sortie.strip()
    if len(sortie) > limite:
        sortie = sortie[:limite].rstrip() + "\n…"
    return sortie or "(aucune sortie)"


def executer_commande_git(texte):
    """Exécute des commandes Git en fonction du texte transcrit.
    Retourne None si le texte n'est pas une commande Git."""
    try:
        validator.validate_command(texte)
    except ValidationError as e:
        return f"Erreur de validation: {str(e)}"

    # Le message d'un commit doit garder sa casse d'origine
    texte_original = texte.strip()
    texte = texte_original.lower()

    def branche(motif):
        """Extrait et valide un nom de branche ou de révision ; (nom, erreur)."""
        return _argument(motif, validate_branch_name)

    def chemin(motif):
        """Extrait et valide un chemin de fichier à indexer ; (nom, erreur)."""
        return _argument(motif, validate_git_path, "Chemin")

    def _argument(motif, validation, nature="Nom"):
        correspondance = re.search(motif, texte_original, re.IGNORECASE)
        if not correspondance:
            return None, "Nom non spécifié"
        nom = correspondance.group(1).strip().strip('"\'')
        if not validation(nom):
            return None, f"{nature} invalide ou non autorisé : {nom}"
        return nom, None

    # ===== COMMIT CONVENTIONNEL (avant « git commit », dont il contient la phrase) =====
    if "commit conventionnel" in texte:
        types = ["feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert"]
        type_commit = next((t for t in types if re.search(rf"\b{t}\b", texte)), "chore")
        scope = re.search(r"\bscope\s+(?:est|:|comme)?\s*[:\"]?(.+?)[\"]?(?:\s|$)", texte_original, re.IGNORECASE)
        description = re.search(r"(?:description|message)\s+(?:est|:|comme)?\s*[:\"]?(.+?)[\"]?$",
                                texte_original, re.IGNORECASE)
        if not description:
            return "Description du commit non spécifiée"
        message = f"{type_commit}({scope.group(1).strip() if scope else 'general'}): {description.group(1).strip()}"
        ok, sortie = _git("commit", "-m", message)
        if not ok:
            return f"Commit conventionnel impossible : {_courte(sortie, 200)}"
        return f"Commit conventionnel effectué : {message}"

    # ===== COMMANDES DE BASE =====
    if "git status" in texte:
        ok, sortie = _git("status")
        return f"Statut Git :\n{_courte(sortie)}" if ok else f"git status a échoué : {_courte(sortie, 200)}"

    if "git init" in texte:
        ok, sortie = _git("init")
        return "Dépôt Git initialisé" if ok else f"git init a échoué : {_courte(sortie, 200)}"

    if "git clone" in texte:
        correspondance = re.search(r"git clone\s+(https?://\S+|git@\S+)", texte)
        if not correspondance:
            return "URL du dépôt non spécifiée"
        url = correspondance.group(1)
        if not validate_git_url(url):
            return "URL Git non autorisée ou invalide"
        # Un clone crée un nouveau projet : dans le projet courant, ou dans le dossier des projets
        dossier = dossier_projet() or dossier_projets_par_defaut()
        ok, sortie = _git("clone", url, dossier=dossier, timeout=TIMEOUT_RESEAU_S)
        if not ok:
            return f"Erreur lors du clonage : {_courte(sortie, 200)}"
        return f"Dépôt cloné depuis {url} dans {dossier}"

    # ===== STAGING ET COMMIT =====
    if "git add" in texte:
        # Mots entiers : « install.py » contient « all » et ajoutait tout le dépôt
        if re.search(r"\b(?:tout|tous|all)\b", texte):
            ok, sortie = _git("add", "-A")
            return "Tous les fichiers ajoutés au staging" if ok else f"Ajout impossible : {_courte(sortie, 200)}"
        nom, erreur = chemin(r"git add\s+(\S+)")
        if erreur:
            return erreur
        ok, sortie = _git("add", "--", nom)
        return f"Fichier {nom} ajouté au staging" if ok else f"Ajout de {nom} impossible : {_courte(sortie, 200)}"

    if "git commit" in texte:
        correspondance = re.search(r"git commit\s+(?:avec message|avec le message|message)?\s*[:\"]?(.+?)[\"]?$",
                                   texte_original, re.IGNORECASE)
        if not correspondance or not correspondance.group(1).strip():
            # Sans message, git ouvrirait un éditeur et bloquerait l'assistant
            return "Précisez le message : dites « git commit avec message … »"
        message = correspondance.group(1).strip()
        ok, sortie = _git("commit", "-m", message)
        if not ok:
            return f"Commit impossible : {_courte(sortie, 200)}"
        return f"Commit effectué avec le message : {message}"

    # ===== SYNCHRONISATION =====
    if "git pull" in texte:
        ok, sortie = _git("pull", timeout=TIMEOUT_RESEAU_S)
        return f"Pull effectué :\n{_courte(sortie)}" if ok else f"Pull impossible : {_courte(sortie, 200)}"

    if "git push" in texte:
        ok, sortie = _git("push", timeout=TIMEOUT_RESEAU_S)
        return f"Push effectué :\n{_courte(sortie)}" if ok else f"Push impossible : {_courte(sortie, 200)}"

    # ===== BRANCHES =====
    if "git branch" in texte:
        if any(mot in texte for mot in ("crée", "créer", "nouvelle", "nouveau",
                                        "nommé", "nommée", "nommer", "appelé", "appelée", "appeler")):
            # Le verbe de création ne fait pas partie du nom de la branche
            nom, erreur = branche(r"branch\s+(?:(?:cr[ée]e[rz]?|nouvelle?|nomm[ée]e|appel[ée]e)\s+)*[\x22\x27]?(.+?)[\x22\x27]?$")
            if erreur:
                return erreur
            ok, sortie = _git("branch", nom)
            return f"Branche {nom} créée" if ok else f"Création de la branche {nom} impossible : {_courte(sortie, 200)}"
        tout = "tout" in texte or "all" in texte
        ok, sortie = _git("branch", *(["-a"] if tout else []))
        return f"Branches :\n{_courte(sortie)}" if ok else f"Affichage des branches impossible : {_courte(sortie, 200)}"

    if "git checkout" in texte or "git basculer" in texte or "git changer de branche" in texte:
        nom, erreur = branche(r"(?:checkout|basculer|changer de branche)\s+(?:(?:vers|sur)\s+)*[\x22\x27]?(.+?)[\x22\x27]?$")
        if erreur:
            return erreur
        ok, sortie = _git("checkout", nom)
        return f"Basculé sur la branche {nom}" if ok else f"Basculement sur {nom} impossible : {_courte(sortie, 200)}"

    if "git merge" in texte:
        nom, erreur = branche(r"merge\s+(?:(?:avec|de)\s+)*[\x22\x27]?(.+?)[\x22\x27]?$")
        if erreur:
            return erreur
        ok, sortie = _git("merge", "--no-edit", nom)
        return f"Fusion avec la branche {nom} effectuée" if ok else f"Fusion avec {nom} impossible : {_courte(sortie, 200)}"

    # ===== DIFF, LOG =====
    if "git diff" in texte:
        ok, sortie = _git("diff")
        return f"Différences :\n{_courte(sortie)}" if ok else f"git diff a échoué : {_courte(sortie, 200)}"

    if "git log" in texte:
        arguments = ["log", "--oneline", "--graph", "--decorate", "-n", "10"] if ("court" in texte or "résumé" in texte) \
            else ["log", "-n", "5"]
        ok, sortie = _git(*arguments)
        return f"Historique des commits :\n{_courte(sortie, 800)}" if ok else f"git log a échoué : {_courte(sortie, 200)}"

    # ===== STASH =====
    if "git stash" in texte:
        if any(mot in texte for mot in ("sauvegarder", "créer", "mettre")):
            ok, sortie = _git("stash", "push")
            return "Modifications mises de côté" if ok else f"Stash impossible : {_courte(sortie, 200)}"
        if "appliquer" in texte:
            ok, sortie = _git("stash", "apply")
            return "Modifications réappliquées" if ok else f"Réapplication impossible : {_courte(sortie, 200)}"
        if any(mot in texte for mot in ("liste", "affiche", "montre")):
            ok, sortie = _git("stash", "list")
            return f"Liste des stash :\n{_courte(sortie)}" if ok else f"Stash : {_courte(sortie, 200)}"
        ok, sortie = _git("stash")
        return "Modifications mises de côté" if ok else f"Stash impossible : {_courte(sortie, 200)}"

    # ===== RESET =====
    if "git reset" in texte:
        if "hard" in texte:
            # Détruit toutes les modifications non commitées : confirmation explicite requise
            if "confirme" not in texte:
                return ("« git reset hard » supprime définitivement toutes les modifications non commitées. "
                        "Dites « confirme git reset hard » pour l'exécuter.")
            ok, sortie = _git("reset", "--hard", "HEAD")
            return "Reset hard effectué" if ok else f"Reset hard impossible : {_courte(sortie, 200)}"
        if "soft" in texte:
            ok, sortie = _git("reset", "--soft", "HEAD~1")
            return "Reset soft effectué (dernier commit annulé, modifications conservées)" if ok \
                else f"Reset soft impossible : {_courte(sortie, 200)}"
        ok, sortie = _git("reset")
        return "Reset effectué (fichiers retirés du staging)" if ok else f"Reset impossible : {_courte(sortie, 200)}"

    # ===== CONFIGURATION (dépositaire du projet courant uniquement) =====
    if "git config" in texte:
        if "nom utilisateur" in texte or "username" in texte:
            correspondance = re.search(r"(?:nom utilisateur|username)\s+(?:à|comme|en)?\s*[:\"]?(.+?)[\"]?$",
                                       texte_original, re.IGNORECASE)
            if not correspondance:
                return "Nom d'utilisateur non spécifié"
            nom = correspondance.group(1).strip()
            ok, _ = _git("config", "user.name", nom)
            return f"Nom d'utilisateur Git configuré : {nom}" if ok else "Configuration du nom impossible"
        if "email" in texte or "courriel" in texte:
            correspondance = re.search(r"(?:email|courriel)\s+(?:à|comme|en)?\s*[:\"]?(.+?)[\"]?$",
                                       texte_original, re.IGNORECASE)
            if not correspondance:
                return "Email non spécifié"
            email = correspondance.group(1).strip()
            ok, _ = _git("config", "user.email", email)
            return f"Email Git configuré : {email}" if ok else "Configuration de l'email impossible"
        ok, sortie = _git("config", "--list", "--local")
        return f"Configuration Git du projet :\n{_courte(sortie)}" if ok else f"git config a échoué : {_courte(sortie, 200)}"

    return None  # Commande non reconnue
