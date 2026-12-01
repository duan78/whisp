"""Routes de gestion des données de fine-tuning (échantillons de ``records/``).

Chaque opération existe pour un échantillon et pour un lot : les routes ``batch_…``
appliquent la même opération à chaque échantillon et ne régénèrent le dataset qu'une
seule fois, à la fin. Les chemins fournis par le client doivent rester confinés dans
``records/`` (protection path traversal).
"""

import functools
import json
import os
import tempfile
import time
import traceback
import zipfile

from core.chemins import chemin_donnees, dossier_enregistrements

from flask import Blueprint, Response, jsonify, request

bp = Blueprint('finetune', __name__)

SPLITS = ("train", "validation", "test")
MAX_LOT = 5000   # échantillons par requête de lot


def _dossier_records():
    return os.path.realpath(dossier_enregistrements())


def _resolve_in_records(rel_path):
    """Résout un chemin relatif fourni par le client et vérifie qu'il reste
    confiné dans le dossier ``records/`` (protection path traversal).

    Retourne le chemin absolu résolu, ou None si le chemin sort de records/.
    """
    records_dir = _dossier_records()
    abs_path = os.path.realpath(os.path.join(chemin_donnees(), rel_path))
    records_norm = os.path.normcase(records_dir)
    try:
        if os.path.commonpath((records_norm, os.path.normcase(abs_path))) == records_norm:
            return abs_path
    except ValueError:
        # Lecteurs différents sous Windows (ex. C: vs D:)
        return None
    return None


# ---------------------------------------------------------------- opérations sur un échantillon
# Chacune lève ValueError pour une demande que le client doit corriger (chemin refusé,
# fichier introuvable…) ; tout autre échec remonte à la route.

def _resoudre(sample, cles):
    """Chemins absolus des fichiers d'un échantillon, ou ValueError."""
    chemins = {}
    for cle in cles:
        valeur = sample.get(cle)
        if not isinstance(valeur, str) or not valeur:
            raise ValueError("Paramètres manquants")
        chemins[cle] = _resolve_in_records(valeur)
        if chemins[cle] is None:
            raise ValueError("Chemin non autorisé")
    return chemins


def _lire_json(chemin):
    with open(chemin, 'r', encoding='utf-8') as f:
        return json.load(f)


def _ecrire_json(chemin, metadata):
    with open(chemin, 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)


def _mettre_a_jour_transcription(sample):
    """Écrit la nouvelle transcription dans le .txt et le .json de l'échantillon."""
    chemins = _resoudre(sample, ("text_path", "json_path"))
    transcription = sample.get("transcription")
    if not isinstance(transcription, str) or not transcription.strip():
        raise ValueError("Transcription vide")
    for chemin in chemins.values():
        if not os.path.exists(chemin):
            raise ValueError("Fichier non trouvé")

    with open(chemins["text_path"], 'w', encoding='utf-8') as f:
        f.write(transcription)

    metadata = _lire_json(chemins["json_path"])
    metadata['text'] = transcription
    _ecrire_json(chemins["json_path"], metadata)


def _supprimer(sample):
    """Supprime l'audio, la transcription et les métadonnées ; retourne les chemins supprimés."""
    chemins = _resoudre(sample, ("text_path", "json_path", "audio_path"))
    a_supprimer = [chemin for chemin in chemins.values() if os.path.exists(chemin)]
    if not a_supprimer:
        raise ValueError("Aucun fichier à supprimer")
    for chemin in a_supprimer:
        os.remove(chemin)
    return a_supprimer


def _changer_split(sample):
    """Déplace les trois fichiers de l'échantillon dans le dossier du split demandé ;
    retourne leurs nouveaux chemins absolus."""
    chemins = _resoudre(sample, ("text_path", "json_path", "audio_path"))
    split = sample.get("split")
    if split not in SPLITS:
        raise ValueError("Split invalide. Doit être 'train', 'validation' ou 'test'")
    for chemin in chemins.values():
        if not os.path.exists(chemin):
            raise ValueError(f"Fichier non trouvé: {chemin}")

    # Le moteur est le premier dossier sous records/ (records/<moteur>/<split>/<fichier>)
    dossier = _dossier_records()
    parties = os.path.normpath(os.path.relpath(chemins["audio_path"], dossier)).split(os.sep)
    if len(parties) < 2:
        raise ValueError("Moteur non trouvé dans le chemin")
    split_dir = os.path.join(dossier, parties[0], split)
    os.makedirs(split_dir, exist_ok=True)

    nouveaux = {cle: os.path.join(split_dir, os.path.basename(chemin)) for cle, chemin in chemins.items()}
    if all(os.path.normcase(nouveaux[cle]) == os.path.normcase(chemins[cle]) for cle in chemins):
        # Déjà dans ce split (lot portant aussi sur des échantillons déjà rangés) : rien à déplacer
        return chemins
    for chemin in nouveaux.values():
        if os.path.exists(chemin):
            raise ValueError(f"Un fichier portant le même nom existe déjà dans le dossier {split}")

    for cle in chemins:
        os.replace(chemins[cle], nouveaux[cle])

    metadata = _lire_json(nouveaux["json_path"])
    metadata['split'] = split
    _ecrire_json(nouveaux["json_path"], metadata)

    # Le dossier du split d'origine ne reste pas vide sur le disque
    ancien_dossier = os.path.dirname(chemins["audio_path"])
    if os.path.basename(ancien_dossier) in SPLITS and not os.listdir(ancien_dossier):
        os.rmdir(ancien_dossier)
    return nouveaux


def _regenerer_dataset():
    """Reconstruit metadata.jsonl à partir des métadonnées de chaque échantillon. Un échec
    ici ne fait pas échouer l'opération, qui a déjà modifié les fichiers."""
    try:
        from stt.finetune import generate_huggingface_dataset
        return bool(generate_huggingface_dataset())
    except Exception as e:
        print(f"Erreur lors de la régénération du dataset Hugging Face: {e}")
        return False


def _relatifs(chemins):
    """Chemins relatifs au dossier de l'application, avec des « / » (ce qu'attend la page)."""
    if isinstance(chemins, dict):
        return {cle: os.path.relpath(chemin, chemin_donnees()).replace("\\", "/") for cle, chemin in chemins.items()}
    return [os.path.relpath(chemin, chemin_donnees()).replace("\\", "/") for chemin in chemins]


# ---------------------------------------------------------------- routes

def _avec_erreurs(statut_demande=200):
    """Décorateur des routes : une ValueError de l'opération (demande à corriger) devient
    une réponse JSON « success: false » avec le statut donné ; toute autre erreur, un code
    500. Les routes appelées par la page gardent le statut 200, qu'elle ne regarde pas ;
    l'export est un téléchargement, son erreur doit être un code d'erreur HTTP."""
    def decorateur(fonction):
        @functools.wraps(fonction)
        def enveloppe(*args, **kwargs):
            try:
                return fonction(*args, **kwargs)
            except ValueError as e:
                return jsonify({"success": False, "error": str(e)}), statut_demande
            except Exception as e:
                print(f"Erreur sur {request.path}: {e}")
                traceback.print_exc()
                return jsonify({"success": False, "error": str(e)}), 500
        return enveloppe
    return decorateur


def _lot(data, cle_liste):
    """Échantillons du corps d'une requête de lot."""
    elements = data.get(cle_liste) if isinstance(data, dict) else None
    if not isinstance(elements, list) or not elements:
        raise ValueError("Liste d'échantillons vide")
    if len(elements) > MAX_LOT:
        raise ValueError(f"Trop d'échantillons pour une seule requête ({len(elements)} > {MAX_LOT})")
    return [element for element in elements if isinstance(element, dict)]


def _traiter(elements, operation):
    """Applique l'opération à chaque échantillon. Les échecs n'annulent pas les
    réussites : les uns et les autres sont rapportés."""
    faits, erreurs = 0, []
    for index, element in enumerate(elements):
        try:
            operation(element)
            faits += 1
        except ValueError as e:
            erreurs.append({"index": index, "error": str(e)})
    if faits:
        _regenerer_dataset()
    message = f"{faits} échantillon(s) traité(s)"
    if erreurs:
        message += f", {len(erreurs)} en échec"
    return jsonify({"success": not erreurs, "done": faits, "errors": erreurs, "message": message})


@bp.get('/api/finetune/samples')
def get_finetune_samples():
    """Récupère tous les échantillons pour le fine-tuning"""
    try:
        records_dir = dossier_enregistrements()
        if not os.path.exists(records_dir):
            return jsonify({"success": False, "error": "Dossier records non trouvé", "samples": []})

        # Récupérer la liste des échantillons
        samples = []

        # Parcourir tous les moteurs
        engines = [d for d in os.listdir(records_dir) if os.path.isdir(os.path.join(records_dir, d))]

        for engine in engines:
            engine_dir = os.path.join(records_dir, engine)

            # Parcourir récursivement tous les fichiers JSON
            for root, dirs, files in os.walk(engine_dir):
                json_files = [f for f in files if f.endswith('.json')]

                for json_file in json_files:
                    json_path = os.path.join(root, json_file)

                    try:
                        # Charger les métadonnées depuis le fichier JSON
                        metadata = _lire_json(json_path)

                        # Obtenir le chemin du fichier audio
                        audio_file = metadata.get("audio_file")
                        if not audio_file:
                            continue

                        audio_path = os.path.join(os.path.dirname(json_path), audio_file)

                        # Obtenir le chemin du fichier texte (transcription)
                        base_name = os.path.splitext(audio_file)[0]
                        text_file = f"{base_name}.txt"
                        text_path = os.path.join(os.path.dirname(json_path), text_file)

                        # Vérifier que les fichiers existent
                        if not os.path.exists(audio_path) or not os.path.exists(text_path):
                            continue

                        # Lire le contenu du fichier texte
                        with open(text_path, 'r', encoding='utf-8') as f:
                            transcription = f.read().strip()

                        # Déterminer le split (train, validation, test)
                        split_dir = os.path.basename(os.path.dirname(json_path))
                        split = split_dir if split_dir in SPLITS else "unknown"

                        # Déterminer les chemins relatifs pour le frontend
                        rel_audio_path = os.path.relpath(audio_path, chemin_donnees())
                        rel_json_path = os.path.relpath(json_path, chemin_donnees())
                        rel_text_path = os.path.relpath(text_path, chemin_donnees())

                        # Ajouter l'échantillon à la liste
                        sample = {
                            "id": f"{engine}_{os.path.basename(audio_path)}",
                            "engine": engine,
                            "split": split,
                            "transcription": transcription,
                            "audio_path": rel_audio_path.replace("\\", "/"),
                            "json_path": rel_json_path.replace("\\", "/"),
                            "text_path": rel_text_path.replace("\\", "/"),
                            "timestamp": metadata.get("timestamp", 0),
                            "duration": metadata.get("duration", 0),
                            "metadata": metadata
                        }

                        samples.append(sample)
                    except Exception as e:
                        print(f"Erreur lors du traitement du fichier {json_path}: {e}")
                        continue

        # Tri des échantillons par timestamp (du plus récent au plus ancien)
        samples.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

        return jsonify({"success": True, "samples": samples})
    except Exception as e:
        print(f"Erreur lors de la récupération des échantillons: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e), "samples": []})


@bp.post('/api/finetune/update_transcription')
@_avec_erreurs()
def update_transcription():
    """Met à jour la transcription d'un échantillon"""
    _mettre_a_jour_transcription(request.get_json(silent=True) or {})
    _regenerer_dataset()
    return jsonify({"success": True, "message": "Transcription mise à jour avec succès"})


@bp.post('/api/finetune/delete_sample')
@_avec_erreurs()
def delete_sample():
    """Supprime un échantillon de données"""
    supprimes = _supprimer(request.get_json(silent=True) or {})
    _regenerer_dataset()
    return jsonify({
        "success": True,
        "message": f"{len(supprimes)} fichiers supprimés avec succès",
        "deleted_files": _relatifs(supprimes)
    })


@bp.post('/api/finetune/change_split')
@_avec_erreurs()
def change_split():
    """Change le split (train/validation/test) d'un échantillon"""
    data = request.get_json(silent=True) or {}
    nouveaux = _changer_split(data)
    _regenerer_dataset()
    return jsonify({
        "success": True,
        "message": f"Échantillon déplacé vers le split {data.get('split')}",
        "new_paths": _relatifs(nouveaux)
    })


@bp.post('/api/finetune/batch_update')
@_avec_erreurs()
def batch_update():
    """Met à jour la transcription de plusieurs échantillons (corps : {updates: […]})"""
    return _traiter(_lot(request.get_json(silent=True), "updates"), _mettre_a_jour_transcription)


@bp.post('/api/finetune/batch_change_split')
@_avec_erreurs()
def batch_change_split():
    """Change le split de plusieurs échantillons (corps : {updates: […]})"""
    return _traiter(_lot(request.get_json(silent=True), "updates"), _changer_split)


@bp.post('/api/finetune/batch_delete')
@_avec_erreurs()
def batch_delete():
    """Supprime plusieurs échantillons (corps : {samples: […]})"""
    return _traiter(_lot(request.get_json(silent=True), "samples"), _supprimer)


@bp.post('/api/finetune/regenerate_dataset')
@_avec_erreurs()
def regenerate_dataset():
    """Régénère le dataset Hugging Face à partir des échantillons existants"""
    if _regenerer_dataset():
        return jsonify({"success": True, "message": "Dataset régénéré avec succès"})
    return jsonify({"success": False, "error": "Échec de la régénération du dataset"})


def _supprimer_fichier(chemin):
    try:
        os.remove(chemin)
    except OSError:
        pass


def _fichiers_du_dataset():
    """Tous les fichiers de records/, et le nombre d'échantillons (fichiers .json de
    métadonnées, hors fichiers de description du dataset à la racine)."""
    fichiers, echantillons = [], 0
    for root, _, noms in os.walk(_dossier_records()):
        for nom in noms:
            fichiers.append(os.path.join(root, nom))
            if nom.endswith('.json') and os.path.normcase(root) != os.path.normcase(_dossier_records()):
                echantillons += 1
    return fichiers, echantillons


def _servir_puis_supprimer(archive):
    """Réponse envoyant le contenu d'un fichier, supprimé dès que l'envoi est terminé
    (ou interrompu). Le nettoyage est porté par le générateur : il a lieu à la fin de
    l'itération, quel que soit le serveur."""
    def morceaux():
        try:
            with open(archive, "rb") as contenu:
                while True:
                    bloc = contenu.read(64 * 1024)
                    if not bloc:
                        break
                    yield bloc
        finally:
            _supprimer_fichier(archive)

    return Response(morceaux(), mimetype="application/zip", direct_passthrough=True, headers={
        "Content-Disposition": f"attachment; filename={_nom_archive()}",
        "Content-Length": str(os.path.getsize(archive)),
    })


def _nom_archive():
    return f"whisp_dataset_{time.strftime('%Y%m%d_%H%M%S')}.zip"


@bp.get('/api/finetune/export')
@_avec_erreurs(404)
def export_dataset():
    """Télécharge le dataset (audio, transcriptions, métadonnées) dans une archive ZIP."""
    _, echantillons = _fichiers_du_dataset()
    if not echantillons:
        raise ValueError("Aucun échantillon à exporter")
    _regenerer_dataset()
    fichiers, _ = _fichiers_du_dataset()
    dossier = _dossier_records()

    # L'audio est déjà compressé (ou presque) : archive stockée sans compression, plus rapide.
    descripteur, archive = tempfile.mkstemp(prefix="whisp_dataset_", suffix=".zip")
    os.close(descripteur)
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as zip_:
            for chemin in fichiers:
                zip_.write(chemin, os.path.join("dataset", os.path.relpath(chemin, dossier)))
    except Exception:
        _supprimer_fichier(archive)
        raise
    return _servir_puis_supprimer(archive)
