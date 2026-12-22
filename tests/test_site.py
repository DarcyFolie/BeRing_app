"""Le site vitrine (`site/`) : ses trois langues, et son formulaire face au backend.

Gardes structurelles, toutes DÉRIVÉES des fichiers : une clé posée dans le HTML
(l'accueil et la page d'inscription) existe en néerlandais et en anglais (et
aucune n'y traîne pour rien) ; ce que film.js, profils.js et script.js lisent
existe dans les trois langues ; les cases d'accord, les langues et les champs
envoyés par rejoindre.html sont ceux que lit `POST /inscription` ; la page de
confidentialité dit la même chose dans ses trois articles.
"""
from __future__ import annotations

import json
import re
import typing
from html.parser import HTMLParser
from pathlib import Path

from bering.routers.inscription import Formulaire
from bering.services.inscription import ACCORDS, FACULTATIFS

SITE = Path(__file__).resolve().parents[1] / "site"
LANGUES = ("fr", "nl", "en")
PAGES_TRADUITES = ("index.html", "rejoindre.html")   # traduites par script.js et i18n.js
FORMULAIRE = "rejoindre.html"


def _lire(nom: str) -> str:
    return (SITE / nom).read_text(encoding="utf-8")


def _objet_js(nom: str) -> dict:
    """`window.<nom> = {...};` d'i18n.js, lu comme du JSON (clés de langue nues)."""
    texte = re.sub(r"/\*.*?\*/", "", _lire("i18n.js"), flags=re.S)
    corps = re.search(rf"window\.{nom}\s*=\s*(\{{.*?\n\}});", texte, flags=re.S)
    assert corps, f"{nom} introuvable dans i18n.js"
    source = re.sub(r"^(\s*)([a-z]{2}):", r'\1"\2":', corps.group(1), flags=re.M)
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", source))


class _Balises(HTMLParser):
    """Chaque balise ouvrante et ses attributs, dans l'ordre, avec l'article qui la contient."""

    def __init__(self) -> None:
        super().__init__()
        self.balises: list[tuple[str, dict[str, str | None], str | None]] = []
        self._article: str | None = None

    def handle_starttag(self, tag, attrs):
        attributs = dict(attrs)
        if tag == "article":
            self._article = attributs.get("data-langue")
        self.balises.append((tag, attributs, self._article))

    def handle_endtag(self, tag):
        if tag == "article":
            self._article = None


def _balises(nom: str) -> list[tuple[str, dict[str, str | None], str | None]]:
    lecteur = _Balises()
    lecteur.feed(_lire(nom))
    return lecteur.balises


def _cles_du_html() -> dict[str, set[str]]:
    """Par attribut (`data-t`, `data-t-html`…), les clés posées dans les pages traduites."""
    cles: dict[str, set[str]] = {}
    for _, attributs, _ in (b for page in PAGES_TRADUITES for b in _balises(page)):
        for nom, valeur in attributs.items():
            if nom == "data-t" or nom.startswith("data-t-"):
                cles.setdefault(nom, set()).add(valeur or "")
    return cles


# ── Les traductions ─────────────────────────────────────────────────────────

def test_chaque_cle_du_html_existe_en_neerlandais_et_en_anglais():
    du_html = set().union(*_cles_du_html().values())
    traductions = _objet_js("BERING_I18N")
    assert set(traductions) == {"nl", "en"}
    for langue, dico in traductions.items():
        assert not du_html - set(dico), f"{langue} : clés manquantes {sorted(du_html - set(dico))}"
        assert not set(dico) - du_html, f"{langue} : clés orphelines {sorted(set(dico) - du_html)}"
        assert all(isinstance(v, str) and v.strip() for v in dico.values()), langue


def test_le_html_n_emploie_que_les_attributs_que_script_js_traduit():
    lus = set(re.findall(r'querySelectorAll\("\[(data-t(?:-[a-z]+)?)\]"\)', _lire("script.js")))
    assert lus, "script.js ne traduit plus rien ?"
    assert set(_cles_du_html()) <= lus


def test_film_et_messages_ont_les_memes_cles_dans_les_trois_langues():
    for nom in ("BERING_FILM", "BERING_MSG"):
        textes = _objet_js(nom)
        assert set(textes) == set(LANGUES), nom
        assert set(textes["nl"]) == set(textes["fr"]) == set(textes["en"]), nom
    # Les histoires du film et les exemples de l'anneau : les mêmes, dans le même ordre.
    film = _objet_js("BERING_FILM")
    for langue in LANGUES:
        histoires = film[langue]["scenarios"]
        assert len(histoires) == len(film["fr"]["scenarios"]), langue
        assert all(set(h) == set(film["fr"]["scenarios"][0]) for h in histoires), langue
    profils = _objet_js("BERING_PROFILS")
    assert set(profils) == set(LANGUES)
    for langue in LANGUES:
        assert set(profils[langue]) == set(profils["fr"]), langue
        assert [e[:3] for e in profils[langue]["exemples"]] == [
            e[:3] for e in profils["fr"]["exemples"]], langue


def test_ce_que_lisent_film_js_et_script_js_existe():
    film = set(_objet_js("BERING_FILM")["fr"])
    lus = set(re.findall(r"\bS\.(\w+)", _lire("film.js")))
    assert lus and not lus - film, sorted(lus - film)

    profils = set(_objet_js("BERING_PROFILS")["fr"])
    lus = set(re.findall(r"\bT\.(\w+)", _lire("profils.js")))
    assert lus and not lus - profils, sorted(lus - profils)

    messages = set(_objet_js("BERING_MSG")["fr"])
    script = _lire("script.js")
    lus = set(re.findall(r'\b(?:msg|signaler)\("(\w+)"', script))
    assert lus and not lus - messages, sorted(lus - messages)


# ── Le formulaire face au backend ───────────────────────────────────────────

def test_les_cases_d_accord_sont_les_accords_exiges_par_le_backend():
    cases = [a for t, a, _ in _balises(FORMULAIRE)
             if t == "input" and a.get("name") == "accord"]
    # Les cases exigées sont celles qu'exige le backend ; les autres, ses facultatifs.
    assert {a.get("value") for a in cases if "required" in a} == {g.value for g in ACCORDS}
    assert {a.get("value") for a in cases if "required" not in a} == {
        g.value for g in FACULTATIFS}


def test_les_langues_du_formulaire_sont_celles_du_backend():
    radios = {a.get("value") for t, a, _ in _balises(FORMULAIRE)
              if t == "input" and a.get("name") == "langue"}
    permises = set(typing.get_args(Formulaire.model_fields["langue"].annotation))
    assert radios == permises == set(LANGUES)


def test_le_formulaire_envoie_les_champs_que_lit_le_backend():
    corps = re.search(r"body: JSON\.stringify\(\{(.*?)\}\)", _lire("script.js"), flags=re.S)
    assert corps, "l'envoi du formulaire a changé de forme"
    envoyes = set(re.findall(r"\b([a-z_]+):", corps.group(1)))
    assert envoyes == set(Formulaire.model_fields)


# ── La page de confidentialité ──────────────────────────────────────────────

def test_la_confidentialite_dit_la_meme_chose_dans_ses_trois_articles():
    """Une section, une puce ou un repère ajouté dans une langue l'est dans les trois."""
    compte: dict[str, dict[str, int]] = {}
    for tag, attributs, article in _balises("confidentialite.html"):
        if article is None:
            continue
        quoi = "contact" if "data-contact" in attributs else tag
        if quoi in ("h1", "h2", "li", "mark", "contact", "a"):
            compte.setdefault(article, {}).setdefault(quoi, 0)
            compte[article][quoi] += 1
    assert set(compte) == set(LANGUES)
    assert compte["nl"] == compte["fr"] == compte["en"], compte


# ── Les adresses ──────────────────────────────────────────────────────────────

def test_les_pages_s_ecrivent_sans_html():
    """Aucun lien interne en « .html », et chaque lien mène à une page qui existe."""
    for page in ("index.html", "rejoindre.html", "confidentialite.html"):
        for tag, attributs, _ in _balises(page):
            cible = (attributs.get("href") or "").split("#")[0].split("?")[0]
            if tag != "a" or not cible or ":" in cible:
                continue
            assert not cible.endswith(".html"), (page, cible)
            assert cible == "./" or (SITE / f"{cible}.html").is_file(), (page, cible)


def test_en_dev_l_adresse_courte_sert_la_page():
    from bering.main import _SiteSansCache
    site = _SiteSansCache(directory=SITE, html=True)
    assert site.lookup_path("rejoindre")[0].endswith("rejoindre.html")
    assert site.lookup_path("absente")[1] is None
