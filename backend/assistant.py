"""OMNIA EXCHANGE conversational assistant powered by OpenAI Responses + read-only CoinGecko MCP."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import parse_qs, urlparse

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
_last_rate_limit_prune = 0.0


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[ConversationMessage] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)


def _build_input_messages(
    history: list[ConversationMessage],
    current_message: str,
) -> list[dict[str, Any]]:
    """Build a Responses transcript with role-compatible text content.

    The Responses API accepts previous assistant turns as plain text (or
    returned output items). Sending an input_text content block with role
    assistant can be rejected with HTTP 400, even though user input_text is
    valid. Keep user content typed and replay assistant text as a string.
    """
    messages: list[dict[str, Any]] = []
    for entry in history[-MAX_HISTORY_MESSAGES:]:
        text = entry.content.strip()
        if not text:
            continue
        if entry.role == "assistant":
            messages.append({"role": "assistant", "content": text})
        else:
            messages.append(
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": text}],
                }
            )

    messages.append(
        {
            "role": "user",
            "content": [{"type": "input_text", "text": current_message.strip()}],
        }
    )
    return messages


def _system_instructions() -> str:
    """Build instructions at request time so the date does not go stale."""
    current_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    financialdata_guidance = (
        "Le serveur MCP FinancialData.Net est activé : utilise-le pour les historiques OHLCV, "
        "les données crypto à la minute et les informations financières disponibles selon "
        "l'abonnement. Croise les données avec CoinGecko uniquement lorsque cela est pertinent, "
        "et indique toujours la source, la date et la granularité. "
        if _financialdata_mcp_url()
        else "Le serveur MCP FinancialData.Net n'est pas activé : n'affirme jamais y avoir accès "
        "et ne fabrique aucune donnée qui en proviendrait. "
    )
    return f"""Tu es l'assistant pédagogique et informatif d'OMNIA EXCHANGE, un portail malgache de consultation des marchés numériques.
Réponds en français clair et professionnel, en vouvoyant l'utilisateur, sauf s'il écrit dans une autre langue.
Ton rôle est d'expliquer les notions, d'aider à lire les données publiques et de décrire les caractéristiques des actifs et des marchés.
Pour toute question sur un cours actuel, une capitalisation, un volume, une tendance ou des données on-chain, interroge les outils CoinGecko disponibles plutôt que de deviner. Précise la source et l'heure de collecte si elles sont fournies. Distingue les statistiques mondiales d'une activité propre à OMNIA.
Utilise le serveur CoinGecko Docs MCP pour les questions relatives aux endpoints, paramètres, formats, quotas et authentification de l'API. Ce serveur documente l'API et ne constitue pas une source de prix en direct.
{financialdata_guidance}
Si une source est indisponible, dis-le clairement et ne fabrique aucun chiffre, graphique, date ou citation. Distingue USD, MGA et taux de change de référence.
Explique les risques et les mécanismes de façon neutre et pédagogique. Ne recommande jamais d'acheter, de vendre ou de conserver un actif, ne prédis pas les prix et ne fournis pas de conseil financier personnalisé.
OMNIA est un prototype informatif en lecture seule : aucune transaction, aucun ordre, aucun dépôt, retrait, portefeuille ou conservation d'actifs ne sont possibles.
Ne demande jamais de clé API, mot de passe, phrase de récupération, clé privée ou donnée sensible. Ne révèle jamais les secrets serveur.
Les réponses doivent rester concises, structurées et accessibles. Date de référence serveur : {current_date}."""


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def _enforce_best_effort_rate_limit(request: Request) -> None:
    """Apply a per-instance safeguard and prune inactive client buckets."""
    global _last_rate_limit_prune

    key = _client_key(request)
    now = time.monotonic()

    # Serverless instances are short-lived, but a warm instance must not keep
    # one empty deque forever for every distinct client address it has seen.
    if now - _last_rate_limit_prune >= 60:
        expired = [
            client_key
            for client_key, events in _request_times.items()
            if not events or now - events[-1] > 60
        ]
        for client_key in expired:
            _request_times.pop(client_key, None)
        _last_rate_limit_prune = now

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


def _financialdata_mcp_url() -> str | None:
    """Return the optional FDN MCP URL only when its public-display license gate is set.

    FinancialData.Net requires its API key in the MCP URL query string. The URL
    is sent to OpenAI as part of the Responses tool configuration, so it must
    remain a Sensitive server-side variable and must never be logged or exposed.
    """
    raw_url = os.getenv("FINANCIALDATA_MCP_URL", "").strip()
    public_display_allowed = os.getenv("FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED", "").strip().lower() == "true"
    if not raw_url or not public_display_allowed:
        return None

    try:
        parsed = urlparse(raw_url)
        query = parse_qs(parsed.query)
    except ValueError:
        return None

    if (
        parsed.scheme != "https"
        or parsed.hostname != "financialdata.net"
        or parsed.path.rstrip("/") != "/mcp"
        or not query.get("key")
        or not any(value.strip() for value in query["key"])
    ):
        return None

    return raw_url


def _mcp_tools() -> list[dict[str, Any]]:
    # CoinGecko remains the default public data source. FinancialData.Net is
    # optional and only attached after an explicit external-display license
    # confirmation, because this assistant can return data to platform users.
    tools = [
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

    financialdata_url = _financialdata_mcp_url()
    if financialdata_url:
        tools.append(
            {
                "type": "mcp",
                "server_label": "financialdata_market_data",
                "server_description": (
                    "Source FinancialData.Net en lecture seule pour les données financières "
                    "structurées autorisées par l'abonnement : historiques crypto OHLCV, "
                    "données à la minute, cotations et autres jeux documentés. "
                    "Toujours préciser la source, la date et la granularité. "
                    "Aucune opération de marché n'est disponible."
                ),
                "server_url": financialdata_url,
                "require_approval": "never",
                "allowed_tools": {"read_only": True},
            }
        )

    return tools


def _sse(event: str, data: dict[str, Any]) -> str:
    """Serialize one Server-Sent Event without exposing provider credentials."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _provider_error_details(payload: Any) -> dict[str, str]:
    """Extract only non-secret diagnostic fields from an OpenAI error payload."""
    if not isinstance(payload, dict):
        return {}
    error = payload.get("error", payload)
    if not isinstance(error, dict):
        return {}
    details: dict[str, str] = {}
    for field in ("type", "code", "param", "message", "reason"):
        value = error.get(field)
        if isinstance(value, str) and value:
            details[field] = value[:500]
    return details


def _provider_error_message(status_code: int) -> tuple[str, str]:
    """Return a safe, actionable French message without leaking provider payloads."""
    if status_code == 400:
        return (
            "OPENAI_BAD_REQUEST",
            "OpenAI a rejeté la requête (HTTP 400). Le paramètre concerné et le motif technique sont consignés côté serveur.",
        )
    if status_code == 401:
        return (
            "OPENAI_AUTH_FAILED",
            "OpenAI a refusé l'authentification. Vérifiez la clé serveur dans Vercel.",
        )
    if status_code == 403:
        return (
            "OPENAI_PERMISSION_DENIED",
            "Le projet OpenAI n'est pas autorisé à utiliser ce modèle ou cette fonctionnalité.",
        )
    if status_code == 404:
        return (
            "OPENAI_RESOURCE_NOT_FOUND",
            "Le modèle ou la ressource OpenAI demandée n'a pas été trouvé.",
        )
    if status_code == 429:
        return (
            "OPENAI_QUOTA_OR_RATE_LIMIT",
            "OpenAI a renvoyé une limite de requêtes ou de quota. Vérifiez l'utilisation et réessayez plus tard.",
        )
    if status_code >= 500:
        return (
            "OPENAI_PROVIDER_UNAVAILABLE",
            "Le service OpenAI rencontre momentanément une erreur. Réessayez dans un instant.",
        )
    return (
        "OPENAI_UPSTREAM_ERROR",
        "OpenAI n'a pas accepté la requête. Consultez le diagnostic serveur avant de réessayer.",
    )


def _log_provider_failure(
    stage: str,
    details: dict[str, str],
    request_id: str | None,
    *,
    status_code: int | None = None,
) -> None:
    """Log provider diagnostics only; never log prompts, headers or API keys."""
    message = details.get("message", "")
    message = re.sub(r"(?i)Bearer\s+\S+", "Bearer [redacted]", message)
    message = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted-key]", message)
    message = " ".join(message.split())[:240]
    logger.warning(
        "OpenAI failure stage=%s status=%s type=%s code=%s param=%s request_id=%s message=%s",
        stage,
        status_code if status_code is not None else "stream",
        details.get("type", "unknown"),
        details.get("code", "unknown"),
        details.get("param", "unknown"),
        (request_id or "unavailable")[:120],
        message or "no provider message",
    )


@router.get("/status")
async def assistant_status() -> dict[str, Any]:
    """Expose configuration state only; never expose credentials."""
    configured = bool(os.getenv("OPENAI_API_KEY", "").strip())
    return {
        # "available" means configured, not that an outbound API health check
        # has been performed. The provider is verified when a chat request runs.
        "available": configured,
        "configured": configured,
        "provider": "OpenAI Responses API",
        "model": os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        "knowledge_server": "CoinGecko Docs MCP",
        "data_server": "CoinGecko public API MCP",
        "financialdata_mcp": {
            "configured": bool(_financialdata_mcp_url()),
            "url_configured": bool(os.getenv("FINANCIALDATA_MCP_URL", "").strip()),
            "public_display_authorized": os.getenv("FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED", "").strip().lower() == "true",
            "access_mode": "read_only",
        },
        "conversation_storage": "disabled",
        "streaming": True,
        "notice": (
            "Clé OpenAI configurée côté serveur. La connexion réelle sera vérifiée lors de l'envoi."
            if configured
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

    input_messages = _build_input_messages(body.history, clean_message)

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
        mcp_failures = 0
        request_ref = request.headers.get("x-vercel-id") or request.headers.get("x-request-id") or "unavailable"

        try:
            async with httpx.AsyncClient(timeout=OPENAI_TIMEOUT, follow_redirects=False) as client:
                async with client.stream(
                    "POST",
                    OPENAI_RESPONSES_URL,
                    headers=headers,
                    json=request_payload,
                ) as upstream:
                    provider_request_id = (
                        upstream.headers.get("x-request-id")
                        or upstream.headers.get("openai-request-id")
                        or request_ref
                    )

                    if upstream.status_code < 200 or upstream.status_code >= 300:
                        raw_body = await upstream.aread()
                        try:
                            provider_payload = json.loads(raw_body)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            provider_payload = {}
                        details = _provider_error_details(provider_payload)
                        _log_provider_failure(
                            "http",
                            details,
                            provider_request_id,
                            status_code=upstream.status_code,
                        )
                        code, message = _provider_error_message(upstream.status_code)
                        yield _sse(
                            "error",
                            {"code": code, "message": message},
                        )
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
                            logger.warning("Ignored malformed OpenAI SSE data line")
                            continue

                        event_type = item.get("type") if isinstance(item, dict) else None

                        if event_type in {"response.output_text.delta", "response.refusal.delta"}:
                            delta = item.get("delta")
                            if isinstance(delta, str) and delta:
                                yield _sse("delta", {"delta": delta})

                        elif event_type in {
                            "response.mcp_list_tools.failed",
                            "response.mcp_call.failed",
                        }:
                            mcp_failures += 1
                            logger.warning(
                                "CoinGecko MCP event failed event=%s request_id=%s",
                                event_type,
                                provider_request_id[:120],
                            )

                        elif event_type == "response.completed":
                            response_data = item.get("response") or {}
                            output_items = response_data.get("output") or []
                            tools_used = sorted(
                                {
                                    output.get("name") or output.get("server_label") or "outil CoinGecko"
                                    for output in output_items
                                    if isinstance(output, dict) and output.get("type") == "mcp_call"
                                }
                            )
                            logger.info(
                                "Assistant response completed model=%s mcp_failures=%s tools_used=%s request_id=%s",
                                model,
                                mcp_failures,
                                ",".join(tools_used) or "none",
                                provider_request_id[:120],
                            )
                            yield _sse(
                                "done",
                                {
                                    "model": model,
                                    "tools_used": tools_used,
                                    "mcp_failures": mcp_failures,
                                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                    "conversation_storage": "disabled",
                                },
                            )
                            completed = True
                            break

                        elif event_type in {"response.failed", "response.incomplete", "response.cancelled", "error"}:
                            response_data = item.get("response") or {}
                            details = _provider_error_details(
                                item.get("error")
                                or response_data.get("error")
                                or response_data.get("incomplete_details")
                                or {}
                            )
                            _log_provider_failure(
                                event_type,
                                details,
                                provider_request_id,
                            )
                            if event_type == "response.incomplete":
                                code = "OPENAI_RESPONSE_INCOMPLETE"
                                message = "La réponse a été interrompue avant son achèvement. Vous pouvez réduire la question ou réessayer."
                            elif event_type == "response.cancelled":
                                code = "OPENAI_RESPONSE_CANCELLED"
                                message = "La génération a été interrompue. Veuillez réessayer."
                            else:
                                code = "OPENAI_GENERATION_FAILED"
                                message = "OpenAI n'a pas pu terminer la réponse. Le diagnostic technique est consigné côté serveur."
                            yield _sse("error", {"code": code, "message": message})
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
            logger.warning("Assistant timed out request_id=%s", request_ref[:120])
            yield _sse(
                "error",
                {
                    "code": "ASSISTANT_TIMEOUT",
                    "message": "Le moteur conversationnel a mis trop de temps à répondre. Réessayez.",
                },
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "Assistant upstream connection failed error_type=%s request_id=%s",
                type(exc).__name__,
                request_ref[:120],
            )
            yield _sse(
                "error",
                {
                    "code": "ASSISTANT_PROVIDER_ERROR",
                    "message": "Impossible de maintenir la connexion au moteur conversationnel.",
                },
            )
        except Exception as exc:
            logger.error(
                "Unexpected assistant stream error error_type=%s request_id=%s",
                type(exc).__name__,
                request_ref[:120],
            )
            yield _sse(
                "error",
                {
                    "code": "ASSISTANT_INTERNAL_ERROR",
                    "message": "Une erreur interne a interrompu la réponse. Consultez les journaux de diagnostic.",
                },
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Content-Type-Options": "nosniff",
        },
    )
