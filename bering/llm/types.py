"""
Ce qu'on demande à un modèle, et ce qu'il rend.

Deux différences avec Bhoa, voulues :

- **Une demande a une structure** : consigne système, messages, sortie JSON
  attendue. Bhoa passait une seule chaîne `prompt` ; impossible alors de
  mettre la partie stable en cache, ni de séparer ce que dit la plateforme de
  ce que dit le membre.
- **Un échec est un ÉTAT, pas un texte.** Dans Bhoa, un appel raté rendait
  « » ou un message préfixé ⚠️, et chaque appelant devait penser à le
  reconnaître (`is_failure`) — ceux qui oubliaient enregistraient la panne
  comme une réponse. Ici `LLMResult.ok` est faux, et `text` est vide : rien à
  confondre.
"""
from __future__ import annotations

import enum
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal


class Role(enum.StrEnum):
    WRITER = "writer"   # rédige ce que les membres lisent
    FAST = "fast"       # classe, extrait, résume
    EMBED = "embed"     # vecteurs pour la recherche sémantique


@dataclass(frozen=True)
class LLMMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMRequest:
    system: str
    messages: list[LLMMessage]
    # Ce que l'appel sert, pour le compteur (« reponse_accueil »…).
    purpose: str
    member_id: uuid.UUID | None = None
    max_output_tokens: int = 4096
    # Un schéma JSON : la sortie est alors CONTRAINTE par le fournisseur, et
    # lue dans `LLMResult.data`.
    json_schema: dict[str, Any] | None = None
    # Effort de réflexion (Claude : low / medium / high…). `None` = le défaut.
    effort: str | None = None


@dataclass
class Usage:
    """Trois comptes d'entrée DISJOINTS (forme d'Anthropic) : non caché, lu
    dans le cache, écrit dans le cache. Les fournisseurs qui comptent autrement
    (Gemini inclut le caché dans le total) convertissent à la lecture."""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class LLMResult:
    ok: bool
    provider: str
    model: str
    text: str = ""
    data: dict[str, Any] | None = None
    usage: Usage = field(default_factory=Usage)
    # Une catégorie stable (« quota », « reseau », « refus », « json »…),
    # jamais un message d'exception brut qui pourrait citer le contenu.
    error_kind: str | None = None
    latency_ms: int = 0

    @classmethod
    def echec(cls, provider: str, model: str, kind: str, usage: Usage | None = None) -> LLMResult:
        return cls(ok=False, provider=provider, model=model, error_kind=kind,
                   usage=usage or Usage())


@dataclass(frozen=True)
class EmbedRequest:
    """Des textes à changer en vecteurs (un vecteur par texte, dans l'ordre)."""
    texts: list[str]
    purpose: str
    member_id: uuid.UUID | None = None
    # RETRIEVAL_DOCUMENT pour ce qu'on range (profils), RETRIEVAL_QUERY pour ce
    # qu'on cherche (demandes) : les deux côtés ne s'écrivent pas pareil.
    task: str = "RETRIEVAL_DOCUMENT"
    dimensions: int = 768


@dataclass
class EmbedResult:
    ok: bool
    provider: str
    model: str
    vectors: list[list[float]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    error_kind: str | None = None
    latency_ms: int = 0

    @classmethod
    def echec(cls, provider: str, model: str, kind: str) -> EmbedResult:
        return cls(ok=False, provider=provider, model=model, error_kind=kind)


# ── La voix (phase 3) ─────────────────────────────────────────────────────────

@dataclass(frozen=True)
class VoixDemande:
    """Une ligne vocale : une consigne, une voix, et ce qu'elle sert (compteur)."""
    system: str
    purpose: str
    member_id: uuid.UUID | None = None
    voice: str | None = None


@dataclass(frozen=True)
class VoixEvenement:
    """
    Ce que dit la ligne, dans NOS mots (aucun type du SDK ne sort d'ici) :

    - `audio` : du PCM 16 bits mono à 24 kHz, à jouer tel quel ;
    - `membre` / `bering` : un morceau de transcription (à concaténer) ;
    - `fin_tour` : BeRing a fini de parler ;
    - `interrompu` : le membre lui a coupé la parole (vider ce qui reste à jouer).
    """
    genre: Literal["audio", "membre", "bering", "fin_tour", "interrompu"]
    audio: bytes = b""
    texte: str = ""


class VoixIndisponible(Exception):
    """
    La ligne vocale n'a pas pu s'ouvrir. Une exception, et non un résultat en
    échec comme `complete` : une ligne est un contexte (`async with`), pas une
    réponse. `genre` : une catégorie stable, jamais un contenu.
    """

    def __init__(self, genre: str):
        super().__init__(genre)
        self.genre = genre
