"""
Analyse des expressions de temps en français : durées (« cinq minutes », « une heure et
demie », « 1h30 »), heures (« à 15 h », « à quinze heures trente », « midi »), dates
(« demain », « le 12 mars », « lundi »).

Les fonctions renvoient la position de l'expression dans le texte : les commandes s'en
servent pour isoler ce qui entoure le moment (« rappelle-moi de prendre le médicament
dans 30 minutes »). La casse et les accents ne comptent pas.
"""

import datetime
import re
import unicodedata

# ---------------------------------------------------------------- nombres en lettres
_UNITES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
           "onze", "douze", "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _en_lettres(n):
    """Un nombre de 1 à 999 en lettres, sous sa forme canonique (« vingt et un »,
    « soixante et onze », « quatre-vingt-un », « cent vingt »)."""
    if n < 20:
        return _UNITES[n]
    if n < 70:
        dizaine, unite = divmod(n, 10)
        if unite == 0:
            return _DIZAINES[dizaine]
        return _DIZAINES[dizaine] + (" et un" if unite == 1 else f"-{_UNITES[unite]}")
    if n < 80:
        return "soixante et onze" if n == 71 else f"soixante-{_UNITES[n - 60]}"
    if n < 100:
        return "quatre-vingts" if n == 80 else f"quatre-vingt-{_UNITES[n - 80]}"
    centaines, reste = divmod(n, 100)
    debut = "cent" if centaines == 1 else f"{_UNITES[centaines]} cent"
    if reste == 0:
        return debut if centaines == 1 else debut + "s"
    return f"{debut} {_en_lettres(reste)}"


def _ajouter(mot, valeur):
    """Retient un nombre écrit avec des traits d'union ou des espaces, et sa forme au féminin."""
    formes = {mot, mot.replace("-", " ")}
    for forme in list(formes):
        if forme.endswith(" un"):
            formes.add(forme[:-3] + " une")
    for forme in formes:
        _NOMBRES[forme] = valeur


_NOMBRES = {mot: valeur for valeur, mot in enumerate(_UNITES)}
_NOMBRES["une"] = 1
# 1 à 999, puis les multiples de cent et de mille : « deux cents », « deux mille »
for _n in range(20, 1000):
    _ajouter(_en_lettres(_n), _n)
del _n
# Formes entendues à l'oral, sans « s » : « quatre-vingt minutes », « deux cent »
for _valeur, _mot in ((80, "quatre-vingt"), (200, "deux cent"), (300, "trois cent"), (400, "quatre cent"),
                      (500, "cinq cent"), (600, "six cent"), (700, "sept cent"), (800, "huit cent"),
                      (900, "neuf cent")):
    _ajouter(_mot, _valeur)
_NOMBRES["mille"] = 1000
for _n in range(2, 10):
    _NOMBRES[f"{_UNITES[_n]} mille"] = _n * 1000
del _n

# Les plus longues d'abord : « vingt-cinq » ne doit pas être coupé à « vingt »
_NOMBRE = r"\d+|" + "|".join(re.escape(mot) for mot in sorted(_NOMBRES, key=len, reverse=True))


def normaliser(mot):
    """Minuscules, sans accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", mot.lower()) if not unicodedata.combining(c))


# Une lettre accentuable devient une classe : « fevrier » et « février » se reconnaissent
_CLASSES_ACCENTS = {"a": "aàáâãäå", "e": "eéèêë", "i": "iíìîï", "o": "oóòôõö", "u": "uúùûü",
                    "c": "cç", "y": "yÿ"}


def _insensible(mot):
    """Mot en expression rationnelle, insensible aux accents ; l'apostrophe droite ou
    typographique ; l'espace, une ou plusieurs."""
    return "".join(r"\s+" if c == " " else
                   "['’]" if c == "'" else
                   f"[{_CLASSES_ACCENTS[c]}]" if c in _CLASSES_ACCENTS else re.escape(c)
                   for c in normaliser(mot))


# ---------------------------------------------------------------- durées
_MINUTES = r"min(?:ute)?s?"
_RE_DUREE = re.compile(
    rf"(?P<h>{_NOMBRE})\s*h(?:eur)?e?s?\b"                           # 2 h, deux heures
    rf"(?:\s+(?:et\s+)?(?P<m>{_NOMBRE})(?:\s*{_MINUTES}\b)?)?"      # 2 h 30, deux heures trente, 2 h 30 min
    rf"(?P<demie>\s+(?:et\s+)?demie)?(?P<quart>\s+et\s+quart)?"
    rf"|(?P<hm>{_NOMBRE})h(?P<m_colle>\d{{2}})\b"                   # 1h30, 2h05
    rf"|(?P<frac>(?:une?\s+)?demi-heure|un\s+quarts?\s+d['’]heure|trois\s+quarts?\s+d['’]heure)"
    rf"|(?P<min>{_NOMBRE})\s*{_MINUTES}\b"
    rf"|(?P<sec>{_NOMBRE})\s*s(?:econde)?s?\b"
    rf"|(?P<jour>{_NOMBRE})\s*j(?:our)?s?\b"
    rf"|(?P<sem>{_NOMBRE})\s*semaines?\b",
    re.IGNORECASE)

_RE_HEURE = re.compile(
    rf"à\s*(?P<h>{_NOMBRE})\s*(?:h(?:eur)?e?s?|:)\s*(?P<m>{_NOMBRE})?(?:\s*{_MINUTES}\b)?"
    rf"|\b(?:à\s*)?(?P<nom>midi(?:\s+et\s+demie?)?|minuit)\b",
    re.IGNORECASE)


def _vers_nombre(mot):
    return int(mot) if mot.isdigit() else _NOMBRES[mot.lower()]


def _secondes(match):
    """Durée reconnue par _RE_DUREE, en secondes."""
    if match.group("h"):
        total = _vers_nombre(match.group("h")) * 3600
        if match.group("m"):
            total += _vers_nombre(match.group("m")) * 60
    elif match.group("hm"):
        total = _vers_nombre(match.group("hm")) * 3600 + int(match.group("m_colle")) * 60
    elif match.group("frac"):
        frac = match.group("frac").lower()
        total = 1800 if "demi" in frac else 900 if "trois" not in frac else 2700
    elif match.group("min"):
        total = _vers_nombre(match.group("min")) * 60
    elif match.group("sec"):
        total = _vers_nombre(match.group("sec"))
    elif match.group("jour"):
        total = _vers_nombre(match.group("jour")) * 86400
    else:
        total = _vers_nombre(match.group("sem")) * 604800
    if match.group("demie"):
        total += 1800
    if match.group("quart"):
        total += 900
    return total


def decrire_duree(duree):
    """« 30 minutes », « 1 heure 30 minutes », « 2 jours 3 heures »."""
    reste = int(round(duree.total_seconds()))
    jours, reste = divmod(reste, 86400)
    heures, reste = divmod(reste, 3600)
    minutes, secondes = divmod(reste, 60)
    morceaux = []
    for valeur, singulier in ((jours, "jour"), (heures, "heure"), (minutes, "minute")):
        if valeur:
            morceaux.append(f"{valeur} {singulier}{'' if valeur == 1 else 's'}")
    if secondes and not (jours or heures):
        morceaux.append(f"{secondes} seconde{'' if secondes == 1 else 's'}")
    return " ".join(morceaux) if morceaux else "moins d'une seconde"


def decrire_heure(moment):
    """« 15 h 05 » : lu naturellement par la synthèse vocale, contrairement à « 15:05 »."""
    return f"{moment.hour} h {moment.minute:02d}"


def parse_duree(texte):
    """Durée exprimée dans le texte : (timedelta, début, fin), ou (None, None, None)."""
    for match in _RE_DUREE.finditer(texte):
        total = _secondes(match)
        if total > 0:
            return datetime.timedelta(seconds=total), match.start(), match.end()
    return None, None, None


# ---------------------------------------------------------------- moments
_MOIS = (("janvier", 1), ("février", 2), ("mars", 3), ("avril", 4), ("mai", 5), ("juin", 6),
         ("juillet", 7), ("août", 8), ("septembre", 9), ("octobre", 10), ("novembre", 11), ("décembre", 12))
_MOIS_NUMERO = {normaliser(nom): numero for nom, numero in _MOIS}
_MOIS_NOMS = [""] + [nom for nom, _ in _MOIS]
_JOURS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}
_DECALAGES = {normaliser(nom): decalage for nom, decalage in
              (("après-demain", 2), ("après demain", 2), ("demain", 1), ("aujourd'hui", 0))}

_RE_DATE = re.compile(
    r"\ble\s+(?P<jour>\d{1,2})\s+(?P<mois>" + "|".join(_insensible(nom) for nom, _ in _MOIS) + r")"
    r"(?:\s+(?P<annee>\d{4}))?", re.IGNORECASE)
_RE_JOUR_SEMAINE = re.compile(r"\b(?P<jour>" + "|".join(_JOURS) + r")\b", re.IGNORECASE)
_RE_RELATIF = re.compile(r"\b(?P<jour>" + "|".join(_insensible(nom) for nom in _DECALAGES) + r")\b",
                         re.IGNORECASE)
_RE_DANS = re.compile(r"\bdans\s+", re.IGNORECASE)


def _heure_valeur(match):
    """(heure, minute) d'un résultat de _RE_HEURE."""
    if match.group("nom"):
        nom = normaliser(match.group("nom"))
        return (12, 30) if "demi" in nom else ((0, 0) if "minuit" in nom else (12, 0))
    heure = _vers_nombre(match.group("h"))
    minute = _vers_nombre(match.group("m")) if match.group("m") else 0
    return heure, minute


def _heure(texte):
    """Expression d'heure du texte (résultat de _RE_HEURE), ou None si elle est absente
    ou impossible (« à 25 h »)."""
    match = _RE_HEURE.search(texte)
    if not match:
        return None
    heure, minute = _heure_valeur(match)
    return match if heure <= 23 and minute <= 59 else None


def decrire_moment(moment, maintenant=None):
    """« à 15 h 30 » (aujourd'hui), « demain à 9 h 00 », « le 12 mars à 18 h 00 »."""
    maintenant = maintenant or datetime.datetime.now()
    ecart = (moment.date() - maintenant.date()).days
    if ecart == 0:
        return f"à {decrire_heure(moment)}"
    if ecart == 1:
        return f"demain à {decrire_heure(moment)}"
    libelle = f"le {moment.day} {_MOIS_NOMS[moment.month]}"
    if moment.year != maintenant.year:
        libelle += f" {moment.year}"
    return f"{libelle} à {decrire_heure(moment)}"


def parse_moment(texte, maintenant=None):
    """Moment demandé par le texte : (datetime, début, fin, libellé).

    « dans 20 minutes », « dans une heure et demie » ; « à 15 h 30 » (le lendemain si
    l'heure est passée) ; « demain à 9 h », « le 12 mars à 18 h », « lundi à 8 h » ;
    « demain », « le 12 mars » (à midi). Début et fin délimitent l'expression dans le
    texte, libellé la décrit (« demain à 9 h 00 »).

    Sans expression de temps, les quatre valeurs sont None. Quand l'expression est
    reconnue mais impossible (date inexistante, moment déjà passé), le moment vaut None
    et le libellé dit pourquoi.
    """
    maintenant = (maintenant or datetime.datetime.now()).replace(microsecond=0)
    texte = texte.lower()

    relatif = _RE_DANS.search(texte)
    if relatif:
        match = _RE_DUREE.match(texte, relatif.end())
        if match and _secondes(match) > 0:
            duree = datetime.timedelta(seconds=_secondes(match))
            moment = maintenant + duree
            libelle = f"dans {decrire_duree(duree)} ({decrire_moment(moment, maintenant)})"
            return moment, relatif.start(), match.end(), libelle

    heure = _heure(texte)
    candidats = [x for x in (_RE_RELATIF.search(texte), _RE_DATE.search(texte), _RE_JOUR_SEMAINE.search(texte))
                 if x]
    if not heure and not candidats:
        return None, None, None, None
    jour = min(candidats, key=lambda x: x.start()) if candidats else None
    heure_, minute_ = _heure_valeur(heure) if heure else (12, 0)   # sans heure : à midi

    def a_date(date):
        return datetime.datetime.combine(date, datetime.time(heure_, minute_))

    if jour is None:
        moment = a_date(maintenant.date())
        if moment <= maintenant:
            moment = a_date(maintenant.date() + datetime.timedelta(days=1))   # heure passée : demain
    elif jour.re is _RE_RELATIF:
        decalage = _DECALAGES[normaliser(jour.group(0))]
        moment = a_date(maintenant.date() + datetime.timedelta(days=decalage))
    elif jour.re is _RE_DATE:
        mois = _MOIS_NUMERO[normaliser(jour.group("mois"))]
        annee = int(jour.group("annee")) if jour.group("annee") else None
        try:
            moment = datetime.datetime(annee or maintenant.year, mois, int(jour.group("jour")), heure_, minute_)
            if moment <= maintenant and not annee:
                moment = moment.replace(year=moment.year + 1)   # « le 12 mars » : l'année prochaine
        except ValueError:
            return None, jour.start(), jour.end(), "cette date n'existe pas"
    else:
        ecart = (_JOURS[jour.group(0).lower()] - maintenant.weekday()) % 7
        moment = a_date(maintenant.date() + datetime.timedelta(days=ecart))
        if moment <= maintenant:
            moment = a_date(moment.date() + datetime.timedelta(days=7))   # « lundi à 8 h », un lundi, 8 h passées

    if moment <= maintenant:
        return None, jour.start(), jour.end(), "ce moment est passé"

    expressions = [x for x in (heure, jour) if x]
    debut = min(x.start() for x in expressions)
    fin = max(x.end() for x in expressions)
    return moment, debut, fin, decrire_moment(moment, maintenant)
