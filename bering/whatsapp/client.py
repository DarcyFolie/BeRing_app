"""
Le transport vers l'API WhatsApp Business (Cloud API de Meta, Graph API).

Repris de Bhoa (`integrations/whatsapp/client.py`), passé en asynchrone, avec
ce qu'il avait appris :

**Une erreur se lit sur son CODE, jamais sur son message.** Meta rend un code
numérique stable et une phrase qui change d'une version à l'autre. Deux
familles : ce qui passera si l'on réessaie (débit, panne passagère) et ce qui
ne passera jamais (hors fenêtre de 24 h, destinataire injoignable, jeton
révoqué). Réessayer un refus définitif n'apporte que trois refus au lieu d'un.

**On ne réessaie que ce qui n'est sûrement PAS parti.** Une connexion refusée,
un 429, un code passager : Meta n'a rien envoyé. Une réponse perdue en route
(délai de lecture dépassé), en revanche, peut cacher un message bel et bien
délivré : le réessayer, c'est risquer de l'envoyer deux fois. On le signale.

**La fenêtre de 24 h.** Un message libre ne part que dans les 24 h qui
suivent le dernier message du membre. Au-delà, seul un MODÈLE de message
approuvé par Meta peut partir (`envoyer_modele`) — c'est le cas de tout
premier contact, de toute relance, de toute proposition qu'on initie.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from bering.config import Settings, secret

logger = logging.getLogger(__name__)

DELAI = httpx.Timeout(20.0, connect=5.0)
# Trois essais en tout : l'immédiat, puis après 1 s, puis après 3 s.
ATTENTES = (1.0, 3.0)
# Longueur maximale du corps d'un message texte chez Meta, et d'un message à boutons.
LONGUEUR_MAX = 4096
LONGUEUR_MAX_BOUTONS = 1024

# Les codes qui disent « réessaie » : débit, panne passagère de Meta.
CODES_PASSAGERS = {1, 2, 4, 17, 341, 80007, 130429, 131000, 131016, 131056, 133004}
HORS_FENETRE = 131047       # plus de 24 h depuis le dernier message du membre
INJOIGNABLE = 131026        # le destinataire ne peut pas recevoir ce message
JETON_INVALIDE = 190


class ErreurWhatsApp(Exception):
    """Un refus de l'API, avec son code stable et s'il vaut la peine de réessayer."""

    def __init__(self, message: str, *, code: int | None = None, statut: int | None = None,
                 passagere: bool = False, peut_etre_parti: bool = False):
        super().__init__(message)
        self.code = code
        self.statut = statut
        self.passagere = passagere
        # Vrai quand on ne SAIT PAS si Meta a envoyé le message (réponse perdue).
        self.peut_etre_parti = peut_etre_parti


@dataclass(frozen=True)
class ConfigWhatsApp:
    jeton: str
    phone_number_id: str
    app_secret: str
    verify_token: str
    base: str
    version: str

    @classmethod
    def depuis(cls, settings: Settings) -> ConfigWhatsApp | None:
        if not settings.whatsapp_configured:
            return None
        return cls(
            jeton=secret(settings.whatsapp_access_token),
            phone_number_id=settings.whatsapp_phone_number_id.strip(),
            app_secret=secret(settings.whatsapp_app_secret),
            verify_token=secret(settings.whatsapp_verify_token),
            base=settings.whatsapp_graph_url.rstrip("/"),
            version=settings.whatsapp_graph_version.strip(),
        )


def signature_valide(corps: bytes, entete: str | None, secret_app: str) -> bool:
    """
    La notification vient-elle de Meta ? `X-Hub-Signature-256` vaut « sha256= »
    + HMAC-SHA256 du corps BRUT, clé = secret de l'application. Calculée sur les
    octets reçus, jamais sur un JSON relu (un espace change l'empreinte), et
    comparée à temps constant.
    """
    if not entete or not secret_app or not entete.startswith("sha256="):
        return False
    attendu = hmac.new(secret_app.encode(), corps or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, entete[len("sha256="):].strip().lower())


def signer(corps: bytes, secret_app: str) -> str:
    """L'en-tête que Meta poserait (pour le simulateur et les tests)."""
    return "sha256=" + hmac.new(secret_app.encode(), corps, hashlib.sha256).hexdigest()


class ClientWhatsApp:
    """Un client par processus, créé au lifespan ; sans état, sûr à partager."""

    def __init__(self, config: ConfigWhatsApp, http: httpx.AsyncClient | None = None):
        self.config = config
        self._http = http or httpx.AsyncClient(timeout=DELAI)

    def _url(self, chemin: str) -> str:
        return f"{self.config.base}/{self.config.version}/{chemin.lstrip('/')}"

    async def _appel(self, charge: dict[str, Any]) -> dict[str, Any]:
        entetes = {"Authorization": f"Bearer {self.config.jeton}"}
        url = self._url(f"{self.config.phone_number_id}/messages")
        corps = {"messaging_product": "whatsapp", **charge}
        derniere: ErreurWhatsApp | None = None
        for essai in range(len(ATTENTES) + 1):
            try:
                rep = await self._http.post(url, json=corps, headers=entetes)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # La requête n'est jamais partie : réessayer est sans risque.
                derniere = ErreurWhatsApp(f"connexion : {type(exc).__name__}", passagere=True)
            except httpx.HTTPError as exc:
                # Partie, réponse perdue : Meta a peut-être envoyé. On s'arrête.
                raise ErreurWhatsApp(f"réponse perdue : {type(exc).__name__}",
                                     peut_etre_parti=True) from exc
            else:
                if rep.status_code < 400:
                    try:
                        return rep.json()
                    except ValueError:
                        return {}
                derniere = _erreur(rep)
            if not derniere.passagere or essai == len(ATTENTES):
                break
            await asyncio.sleep(ATTENTES[essai])
        assert derniere is not None
        raise derniere

    @staticmethod
    def _wamid(rendu: dict[str, Any]) -> str:
        messages = rendu.get("messages") or [{}]
        wamid = str(messages[0].get("id") or "")
        if not wamid:
            raise ErreurWhatsApp("Meta a accepté le message sans rendre d'identifiant.")
        return wamid

    async def envoyer_texte(self, a: str, texte: str, *, en_reponse_a: str | None = None,
                            apercu_liens: bool = False) -> str:
        """Un message texte (≤ 4096 caractères). Rend son identifiant (`wamid…`)."""
        if len(texte) > LONGUEUR_MAX:
            raise ValueError("Texte trop long pour un message WhatsApp : le découper avant.")
        charge: dict[str, Any] = {"recipient_type": "individual", "to": a, "type": "text",
                                  "text": {"body": texte, "preview_url": apercu_liens}}
        if en_reponse_a:
            charge["context"] = {"message_id": en_reponse_a}
        return self._wamid(await self._appel(charge))

    async def envoyer_boutons(self, a: str, texte: str, boutons: list[tuple[str, str]], *,
                              en_reponse_a: str | None = None) -> str:
        """
        Un message à boutons de réponse (trois au plus). Chaque bouton :
        (identifiant rendu dans la notification, titre de 20 caractères au plus).
        """
        if len(texte) > LONGUEUR_MAX_BOUTONS:
            raise ValueError("Texte trop long pour un message à boutons (1024 caractères).")
        charge: dict[str, Any] = {
            "recipient_type": "individual", "to": a, "type": "interactive",
            "interactive": {"type": "button", "body": {"text": texte}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": ident[:256], "title": titre[:20]}}
                for ident, titre in boutons[:3]]}}}
        if en_reponse_a:
            charge["context"] = {"message_id": en_reponse_a}
        return self._wamid(await self._appel(charge))

    async def envoyer_modele(self, a: str, nom: str, langue: str,
                             composants: list[dict[str, Any]] | None = None) -> str:
        """
        Un modèle de message approuvé par Meta (`hello_world`, `invitation_appel`…).
        Seule forme permise hors de la fenêtre de 24 h. `langue` est le code
        du modèle chez Meta (« fr », « nl_BE », « en_US »…).
        """
        modele: dict[str, Any] = {"name": nom, "language": {"code": langue}}
        if composants:
            modele["components"] = composants
        return self._wamid(await self._appel(
            {"recipient_type": "individual", "to": a, "type": "template", "template": modele}))

    async def marquer_lu(self, wamid: str, *, saisie: bool = True) -> None:
        """
        Les deux coches bleues, et « en train d'écrire… » sous le nom : l'accusé
        de réception le plus naturel, immédiat et sans un mot de trop.
        L'indicateur tombe seul au bout de 25 s, ou dès qu'un message part.
        """
        charge: dict[str, Any] = {"status": "read", "message_id": wamid}
        if saisie:
            charge["typing_indicator"] = {"type": "text"}
        await self._appel(charge)

    async def fermer(self) -> None:
        await self._http.aclose()


def _erreur(rep: httpx.Response) -> ErreurWhatsApp:
    """Le refus d'une requête, classé : passager ou définitif."""
    code = None
    message = f"HTTP {rep.status_code}"
    try:
        erreur = (rep.json() or {}).get("error") or {}
        code = erreur.get("code")
        if erreur.get("message"):
            message = f"{message} : {erreur['message']}"
    except ValueError:
        pass
    passagere = rep.status_code == 429 or rep.status_code >= 500 or code in CODES_PASSAGERS
    return ErreurWhatsApp(message, code=code, statut=rep.status_code, passagere=passagere)
