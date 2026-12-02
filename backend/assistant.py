"""OMNIA EXCHANGE conversational assistant powered by OpenAI Responses + read-only CoinGecko MCP."""
from __future__ import annotations

import json
import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/assistant", tags=["omnia-assistant"])
logger = logging.getLogger("omnia.assistant")

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6-luna"
OPENAI_TIMEOUT = httpx.Timeout(90.0, connect=8.0)
MAX_MESSAGE_CHARS = 1200
MAX_HISTORY_MESSAGES = 8
MAX_REQUESTS_PER_MINUTE = 10

# Best-effort per-instance guard. Vercel Functions are stateless and may scale
# horizontally; configure an edge/WAF rate limit for a strict global limit.
_request_times: dict[str, deque[float]] = defaultdict(deque)


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[ConversationMessage] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)


def _system_instructions() -> str:
    """Build instructions at request time so the date does not go stale."""
    current_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""Tu es l'assistant pédagogique et informatif d'OMNIA EXCHANGE, un portail malgache de consultation des marchés numériques.
Réponds en français clair et professionnel, en vouvoyant l'utilisateur, sauf s'il écrit dans une autre langue.
Ton rôle est d'expliquer les notions, d'aider à lire les données publiques et de décrire les caractéristiques des actifs et des marchés.
Pour toute question sur un cours actuel, une capitalisation, un volume, une tendance ou des données on-chain, interroge les outils CoinGecko disponibles plutôt que de deviner. Précise la source et l'heure de collecte si elles sont fournies. Distingue les statistiques mondiales d'une activité propre à OMNIA.
Utilise le serveur CoinGecko Docs MCP pour les questions relatives aux endpoints, paramètres, formats, quotas et authentification de l'API. Ce serveur documente l'API et ne constitue pas une source de prix en direct.
Si une source est indisponible, dis-le clairement et ne fabrique aucun chiffre, graphique, date ou citation. Distingue USD, MGA et taux de change de référence.
Explique les risques et les mécanismes de façon neutre et pédagogique. Ne recommande jamais d'acheter, de vendre ou de conserver un actif, ne prédis pas les prix et ne fournis pas de conseil financier personnalisé.
OMNIA est un prototype informatif en lecture seule : aucune transaction, aucun ordre, aucun dépôt, retrait, portefeuille ou conservation d'actifs ne sont possibles.
Ne demande jamais de clé API, mot de passe, phrase de récupération, clé privée ou donnée sensible. Ne révèle jamais les secrets serveur.
Les réponses doivent rester concises, structurées et accessibles. Date de référence serveur : {current_date}."""


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def _enforce_best_effort_rate_limit(request: Request) -> None:
    key = _client_key(request)
    now = time.monotonic()
    events = _request_times[key]
    while events and now - events[0] > 60:
        events.popleft()
    if len(events) >= MAX_REQUESTS_PER_MINUTE:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "ASSISTANT_RATE_LIMIT",
                "message": "Trop de demandes rapprochées. Veuillez patienter une minute avant de réessayer.",
            },
        )
    events.append(now)


def _mcp_tools() -> list[dict[str, Any]]:
    # Both servers are public, official CoinGecko endpoints. The data server
    # is the free public MCP; it can be rate-limited independently of the
    # CoinGecko Demo REST key used by OMNIA's existing market endpoints.
    return [
        {
            "type": "mcp",
            "server_label": "coingecko_docs",
            "server_description": (
                "Recherche dans la documentation technique officielle CoinGecko. "
                "Pour endpoints, paramètres, authentification, quotas et guides; "
                "ne fournit pas de cours en direct."
            ),
            "server_url": os.getenv("COINGECKO_DOCS_MCP_URL", "https://docs.coingecko.com/mcp").strip(),
            "require_approval": "never",
            "allowed_tools": {"read_only": True},
        },
        {
            "type": "mcp",
            "server_label": "coingecko_market_data",
            "server_description": (
                "Consultation en lecture seule des prix publics, marchés, historiques "
                "et données on-chain CoinGecko / GeckoTerminal."
            ),
            "server_url": os.getenv("COINGECKO_API_MCP_URL", "https://mcp.api.coingecko.com/mcp").strip(),
            "require_approval": "never",
            "allowed_tools": {"read_only": True},
        },
    ]


def _sse(event: str, data: dict[str, Any]) -> str:
    """Serialize one Server-Sent Event without exposing provider credentials."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _provider_error_message(status_code: int) -> tuple[str, str]:
    if status_code == 401:
        return (
            "OPENAI_AUTH_FAILED",
            "OpenAI a refusé la clé configurée. Vérifiez la clé serveur dans Vercel.",
        )
    if status_code == 403:
        return (
            "OPENAI_PERMISSION_DENIED",
            "Le projet OpenAI n'est pas autorisé à utiliser ce modèle ou cet endpoint.",
        )
    if status_code == 429:
        return (
            "OPENAI_QUOTA_OR_RATE_LIMIT",
            "OpenAI a renvoyé une limite de requêtes ou de quota. Vérifiez l'utilisation et réessayez plus tard.",
        )
    return (
        "OPENAI_UPSTREAM_ERROR",
        "Le service OpenAI est momentanément indisponible.",
    )


@router.get("/status")
async def assistant_status() -> dict[str, Any]:
    """Expose configuration state only; never expose credentials."""
    return {
        "available": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "provider": "OpenAI Responses API",
        "model": os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        "knowledge_server": "CoinGecko Docs MCP",
        "data_server": "CoinGecko public API MCP",
        "conversation_storage": "disabled",
        "streaming": True,
        "notice": (
            "L'assistant est prêt à répondre." if os.getenv("OPENAI_API_KEY", "").strip()
            else "Le moteur OpenAI doit être configuré côté serveur pour activer la conversation."
        ),
    }


@router.post("/chat")
async def assistant_chat(body: AssistantChatRequest, request: Request) -> StreamingResponse:
    """Stream one assistant turn using OpenAI Responses and read-only CoinGecko MCP tools."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "OPENAI_API_KEY_REQUIRED",
                "message": (
                    "Le moteur conversationnel n'est pas encore configuré. "
                    "Ajoutez OPENAI_API_KEY dans les variables sensibles Vercel."
                ),
            },
        )

    _enforce_best_effort_rate_limit(request)

    clean_message = body.message.strip()
    if not clean_message:
        raise HTTPException(status_code=422, detail="Votre message est vide.")

    input_messages: list[dict[str, Any]] = []
    for entry in body.history[-MAX_HISTORY_MESSAGES:]:
        text = entry.content.strip()
        if text:
            input_messages.append(
                {
                    "role": entry.role,
                    "content": [{"type": "input_text", "text": text}],
                }
            )
    input_messages.append(
        {
            "role": "user",
            "content": [{"type": "input_text", "text": clean_message}],
        }
    )

    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    reasoning_effort = os.getenv("OPENAI_REASONING_EFFORT", "medium").strip() or "medium"
    service_tier = os.getenv("OPENAI_SERVICE_TIER", "default").strip() or "default"

    request_payload = {
        "model": model,
        "service_tier": service_tier,
        "instructions": _system_instructions(),
        "input": input_messages,
        "tools": _mcp_tools(),
        "reasoning": {"effort": reasoning_effort, "summary": "auto"},
        "max_output_tokens": 900,
        "stream": True,
        "store": False,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    async def generate():
        completed = False
        try:
            async with httpx.AsyncClient(timeout=OPENAI_TIMEOUT, follow_redirects=False) as client:
                async with client.stream(
                    "POST",
                    OPENAI_RESPONSES_URL,
                    headers=headers,
                    json=request_payload,
                ) as upstream:
                    if upstream.status_code < 200 or upstream.status_code >= 300:
                        code, message = _provider_error_message(upstream.status_code)
                        logger.warning("OpenAI Responses API returned HTTP %s", upstream.status_code)
                        yield _sse("error", {"code": code, "message": message})
                        return

                    async for line in upstream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw_data = line[5:].strip()
                        if not raw_data or raw_data == "[DONE]":
                            continue
                        try:
                            item = json.loads(raw_data)
                        except json.JSONDecodeError:
                            continue

                        event_type = item.get("type")
                        if event_type in {"response.output_text.delta", "response.refusal.delta"}:
                            delta = item.get("delta")
                            if isinstance(delta, str) and delta:
                                yield _sse("delta", {"delta": delta})
                        elif event_type == "response.completed":
                            response_data = item.get("response", {})
                            tools_used = sorted(
                                {
                                    output.get("name") or output.get("server_label") or "outil CoinGecko"
                                    for output in response_data.get("output", [])
                                    if output.get("type") == "mcp_call"
                                }
                            )
                            yield _sse(
                                "done",
                                {
                                    "model": model,
                                    "tools_used": tools_used,
                                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                    "conversation_storage": "disabled",
                                },
                            )
                            completed = True
                            break
                        elif event_type in {"response.failed", "error"}:
                            logger.warning("OpenAI Responses stream ended with event %s", event_type)
                            yield _sse(
                                "error",
                                {
                                    "code": "OPENAI_GENERATION_FAILED",
                                    "message": "La génération de la réponse a échoué. Veuillez réessayer.",
                                },
                            )
                            return

            if not completed:
                yield _sse(
                    "error",
                    {
                        "code": "OPENAI_STREAM_INTERRUPTED",
                        "message": "Le flux de réponse s'est interrompu avant sa fin. Veuillez réessayer.",
                    },
                )
        except httpx.TimeoutException:
            yield _sse(
                "error",
                {
                    "code": "ASSISTANT_TIMEOUT",
                    "message": "Le moteur conversationnel a mis trop de temps à répondre. Réessayez.",
                },
            )
        except httpx.HTTPError:
            logger.warning("OpenAI Responses streaming connection failed")
            yield _sse(
                "error",
                {
                    "code": "ASSISTANT_PROVIDER_ERROR",
                    "message": "Impossible de maintenir la connexion au moteur conversationnel.",
                },
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
