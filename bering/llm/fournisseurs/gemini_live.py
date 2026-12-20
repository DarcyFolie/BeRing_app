"""
La voix : Gemini Live sur Vertex, dans UNE région de l'UE (`LIVE_LOCATION`).

Une ligne = une session Live = une partie d'appel. Le reste du code ne voit
jamais un type du SDK : il envoie des octets (PCM 16 kHz) ou un texte, et lit
des `VoixEvenement`. Repris de Bhoa (`live_voice.py`, `onboarding_service.py`),
par le SDK au lieu d'un WebSocket écrit à la main : la configuration est la
même (pas de réflexion, transcription des deux côtés, détection de parole
sensible, 500 ms de silence pour finir un tour).

Pourquoi une session par partie : chaque tour de parole refacture TOUT le
contexte de la session ; une session courte coûte bien moins qu'une longue.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from google import genai
from google.genai import types

from bering.config import Settings
from bering.llm.types import Usage, VoixDemande, VoixEvenement, VoixIndisponible

logger = logging.getLogger(__name__)

TAUX_ENTREE = 16_000     # ce que le navigateur envoie
TAUX_SORTIE = 24_000     # ce que Gemini rend


class LigneGemini:
    """Une session Live ouverte : ce qu'on y envoie, ce qu'on en lit."""

    def __init__(self, session: Any):
        self._session = session
        self.usage = Usage()
        self.coupee = False     # Google a fermé la ligne (ou une erreur l'a fait tomber)

    async def audio(self, pcm: bytes) -> None:
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm, mime_type=f"audio/pcm;rate={TAUX_ENTREE}"))

    async def texte(self, texte: str) -> None:
        """Un tour « écrit » (une consigne de la salle) : Gemini y répond à voix haute."""
        await self._session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=texte)]), turn_complete=True)

    async def evenements(self) -> AsyncIterator[VoixEvenement]:
        """
        Tout ce que dit la ligne, jusqu'à sa fermeture. `receive()` du SDK
        s'arrête à chaque fin de tour : on le relance ; un passage sans aucun
        message veut dire que la connexion est fermée.
        """
        try:
            while True:
                recu = False
                async for message in self._session.receive():
                    recu = True
                    for evenement in self._lire(message):
                        yield evenement
                if not recu:
                    break
        except Exception as exc:   # connexion tombée : la salle rouvre ou termine
            # Le message de Google est un code (« 1006 … abnormal closure [internal] »),
            # jamais une parole : il dit si la coupure vient de chez eux.
            logger.warning("[voix] Ligne tombée (%s : %s).", type(exc).__name__,
                           str(exc).replace("\n", " ")[:160])
        self.coupee = True

    def _lire(self, message: Any) -> list[VoixEvenement]:
        sortie: list[VoixEvenement] = []
        meta = getattr(message, "usage_metadata", None)
        if meta is not None:
            # Chaque trame porte l'usage de SON tour : on additionne (Bhoa).
            self.usage.input_tokens += int(meta.prompt_token_count or 0)
            self.usage.output_tokens += int(getattr(meta, "response_token_count", None)
                                            or getattr(meta, "candidates_token_count", None)
                                            or 0)
        contenu = getattr(message, "server_content", None)
        if contenu is None:
            return sortie
        if contenu.interrupted:
            sortie.append(VoixEvenement("interrompu"))
        if contenu.input_transcription and contenu.input_transcription.text:
            sortie.append(VoixEvenement("membre", texte=contenu.input_transcription.text))
        if contenu.model_turn and contenu.model_turn.parts:
            for partie in contenu.model_turn.parts:
                donnees = getattr(partie.inline_data, "data", None) if partie.inline_data else None
                if donnees:
                    sortie.append(VoixEvenement("audio", audio=donnees))
        if contenu.output_transcription and contenu.output_transcription.text:
            sortie.append(VoixEvenement("bering", texte=contenu.output_transcription.text))
        if contenu.turn_complete:
            sortie.append(VoixEvenement("fin_tour"))
        return sortie


class GeminiLive:
    nom = "gemini"

    def __init__(self, client: Any, modele: str, voix: str, projet: str, region: str):
        self.client = client
        self.modele = modele
        self.voix = voix
        self._chemin = f"projects/{projet}/locations/{region}/publishers/google/models/{modele}"

    @classmethod
    def depuis(cls, settings: Settings) -> GeminiLive | None:
        """Seulement par Vertex, avec un projet : l'API Developer n'a pas de région."""
        if not (settings.google_genai_use_vertexai and settings.google_cloud_project):
            return None
        client = genai.Client(vertexai=True, project=settings.google_cloud_project,
                              location=settings.live_location)
        return cls(client, settings.live_model, settings.live_voice,
                   settings.google_cloud_project, settings.live_location)

    def _config(self, demande: VoixDemande) -> types.LiveConnectConfig:
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=demande.system,
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                    voice_name=demande.voice or self.voix))),
            thinking_config=types.ThinkingConfig(thinking_budget=0),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                    prefix_padding_ms=300, silence_duration_ms=500)),
        )

    @asynccontextmanager
    async def ouvrir(self, demande: VoixDemande) -> AsyncIterator[LigneGemini]:
        try:
            connexion = self.client.aio.live.connect(model=self._chemin,
                                                     config=self._config(demande))
            session = await connexion.__aenter__()
        except Exception as exc:
            logger.warning("[voix] Ouverture refusée (%s : %s).", type(exc).__name__,
                           str(exc).replace("\n", " ")[:160])
            raise VoixIndisponible("ouverture") from None
        ligne = LigneGemini(session)
        try:
            yield ligne
        finally:
            try:
                await connexion.__aexit__(None, None, None)
            except Exception:  # noqa: S110 — fermeture au mieux
                pass

    async def fermer(self) -> None:
        aclose = getattr(self.client.aio, "aclose", None)
        if aclose is not None:
            await aclose()
