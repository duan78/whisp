"""
Chemins des données de l'application.

Par défaut les données (base, sauvegardes) restent à la racine de l'application,
comme auparavant. Lorsque la variable d'environnement WHISP_DATA_DIR est définie
— tests, installation par pip —, elles y sont toutes rangées à la place.
"""

import os

RACINE_APPLICATION = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def chemin_donnees(*elements):
    """Chemin d'une donnée de l'application, sous le dossier des données."""
    dossier = os.environ.get("WHISP_DATA_DIR") or RACINE_APPLICATION
    return os.path.join(os.path.abspath(os.path.expanduser(dossier)), *elements)
