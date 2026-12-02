"""
Alias de la page Commandes : chaque alias vaut la phrase de référence de sa commande
(« copie ça » → « copier »), et la chaîne réelle reconnaît chaque phrase de référence.
Les alias sont ceux d'origine, indépendamment de la base de l'utilisateur ; les effets
(touches, clics, lancements) sont neutralisés par le filet de sécurité de conftest.
"""

from unittest.mock import patch

import pytest

import command_aliases as alias
import command_processor as cp
from command_processor import COMMANDE_NON_RECONNUE, CommandProcessor


@pytest.fixture(autouse=True)
def alias_d_origine():
    defauts = alias.command_aliases._get_default_aliases()
    recherche = {a: commande for commande, liste in defauts.items() for a in liste}
    with patch.object(alias.command_aliases, "aliases", defauts), \
            patch.object(alias.command_aliases, "command_lookup", recherche):
        yield defauts


class TestTraductionDesAlias:
    @pytest.mark.parametrize("phrase, reference", [
        ("copie ça", "copier"), ("colle ici", "coller"), ("coupe ça", "couper"),
        ("annule ça", "annuler"), ("rétablis ça", "rétablir"), ("sauvegarde le document", "enregistrer"),
        ("clique ici", "clic"), ("double-clique", "double clic"), ("ouvre le menu contextuel", "clic droit"),
        ("remonter", "défile vers le haut"), ("agrandis", "maximise la fenêtre"), ("réduis", "minimise la fenêtre"),
        ("fermer cette fenêtre", "ferme la fenêtre"), ("passe à la fenêtre", "change de fenêtre"),
        ("ouvre un onglet", "nouvel onglet"), ("ferme cet onglet", "ferme l'onglet"),
        ("prochain onglet", "onglet suivant"), ("va à l'onglet précédent", "onglet précédent"),
        ("verrouiller", "verrouille l'écran"), ("mets en sourdine", "couper le son"),
        ("plus fort", "monte le volume"), ("moins fort", "baisse le volume"), ("arrête de parler", "stop"),
        ("Copie ça.", "copier"),
    ])
    def test_alias_vaut_sa_phrase_de_reference(self, phrase, reference):
        assert alias.phrase_de_reference(phrase) == reference

    @pytest.mark.parametrize("phrase", [
        "plein écran", "veille", "glisse", "dépose", "éteindre", "redémarre", "change de voix",
        "copier", "ouvre gmail", "quelle heure est-il", "clic", "",
    ])
    def test_laisse_tel_quel(self, phrase):
        assert alias.phrase_de_reference(phrase) is None

    @pytest.mark.parametrize("commande, sans_effet", [
        ("shutdown", True), ("restart", True), ("drag", True), ("drop", True), ("move_window", True),
        ("resize_window", True), ("change_tts_engine", True), ("change_stt_engine", True),
        ("commande_inventée", True),
        ("copy", False), ("exit", False), ("set_reminder", False), ("screen_read", False), ("volume_up", False),
    ])
    def test_commandes_sans_effet(self, commande, sans_effet):
        assert alias.commande_sans_effet(commande) is sans_effet

    def test_toutes_les_phrases_de_reference_sont_des_alias(self, alias_d_origine):
        """La référence d'une commande doit être reconnue comme un alias de cette commande
        (« stop_tts » excepté : « stop » est le mot d'arrêt du processeur, hors aliases)."""
        for commande, reference in alias.PHRASES_REFERENCE.items():
            if commande == "stop_tts":
                continue
            assert alias.command_aliases.get_command_from_alias(reference) == commande, (commande, reference)

    def test_tout_groupe_est_classe(self, alias_d_origine):
        for commande in alias_d_origine:
            classe = (commande in alias.PHRASES_REFERENCE) + (commande in alias.COMMANDES_PRIS_EN_CHARGE) \
                + (commande in alias.COMMANDES_SANS_EFFET)
            assert classe == 1, commande


class TestDansLaChaine:
    """La chaîne réelle, effets neutralisés : chaque phrase de référence est reconnue."""

    def executer(self, phrase):
        # Sans journal dans l'interface : les commandes d'essai ne doivent pas apparaître
        # dans l'activité récente de l'utilisateur. Les commandes système (mise en veille,
        # bloc-notes…) sont simulées : aucune ne doit agir sur le poste.
        import system_commands
        with patch.object(cp, "web_interface_available", False), \
                patch.object(system_commands.subprocess, "run"), \
                patch.object(system_commands.subprocess, "Popen"):
            return CommandProcessor.__new__(CommandProcessor)._executer(phrase, "web")

    def test_un_alias_est_traite_comme_sa_reference(self):
        with patch.object(cp.pyautogui, "hotkey") as touches:
            assert self.executer("copie ça") != COMMANDE_NON_RECONNUE
        assert ("ctrl", "c") in [appel.args for appel in touches.call_args_list]

    @pytest.mark.parametrize("commande, reference", sorted(alias.PHRASES_REFERENCE.items()))
    def test_les_phrases_de_reference_sont_reconnues(self, commande, reference):
        assert self.executer(reference) != COMMANDE_NON_RECONNUE, (commande, reference)

    def test_les_alias_sont_reconnus(self):
        for phrase in ("colle ici", "clique ici", "clic", "ouvre un onglet", "plus fort", "moins fort"):
            assert self.executer(phrase) != COMMANDE_NON_RECONNUE, phrase

    def test_volume(self):
        with patch.object(cp.pyautogui, "press") as presser:
            assert self.executer("monte le volume") == "Volume augmenté"
            assert self.executer("baisse le volume") == "Volume baissé"
        assert [appel.args for appel in presser.call_args_list] == [("volumeup",), ("volumedown",)]


class TestPageDesCommandes:
    def test_les_groupes_sans_effet_sont_signales(self):
        import web_interface

        donnees = web_interface.app.test_client().get("/get_command_aliases").get_json()
        assert donnees["success"] is True
        assert "shutdown" in donnees["sans_effet"] and "drag" in donnees["sans_effet"]
        assert "copy" not in donnees["sans_effet"] and "exit" not in donnees["sans_effet"]
        assert set(donnees["sans_effet"]) <= set(donnees["aliases"])

    def test_ajout_et_retrait_ne_reecrivent_pas_toute_la_table(self):
        """add_alias et remove_alias mettent déjà SQLite à jour ligne par ligne :
        l'appel à save_to_database() effaçait puis réinsérait tous les alias."""
        import core.database_manager as base
        import web_interface
        client = web_interface.app.test_client()
        phrase = "alias de test unitaire unique"
        with patch.object(base, "save_command_aliases") as reecriture:
            ajout = client.post("/add_command_alias", json={"command": "copy", "alias": phrase}).get_json()
            assert ajout["success"] is True
            retrait = client.post("/remove_command_alias", json={"alias": phrase}).get_json()
            assert retrait["success"] is True
        reecriture.assert_not_called()
