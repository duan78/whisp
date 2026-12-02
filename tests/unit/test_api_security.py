"""Clés API : chiffrées au repos, avec une clé de chiffrement jamais stockée en clair."""

import sys

import pytest
from cryptography.fernet import Fernet

from core.api_security import _MAGIE_CLAIRE, _MAGIE_SCELLEE, APIKeyManager

CLE = "cle-api-de-test-0123456789abcdef"


@pytest.fixture(autouse=True)
def sans_cle_dans_l_environnement(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def test_stockage_et_lecture(tmp_path):
    gestionnaire = APIKeyManager(dossier=tmp_path)
    gestionnaire.store_api_key("mistral", CLE)
    assert gestionnaire.get_api_key("mistral") == CLE
    assert gestionnaire.get_api_key("openai") == ""


def test_la_cle_n_est_pas_lisible_dans_le_fichier_chiffre(tmp_path):
    gestionnaire = APIKeyManager(dossier=tmp_path)
    gestionnaire.store_api_key("mistral", CLE)
    assert CLE.encode() not in (tmp_path / "api_keys.enc").read_bytes()


def test_la_cle_de_chiffrement_n_est_jamais_en_clair(tmp_path):
    """Sous Windows, .key ne contient que le scellement DPAPI de la clé : copié sur un autre
    compte ou une autre machine, il est inutilisable. Ailleurs, la clé reste claire mais le
    fichier n'est lisible que par son propriétaire."""
    gestionnaire = APIKeyManager(dossier=tmp_path)
    contenu = (tmp_path / ".key").read_bytes()
    if sys.platform == "win32":
        assert gestionnaire.master_key not in contenu
        assert contenu.startswith(_MAGIE_SCELLEE)
    else:
        assert contenu.startswith(_MAGIE_CLAIRE)
        assert (tmp_path / ".key").stat().st_mode & 0o077 == 0


def test_une_ancienne_cle_en_clair_est_resscellee(tmp_path):
    """Les installations existantes ont la clé en clair dans .key : elle est scellée au
    premier démarrage, sans perdre les clés API déjà chiffrées."""
    ancienne = Fernet.generate_key()
    (tmp_path / ".key").write_bytes(ancienne)
    (tmp_path / "api_keys.enc").write_bytes(Fernet(ancienne).encrypt(b'{"mistral": "' + CLE.encode() + b'"}'))

    gestionnaire = APIKeyManager(dossier=tmp_path)
    assert gestionnaire.get_api_key("mistral") == CLE
    assert (tmp_path / ".key").read_bytes().startswith(_MAGIE_SCELLEE if sys.platform == "win32" else _MAGIE_CLAIRE)
    assert (tmp_path / ".key").read_bytes()[len(_MAGIE_SCELLEE):] != ancienne or sys.platform != "win32"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI n'existe que sous Windows")
def test_dpapi_scelle_et_descelle():
    from core.api_security import _dpapi
    scelle = _dpapi(b"secret", proteger=True)
    assert b"secret" not in scelle
    assert _dpapi(scelle, proteger=False) == b"secret"


def test_suppression(tmp_path):
    gestionnaire = APIKeyManager(dossier=tmp_path)
    gestionnaire.store_api_key("mistral", CLE)
    gestionnaire.remove_api_key("mistral")
    assert gestionnaire.get_api_key("mistral") == ""
    assert not (tmp_path / "api_keys.enc").exists()


def test_une_cle_illisible_est_remplacee(tmp_path, capsys):
    """Un .key scellé sur un autre compte ne doit pas empêcher le démarrage."""
    (tmp_path / ".key").write_bytes(_MAGIE_SCELLEE + b"pas-un-scellement-valide")
    gestionnaire = APIKeyManager(dossier=tmp_path)
    assert isinstance(gestionnaire.cipher, Fernet)
    assert "saisies à nouveau" in capsys.readouterr().out


def test_les_cles_ne_sont_pas_recopiees_dans_l_environnement(monkeypatch):
    """Tout sous-processus (script de raccourci, pip, npm) hérite de l'environnement : une
    clé API saisie dans l'interface n'y figure donc jamais."""
    import os
    from config import force_set_env_variables, get_mistral_api_key, set_mistral_api_key
    cle = "cle-de-test-0123456789-abcdefghijklmn"
    try:
        assert set_mistral_api_key(cle) is True
        assert os.environ.get("MISTRAL_API_KEY") is None
        assert get_mistral_api_key() == cle          # lue dans le stockage chiffré
        force_set_env_variables()
        assert os.environ.get("MISTRAL_API_KEY") is None
    finally:
        set_mistral_api_key("")


def test_route_set_api_key_supprime_ecrit_une_fois_et_relance_sous_verrou(tmp_path, monkeypatch):
    """Une clé vide supprime l'entrée du fichier chiffré (au lieu d'y écrire ""),
    l'enregistrement n'écrit qu'une fois, et Whisper redémarre via _redemarrer_ecoute."""
    from unittest.mock import patch
    import core.api_security as sec
    import web_interface

    gestionnaire = APIKeyManager(dossier=tmp_path)
    monkeypatch.setattr(sec, "api_key_manager", gestionnaire)
    client = web_interface.app.test_client()
    cle_openai = "sk-" + "a" * 35
    ecritures = []
    relances = []
    ecrire_original = gestionnaire.store_api_key

    def espion_ecriture(service, cle):
        ecritures.append((service, cle))
        return ecrire_original(service, cle)

    with patch.object(gestionnaire, "store_api_key", side_effect=espion_ecriture), \
         patch.object(web_interface, "_moteur_stt_effectif", return_value="whisper"), \
         patch.object(web_interface, "_redemarrer_ecoute", side_effect=lambda m: (relances.append(m), True)[1]), \
         patch.object(web_interface, "add_log") as journal:
        # Enregistrement : une seule écriture chiffrée, et Whisper relancé via le verrou de main
        assert client.post("/set_api_key", json={"type": "openai", "key": cle_openai}).get_json()["success"] is True
        assert ecritures == [("openai", cle_openai)]
        assert relances == ["whisper"]
        assert gestionnaire.get_api_key("openai") == cle_openai
        assert any("configurée" in appel.args[0] for appel in journal.call_args_list)

        # Suppression par clé vide : l'entrée et le fichier disparaissent, journal « supprimée »
        journal.reset_mock()
        assert client.post("/set_api_key", json={"type": "openai", "key": ""}).get_json()["success"] is True
        assert gestionnaire.get_api_key("openai") == ""
        assert not (tmp_path / "api_keys.enc").exists()
        assert any("supprimée" in appel.args[0] for appel in journal.call_args_list)
        assert not any("configurée" in appel.args[0] for appel in journal.call_args_list)
