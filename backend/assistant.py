"""OMNIA EXCHANGE conversational assistant powered by OpenAI Responses + read-only CoinGecko MCP."""
from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/assistant", tags=["omnia-assistant"])
logger = logging.getLogger("omnia.assistant")

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6.2-sol"
OPENAI_TIMEOUT = httpx.Timeout(45.0, connect=8.0)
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


def _extract_response_text(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    for item in payload.get("output", []):
        if item.get("type") != "message" or item.get("role") != "assistant":
            continue
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                parts.append(content["text"])
    return "\n".join(part for part in parts if part).strip()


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
        "notice": (
            "L'assistant est prêt à répondre." if os.getenv("OPENAI_API_KEY", "").strip()
            else "Le moteur OpenAI doit être configuré côté serveur pour activer la conversation."
        ),
    }


@router.post("/chat")
async def assistant_chat(body: AssistantChatRequest, request: Request) -> dict[str, Any]:
    """Answer one text turn using OpenAI and read-only CoinGecko MCP tools."""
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

    history = body.history[-MAX_HISTORY_MESSAGES:]
    input_messages: list[dict[str, Any]] = []
    for entry in history:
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
    request_payload = {
        "model": model,
        "instructions": _system_instructions(),
        "input": input_messages,
        "tools": _mcp_tools(),
        "reasoning": {"effort": os.getenv("OPENAI_REASONING_EFFORT", "low").strip() or "low"},
        "max_output_tokens": 900,
        "store": False,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=OPENAI_TIMEOUT, follow_redirects=False) as client:
            response = await client.post(OPENAI_RESPONSES_URL, headers=headers, json=request_payload)
            if response.status_code == 401:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "OPENAI_AUTH_FAILED",
                        "message": "OpenAI a refusé la clé configurée. Vérifiez OPENAI_API_KEY dans Vercel.",
                    },
                )
            if response.status_code == 429:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "OPENAI_QUOTA_OR_RATE_LIMIT",
                        "message": "Le service OpenAI a atteint une limite temporaire. Réessayez plus tard.",
                    },
                )
            response.raise_for_status()
            payload = response.json()
    except HTTPException:
        raise
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail={
                "code": "ASSISTANT_TIMEOUT",
                "message": "Les services conversationnels ont mis trop de temps à répondre. Réessayez.",
            },
        ) from None
    except httpx.HTTPStatusError as exc:
        logger.warning("OpenAI Responses API returned HTTP %s", exc.response.status_code)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "OPENAI_UPSTREAM_ERROR",
                "message": "OpenAI est momentanément indisponible.",
            },
        ) from None
    except (httpx.HTTPError, ValueError):
        logger.exception("OpenAI Responses API request failed")
        raise HTTPException(
            status_code=502,
            detail={
                "code": "ASSISTANT_PROVIDER_ERROR",
                "message": "Impossible de joindre le moteur conversationnel pour le moment.",
            },
        ) from None

    answer = _extract_response_text(payload)
    if not answer:
        logger.warning(
            "OpenAI response contained no assistant text (response_id=%s, status=%s)",
            payload.get("id"),
            payload.get("status"),
        )
        raise HTTPException(
            status_code=502,
            detail={
                "code": "ASSISTANT_EMPTY_RESPONSE",
                "message": "Le moteur n'a pas fourni de réponse exploitable. Vous pouvez réessayer.",
            },
        )

    tools_used = sorted(
        {
            item.get("name") or item.get("server_label") or "outil CoinGecko"
            for item in payload.get("output", [])
            if item.get("type") == "mcp_call"
        }
    )
    return {
        "answer": answer,
        "model": model,
        "provider": "OpenAI Responses API",
        "tools_used": tools_used,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "conversation_storage": "disabled",
    }
