"""Interface web : pages rendues par le client de test de Flask.

Vérifications sur les gabarits (templates/**) et les fichiers statiques (static/**) :
chaque page répond, ses ressources (scripts, feuilles de style, images, polices) sont
servies localement et existent sur le disque, et les correctifs de l'audit de décembre
2026 sont en place. Aucune page n'est ouverte dans un navigateur : le HTML vérifié est
celui que le serveur produirait.
"""

import re
from pathlib import Path

import pytest

import web_interface

RACINE = Path(__file__).resolve().parent.parent.parent
PAGES = ["/", "/config", "/aliases", "/finetune", "/presentation", "/roadmap", "/bugs"]
# Balises qui chargent une ressource ; les liens de contenu (dépôt, documentation) sont libres
BALISE_RESSOURCE = re.compile(r"<(script|link|img)\b[^>]*?\b(?:src|href)\s*=\s*[\"']([^\"']+)[\"']", re.I)
REGLE_CSS = re.compile(r"([^{}]+)\{[^{}]*\}", re.S)


@pytest.fixture(scope="module")
def client():
    web_interface.app.config["TESTING"] = True
    with web_interface.app.test_client() as c:
        yield c


@pytest.fixture(scope="module")
def reponses(client):
    """Statut et HTML de chaque page, une seule fois par module."""
    return {route: client.get(route) for route in PAGES}


@pytest.fixture(scope="module")
def pages(reponses):
    return {route: reponse.get_data(as_text=True) for route, reponse in reponses.items()}


def ressources(html):
    """(balise, url) de chaque script, feuille de style et image de la page."""
    return BALISE_RESSOURCE.findall(html)


def fichier_local(url):
    """Fichier du dépôt désigné par une URL /static/…, sinon None."""
    if not url.startswith("/static/"):
        return None
    return RACINE / "static" / url[len("/static/"):].split("?")[0].lstrip("/")


def css_lies(html):
    """Styles de la page : blocs <style> et contenu des feuilles locales liées."""
    textes = re.findall(r"<style\b[^>]*>(.*?)</style>", html, flags=re.I | re.S)
    for _, url in ressources(html):
        fichier = fichier_local(url)
        if fichier and fichier.suffix == ".css":
            textes.append(fichier.read_text(encoding="utf-8"))
    return "\n".join(textes)


def regles(css):
    """Sélecteurs de chaque règle d'une feuille (les commentaires sont retirés d'abord)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for selection in REGLE_CSS.findall(css):
        for selecteur in selection.split(","):
            if selecteur.strip():
                yield selecteur.strip()


class TestPages:
    @pytest.mark.parametrize("route", PAGES)
    def test_repond_200(self, reponses, route):
        assert reponses[route].status_code == 200, f"la page {route} ne répond pas en 200"
        assert "<html" in reponses[route].get_data(as_text=True).lower()

    @pytest.mark.parametrize("route", PAGES)
    def test_aucune_ressource_distante(self, pages, route):
        """Hors connexion, les boutons à icône seule étaient vides et, dans le finetuning,
        jQuery manquait : suppression, split et fermeture des alertes levaient une erreur."""
        distantes = [url for _, url in ressources(pages[route]) if re.match(r"(https?:)?//", url, re.I)]
        assert not distantes, f"{route} charge encore des ressources distantes : {distantes}"

    @pytest.mark.parametrize("route", PAGES)
    def test_les_ressources_locales_existent(self, pages, route):
        manquantes = [url for _, url in ressources(pages[route])
                      if url.startswith("/static/") and not fichier_local(url).is_file()]
        assert not manquantes, f"{route} référence des fichiers absents : {manquantes}"

    @pytest.mark.parametrize("route", PAGES)
    def test_les_feuilles_de_style_referencent_des_fichiers_existants(self, pages, route):
        """Polices et images appelées par url(…) dans les feuilles liées (Font Awesome, Inter).
        Sont attendus : les replis .ttf de Font Awesome (le woff2 est servi le premier et
        reconnu par tous les navigateurs visés) et sa police de compatibilité v4, que rien
        ne demande tant qu'aucune page n'emploie la syntaxe « fa fa-… » (voir ci-dessous)."""
        absents = []
        for _, url in ressources(pages[route]):
            feuille = fichier_local(url)
            if not (feuille and feuille.suffix == ".css" and feuille.is_file()):
                continue
            for cible in re.findall(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)", feuille.read_text(encoding="utf-8")):
                if re.match(r"(data:|https?:)?//", cible, re.I) or cible.endswith(".ttf"):
                    continue
                if "fa-v4compatibility" in cible:
                    continue
                if not (feuille.parent / cible).resolve().is_file():
                    absents.append(f"{feuille.name} -> {cible}")
        assert not absents, f"{route} : {absents}"

    def test_aucune_icone_en_syntaxe_v4(self):
        """La syntaxe « fa fa-… » (Font Awesome 4) chargerait une police non embarquée."""
        for fichier in [*sorted((RACINE / "templates").rglob("*.html")), *sorted((RACINE / "static" / "js").glob("*.js"))]:
            assert not re.search(r"(?:class=|[\"'`\s])fa fa-[\w-]+", fichier.read_text(encoding="utf-8")), fichier


class TestBibliothequesLocales:
    def test_taille_et_formats(self):
        """Moins de 3 Mo ajoutés, ni .ttf ni .map."""
        fichiers = [f for f in (RACINE / "static" / "vendor").rglob("*") if f.is_file()]
        assert fichiers, "static/vendor est vide"
        assert sum(f.stat().st_size for f in fichiers) < 3_000_000
        assert not [f.name for f in fichiers if f.suffix.lower() in (".ttf", ".map")]

    @pytest.mark.parametrize("bibliotheque", ["font-awesome", "bootstrap", "jquery", "inter"])
    def test_licence(self, bibliotheque):
        noms = [f.name.lower() for f in (RACINE / "static" / "vendor" / bibliotheque).rglob("*") if f.is_file()]
        assert any(n.startswith("license") for n in noms), f"pas de licence pour {bibliotheque}"


class TestAudit:
    def test_index_a_un_style_pour_les_notifications(self, pages):
        """Tous les retours du tchat passent par .notification, qui n'avait aucune règle."""
        selecteurs = list(regles(css_lies(pages["/"])))
        assert any(re.fullmatch(r"\.notification(\.[\w-]+)?", s) for s in selecteurs), \
            "aucune règle .notification dans la page d'accueil ni ses feuilles liées"

    def test_aucun_moteur_retire_dans_les_gabarits(self):
        for gabarit in (RACINE / "templates").rglob("*.html"):
            texte = gabarit.read_text(encoding="utf-8").lower()
            assert "sherpa_ncnn" not in texte and "sherpa-ncnn" not in texte, gabarit
            assert not re.search(r"\bnemo\b", texte), gabarit

    def test_config_reflete_les_reglages_serveur(self, pages):
        html = pages["/config"]
        assert 'data-preference="moteurs_tts_en_ligne"' in html
        assert ("Ces réglages s'appliquent au moteur SpeechRecognition (Google). "
                "Le moteur par défaut, Vosk, n'en dépend pas.") in html

    def test_une_seule_source_pour_le_bouton_de_theme(self):
        """Le thème et les animations ne sont gérés que par le bloc commun."""
        gabarits = [g for g in (RACINE / "templates").rglob("*.html")
                    if re.search(r"getElementById\(\s*['\"]toggle-dark-mode['\"]\s*\)", g.read_text(encoding="utf-8"))]
        assert [g.relative_to(RACINE).as_posix() for g in gabarits] == ["templates/components/theme-toggle.html"]

    @pytest.mark.parametrize("route", PAGES)
    def test_le_bouton_de_theme_n_a_qu_un_gestionnaire(self, pages, route):
        """Deux écouteurs basculaient <html> et <body> en même temps."""
        ecouteurs = len(re.findall(r"getElementById\(\s*['\"]toggle-dark-mode['\"]\s*\)", pages[route]))
        attendu = 1 if 'id="toggle-dark-mode"' in pages[route] else 0
        assert ecouteurs == attendu, f"{route} : {ecouteurs} gestionnaires pour le thème"

    def test_index_affiche_whisper_french_et_les_notifications(self, pages):
        html = pages["/"]
        assert 'id="whisper-french-requests"' in html
        assert 'id="whisper-french-latency-bar"' in html
        assert 'id="control-panel"' not in html          # lien d'évitement sans cible

    def test_lien_aide_rapide_seulement_sur_l_index(self, pages):
        """Le lien n'a de fenêtre que sur la page d'accueil."""
        assert 'id="help-button"' in pages["/"]
        for route in PAGES[1:]:
            assert 'id="help-button"' not in pages[route], route
