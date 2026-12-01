"""Pipeline vocal : le moteur réellement écouté, la reprise sans recharger le modèle, la fin de
la double écoute, l'écho de la voix de l'assistant, les métriques du moteur par défaut."""

import queue
import threading
from collections import deque
from unittest.mock import MagicMock, patch

import pytest

import main
import speech_recognition_module as srm
import tts_module
import vosk_sounddevice_stt
from vosk_sounddevice_stt import VoskSTTEngine


@pytest.fixture(autouse=True)
def ecoute_reinitialisee():
    main.ecoute.update({"moteur": None, "stop": None, "ecoute_demarree": False})
    yield
    main.ecoute.update({"moteur": None, "stop": None, "ecoute_demarree": False})
    tts_module.tts_is_speaking = False
    tts_module._garde_echo_jusqu_a = 0.0


class TestMoteurAuDemarrage:
    @pytest.mark.parametrize("enregistre, confirme, attendu", [
        ("vosk", None, "vosk"),
        ("", None, "vosk"),
        (None, None, "vosk"),
        ("speechrecognition", None, "vosk"),
        ("speechrecognition", False, "vosk"),
        ("speechrecognition", True, "speechrecognition"),
        ("whisper", True, "whisper"),
        ("whisper_ct2", False, "whisper_ct2"),
        ("whisper_french", None, "whisper_french"),
    ])
    def test_le_moteur_enregistre_ne_s_applique_que_s_il_est_choisi(self, enregistre, confirme, attendu):
        """« speechrecognition » (audio envoyé à Google en clair) était la valeur par défaut
        historique : il ne s'applique qu'après un choix explicite."""
        with patch.object(srm, "get_stt_engine", return_value=enregistre), \
                patch.object(srm, "_choix_du_moteur_confirme", return_value=bool(confirme)):
            assert srm.moteur_au_demarrage() == attendu


class FauxBackend:
    def __init__(self, nom, disponible=True):
        self.name = nom
        self.disponible = disponible
        self.initialisations = 0

    def is_available(self):
        return self.disponible

    def setup(self):
        self.initialisations += 1
        return self.disponible, MagicMock()


def faux_universel(*backends):
    universel = MagicMock()
    universel.backends = list(backends)
    universel.get_backend_info.return_value = {
        "platform": "test", "python_version": "3.x", "available_backends": [], "recommended_install": None}
    return universel


class TestSelectionDuBackend:
    def lance(self, universel, moteur):
        with patch("universal_audio_backend.get_universal_backend", return_value=universel), \
                patch("platform_audio_config.check_microphone_available", return_value=True), \
                patch("platform_audio_config.get_audio_error_message", return_value=""), \
                patch.object(srm, "moteur_au_demarrage", return_value=moteur):
            return srm.setup_recognition_universal()

    def test_jamais_de_repli_silencieux_vers_google(self):
        """Sans Vosk disponible, l'assistant reste en mode web : il n'envoie pas l'audio à
        Google sans que l'utilisateur l'ait demandé."""
        vosk, google = FauxBackend("vosk_sounddevice", disponible=False), FauxBackend("sounddevice_google")
        resultat = self.lance(faux_universel(vosk, google), "vosk")
        assert resultat == (None, None, None)
        assert google.initialisations == 0

    def test_vosk_est_le_moteur_par_defaut(self):
        vosk, google = FauxBackend("vosk_sounddevice"), FauxBackend("sounddevice_google")
        marqueur = (None, "moteur-vosk", "stop")
        with patch.object(srm, "_setup_vosk_universal", return_value=marqueur) as creer:
            assert self.lance(faux_universel(vosk, google), "vosk") == marqueur
        creer.assert_called_once()
        assert google.initialisations == 0

    def test_google_choisi_est_utilise(self):
        vosk, google = FauxBackend("vosk_sounddevice"), FauxBackend("sounddevice_google")
        marqueur = (None, "moteur-google", None)
        with patch.object(srm, "_setup_sounddevice_google_universal", return_value=marqueur):
            assert self.lance(faux_universel(google, vosk), "speechrecognition") == marqueur
        assert vosk.initialisations == 0

    def test_un_moteur_herite_passe_par_sa_propre_configuration(self):
        resultat_herite = ("reconnaisseur", "micro", "stop")
        with patch.object(srm, "setup_recognition_legacy", return_value=resultat_herite) as herite:
            assert self.lance(faux_universel(FauxBackend("vosk_sounddevice")), "whisper_ct2") == resultat_herite
        herite.assert_called_once_with()

    def test_un_moteur_herite_qui_echoue_replie_sur_vosk(self):
        vosk = FauxBackend("vosk_sounddevice")
        marqueur = (None, "moteur-vosk", "stop")
        with patch.object(srm, "setup_recognition_legacy", return_value=(None, None, None)), \
                patch.object(srm, "_setup_vosk_universal", return_value=marqueur):
            assert self.lance(faux_universel(vosk), "whisper") == marqueur


class FauxMoteurVosk:
    """Passe pour un VoskSTTEngine auprès de main.demarrer_ecoute."""
    def __init__(self):
        self.demarrages = 0
        self.arrets = 0

    def start_listening(self, callback=None):
        self.demarrages += 1

    def stop_listening(self, wait_for_stop=False):
        self.arrets += 1


class TestEcouteDansMain:
    def chargeur(self, moteur):
        setup = MagicMock(name="setup_recognition")
        return (setup, MagicMock(), lambda: moteur)

    def test_le_moteur_vosk_est_conserve_a_la_reprise(self):
        """Sortir de pause ou réessayer le micro ne recharge pas le modèle Vosk."""
        moteur = FauxMoteurVosk()
        main.ecoute["moteur"] = moteur
        setup, _, _ = chargeur = self.chargeur("vosk")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch.object(vosk_sounddevice_stt, "VoskSTTEngine", FauxMoteurVosk):
            for _ in range(3):
                assert main.demarrer_ecoute() is True
                assert main.ecoute["ecoute_demarree"] is True
                main.arreter_ecoute()
                assert main.ecoute["ecoute_demarree"] is False
        assert moteur.demarrages == 3 and moteur.arrets == 3
        setup.assert_not_called()

    def test_un_micro_indisponible_garde_le_modele(self):
        """Un micro absent ne doit pas faire recharger le modèle à chaque nouvelle tentative."""
        moteur = FauxMoteurVosk()
        moteur.start_listening = MagicMock(side_effect=RuntimeError("micro absent"))
        main.ecoute["moteur"] = moteur
        chargeur = self.chargeur("vosk")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch.object(vosk_sounddevice_stt, "VoskSTTEngine", FauxMoteurVosk), \
                patch.object(main, "log_to_web"):
            assert main.demarrer_ecoute() is False
        assert main.ecoute["moteur"] is moteur
        assert main.ecoute["ecoute_demarree"] is False

    def test_le_premier_demarrage_charge_le_moteur(self):
        moteur = FauxMoteurVosk()
        setup = MagicMock(name="setup_recognition", return_value=(None, moteur, None))
        chargeur = (setup, MagicMock(), lambda: "vosk")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch.object(vosk_sounddevice_stt, "VoskSTTEngine", FauxMoteurVosk):
            assert main.demarrer_ecoute() is True
        setup.assert_called_once_with()
        assert main.ecoute["moteur"] is moteur

    def test_un_autre_moteur_ne_reprend_pas_le_moteur_vosk_conserve(self):
        main.ecoute["moteur"] = FauxMoteurVosk()
        chargeur = self.chargeur("whisper_ct2")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch("speech_recognition_module.redemarrer_reconnaissance_vocale", return_value=True) as herite:
            assert main.redemarrer_ecoute("whisper_ct2") is True
        herite.assert_called_once()
        assert main.ecoute["moteur"] is None

    def test_plus_de_double_ecoute(self):
        """Après un changement de moteur, l'écoute héritée était prise pour arrêtée : la boucle
        de surveillance relançait un moteur Vosk en parallèle."""
        chargeur = self.chargeur("whisper_ct2")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch("speech_recognition_module.redemarrer_reconnaissance_vocale", return_value=True):
            assert main.redemarrer_ecoute("whisper_ct2") is True
        assert main.ecoute["ecoute_demarree"] is True

    def test_un_redemarrage_herite_que_echoue_est_signale(self):
        """L'échec est renvoyé à l'interface, qui rétablit le moteur précédent et le journalise."""
        chargeur = self.chargeur("whisper_ct2")
        with patch.object(main, "load_speech_recognition_module", return_value=chargeur), \
                patch("speech_recognition_module.redemarrer_reconnaissance_vocale", return_value=False):
            assert main.redemarrer_ecoute("whisper_ct2") is False
        assert main.ecoute["ecoute_demarree"] is False


class FauxReconnaisseur:
    """Rend des résultats partiels puis un résultat final, et arrête le moteur à la fin."""
    def __init__(self, moteur, texte="quelle heure est-il"):
        self.moteur = moteur
        self.texte = texte
        self.blocs = 0
        self.reinitialisations = 0
        self.acceptes = 0

    def AcceptWaveform(self, donnees):
        self.blocs += 1
        self.acceptes += 1
        if self.blocs >= 4:
            return True
        return False

    def PartialResult(self):
        return '{"partial": "%s"}' % (self.texte if self.blocs >= 2 else "")

    def Result(self):
        self.moteur.is_running = False
        return '{"text": "%s"}' % self.texte

    def Reset(self):
        self.reinitialisations += 1


def moteur_vosk(texte="quelle heure est-il"):
    moteur = object.__new__(VoskSTTEngine)
    moteur.is_running = True
    moteur.audio_queue = queue.Queue()
    moteur.result_queue = queue.Queue()
    moteur._pre_buffer = deque()
    moteur._audio_phrase = []
    moteur._debut_phrase = None
    moteur._echo_ignore = False
    moteur.recognizer = FauxReconnaisseur(moteur, texte)
    return moteur


def nourrir(moteur, blocs=4):
    """Ajoute `blocs` blocs de 10 ms et laisse le fil de traitement les consommer ; le moteur
    s'arrête quand la file est vide."""
    for _ in range(blocs):
        moteur.audio_queue.put(b"\x00\x01" * 160)
    get_reel = moteur.audio_queue.get

    def get(timeout=None):
        if moteur.audio_queue.empty():
            moteur.is_running = False
            raise queue.Empty
        return get_reel(timeout=timeout)

    moteur.audio_queue.get = get
    moteur._process_audio()


def resultat_final(moteur):
    """Le résultat final parmi les résultats partiels."""
    return next(r for r in list(moteur.result_queue.queue) if r["type"] == "final")


class TestEchoEtMetriques:
    def test_la_voix_de_l_assistant_n_est_pas_retranscrite(self):
        moteur = moteur_vosk()
        with patch.object(vosk_sounddevice_stt, "_assistant_parle", return_value=True):
            nourrir(moteur)
        assert moteur.recognizer.acceptes == 0
        assert moteur.recognizer.reinitialisations == 1
        assert moteur.result_queue.empty()

    def test_l_ecoute_reprend_apres_la_lecture(self):
        moteur = moteur_vosk()
        avec_parole = [True, True, False, False, False, False]
        with patch.object(vosk_sounddevice_stt, "_assistant_parle", side_effect=avec_parole):
            nourrir(moteur, blocs=6)
        assert moteur.result_queue.qsize() >= 1

    def test_une_phrase_reconnue_est_transmise_et_mesuree(self):
        moteur = moteur_vosk("quelle heure est-il")
        with patch.object(vosk_sounddevice_stt, "_assistant_parle", return_value=False), \
             patch.object(vosk_sounddevice_stt, "_enregistrement_demande", return_value=False), \
             patch.object(srm, "update_stt_metrics") as mesurer:
            nourrir(moteur)
            resultat = resultat_final(moteur)
            moteur._relever(resultat)
        assert resultat["text"] == "quelle heure est-il"
        assert resultat["latence"] is not None and resultat["audio"] is None
        mesurer.assert_called_once()
        assert mesurer.call_args.args[0] == "vosk"

    def test_le_callback_recoit_le_texte(self):
        moteur = moteur_vosk("ouvre le bloc-notes")
        recus = []
        with patch.object(vosk_sounddevice_stt, "_assistant_parle", return_value=False), \
             patch.object(srm, "update_stt_metrics"):
            fil = threading.Thread(target=moteur._handle_results, args=(recus.append,), daemon=True)
            moteur.is_running = True
            fil.start()
            nourrir(moteur)
            fil.join(timeout=3)
        assert recus == ["ouvre le bloc-notes"]

    def test_echantillon_enregistre_sur_option(self):
        moteur = moteur_vosk("bonjour")
        with patch.object(vosk_sounddevice_stt, "_assistant_parle", return_value=False), \
             patch.object(vosk_sounddevice_stt, "_enregistrement_demande", return_value=True), \
             patch.object(srm, "update_stt_metrics"), patch.object(srm, "save_audio_for_fine_tuning") as sauver:
            nourrir(moteur)
            resultat = resultat_final(moteur)
            moteur._relever(resultat)
        assert resultat["audio"]
        sauver.assert_called_once()
        assert sauver.call_args.args[2] == "vosk"


class TestGardeEcho:
    def test_pendant_unelecture_et_juste_apres(self):
        with patch.object(tts_module, "tts_queue", new=queue.Queue()):
            tts_module._set_speaking(True)
            assert tts_module.echo_possible() is True
            tts_module._set_speaking(False)
            assert tts_module.echo_possible() is True      # garde de 0,6 s
            tts_module._garde_echo_jusqu_a = 0.0
            assert tts_module.echo_possible() is False

    def test_une_lecture_en_attente_compte(self):
        with patch.object(tts_module, "lecture_en_cours", return_value=True):
            assert tts_module.echo_possible() is True
