"""Extraction d'archives zip : rien ne s'écrit jamais hors du dossier cible."""

import os
import zipfile

import pytest

from core.archives import ArchiveRefusee, extraire_archive


def cree_archive(chemin, entrees):
    """`entrees` : {nom dans l'archive: contenu} ; un contenu valant None crée un dossier."""
    with zipfile.ZipFile(chemin, "w") as archive:
        for nom, contenu in entrees.items():
            if contenu is None:
                archive.writestr(nom + "/", "")
            else:
                archive.writestr(nom, contenu)


def test_extraction_normale(tmp_path):
    archive = tmp_path / "modele.zip"
    cree_archive(archive, {"modele/lire.wav": b"audio", "modele/README.txt": "lu", "vide/": None})
    cible = tmp_path / "sortie"
    ecrits = extraire_archive(archive, cible)
    assert sorted(os.path.relpath(e, cible).replace(os.sep, "/") for e in ecrits) == [
        "modele/README.txt", "modele/lire.wav", "vide"]
    assert (cible / "modele" / "lire.wav").read_bytes() == b"audio"


@pytest.mark.parametrize("nom", [
    "../dehors.txt", "dossier/../../dehors.txt", "/absolu.txt",
    # Un nom de lecteur (« C: ») n'est un chemin absolu que sous Windows
    pytest.param("C:/dehors.txt", marks=pytest.mark.skipif(os.name != "nt", reason="lecteur Windows")),
])
def test_entee_hors_dossier_refusee(tmp_path, nom):
    archive = tmp_path / "piege.zip"
    cree_archive(archive, {nom: "piégé"})
    with pytest.raises(ArchiveRefusee):
        extraire_archive(archive, tmp_path / "sortie")
    assert not (tmp_path / "dehors.txt").exists()


def test_rien_n_est_ecrit_avant_le_refus(tmp_path):
    """Les entrées sont toutes vérifiées avant la première écriture."""
    archive = tmp_path / "piege.zip"
    cree_archive(archive, {"a.txt": "a", "../b.txt": "b"})
    with pytest.raises(ArchiveRefusee):
        extraire_archive(archive, tmp_path / "sortie")
    assert not (tmp_path / "sortie" / "a.txt").exists()


def test_archive_trop_volumineuse(tmp_path):
    archive = tmp_path / "gros.zip"
    cree_archive(archive, {"a.txt": "x" * 5000})
    with pytest.raises(ArchiveRefusee, match="volumineuse"):
        extraire_archive(archive, tmp_path / "sortie", limite=1000)
    assert not (tmp_path / "sortie" / "a.txt").exists()


def test_archive_absente(tmp_path):
    with pytest.raises(FileNotFoundError):
        extraire_archive(tmp_path / "absente.zip", tmp_path / "sortie")
