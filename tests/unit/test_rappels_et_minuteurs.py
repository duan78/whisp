"""
Rappels et minuteurs : création (« rappelle-moi … dans … », « à 15 h »), annonce à
l'heure dite, liste, suppression ; minuteurs, pomodoro, chronomètre.

La base de rappels est en mémoire, les canaux d'annonce (voix, journal web, notification
de bureau) sont simulés, l'horloge est figée : rien n'est prononcé ni écrit.
"""

import contextlib
import copy
import datetime
import threading
import time
from unittest.mock import patch

import pytest

import reminder_commands as rappels
import timers


MAINTENANT = datetime.datetime(2026, 11, 30, 14, 22, 0)   # un lundi


@pytest.fixture
def horloge():
    """Fige l'horloge pour tous les modules (ils utilisent datetime.datetime.now())."""
    classe = type("Maintenant", (datetime.datetime,), {"now": staticmethod(lambda: MAINTENANT)})
    with patch.object(datetime, "datetime", classe):
        yield


@pytest.fixture
def base_rappels():
    contenu = {"reminders": []}

    def sauver(donnees):
        contenu["reminders"] = copy.deepcopy(donnees["reminders"])

    with patch.object(rappels, "load_reminders", side_effect=lambda: copy.deepcopy(contenu)), \
            patch.object(rappels, "save_reminders", side_effect=sauver):
        yield contenu


@pytest.fixture
def canaux():
    """Canaux d'annonce simulés ; le journal (interface web) est toujours disponible."""
    with contextlib.ExitStack() as pile:
        voix = pile.enter_context(patch("tts_module.ajouter_texte_a_lire", return_value=True))
        bip = pile.enter_context(patch("tts_module.jouer_bip"))
        journal = pile.enter_context(patch("web_interface.log_to_web"))
        bureau = pile.enter_context(patch("plyer.notification.notify"))
        yield {"voix": voix, "bip": bip, "journal": journal, "bureau": bureau}


@pytest.fixture(autouse=True)
def aucun_minuteur():
    timers.annuler()
    timers.arreter_chrono()
    yield
    timers.annuler()
    timers.arreter_chrono()


class TestCreationDRappel:
    def test_dans_une_duree(self, horloge, base_rappels):
        reponse = rappels.executer_commande_rappel("rappelle-moi de prendre le médicament dans 30 minutes")
        assert reponse == "C'est noté : prendre le médicament, dans 30 minutes (à 14 h 52)."
        rappel = base_rappels["reminders"][0]
        assert rappel["description"] == "prendre le médicament"
        assert rappel["time"] == (MAINTENANT + datetime.timedelta(minutes=30)).isoformat()
        assert rappel["completed"] is False

    def test_casse_conservee_et_date(self, horloge, base_rappels):
        reponse = rappels.executer_commande_rappel("Rappelle-moi d'appeler Paul demain à 9h")
        assert reponse == "C'est noté : appeler Paul, demain à 9 h 00."
        assert base_rappels["reminders"][0]["time"] == "2026-12-01T09:00:00"

    def test_heure_sans_minutes(self, horloge, base_rappels):
        """« à 15h » n'était pas reconnu : les minutes étaient obligatoires."""
        reponse = rappels.executer_commande_rappel("rappelle-moi à 15h de réunion")
        assert reponse == "C'est noté : réunion, à 15 h 00."

    @pytest.mark.parametrize("phrase, description", [
        ("crée un rappel réunion dans 10 minutes", "réunion"),
        ("ajoute un rappel de réunion dans 10 minutes", "réunion"),
        ("définis un rappel de réunion dans une heure", "réunion"),
        ("programme un rappel réunion dans deux jours", "réunion"),
        ("mets un rappel pour arroser les plantes dans 3 minutes", "arroser les plantes"),
        ("rappel moi de fermer le portail dans 5 minutes", "fermer le portail"),
    ])
    def test_formulations(self, horloge, base_rappels, phrase, description):
        assert rappels.executer_commande_rappel(phrase) is not None
        assert base_rappels["reminders"][-1]["description"] == description, phrase

    def test_sans_description(self, horloge, base_rappels):
        reponse = rappels.executer_commande_rappel("rappelle-moi dans une heure")
        assert reponse == "C'est noté : c'est l'heure, dans 1 heure (à 15 h 22)."

    def test_sans_moment(self, horloge, base_rappels):
        reponse = rappels.executer_commande_rappel("rappelle-moi d'appeler Paul")
        assert "Quand ?" in reponse
        assert base_rappels["reminders"] == []

    def test_moment_passe(self, horloge, base_rappels):
        reponse = rappels.executer_commande_rappel("rappelle-moi aujourd'hui à 8h de sortir")
        assert reponse == "Impossible de programmer ce rappel : ce moment est passé."
        assert base_rappels["reminders"] == []

    def test_pas_une_commande_de_rappel(self, base_rappels):
        assert rappels.executer_commande_rappel("ouvre le bloc-notes") is None
        assert rappels.executer_commande_rappel("quelle heure est-il") is None


class TestListeEtSuppression:
    def creer(self, *phrases):
        for phrase in phrases:
            assert rappels.executer_commande_rappel(phrase) is not None

    def test_liste(self, horloge, base_rappels):
        assert rappels.executer_commande_rappel("liste mes rappels") == "Vous n'avez aucun rappel en attente."
        self.creer("rappelle-moi de réunion dans 10 minutes", "rappelle-moi d'appeler Paul demain")
        assert (rappels.executer_commande_rappel("quels sont mes rappels")
                == "Vos rappels : numéro 1, réunion, dans 10 minutes (à 14 h 32) ; "
                   "numéro 2, appeler Paul, demain à 12 h 00.")

    def test_suppression_par_numero(self, horloge, base_rappels):
        self.creer("rappelle-moi de réunion dans 10 minutes", "rappelle-moi d'appeler Paul demain")
        assert rappels.executer_commande_rappel("supprime le rappel 1") == "Rappel supprimé : réunion."
        assert [r["id"] for r in base_rappels["reminders"]] == [2]
        assert "Aucun rappel numéro 1" in rappels.executer_commande_rappel("supprime le rappel 1")

    def test_suppression_par_description(self, horloge, base_rappels):
        self.creer("rappelle-moi de réunion dans 10 minutes", "rappelle-moi d'appeler Paul demain")
        assert rappels.executer_commande_rappel("efface le rappel de Paul") == "Rappel supprimé : appeler Paul."
        assert [r["description"] for r in base_rappels["reminders"]] == ["réunion"]

    def test_suppression_sans_rapport(self, horloge, base_rappels):
        """« supprime le rappel précédent » ne supprime rien : il n'y a pas de tel rappel."""
        self.creer("rappelle-moi de réunion dans 10 minutes")
        reponse = rappels.executer_commande_rappel("supprime le rappel précédent")
        assert reponse == "Aucun rappel ne correspond à « précédent »."
        assert len(base_rappels["reminders"]) == 1

    def test_suppression_de_tous(self, horloge, base_rappels):
        self.creer("rappelle-moi de réunion dans 10 minutes", "rappelle-moi d'appeler Paul demain")
        assert rappels.executer_commande_rappel("supprime tous les rappels") == "2 rappels supprimés."
        assert base_rappels["reminders"] == []


class TestAnnonce:
    def ajouter(self, description="sortir les poubelles", minutes=-1):
        base = {"reminders": [{"id": 1, "description": description, "completed": False,
                               "created_at": MAINTENANT.isoformat(),
                               "time": (MAINTENANT + datetime.timedelta(minutes=minutes)).isoformat()}]}

        def sauver(donnees):
            base["reminders"] = donnees["reminders"]
        return base, sauver

    def test_rappel_du_est_prononce(self, horloge, canaux):
        """Un rappel n'était qu'une notification de bureau : il est maintenant dit à voix haute."""
        base, sauver = self.ajouter()
        with patch.object(rappels, "load_reminders", return_value=base), \
                patch.object(rappels, "marquer_rappels_termines") as marquer:
            annonces = rappels.verifier_rappels()
        assert [r["description"] for r in annonces] == ["sortir les poubelles"]
        assert base["reminders"][0]["completed"] is True
        marquer.assert_called_once_with([1])
        canaux["voix"].assert_called_once_with("Rappel : sortir les poubelles")
        canaux["journal"].assert_called_once()
        assert canaux["bureau"].call_args.kwargs["message"] == "sortir les poubelles"

    def test_rappel_non_du_n_est_pas_touche(self, horloge, canaux):
        base, sauver = self.ajouter(minutes=30)
        with patch.object(rappels, "load_reminders", return_value=base), \
                patch.object(rappels, "marquer_rappels_termines") as marquer:
            assert rappels.verifier_rappels() == []
        assert base["reminders"][0]["completed"] is False
        marquer.assert_not_called()
        canaux["voix"].assert_not_called()

    def test_aucun_canneau_ne_fonctionne(self, horloge):
        """Sans canal disponible, le rappel reste en attente au lieu d'être marqué donné sans
        avoir été annoncé."""
        base, sauver = self.ajouter()
        with patch.object(rappels, "load_reminders", return_value=base), \
                patch.object(rappels, "marquer_rappels_termines") as marquer, \
                patch("tts_module.ajouter_texte_a_lire", side_effect=RuntimeError("aucune voix")), \
                patch("tts_module.jouer_bip", side_effect=RuntimeError("pas de son")), \
                patch("web_interface.log_to_web", side_effect=RuntimeError("pas de web")), \
                patch("plyer.notification.notify", side_effect=RuntimeError("pas de bureau")):
            assert rappels.verifier_rappels() == []
        assert base["reminders"][0]["completed"] is False
        marquer.assert_not_called()

    def test_boucle_et_garde_fou(self, horloge, canaux):
        """Une seule boucle de vérification, même si l'écoute vocale redémarre (le
        processeur de commandes est recréé et relance le vérificateur)."""
        liberer = threading.Event()
        attentes = []

        def attendre(_):
            attentes.append(1)
            liberer.wait(5)
            return True

        with patch.object(rappels, "verifier_rappels", return_value=[]) as verifier:
            with patch.object(rappels._arret, "wait", side_effect=attendre):
                rappels.start_reminder_checker()
                thread = rappels._thread
                assert thread is not None and thread.daemon
                rappels.start_reminder_checker()
                assert rappels._thread is thread
                deadline = time.monotonic() + 5
                while not attentes and time.monotonic() < deadline:
                    time.sleep(0.01)
                liberer.set()
                thread.join(timeout=5)
            assert not thread.is_alive()
        rappels._thread = None
        assert verifier.call_count == 1


class TestMinuteurs:
    def test_minuteur(self, horloge, canaux):
        reponse = timers.executer_commande("démarre un minuteur de 5 minutes")
        assert reponse == "Minuteur de 5 minutes démarré. Il sonnera à 14 h 27."
        en_cours = timers.en_cours()
        assert len(en_cours) == 1 and en_cours[0]["duree"] == datetime.timedelta(minutes=5)

    def test_minuteur_nomme(self, horloge, canaux):
        reponse = timers.executer_commande("mets un minuteur pour les pâtes de 8 minutes")
        assert reponse == "Minuteur « les pâtes » démarré. Il sonnera à 14 h 30."
        assert timers.en_cours()[0]["nom"] == "les pâtes"

    def test_duree_manquante_et_hors_duree(self, canaux):
        assert "Quelle durée ?" in timers.executer_commande("démarre un minuteur")
        assert timers.executer_commande("démarre un minuteur pour les pâtes") is not None

    def test_annulation(self, horloge, canaux):
        timers.executer_commande("minuteur de 5 minutes")
        timers.executer_commande("minuteur de 10 minutes")
        assert timers.executer_commande("annule les minuteurs") == "2 minuteurs annulés."
        assert timers.en_cours() == []
        assert timers.executer_commande("annule le minuteur") == "Aucun minuteur en cours."

    def test_temps_restant(self, horloge, canaux):
        assert timers.executer_commande("combien de temps reste-t-il") == "Aucun minuteur en cours."
        timers.executer_commande("minuteur pour le thé de 10 minutes")
        assert timers.executer_commande("combien de temps reste-t-il") == \
            "Il reste 10 minutes pour le minuteur « le thé »."

    def test_minuteur_ecoule_est_annonce(self, canaux):
        """Le minuteur était simulé : rien ne sonnait à la fin."""
        timers.programmer(datetime.timedelta(seconds=0.05), nom="thé")
        assert len(timers.en_cours()) == 1
        deadline = time.monotonic() + 5
        while not canaux["voix"].called and time.monotonic() < deadline:
            time.sleep(0.01)
        assert canaux["voix"].call_args == ((("Le minuteur « thé » est terminé.",)), {})
        assert timers.en_cours() == []
        assert canaux["journal"].called and canaux["bureau"].called

    def test_pomodoro(self, horloge, canaux):
        assert (timers.executer_commande("lance un pomodoro")
                == "Pomodoro de 25 minutes démarré. Il se terminera à 14 h 47.")
        assert (timers.executer_commande("démarre un pomodoro de 45 minutes")
                == "Pomodoro de 45 minutes démarré. Il se terminera à 15 h 07.")
        assert len(timers.en_cours("pomodoro")) == 2
        assert timers.executer_commande("annule le pomodoro") == "2 pomodoros annulés."

    def test_annuler_le_pomodoro_epargne_les_autres(self, horloge, canaux):
        timers.executer_commande("minuteur de 5 minutes")
        timers.executer_commande("lance un pomodoro")
        assert timers.executer_commande("annule le pomodoro") == "Pomodoro annulé."
        assert [f["genre"] for f in timers.en_cours()] == ["minuteur"]

    def test_pause(self, horloge, canaux):
        assert (timers.executer_commande("démarre une pause de 5 minutes")
                == "Minuteur « pause » démarré. Il sonnera à 14 h 27.")

    def test_chronometre(self, horloge, canaux):
        assert timers.executer_commande("temps du chronomètre") == "Le chronomètre n'est pas démarré."
        assert timers.executer_commande("lance le chronomètre") is not None
        assert timers.ecoule_chrono() >= datetime.timedelta(0)
        assert timers.executer_commande("arrête le chronomètre").startswith("Chronomètre arrêté : ")
        assert timers.ecoule_chrono() is None

    @pytest.mark.parametrize("phrase", ["ouvre le bloc-notes", "il reste des courses à faire",
                                        "combien de temps met un œuf à cuire"])
    def test_pas_une_commande_de_minuteur(self, canaux, phrase):
        timers.executer_commande("minuteur de 5 minutes")
        assert timers.executer_commande(phrase) is None
