"""
Saisie de texte dans l'application active : envoi direct au clavier sous Windows (le
presse-papiers n'est pas touché), collage depuis le presse-papiers ailleurs (avec
restitution du presse-papiers). Chemins accentués.

Rien n'est réellement saisi : l'envoi au clavier, pyautogui et pyperclip sont simulés.
"""

import ctypes
import sys
from unittest.mock import patch

import pytest

import text_processing as tp

# La vraie fonction : le filet de sécurité de conftest la remplace par un simulacre
RENDRE = tp._rendre_presse_papiers


def texte_envoye(send_input):
    """Texte reconstitué des unités UTF-16 reçues par SendInput (un appui par unité)."""
    bruts = b""
    for appel in send_input.call_args_list:
        entrees = appel.args[0]
        bruts += b"".join(entree.valeur.clavier.scan.to_bytes(2, "little") for entree in entrees[::2])
    return bruts.decode("utf-16-le")


@pytest.fixture(autouse=True)
def presse_papiers_reinitialise():
    tp._presse_papiers.update(original=None, a_rendre=False)
    tp._restauration = None


@pytest.mark.skipif(sys.platform != "win32", reason="structures propres à Windows")
class TestEnvoiClavierWindows:
    def test_tous_les_caracteres_passent(self):
        """pyautogui.write laissait tomber les accents ; le presse-papiers servait de contournement."""
        with patch.object(tp, "_send_input", side_effect=lambda entrees: len(entrees)) as send_input, \
                patch.object(tp, "get_os_type", return_value="windows"), \
                patch("pyperclip.copy") as copier, patch.object(tp.pyautogui, "hotkey") as combiner:
            assert tp.ecrire_texte_avec_accents("Éléphant 🐘 à vélo") is True
        assert texte_envoye(send_input) == "Éléphant 🐘 à vélo"
        copier.assert_not_called()
        combiner.assert_not_called()

    def test_appui_puis_relachement(self):
        with patch.object(tp, "_send_input", side_effect=lambda entrees: len(entrees)) as send_input, \
                patch.object(tp, "get_os_type", return_value="windows"):
            tp.ecrire_texte_avec_accents("ab")
        entrees = send_input.call_args.args[0]
        assert [entree.type for entree in entrees] == [1, 1, 1, 1]
        assert [entree.valeur.clavier.drapeaux for entree in entrees] == [0x0004, 0x0006, 0x0004, 0x0006]

    def test_retours_a_la_ligne_et_tabulations(self):
        with patch.object(tp, "_send_input", side_effect=lambda entrees: len(entrees)) as send_input, \
                patch.object(tp, "get_os_type", return_value="windows"), \
                patch.object(tp.pyautogui, "press") as presser:
            assert tp.ecrire_texte_avec_accents("première\nseconde\n\tà faire") is True
        assert texte_envoye(send_input) == "premièresecondeà faire"
        assert [appel.args for appel in presser.call_args_list] == [("enter",), ("enter",), ("tab",)]

    def test_structure_input(self):
        """SendInput lit la structure INPUT octet par octet : 40 octets en 64 bits, 28 en 32."""
        assert ctypes.sizeof(tp.ENTREE) == (40 if sys.maxsize > 2 ** 32 else 28)

    def test_echec_repli_sur_le_presse_papiers(self):
        with patch.object(tp, "_send_input", return_value=0), \
                patch.object(tp, "get_os_type", return_value="windows"), \
                patch("pyperclip.paste", return_value="ancien"), patch("pyperclip.copy") as copier, \
                patch.object(tp.pyautogui, "hotkey") as combiner:
            assert tp.ecrire_texte_avec_accents("déjà vu") is True
        copier.assert_called_once_with("déjà vu")
        combiner.assert_called_once_with("ctrl", "v")


class TestCollerDepuisLePressePapiers:
    def test_macos_utilise_commande_v_et_rend_le_presse_papiers(self):
        """Cmd+V sous macOS (Ctrl+V n'y colle rien) ; le presse-papiers n'était pas rendu."""
        with patch.object(tp, "get_os_type", return_value="mac"), \
                patch("pyperclip.paste", return_value="mon texte"), patch("pyperclip.copy") as copier, \
                patch.object(tp.pyautogui, "hotkey") as combiner, \
                patch.object(tp, "_planifier_restauration") as planifier:
            assert tp.ecrire_texte_avec_accents("été") is True
            copier.assert_called_once_with("été")
            planifier.assert_called_once()
            RENDRE()
        combiner.assert_called_once_with("command", "v")
        assert copier.call_args_list[-1].args == ("mon texte",)
        # Rendu une seule fois : rien ne se passe ensuite
        RENDRE()
        assert copier.call_count == 2

    def test_linux_utilise_ctrl_v(self):
        with patch.object(tp, "get_os_type", return_value="linux"), \
                patch("pyperclip.paste", return_value=""), patch("pyperclip.copy"), \
                patch.object(tp.pyautogui, "hotkey") as combiner, patch.object(tp, "_planifier_restauration"):
            assert tp.ecrire_texte_avec_accents("un deux") is True
        combiner.assert_called_once_with("ctrl", "v")

    def test_deux_collages_rapides_rendent_le_contenu_initial(self):
        with patch.object(tp, "get_os_type", return_value="linux"), \
                patch("pyperclip.paste", side_effect=["texte initial", "premier"]), patch("pyperclip.copy") as copier, \
                patch.object(tp.pyautogui, "hotkey"), patch.object(tp, "_planifier_restauration") as planifier:
            tp.ecrire_texte_avec_accents("premier")
            tp.ecrire_texte_avec_accents("deuxième")
            assert [appel.args for appel in copier.call_args_list] == [("premier",), ("deuxième",)]
            assert planifier.call_count == 2
            RENDRE()
        assert copier.call_args_list[-1].args == ("texte initial",)
        assert copier.call_count == 3

    def test_sans_presse_papiers(self):
        """Ni presse-papiers ni caractères accentués : la saisie directe ne passe que pour l'ASCII."""
        avec_erreur = {"side_effect": RuntimeError("aucun mécanisme de copie")}
        with patch.object(tp, "get_os_type", return_value="linux"), \
                patch("pyperclip.paste", **avec_erreur), patch("pyperclip.copy", **avec_erreur), \
                patch.object(tp.pyautogui, "write") as ecrire:
            assert tp.ecrire_texte_avec_accents("hello world") is True
            ecrire.assert_called_once()
            with pytest.raises(RuntimeError, match="Saisie impossible"):
                tp.ecrire_texte_avec_accents("été")

    def test_texte_vide(self):
        with patch.object(tp, "_coller") as coller:
            assert tp.ecrire_texte_avec_accents("") is False
        coller.assert_not_called()


class TestCheminsAccentes:
    """Un chemin accentué était refusé (« Caractères non autorisés »)."""

    def valide(self, chemin):
        from input_validation import InputValidator
        return InputValidator().validate_file_path(chemin)

    def test_chemin_accorde_accepte(self):
        resultat = self.valide("~/Documents/Été/rapport été.txt")
        assert resultat.replace("\\", "/").endswith("Documents/Été/rapport été.txt")

    def test_nom_seul_dans_documents(self):
        """« crée un dossier toto » : résolu dans le dossier de l'assistant, le nom seul y était
        refusé, ou y créait le dossier selon l'emplacement de l'installation."""
        import os
        documents = os.path.normpath(os.path.expanduser("~/Documents"))
        assert os.path.normpath(self.valide("toto")) == os.path.join(documents, "toto")
        assert os.path.normpath(self.valide("projets/site")) == os.path.join(documents, "projets", "site")

    def test_reste_refuse(self):
        """Guillemets, apostrophe et caractères de shell restent refusés."""
        from input_validation import InputValidator, ValidationError
        valide = InputValidator().validate_file_path
        for chemin in ('~/Documents/rapport;rm -rf.txt', '~/Documents/a"b.txt', "~/Documents/a'b.txt",
                       '~/Documents/$(x).txt', "~/Documents/a|b.txt", "~/Documents/a&b.txt"):
            with pytest.raises(ValidationError):
                valide(chemin)
        with pytest.raises(ValidationError):
            valide("~/Documents/../secret.txt")
        # Les caractères de contrôle sont retirés, pas refusés
        assert valide("~/Documents/a\nb.txt").replace("\\", "/").endswith("Documents/ab.txt")
