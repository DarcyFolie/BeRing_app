"""Ce que le démarrage refuse : résidence UE, configuration incohérente, simulateur hors du dev."""
from __future__ import annotations

import dataclasses

import httpx
import pytest

from bering import demo
from bering.core import environnement, residence
from bering.main import create_app
from tests.conftest import reglages

PROD_SAINE = dict(
    app_env="prod", encryption_key="x" * 44, public_url="https://bering.example",
    whatsapp_simulator=False, whatsapp_graph_url="https://graph.facebook.com",
)


def test_configuration_par_defaut_conforme():
    assert residence.ecarts(reglages()) == []


@pytest.mark.parametrize("surcharge, fragment", [
    ({"claude_backend": "anthropic"}, "CLAUDE_BACKEND=anthropic"),
    ({"claude_vertex_region": "global"}, "CLAUDE_VERTEX_REGION=global"),
    ({"gemini_location": "us-central1"}, "GEMINI_LOCATION=us-central1"),
    ({"gemini_location": "europe-west2"}, "GEMINI_LOCATION=europe-west2"),   # Londres
    ({"gemini_embed_location": "us-central1"}, "GEMINI_EMBED_LOCATION=us-central1"),
    ({"google_genai_use_vertexai": False}, "API Developer"),
    ({"llm_role_writer": "mistral", "mistral_api_url": "https://exemple.com/v1"},
     "MISTRAL_API_URL"),
])
def test_ecarts_de_residence(surcharge, fragment):
    [ecart] = residence.ecarts(reglages(**surcharge))
    assert fragment in ecart


def test_un_fournisseur_inutilise_ne_compte_pas():
    """Claude par l'API d'Anthropic ne pose problème que si un rôle le désigne."""
    assert residence.ecarts(reglages(claude_backend="anthropic", llm_role_writer="gemini")) == []


def test_mode_strict_empeche_le_demarrage():
    with pytest.raises(RuntimeError, match="UE"):
        residence.verifier_au_demarrage(reglages(eu_strict=True, claude_backend="anthropic"))
    # Hors mode strict (dev), on prévient sans bloquer.
    residence.verifier_au_demarrage(reglages(claude_backend="anthropic"))


def test_strict_par_defaut_en_production():
    assert reglages(app_env="prod").eu_strict_effective
    assert reglages(app_env="staging").eu_strict_effective
    assert not reglages(app_env="dev").eu_strict_effective


def test_production_saine_acceptee():
    environnement.verifier_au_demarrage(reglages(**PROD_SAINE))


@pytest.mark.parametrize("surcharge, fragment", [
    ({"whatsapp_simulator": True}, "WHATSAPP_SIMULATOR"),
    ({"whatsapp_graph_url": "http://bering/dev/wa/graph"}, "WHATSAPP_GRAPH_URL"),
    ({"public_url": "http://bering.example"}, "HTTPS"),
    ({"encryption_key": None}, "ENCRYPTION_KEY"),
])
def test_production_refusee(surcharge, fragment):
    with pytest.raises(RuntimeError, match=fragment):
        environnement.verifier_au_demarrage(reglages(**(PROD_SAINE | surcharge)))


ESSAI = PROD_SAINE | {"app_env": "staging", "whatsapp_simulator": True,
                      "whatsapp_graph_url": environnement.GRAPH_LOCAL}


def test_serveur_d_essai_sur_le_simulateur_accepte():
    environnement.verifier_au_demarrage(reglages(**ESSAI))


@pytest.mark.parametrize("surcharge, fragment", [
    ({"whatsapp_graph_url": "https://graph.facebook.com"}, "WHATSAPP_GRAPH_URL"),
    ({"whatsapp_graph_url": "http://ailleurs.example/dev/wa/graph"}, "WHATSAPP_GRAPH_URL"),
    ({"public_url": "http://bering.example"}, "HTTPS"),
    ({"encryption_key": None}, "ENCRYPTION_KEY"),
    ({"app_env": "prod"}, "WHATSAPP_SIMULATOR"),
])
def test_serveur_d_essai_refuse(surcharge, fragment):
    with pytest.raises(RuntimeError, match=fragment):
        environnement.verifier_au_demarrage(reglages(**(ESSAI | surcharge)))


def test_whatsapp_a_moitie_configure_refuse_meme_en_dev():
    with pytest.raises(RuntimeError, match="à moitié"):
        environnement.verifier_au_demarrage(reglages(whatsapp_app_secret=None))


async def _statut(settings, chemin: str) -> int:
    """Le code rendu pour `chemin` (sans démarrage : ces routes n'en ont pas besoin)."""
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://bering") as client:
        return (await client.get(chemin)).status_code


async def test_simulateur_monte_en_dev_test_et_essai_seulement():
    assert await _statut(reglages(), "/dev/wa/console") == 200
    assert await _statut(reglages(**PROD_SAINE), "/dev/wa/console") == 404
    # Même avec le drapeau, jamais hors du dev et du test (le démarrage le refuse aussi).
    avec_drapeau = reglages(**(PROD_SAINE | {"whatsapp_simulator": True}))
    assert await _statut(avec_drapeau, "/dev/wa/console") == 404
    # Le serveur d'essai : seulement avec le drapeau.
    assert await _statut(reglages(**ESSAI), "/dev/wa/console") == 200
    assert await _statut(reglages(**(ESSAI | {"whatsapp_simulator": False})), "/dev/wa/console") == 404


async def test_pas_de_schema_d_api_public_hors_du_dev():
    assert await _statut(reglages(app_env="dev"), "/openapi.json") == 200
    assert await _statut(reglages(**PROD_SAINE), "/openapi.json") == 404


def test_eu_strict_vide_vaut_la_valeur_par_defaut(monkeypatch):
    # Les fichiers d'exemple portent `EU_STRICT=` : vide = strict en staging.
    from bering.config import Settings
    monkeypatch.setenv("EU_STRICT", "")
    monkeypatch.setenv("APP_ENV", "staging")
    reglage = Settings(_env_file=None)
    assert reglage.eu_strict is None and reglage.eu_strict_effective


async def test_le_cercle_fictif_jamais_en_production(ctx):
    prod = dataclasses.replace(ctx, settings=ctx.settings.model_copy(update={"app_env": "prod"}))
    with pytest.raises(RuntimeError):
        await demo.semer(prod)
