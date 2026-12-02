"""
Routes de gestion des données de fine-tuning (records/) : liste, transcription, split,
suppression, lot, export. Tout se passe dans un dossier records/ temporaire : aucun
enregistrement de l'utilisateur n'est touché.
"""

import glob
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from web_interface import app


AUDIO = b"RIFF faux audio WAVE"


@pytest.fixture
def client(tmp_path, monkeypatch):
    app.config["TESTING"] = True
    # Les échantillons vivent sous le dossier des données (indépendant du dossier courant,
    # qu'une commande de développement peut changer) : on le pointe ici
    monkeypatch.setenv("WHISP_DATA_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "hors_records.txt").write_text("secret", encoding="utf-8")
    with app.test_client() as c:
        yield c


def enregistrer(dossier, engine, split, nom, texte, timestamp):
    """Crée un échantillon comme le fait l'enregistrement des phrases (wav, txt, json)."""
    repertoire = dossier / "records" / engine / split
    repertoire.mkdir(parents=True, exist_ok=True)
    (repertoire / f"{nom}.wav").write_bytes(AUDIO)
    (repertoire / f"{nom}.txt").write_text(texte, encoding="utf-8")
    (repertoire / f"{nom}.json").write_text(json.dumps({
        "audio_file": f"{nom}.wav", "text": texte, "engine": engine,
        "timestamp": timestamp, "duration": 1.5, "sample_rate": 16000, "split": split,
    }), encoding="utf-8")


@pytest.fixture
def echantillons(tmp_path):
    enregistrer(tmp_path, "vosk", "train", "1000_vosk", "bonjour", 1000)
    enregistrer(tmp_path, "vosk", "train", "2000_vosk", "au revoir", 2000)
    enregistrer(tmp_path, "vosk", "validation", "3000_vosk", "merci beaucoup", 3000)
    enregistrer(tmp_path, "whisper", "train", "4000_whisper", "bonjour", 4000)
    return {
        "vosk_1000_vosk.wav": {"text_path": "records/vosk/train/1000_vosk.txt",
                               "json_path": "records/vosk/train/1000_vosk.json",
                               "audio_path": "records/vosk/train/1000_vosk.wav"},
        "vosk_2000_vosk.wav": {"text_path": "records/vosk/train/2000_vosk.txt",
                               "json_path": "records/vosk/train/2000_vosk.json",
                               "audio_path": "records/vosk/train/2000_vosk.wav"},
        "vosk_3000_vosk.wav": {"text_path": "records/vosk/validation/3000_vosk.txt",
                               "json_path": "records/vosk/validation/3000_vosk.json",
                               "audio_path": "records/vosk/validation/3000_vosk.wav"},
    }


def lire_jsonl(client):
    fichier = os.path.join(os.getcwd(), "records", "metadata.jsonl")
    with open(fichier, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f if ligne.strip()]


class TestListe:
    def test_echantillons_tries_du_plus_recent(self, client, echantillons):
        reponse = client.get("/api/finetune/samples")
        donnees = reponse.get_json()
        assert donnees["success"] is True
        assert [e["id"] for e in donnees["samples"]] == [
            "whisper_4000_whisper.wav", "vosk_3000_vosk.wav", "vosk_2000_vosk.wav", "vosk_1000_vosk.wav"]
        premier = donnees["samples"][1]
        assert premier["split"] == "validation"
        assert premier["transcription"] == "merci beaucoup"
        assert premier["audio_path"] == "records/vosk/validation/3000_vosk.wav"

    def test_sans_dossier_records(self, client):
        assert client.get("/api/finetune/samples").get_json()["success"] is False


class TestTranscription:
    def test_mise_a_jour(self, client, echantillons):
        corps = dict(echantillons["vosk_1000_vosk.wav"], transcription="bonjour tout le monde")
        assert client.post("/api/finetune/update_transcription", json=corps).get_json()["success"] is True
        assert open("records/vosk/train/1000_vosk.txt", encoding="utf-8").read() == "bonjour tout le monde"
        assert json.load(open("records/vosk/train/1000_vosk.json", encoding="utf-8"))["text"] == "bonjour tout le monde"
        # Le dataset est régénéré
        entrees = {e["path"].replace("\\", "/"): e for e in lire_jsonl(client)}
        assert entrees["vosk/train/1000_vosk.wav"]["sentence"] == "bonjour tout le monde"

    def test_transcription_vide_refusee(self, client, echantillons):
        corps = dict(echantillons["vosk_1000_vosk.wav"], transcription="  ")
        assert client.post("/api/finetune/update_transcription", json=corps).get_json()["success"] is False

    def test_lot_avec_un_echec(self, client, echantillons):
        """Un lot n'est pas annulé parce qu'un échantillon échoue : les deux autres sont
        traités, et l'échec est rapporté avec son index."""
        corps = {"updates": [
            dict(echantillons["vosk_1000_vosk.wav"], transcription="premier"),
            {"text_path": "records/inconnu.txt", "json_path": "records/inconnu.json", "transcription": "perdu"},
            dict(echantillons["vosk_2000_vosk.wav"], transcription="deuxième"),
        ]}
        donnees = client.post("/api/finetune/batch_update", json=corps).get_json()
        assert donnees["success"] is False
        assert donnees["done"] == 2
        assert [e["index"] for e in donnees["errors"]] == [1]
        assert open("records/vosk/train/1000_vosk.txt", encoding="utf-8").read() == "premier"
        assert open("records/vosk/train/2000_vosk.txt", encoding="utf-8").read() == "deuxième"

    def test_lot_vide(self, client, echantillons):
        for corps in ({}, {"updates": []}, None):
            assert client.post("/api/finetune/batch_update", json=corps).get_json()["success"] is False


class TestSuppression:
    def test_suppression(self, client, echantillons):
        donnees = client.post("/api/finetune/delete_sample", json=echantillons["vosk_1000_vosk.wav"]).get_json()
        assert donnees["success"] is True
        assert sorted(donnees["deleted_files"]) == sorted(echantillons["vosk_1000_vosk.wav"].values())
        for chemin in echantillons["vosk_1000_vosk.wav"].values():
            assert not os.path.exists(chemin)
        chemins = [e["path"].replace("\\", "/") for e in lire_jsonl(client)]
        assert "vosk/train/1000_vosk.wav" not in chemins
        assert "vosk/train/2000_vosk.wav" in chemins

    def test_hors_records_refuse(self, client, echantillons):
        """Le client fournit les chemins : ils ne doivent jamais sortir de records/."""
        corps = dict(echantillons["vosk_1000_vosk.wav"], audio_path="../hors_records.txt")
        donnees = client.post("/api/finetune/delete_sample", json=corps).get_json()
        assert donnees["success"] is False
        assert "non autorisé" in donnees["error"]
        assert open("hors_records.txt", encoding="utf-8").read() == "secret"
        assert os.path.exists("records/vosk/train/1000_vosk.wav")

    def test_chemin_absolu_refuse(self, client, echantillons, tmp_path):
        corps = dict(echantillons["vosk_1000_vosk.wav"], audio_path=str(tmp_path / "hors_records.txt"))
        assert client.post("/api/finetune/delete_sample", json=corps).get_json()["success"] is False
        assert os.path.exists("hors_records.txt")

    def test_parametres_manquants(self, client, echantillons):
        assert client.post("/api/finetune/delete_sample", json={"audio_path": "records/vosk/train/1000_vosk.wav"}) \
            .get_json()["error"] == "Paramètres manquants"
        assert client.post("/api/finetune/delete_sample", json={"audio_path": 3, "text_path": "a", "json_path": "b"}) \
            .get_json()["success"] is False

    def test_lot(self, client, echantillons):
        corps = {"samples": [echantillons["vosk_1000_vosk.wav"], echantillons["vosk_2000_vosk.wav"],
                             echantillons["vosk_3000_vosk.wav"]]}
        donnees = client.post("/api/finetune/batch_delete", json=corps).get_json()
        assert donnees == {"success": True, "done": 3, "errors": [], "message": "3 échantillon(s) traité(s)"}
        restants = [e["id"] for e in client.get("/api/finetune/samples").get_json()["samples"]]
        assert restants == ["whisper_4000_whisper.wav"]
        assert len(lire_jsonl(client)) == 1


class TestSplit:
    def test_changement(self, client, echantillons):
        corps = dict(echantillons["vosk_1000_vosk.wav"], split="test")
        donnees = client.post("/api/finetune/change_split", json=corps).get_json()
        assert donnees["success"] is True
        assert donnees["new_paths"] == {"audio_path": "records/vosk/test/1000_vosk.wav",
                                        "text_path": "records/vosk/test/1000_vosk.txt",
                                        "json_path": "records/vosk/test/1000_vosk.json"}
        assert not os.path.exists("records/vosk/train/1000_vosk.wav")
        assert open("records/vosk/test/1000_vosk.wav", "rb").read() == AUDIO
        assert json.load(open("records/vosk/test/1000_vosk.json", encoding="utf-8"))["split"] == "test"
        entrees = {e["path"].replace("\\", "/"): e["split"] for e in lire_jsonl(client)}
        assert entrees["vosk/test/1000_vosk.wav"] == "test"

    def test_deja_dans_le_split(self, client, echantillons):
        """Un lot porte souvent sur des échantillons déjà rangés : ce n'est pas une erreur."""
        corps = dict(echantillons["vosk_1000_vosk.wav"], split="train")
        assert client.post("/api/finetune/change_split", json=corps).get_json()["success"] is True

    def test_split_invalide(self, client, echantillons):
        corps = dict(echantillons["vosk_1000_vosk.wav"], split="apprentissage")
        assert "Split invalide" in client.post("/api/finetune/change_split", json=corps).get_json()["error"]

    def test_nom_deja_pris(self, client, echantillons):
        enregistrer(Path(os.getcwd()), "vosk", "test", "1000_vosk", "autre", 5000)
        corps = dict(echantillons["vosk_1000_vosk.wav"], split="test")
        donnees = client.post("/api/finetune/change_split", json=corps).get_json()
        assert donnees["success"] is False
        assert "existe déjà" in donnees["error"]
        # Rien n'a bougé
        assert os.path.exists("records/vosk/train/1000_vosk.wav")

    def test_lot(self, client, echantillons):
        corps = {"updates": [dict(echantillons["vosk_1000_vosk.wav"], split="test"),
                             dict(echantillons["vosk_2000_vosk.wav"], split="test"),
                             dict(echantillons["vosk_3000_vosk.wav"], split="test")]}
        donnees = client.post("/api/finetune/batch_change_split", json=corps).get_json()
        assert donnees["done"] == 3
        assert not os.path.exists("records/vosk/train")
        assert len(os.listdir("records/vosk/test")) == 9   # 3 échantillons × (wav, txt, json)


class TestDataset:
    def test_regeneration(self, client, echantillons):
        assert client.post("/api/finetune/regenerate_dataset").get_json()["success"] is True
        assert len(lire_jsonl(client)) == 4
        assert os.path.exists(os.path.join("records", "dataset_info.json"))

    def test_export(self, client, echantillons):
        def archives_temporaires():
            return set(glob.glob(os.path.join(tempfile.gettempdir(), "whisp_dataset_*.zip")))
        presentes = archives_temporaires()
        reponse = client.get("/api/finetune/export")
        assert reponse.status_code == 200
        assert reponse.mimetype == "application/zip"
        assert "attachment" in reponse.headers["Content-Disposition"]
        assert reponse.headers["Content-Disposition"].endswith('.zip')
        assert int(reponse.headers["Content-Length"]) == len(reponse.data)
        with zipfile.ZipFile(io.BytesIO(reponse.data)) as archive:
            noms = sorted(archive.namelist())
            assert "dataset/vosk/train/1000_vosk.wav" in noms
            assert "dataset/vosk/train/1000_vosk.txt" in noms
            assert "dataset/metadata.jsonl" in noms
            assert archive.read("dataset/vosk/train/1000_vosk.wav") == AUDIO
        # L'archive temporaire ne survit pas à l'envoi
        reponse.close()
        assert archives_temporaires() == presentes

    def test_export_sans_echantillon(self, client):
        """Le statut doit être une erreur : le navigateur téléchargerait sinon le JSON."""
        os.makedirs("records")
        reponse = client.get("/api/finetune/export")
        assert reponse.status_code == 404
        assert reponse.get_json() == {"success": False, "error": "Aucun échantillon à exporter"}

    def test_export_dossier_absent(self, client):
        reponse = client.get("/api/finetune/export")
        assert reponse.status_code == 404
        assert reponse.get_json()["success"] is False


class TestEnregistrementDesEchantillons:
    def test_option_accessible_depuis_l_interface(self, client):
        """L'enregistrement des phrases entendues est désactivé par défaut (vie privée) et
        n'était proposé nulle part dans l'interface : la page de fine-tuning ne recevait
        jamais d'échantillon. La case figure dans les réglages de reconnaissance."""
        assert "record_samples" in client.get("/get_stt_settings").get_json()["settings"]
        with patch("speech_recognition_module.update_stt_setting", return_value=True) as maj:
            reponse = client.post("/update_stt_setting", json={"key": "record_samples", "value": True})
        assert reponse.get_json() == {"success": True, "key": "record_samples", "value": True}
        maj.assert_called_once_with("record_samples", True)

    def test_la_page_de_finetuning_existe(self, client, echantillons):
        assert client.get("/finetune").status_code == 200

    def test_serve_records_supporte_les_requetes_range(self, client, echantillons):
        """send_file(..., conditional=True) permet au lecteur <audio> de déplacer le curseur."""
        reponse = client.get("/records/vosk/train/1000_vosk.wav", headers={"Range": "bytes=0-3"})
        try:
            assert reponse.status_code == 206
            assert reponse.data == AUDIO[:4]
            assert reponse.headers.get("Accept-Ranges") == "bytes"
        finally:
            reponse.close()
