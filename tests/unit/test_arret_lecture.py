"""Arrêt de la voix. « stop », « ok », « merci », « c'est bon »… n'interrompent une lecture que
si une lecture est en cours ; sinon ils confirment une sortie, terminent une traduction, sont
dictés, ou ne donnent lieu à aucune réponse (« Commande non reconnue » était prononcé)."""

from unittest.mock import patch

import pytest

import command_processor as cp
import exit_commands
import tts_module
from config import get_dictation_mode, get_dictated_text, get_translation_mode, set_dictation_mode, set_translation_mode


def executer(phrase):
    with patch.object(cp, "web_interface_available", False):
        return cp.CommandProcessor.__new__(cp.CommandProcessor)._executer(phrase, "voice")


@pytest.fixture(autouse=True)
def etats_reinitialises():
    set_dictation_mode(False)
    set_translation_mode(False)
    exit_commands.confirmation_en_cours = False
    yield
    set_dictation_mode(False)
    set_translation_mode(False)
    exit_commands.confirmation_en_cours = False


class TestPendantUneLecture:
    @pytest.mark.parametrize("phrase", ["stop", "Stop.", "merci", "ok", "c'est bon", "arrête de parler", "Ça suffit !"])
    def test_la_lecture_est_interrompue(self, phrase):
        with patch.object(cp, "lecture_en_cours", return_value=True), \
                patch.object(cp, "interrompre_lecture") as interrompre:
            assert executer(phrase) is None
        interrompre.assert_called_once_with()


class TestSansLecture:
    @pytest.mark.parametrize("phrase", ["stop", "merci", "ok", "c'est bon", "pause", "tais-toi"])
    def test_rien_n_est_interrompu_ni_repondu(self, phrase):
        with patch.object(cp, "lecture_en_cours", return_value=False), \
                patch.object(cp, "interrompre_lecture") as interrompre:
            assert executer(phrase) is None
        interrompre.assert_not_called()

    def test_merci_est_dicte(self):
        set_dictation_mode(True, "")
        with patch.object(cp, "lecture_en_cours", return_value=False):
            executer("merci")
        assert get_dictated_text() == "merci"
        assert get_dictation_mode() is True

    @pytest.mark.parametrize("phrase", ["ok", "c'est bon"])
    def test_les_mots_courts_terminent_une_traduction(self, phrase):
        import analysis_commands
        set_translation_mode(True, "en", "bonjour")
        with patch.object(cp, "lecture_en_cours", return_value=False), \
                patch.object(analysis_commands, "traduire_texte", return_value="hello"), \
                patch.object(analysis_commands, "ecrire_texte_avec_accents") as ecrire:
            executer(phrase)
        assert get_translation_mode() is False
        assert ecrire.call_args.args[0] == "hello"

    def test_une_commande_inconnue_reste_inconnue(self):
        with patch.object(cp, "lecture_en_cours", return_value=False):
            assert executer("blorptik zorp") == cp.COMMANDE_NON_RECONNUE


class TestConfirmationDeSortie:
    def test_ok_confirme(self):
        exit_commands.confirmation_en_cours = True
        with patch.object(exit_commands, "ajouter_texte_a_lire"), patch.object(exit_commands, "attendre_fin_lecture"), \
                patch.object(exit_commands, "set_running") as arreter, patch("os._exit") as quitter:
            assert executer("ok") == "Traitement de la confirmation de sortie"
        arreter.assert_called_once_with(False)
        quitter.assert_called_once_with(0)

    @pytest.mark.parametrize("phrase", ["stop", "c'est bon", "merci", "tais-toi"])
    def test_stop_tait_la_question_sans_quitter(self, phrase):
        exit_commands.confirmation_en_cours = True
        with patch.object(exit_commands, "ajouter_texte_a_lire"), patch.object(exit_commands, "set_running") as arreter, \
                patch.object(exit_commands, "interrompre_lecture") as interrompre, patch("os._exit") as quitter:
            assert executer(phrase) == "Traitement de la confirmation de sortie"
        arreter.assert_not_called()
        quitter.assert_not_called()
        interrompre.assert_called_once_with()
        assert exit_commands.confirmation_en_cours is True


def test_detection_malgre_la_ponctuation():
    assert tts_module.est_commande_arret_tts("Stop.") is True
    assert tts_module.est_commande_arret_tts("  Merci ! ") is True
    assert tts_module.est_commande_arret_tts("merci beaucoup") is False
    assert tts_module.est_commande_arret_tts("stopp") is False
