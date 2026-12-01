"""
Tests du module de synthèse vocale : dispatcheur et replis, file d'attente,
interruption, réglages (voix, vitesse, volume), lecture audio et moteurs.
Les moteurs sont simulés : aucun son n'est joué et aucune préférence n'est écrite.
"""

import builtins
import queue
import sys
import wave
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

import tts_module
from tts_module import (
    MOTEURS_TTS, ORDRE_PAR_DEFAUT, PIPER_VOIX_PAR_DEFAUT, EDGE_VOIX_PAR_DEFAUT,
)


@pytest.fixture(autouse=True)
def isolement():
    """Réinitialise l'état du module, intercepte la base et empêche le thread de
    lecture de démarrer : aucun son n'est joué, aucune préférence n'est écrite."""
    prefs = {}
    voix_edge, voix_piper = tts_module.edge_tts_voice, tts_module.piper_model_name

    def sauver(cle, valeur):
        prefs[cle] = valeur

    def lire(cle, default=None):
        return prefs.get(cle, default)

    with patch.object(tts_module, "_sauver_preference", side_effect=sauver), \
         patch.object(tts_module, "_lire_preference", side_effect=lire), \
         patch.object(tts_module, "initialiser_tts"):
        yield prefs
    tts_module._preferences_chargees = False
    tts_module.tts_engine_type = "pyttsx3"
    tts_module.tts_is_speaking = False
    tts_module.edge_tts_voice, tts_module.piper_model_name = voix_edge, voix_piper
    tts_module.piper_voice = None
    tts_module._echecs_signales.clear()
    tts_module.tts_rate.update({moteur: 1.0 for moteur in MOTEURS_TTS})
    tts_module._volume = 1.0
    tts_module.vider_file_attente()


@pytest.fixture
def moteurs_simules():
    """Remplace tous les moteurs par des fonctions simulées, toutes disponibles."""
    sims = {moteur: MagicMock(return_value=True) for moteur in MOTEURS_TTS}
    with patch.dict(tts_module.LECTURES, sims), \
         patch.object(tts_module, "moteur_tts_disponible", return_value=(True, "")):
        yield sims


class TestMoteurs:
    def test_sept_moteurs_declares(self):
        assert MOTEURS_TTS == ("piper", "edge_tts", "pyttsx3", "gtts", "coqui", "macos_say", "espeak")
        assert set(tts_module.LECTURES) == set(MOTEURS_TTS)
        assert set(tts_module.INFOS_MOTEURS) == set(MOTEURS_TTS)

    def test_vitesse_par_defaut_normale(self):
        for moteur in MOTEURS_TTS:
            assert tts_module.tts_rate[moteur] == 1.0

    def test_lister_moteurs(self):
        with patch.object(tts_module, "moteur_tts_disponible", return_value=(True, "")):
            moteurs = tts_module.lister_moteurs_tts()
        assert [m["id"] for m in moteurs] == list(MOTEURS_TTS)
        assert all({"nom", "description", "hors_ligne", "disponible", "raison", "actif"} <= set(m) for m in moteurs)
        assert sum(m["actif"] for m in moteurs) == 1

    def test_moteur_inconnu_indisponible(self):
        assert tts_module.moteur_tts_disponible("nemo") == (False, "Moteur TTS inconnu : nemo")

    def test_definir_moteur_invalide_refuse(self):
        assert tts_module.definir_moteur_tts("invalid_engine") is False
        assert tts_module.obtenir_moteur_tts() == "pyttsx3"

    def test_definir_moteur_disponible(self):
        with patch.object(tts_module, "edge_tts", MagicMock()), \
             patch.object(tts_module, "_precharger_modele"), \
             patch.object(tts_module, "moteur_tts_disponible", return_value=(True, "")):
            assert tts_module.definir_moteur_tts("edge_tts") is True
        assert tts_module.obtenir_moteur_tts() == "edge_tts"

    def test_definir_moteur_indisponible_refuse(self):
        raison = "piper-tts n'est pas installé (pip install piper-tts)"
        with patch.object(tts_module, "moteur_tts_disponible", return_value=(False, raison)):
            assert tts_module.definir_moteur_tts("piper") is False
        assert tts_module.obtenir_moteur_tts() == "pyttsx3"

    def test_resoudre_moteur_bascule_si_indisponible(self):
        tts_module.tts_engine_type = "coqui"
        tts_module._preferences_chargees = True
        with patch.object(tts_module, "moteur_tts_disponible",
                          side_effect=lambda m: (m == "pyttsx3", "absent" if m != "pyttsx3" else "")):
            assert tts_module.initialiser_moteur_tts() is True
        assert tts_module.tts_engine_type == "pyttsx3"


class TestLectureEtReplis:
    def test_texte_vide_ne_lit_rien(self, moteurs_simules):
        assert tts_module.lire_texte("   ") is True
        for sim in moteurs_simules.values():
            sim.assert_not_called()

    def test_utilise_le_moteur_courant(self, moteurs_simules):
        tts_module.tts_engine_type = "edge_tts"
        assert tts_module.lire_texte("Il est vingt heures.") is True
        moteurs_simules["edge_tts"].assert_called_once_with("Il est vingt heures.")
        moteurs_simules["pyttsx3"].assert_not_called()

    def test_repli_quand_le_moteur_echoue(self, moteurs_simules):
        tts_module.tts_engine_type = "edge_tts"
        moteurs_simules["edge_tts"].side_effect = RuntimeError("pas de réseau")
        assert tts_module.lire_texte("Bonjour") is True
        moteurs_simules["edge_tts"].assert_called_once()
        # le premier moteur de l'ordre par défaut encore disponible prend le relais
        moteurs_simules["piper"].assert_called_once_with("Bonjour")
        moteurs_simules["pyttsx3"].assert_not_called()

    def test_echec_signale_une_seule_fois(self, moteurs_simules):
        tts_module.tts_engine_type = "gtts"
        moteurs_simules["gtts"].side_effect = RuntimeError("pas de réseau")
        with patch.object(tts_module, "_log_web") as log_web:
            tts_module.lire_texte("Un")
            tts_module.lire_texte("Deux")
        messages = [c.args[0] for c in log_web.call_args_list]
        assert len([m for m in messages if "Google TTS" in m]) == 1

    def test_aucun_moteur_ne_reussit(self, moteurs_simules):
        """Sans moteur hors ligne, les moteurs en ligne ne sont pas essayés : le texte ne
        part chez Microsoft ou Google que si l'utilisateur l'a demandé."""
        for sim in moteurs_simules.values():
            sim.return_value = False
        assert tts_module.lire_texte("Bonjour") is False
        moteurs_simules["piper"].assert_called_once()
        moteurs_simules["pyttsx3"].assert_called_once()
        moteurs_simules["edge_tts"].assert_not_called()
        moteurs_simules["gtts"].assert_not_called()

    def test_les_moteurs_en_ligne_servent_de_repli_sur_option(self, moteurs_simules, isolement):
        isolement["moteurs_tts_en_ligne"] = True
        for sim in moteurs_simules.values():
            sim.return_value = False
        assert tts_module.lire_texte("Bonjour") is False
        assert all(sim.call_count == 1 for sim in moteurs_simules.values())

    def test_un_moteur_en_ligne_choisi_est_utilise(self, moteurs_simules):
        for sim in moteurs_simules.values():
            sim.return_value = False
        tts_module.tts_engine_type = "gtts"
        assert tts_module.lire_texte("Bonjour") is False
        moteurs_simules["gtts"].assert_called_once()
        moteurs_simules["edge_tts"].assert_not_called()

    def test_interruption_sans_repli(self, moteurs_simules):
        def interrompu(texte):
            tts_module.tts_is_speaking = False
            return False

        tts_module.tts_engine_type = "piper"
        moteurs_simules["piper"].side_effect = interrompu
        assert tts_module.lire_texte("Bonjour") is False
        moteurs_simules["pyttsx3"].assert_not_called()

    def test_texte_trop_long_tronque(self, moteurs_simules):
        assert tts_module.lire_texte("a" * 4000) is True
        texte = moteurs_simules["pyttsx3"].call_args.args[0]
        assert len(texte) == tts_module.LONGUEUR_MAX_TEXTE
        assert texte.endswith("…")

    def test_drapeau_speaking_reinitialise_apres_erreur(self, moteurs_simules):
        moteurs_simules["pyttsx3"].side_effect = RuntimeError("panne")
        moteurs_simules["piper"].side_effect = RuntimeError("panne")
        for moteur in MOTEURS_TTS:
            moteurs_simules[moteur].side_effect = RuntimeError("panne")
        tts_module.lire_texte("Bonjour")
        assert tts_module.tts_is_speaking is False


class TestFileAttente:
    def test_ajouter_incremente_le_compteur(self):
        avant = tts_module.compteur_file_attente()
        assert tts_module.ajouter_texte_a_lire("Bonjour") is True
        assert tts_module.compteur_file_attente() == avant + 1
        assert tts_module.lecture_en_cours() is True
        tts_module.vider_file_attente()

    def test_ajouter_refuse_le_vide(self):
        avant = tts_module.compteur_file_attente()
        assert tts_module.ajouter_texte_a_lire("  ") is False
        assert tts_module.ajouter_texte_a_lire(None) is False
        assert tts_module.compteur_file_attente() == avant

    def test_interrompre_vide_la_file(self):
        tts_module.tts_queue.put("Un")
        tts_module.tts_queue.put("Deux")
        assert tts_module.interrompre_lecture() is True
        assert tts_module.tts_queue.empty()
        assert tts_module.tts_is_speaking is False

    def test_interrompre_sans_lecture_ne_leve_rien(self):
        assert tts_module.interrompre_lecture() is False

    def test_est_commande_arret_correspondance_exacte(self):
        for phrase in ("stop", "merci", "tais-toi", "chut", "Ça suffit", "arrête TTS"):
            assert tts_module.est_commande_arret_tts(phrase), phrase
        for phrase in ("stop dictée", "arrête la dictée", "merci d'avoir ouvert", "aide", ""):
            assert not tts_module.est_commande_arret_tts(phrase), phrase

    def test_attendre_fin_lecture_expire(self):
        tts_module.tts_queue.put("En attente")
        assert tts_module.attendre_fin_lecture(timeout=0.05) is False
        tts_module.vider_file_attente()
        assert tts_module.attendre_fin_lecture(timeout=0.05) is True

    def test_feedback_court_passe_par_la_file(self):
        tts_module.preparer_feedback_court("Clic effectué")
        tts_module.jouer_feedback_court()
        assert list(tts_module.tts_queue.queue) == ["Clic effectué"]
        tts_module.vider_file_attente()


class TestReglages:
    def test_vitesse_est_limitee_et_refusee(self):
        assert tts_module.definir_vitesse_tts(1.5) is True
        assert tts_module.obtenir_vitesse_tts() == 1.5
        tts_module.definir_vitesse_tts(9)
        assert tts_module.obtenir_vitesse_tts() == tts_module.FACTEUR_MAX
        tts_module.definir_vitesse_tts(0.1)
        assert tts_module.obtenir_vitesse_tts() == tts_module.FACTEUR_MIN
        assert tts_module.definir_vitesse_tts(0) is False
        assert tts_module.definir_vitesse_tts("vite") is False

    def test_volume_est_limite_et_refuse(self):
        assert tts_module.definir_volume_tts(0.25) is True
        assert tts_module.obtenir_volume_tts() == 0.25
        tts_module.definir_volume_tts(3)
        assert tts_module.obtenir_volume_tts() == 1.0
        assert tts_module.definir_volume_tts("fort") is False
        tts_module._volume = 1.0

    def test_reglages_persistes_par_cle(self, isolement):
        tts_module.definir_vitesse_tts(1.2, "piper")
        tts_module.definir_volume_tts(0.4)
        tts_module._volume = 1.0
        tts_module._preferences_chargees = False
        assert tts_module.obtenir_vitesse_tts("piper") == 1.2
        assert tts_module.obtenir_volume_tts() == 0.4
        tts_module._volume = 1.0

    def test_langue_par_defaut_francaise(self):
        assert tts_module.piper_model_name == PIPER_VOIX_PAR_DEFAUT
        assert tts_module.piper_model_name.startswith("fr_FR")
        assert tts_module.edge_tts_voice == EDGE_VOIX_PAR_DEFAUT
        assert tts_module.edge_tts_voice.startswith("fr-FR")

    def test_toutes_les_voix_piper_du_catalogue_sont_valides(self):
        for voix in tts_module.PIPER_VOIX:
            assert tts_module._MOTIF_VOIX_PIPER.match(voix["id"]), voix["id"]
        for nom in ("siwis", "fr_FR-siwis", "fr_FR-siwis-xlarge", "../fr_FR-siwis-medium"):
            assert tts_module.definir_voix_tts("piper", nom) is False, nom

    def test_definir_voix_piper(self):
        with patch.object(tts_module, "precharger_piper"):
            assert tts_module.definir_voix_tts("piper", "fr_FR-tom-medium") is True
        assert tts_module.obtenir_voix_tts("piper") == "fr_FR-tom-medium"
        assert tts_module.piper_voice is None

    def test_definir_voix_edge(self):
        assert tts_module.definir_voix_tts("edge_tts", "fr-FR-HenriNeural") is True
        assert tts_module.obtenir_voix_tts("edge_tts") == "fr-FR-HenriNeural"
        assert tts_module.definir_voix_tts("edge_tts", "Denise") is False

    def test_definir_voix_moteur_sans_voix(self):
        assert tts_module.definir_voix_tts("gtts", "fr") is False

    def test_lister_voix_piper(self):
        voix = tts_module.lister_voix_tts("piper")
        assert PIPER_VOIX_PAR_DEFAUT in [v["id"] for v in voix]
        assert all({"id", "label", "langue"} <= set(v) for v in voix)

    def test_lister_voix_edge_sans_reseau(self):
        module = MagicMock()
        module.list_voices.side_effect = OSError("hors ligne")
        with patch.object(tts_module, "edge_tts", module):
            voix = tts_module.lister_voix_edge()
        assert [v["id"] for v in voix] == list(tts_module.EDGE_VOIX_FRANCAISES)


class TestLectureAudio:
    @staticmethod
    def _ecrire_wav(chemin, frequence=16000, images=1600):
        with wave.open(str(chemin), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(frequence)
            wav.writeframes(np.zeros(images, dtype=np.int16).tobytes())

    def test_decoder_un_wav(self, tmp_path):
        chemin = tmp_path / "test.wav"
        self._ecrire_wav(chemin)
        donnees, frequence = tts_module.decoder_audio(chemin)
        assert frequence == 16000
        assert donnees.shape == (1600,)
        assert donnees.dtype == np.int16

    def test_decoder_un_wav_mono_avec_soundfile(self, tmp_path):
        """Avec soundfile (installé sous Linux), un fichier mono sort en (n, 1) :
        la même forme (n,) que le lecteur standard doit être rendue."""
        pytest.importorskip("soundfile")
        chemin = tmp_path / "mono.wav"
        self._ecrire_wav(chemin)
        donnees, frequence = tts_module.decoder_audio(chemin)
        assert frequence == 16000
        assert donnees.shape == (1600,)
        assert donnees.dtype == np.int16

    def test_numpy_disponible_meme_sans_sounddevice(self, monkeypatch):
        """Sans serveur audio, l'import de sounddevice échoue : NumPy doit rester
        disponible (synthèse, fichiers son)."""
        reel_import = builtins.__import__

        def import_piege(nom, *args, **kwargs):
            if nom == "sounddevice":
                raise RuntimeError("Error initializing PortAudio: pas de serveur audio")
            return reel_import(nom, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", import_piege)
        monkeypatch.setattr(tts_module, "_sounddevice", None)
        monkeypatch.setattr(tts_module, "_numpy", None)
        monkeypatch.setattr(tts_module, "_imports_tentes", set(tts_module._imports_tentes) - {"numpy"})
        assert tts_module._charger_lecteur()[0] is None
        assert tts_module._numpy_obligatoire() is np

    def test_cache_stable_et_distinct(self, tmp_path):
        with patch.object(tts_module, "_dossier_cache", return_value=tmp_path):
            a1 = tts_module._chemin_cache("piper", "voix|1.0|Bonjour", "wav")
            a2 = tts_module._chemin_cache("piper", "voix|1.0|Bonjour", "wav")
            b = tts_module._chemin_cache("piper", "voix|1.0|Bonsoir", "wav")
        assert a1 == a2 and a1 != b
        assert a1.suffix == ".wav" and a1.name.startswith("piper_")

    def test_jouer_avec_sounddevice(self):
        sd = MagicMock()
        sd.get_stream.return_value.active = False
        with patch.object(tts_module, "_sounddevice", sd), patch.object(tts_module, "_numpy", np):
            tts_module.tts_is_speaking = True
            assert tts_module.jouer_audio(donnees=np.zeros(160, dtype=np.int16), frequence=16000) is True
        sd.play.assert_called_once()
        assert sd.play.call_args.args[1] == 16000
        tts_module.tts_is_speaking = False

    def test_interruption_pendant_la_lecture(self):
        class Flux:
            """Le flux reste actif deux tours puis se termine."""

            tours = 0

            @property
            def active(self):
                Flux.tours += 1
                return Flux.tours <= 2

        sd = MagicMock()
        sd.get_stream.return_value = Flux()
        sd.sleep.side_effect = lambda ms: setattr(tts_module, "tts_is_speaking", False)
        with patch.object(tts_module, "_sounddevice", sd), patch.object(tts_module, "_numpy", np):
            tts_module.tts_is_speaking = True
            tts_module.jouer_audio(donnees=np.zeros(160, dtype=np.int16), frequence=16000)
        sd.stop.assert_called_once()
        tts_module.tts_is_speaking = False

    def test_volume_applique_aux_echantillons(self):
        sd = MagicMock()
        sd.get_stream.return_value.active = False
        with patch.object(tts_module, "_sounddevice", sd), patch.object(tts_module, "_numpy", np):
            tts_module._volume = 0.5
            tts_module.tts_is_speaking = True
            tts_module.jouer_audio(donnees=np.full(10, 1000, dtype=np.int16), frequence=16000)
        assert int(sd.play.call_args.args[0][0]) == 500
        tts_module._volume = 1.0
        tts_module.tts_is_speaking = False

    def test_sans_lecteur_ni_fichier(self):
        with patch.object(tts_module, "_charger_lecteur", return_value=(None, None)), \
             patch.object(tts_module, "pygame", None), patch.object(tts_module, "_imports_tentes", {"pygame"}), \
             patch.object(tts_module.shutil, "which", return_value=None):
            with pytest.raises(RuntimeError, match="Aucun moyen de lecture"):
                tts_module.jouer_audio(donnees=np.zeros(10, dtype=np.int16), frequence=16000)

    def test_arreter_son_sans_flux(self):
        """Sans flux ni lecteur externe, arrêter la lecture ne touche à rien et ne lève rien"""
        with patch.object(tts_module, "_flux_actif", None), patch.object(tts_module, "_processus_actif", None), \
             patch.object(tts_module, "_sounddevice") as sd:
            tts_module.arrester_lecture_audio()
        sd.stop.assert_not_called()

    def test_vider_cache(self, tmp_path):
        with patch.object(tts_module.tempfile, "gettempdir", return_value=str(tmp_path)):
            tts_module._dossier_cache().joinpath("piper_x.wav").write_bytes(b"0")
            assert tts_module.vider_cache_tts() == 1
            assert list(tts_module._dossier_cache().iterdir()) == []


class TestPiper:
    @staticmethod
    def _fausse_voix(frequence=22050):
        chunk = MagicMock()
        chunk.audio_int16_array = np.zeros(2205, dtype=np.int16)
        voix = MagicMock()
        voix.config.sample_rate = frequence
        voix.synthesize.return_value = [chunk, chunk]
        return voix

    def test_synthese_puis_cache(self, tmp_path):
        voix = self._fausse_voix()
        module = MagicMock()
        module.SynthesisConfig.return_value = object()
        lus = []
        with patch.object(tts_module, "piper_tts", module), \
             patch.object(tts_module, "_attendre_voix_piper", return_value=voix) as attendre, \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio", side_effect=lambda chemin: lus.append(chemin)):
            assert tts_module.lire_texte_piper("Bonjour") is True
            assert tts_module.lire_texte_piper("Bonjour") is True
        assert attendre.call_count == 1 and voix.synthesize.call_count == 1
        assert len(lus) == 2 and lus[0] == lus[1] and lus[0].exists()
        with wave.open(str(lus[0]), "rb") as wav:
            assert wav.getframerate() == 22050
            assert wav.getnframes() == 4410

    def test_vitesse_transmise_a_piper(self, tmp_path):
        voix = self._fausse_voix()
        module = MagicMock()
        module.SynthesisConfig.return_value = object()
        with patch.object(tts_module, "piper_tts", module), \
             patch.object(tts_module, "_attendre_voix_piper", return_value=voix), \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio"):
            tts_module.definir_vitesse_tts(1.25, "piper")
            tts_module.lire_texte_piper("Vite")
        assert module.SynthesisConfig.call_args.kwargs["length_scale"] == 0.8

    def test_voix_non_prete_laisse_le_repli_agir(self):
        with patch.object(tts_module, "piper_tts", MagicMock()), \
             patch.object(tts_module, "_attendre_voix_piper", return_value=None), \
             patch.object(tts_module, "jouer_audio") as jouer:
            assert tts_module.lire_texte_piper("Bonjour") is False
        jouer.assert_not_called()

    def test_module_absant(self):
        with patch.object(tts_module, "piper_tts", None), \
             patch.object(tts_module, "_modules_testes", {"piper": False}):
            with pytest.raises(tts_module.MoteurIndisponible):
                tts_module.lire_texte_piper("Bonjour")

    def test_telechargement_construit_les_bonnes_urls(self, tmp_path):
        telecharges = []
        with patch.object(tts_module, "PIPER_DOSSIER_VOIX", tmp_path), \
             patch.object(tts_module, "_telecharger", side_effect=lambda url, cible: telecharges.append(url)):
            chemin = tts_module.telecharger_voix_piper("fr_FR-siwis-medium")
        assert chemin == tmp_path / "fr_FR-siwis-medium.onnx"
        assert telecharges == [
            "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/"
            "fr_FR-siwis-medium.onnx?download=true",
            "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/"
            "fr_FR-siwis-medium.onnx.json?download=true",
        ]

    def test_telechargement_ne_repete_pas(self, tmp_path):
        (tmp_path / "fr_FR-gilles-low.onnx").write_bytes(b"x" * 10)
        (tmp_path / "fr_FR-gilles-low.onnx.json").write_bytes(b"{}")
        with patch.object(tts_module, "PIPER_DOSSIER_VOIX", tmp_path), \
             patch.object(tts_module, "_telecharger") as telecharger:
            tts_module.telecharger_voix_piper("fr_FR-gilles-low")
        telecharger.assert_not_called()

    def test_telechargement_nom_invalide(self, tmp_path):
        with patch.object(tts_module, "PIPER_DOSSIER_VOIX", tmp_path):
            with pytest.raises(ValueError):
                tts_module.telecharger_voix_piper("../../etc/passwd")


class TestEdgeTts:
    @staticmethod
    def _module_edge():
        module = MagicMock()

        class Communication:
            dernier = None

            def __init__(self, texte, voix, rate="+0%", volume="+0%"):
                Communication.dernier = (texte, voix, rate, volume)

            async def save(self, chemin):
                with open(chemin, "wb") as fichier:
                    fichier.write(b"mp3")

        module.Communicate = Communication
        module.communication = Communication
        return module

    def test_synthese_avec_voix_et_vitesse(self, tmp_path):
        module = self._module_edge()
        with patch.object(tts_module, "edge_tts", module), \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio", return_value=True) as jouer:
            tts_module.definir_vitesse_tts(1.2, "edge_tts")
            assert tts_module.lire_texte_edge_tts("Bonjour") is True
            assert tts_module.lire_texte_edge_tts("Bonjour") is True
        assert module.communication.dernier == ("Bonjour", EDGE_VOIX_PAR_DEFAUT, "+20%", "+0%")
        assert jouer.call_count == 2 and jouer.call_args.kwargs["chemin"].suffix == ".mp3"

    def test_module_absent(self):
        with patch.object(tts_module, "edge_tts", None), \
             patch.object(tts_module, "_modules_testes", {"edge_tts": False}):
            with pytest.raises(tts_module.MoteurIndisponible):
                tts_module.lire_texte_edge_tts("Bonjour")

    def test_sans_audio_leve_une_erreur(self, tmp_path):
        module = MagicMock()

        class Communication:
            def __init__(self, *args, **kwargs):
                pass

            async def save(self, chemin):
                pass   # fichier vide : coupure réseau

        module.Communicate = Communication
        with patch.object(tts_module, "edge_tts", module), \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio") as jouer:
            with pytest.raises(RuntimeError, match="aucun audio"):
                tts_module.lire_texte_edge_tts("Bonjour")
        jouer.assert_not_called()


class TestGoogleTts:
    def test_synthese_avec_timeout_et_sans_controle_de_langue(self, tmp_path):
        appels = []

        class FausseGTTS:
            def __init__(self, **kwargs):
                appels.append(kwargs)

            def save(self, chemin):
                with open(chemin, "wb") as fichier:
                    fichier.write(b"mp3")

        with patch.object(tts_module, "gTTS", FausseGTTS), \
             patch.object(tts_module, "_dossier_cache", return_value=tmp_path), \
             patch.object(tts_module, "jouer_audio", return_value=True) as jouer:
            assert tts_module.lire_texte_gtts("Bonjour") is True
        assert appels[0]["lang"] == "fr"
        assert appels[0]["lang_check"] is False
        assert appels[0]["timeout"] == (5, 15)
        assert jouer.call_args.kwargs["chemin"].exists()


class TestPyttsx3:
    @staticmethod
    def _fake_moteurs(duree):
        """Retourne une fabrique de moteurs dont runAndWait fait avancer une horloge fictive."""
        horloge = [0.0]
        crees = []

        def fabrique():
            moteur = MagicMock()

            def run_and_wait():
                horloge[0] += duree

            moteur.runAndWait.side_effect = run_and_wait
            moteur.getProperty.return_value = []
            crees.append(moteur)
            return moteur

        return fabrique, horloge, crees

    def test_moteur_neuf_par_phrase(self):
        fabrique, horloge, crees = self._fake_moteurs(2.0)
        with patch.object(tts_module, "pyttsx3", MagicMock()), \
             patch.object(tts_module, "_creer_moteur_pyttsx3", side_effect=fabrique), \
             patch.object(tts_module.time, "time", side_effect=lambda: horloge[0]), \
             patch.object(tts_module.time, "sleep"):
            tts_module.tts_is_speaking = True
            assert tts_module.lire_texte_pyttsx3("Il est vingt et une heures.") is True
            tts_module.tts_is_speaking = True
            assert tts_module.lire_texte_pyttsx3("Deuxième phrase.") is True
        assert len(crees) == 2
        assert crees[0].say.call_args.args[0] == "Il est vingt et une heures."
        tts_module.tts_is_speaking = False

    def test_phrase_avalee_est_rejouee(self):
        fabrique, horloge, crees = self._fake_moteurs(0.05)
        with patch.object(tts_module, "pyttsx3", MagicMock()), \
             patch.object(tts_module, "_creer_moteur_pyttsx3", side_effect=fabrique), \
             patch.object(tts_module.time, "time", side_effect=lambda: horloge[0]), \
             patch.object(tts_module.time, "sleep", side_effect=lambda d: horloge.__setitem__(0, horloge[0] + d)):
            tts_module.tts_is_speaking = True
            assert tts_module.lire_texte_pyttsx3("Une phrase assez longue.") is False
        assert len(crees) == 3
        tts_module.tts_is_speaking = False

    def test_interruption_pendant_la_lecture(self):
        horloge = [0.0]

        def interrompue(*args):
            tts_module.tts_is_speaking = False
            horloge[0] += 1.0

        moteur = MagicMock()
        moteur.runAndWait.side_effect = interrompue
        moteur.getProperty.return_value = []
        with patch.object(tts_module, "pyttsx3", MagicMock()), \
             patch.object(tts_module, "_creer_moteur_pyttsx3", return_value=moteur), \
             patch.object(tts_module.time, "time", side_effect=lambda: horloge[0]), \
             patch.object(tts_module.time, "sleep"):
            tts_module.tts_is_speaking = True
            assert tts_module.lire_texte_pyttsx3("Bonjour") is False
        assert moteur.say.call_count == 1
        assert tts_module._pyttsx3_actif is None

    def test_module_absent(self):
        with patch.object(tts_module, "pyttsx3", None), \
             patch.object(tts_module, "_modules_testes", {"pyttsx3": False}):
            with pytest.raises(tts_module.MoteurIndisponible):
                tts_module.lire_texte_pyttsx3("Bonjour")

    def test_choix_de_la_voix_francaise(self):
        voix_fr = MagicMock()
        voix_fr.id, voix_fr.name, voix_fr.languages = "HKEY\\french", "Microsoft Hortense", ["fr-FR"]
        voix_en = MagicMock()
        voix_en.id, voix_en.name, voix_en.languages = "HKEY\\english", "Microsoft Zira", ["en-US"]
        moteur = MagicMock()
        moteur.getProperty.return_value = [voix_en, voix_fr]
        tts_module._choisir_voix_pyttsx3(moteur)
        moteur.setProperty.assert_called_once_with("voice", "HKEY\\french")
        assert tts_module._voix_pyttsx3[0]["id"] == "HKEY\\english"


class TestCoqui:
    def test_non_installe(self):
        with patch.object(tts_module, "TTS_API", None), patch.object(tts_module, "coqui_available", False), \
             patch.object(tts_module, "_modules_testes", {"TTS": False}):
            assert tts_module.import_coqui_tts() is False
            assert tts_module.moteur_tts_disponible("coqui")[0] is False

    def test_modeles_du_catalogue(self):
        modeles = tts_module.get_coqui_models()
        identifiants = [m["id"] for m in modeles]
        assert len(identifiants) == len(set(identifiants))
        assert all(m["name"] for m in modeles)
        assert "glow-tts-fr" not in identifiants   # modèle absent du dépôt officiel
        assert tts_module.get_coqui_model_description("vits-fr") == "VITS français (haute qualité)"

    def test_definir_modele_inconnu(self):
        assert tts_module.definir_coqui_model("inexistant") is False
