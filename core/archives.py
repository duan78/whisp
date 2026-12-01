"""
Décompression d'une archive zip sans jamais écrire hors du dossier cible.

`ZipFile.extractall` retire déjà « .. » des chemins ; ce module ajoute ce qui manque quand
l'archive vient d'Internet : refus d'une entrée qui s'écrirait hors du dossier (chemin
absolu, partage réseau), d'un lien symbolique, et d'une archive qui se dilate démesurément.
"""

import os
import stat
import zipfile

LIMITE_DECOMPRESSE_OCTETS = 4 * 1024 ** 3      # 4 Gio une fois décompressée


class ArchiveRefusee(ValueError):
    """L'archive contient une entrée qui sortirait du dossier cible, ou est trop volumineuse."""


def extraire_archive(chemin_archive, dossier_cible, limite=LIMITE_DECOMPRESSE_OCTETS):
    """Extrait l'archive dans `dossier_cible` et retourne les chemins écrits."""
    racine = os.path.realpath(dossier_cible)
    os.makedirs(racine, exist_ok=True)
    with zipfile.ZipFile(chemin_archive) as archive:
        entrees = archive.infolist()
        totale = sum(info.file_size for info in entrees)
        if totale > limite:
            raise ArchiveRefusee(
                f"Archive trop volumineuse une fois décompressée ({totale / 1e9:.1f} Go) : extraction refusée")
        # Toutes les entrées sont vérifiées avant la première écriture
        cibles = []
        for info in entrees:
            cible = os.path.realpath(os.path.join(racine, info.filename))
            if cible != racine and not cible.startswith(racine + os.sep):
                raise ArchiveRefusee(f"Entrée d'archive refusée, elle s'écrirait hors du dossier : {info.filename}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ArchiveRefusee(f"Entrée d'archive refusée, c'est un lien symbolique : {info.filename}")
            cibles.append((info, cible))
        for info, cible in cibles:
            archive.extract(info, racine)
        return [cible for _, cible in cibles]
