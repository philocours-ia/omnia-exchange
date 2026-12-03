"""OMNIA EXCHANGE — FastAPI backend.

This API is intentionally read-only in this stage:
- health diagnostics
- public market quotes (CoinGecko + USD/MGA reference rate)
- sample editorial cards

It does not provide accounts, orders, deposits, withdrawals, wallets, or custody.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.guide import router as guide_router
from backend.history import router as history_router
from backend.platform import router as platform_router
from backend.onchain import router as onchain_router
from backend.assistant import router as assistant_router
from backend.assets import normalize_market_asset, router as assets_router
from backend.dex import router as dex_router
from backend.coingecko import get_coingecko_config

logger = logging.getLogger("omnia.api")

ROOT_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT_DIR / "frontend"

FRANKFURTER_RATE_API = "https://api.frankfurter.dev/v2/rate/USD/MGA"

def _read_ttl(name: str, default: int, minimum: int) -> int:
    """Read a cache duration safely so a malformed env value cannot break startup."""
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        logger.warning("Invalid %s value; using default=%s", name, default)
        value = default
    return max(minimum, value)


def _finite_float(value: Any) -> float | None:
    """Convert a provider value while rejecting NaN and infinity."""
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


MARKET_CACHE_TTL_SECONDS = _read_ttl("MARKET_CACHE_TTL_SECONDS", 90, 30)
FX_CACHE_TTL_SECONDS = _read_ttl("FX_CACHE_TTL_SECONDS", 21600, 300)
HTTP_TIMEOUT_SECONDS = 12.0

NEWS_EXAMPLES: list[dict[str, str]] = [
    {
        "category": "PÉDAGOGIE",
        "title": "Comprendre la volatilité avant de lire un graphique",
        "summary": "Un repère pédagogique pour distinguer variation de prix, risque et horizon d'observation.",
        "source": "Rédaction OMNIA · exemple",
        "date": "Article de démonstration",
        "tag": "ÉDUCATION",
    },
    {
        "category": "ÉCONOMIE MALGACHE",
        "title": "Pourquoi le taux USD/MGA doit être daté et sourcé",
        "summary": "Les cours de référence, les taux indicatifs et les prix réellement proposés ne sont pas interchangeables.",
        "source": "Rédaction OMNIA · exemple",
        "date": "Article de démonstration",
        "tag": "MADAGASCAR",
    },
    {
        "category": "SÉCURITÉ",
        "title": "Les bons réflexes face aux faux supports et aux liens suspects",
        "summary": "Vérifier le domaine, ne jamais partager ses codes et contacter le support par les canaux officiels.",
        "source": "Rédaction OMNIA · exemple",
        "date": "Article de démonstration",
        "tag": "PROTECTION",
    },
]

app = FastAPI(
    title="OMNIA EXCHANGE API",
    description=(
        "API de consultation en lecture seule pour les données publiques de marché. "
        "Aucune opération financière ou conservation d'actifs n'est exposée."
    ),
    version="0.2.0",
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)

_market_cache: dict[str, Any] | None = None
_market_cache_expires_at = 0.0
_market_cache_lock = asyncio.Lock()

_fx_cache: dict[str, Any] | None = None
_fx_cache_expires_at = 0.0
_fx_cache_lock = asyncio.Lock()


def utc_now() -> str:
    """Return an ISO-8601 timestamp in UTC."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def request_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """Fetch JSON from a trusted upstream provider with bounded timeouts."""
    response = await client.get(url, params=params, headers=headers)
    response.raise_for_status()
    return response.json()


async def get_usd_mga_reference(client: httpx.AsyncClient) -> dict[str, Any]:
    """Get the official BFM reference when available, otherwise Frankfurter's blend."""
    global _fx_cache, _fx_cache_expires_at

    if _fx_cache and time.monotonic() < _fx_cache_expires_at:
        return _fx_cache

    async with _fx_cache_lock:
        if _fx_cache and time.monotonic() < _fx_cache_expires_at:
            return _fx_cache

        provider_name = "BFM"
        try:
            payload = await request_json(
                client,
                FRANKFURTER_RATE_API,
                params={"providers": "BFM"},
            )
            if not isinstance(payload, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            rate = _finite_float(payload.get("rate"))
            if rate is None or rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            rate_date = payload.get("date")
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            # Keep the public market view available if the BFM-specific pair
            # is temporarily unavailable. The response records this fallback.
            payload = await request_json(client, FRANKFURTER_RATE_API)
            if not isinstance(payload, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            rate = _finite_float(payload.get("rate"))
            if rate is None or rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            rate_date = payload.get("date")
            provider_name = "Frankfurter blend"

        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("The USD/MGA reference rate must be positive and finite.")

        _fx_cache = {
            "rate": rate,
            "date": rate_date,
            "provider": provider_name,
            "source": "Frankfurter",
        }
        _fx_cache_expires_at = time.monotonic() + FX_CACHE_TTL_SECONDS
        return _fx_cache


async def fetch_market_payload(client: httpx.AsyncClient) -> dict[str, Any]:
    """Fetch the six highest-ranked available crypto assets and convert fresh quotes to MGA."""
    coingecko = get_coingecko_config()
    market_url = f"{coingecko.base_url}/coins/markets"
    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": "6",
        "page": "1",
        "sparkline": "false",
        "price_change_percentage": "24h",
    }

    crypto_rows, fx = await asyncio.gather(
        request_json(client, market_url, params=params, headers=coingecko.headers),
        get_usd_mga_reference(client),
    )
    if not isinstance(crypto_rows, list) or not crypto_rows:
        raise ValueError("CoinGecko returned an empty market response.")

    fx_rate = _finite_float(fx.get("rate")) if isinstance(fx, dict) else None
    colors = {
        "BTC": "#f7931a", "ETH": "#a9a9ff", "USDT": "#26a17b",
        "BNB": "#f3ba2f", "SOL": "#9b82ff", "XRP": "#4f83cc",
        "USDC": "#2775ca", "ADA": "#3b82f6", "DOGE": "#c2a633",
    }
    converted_assets: list[dict[str, Any]] = []
    for row in crypto_rows:
        if not isinstance(row, dict):
            continue
        asset = normalize_market_asset(row, fx_rate)
        if asset is None:
            continue
        asset["color"] = colors.get(asset["symbol"], "#777777")
        if asset["symbol"] == "BTC":
            asset["icon"] = "₿"
        elif asset["symbol"] == "USDT":
            asset["icon"] = "₮"
        else:
            asset["icon"] = asset["name"][:1].upper()
        converted_assets.append(asset)

    if not converted_assets:
        raise ValueError("CoinGecko returned no usable market assets.")

    timestamps = [
        row.get("last_updated")
        for row in crypto_rows
        if isinstance(row, dict) and row.get("last_updated")
    ]

    return {
        "demo": False,
        "coingecko_api_plan": coingecko.plan,
        "quote_currency": "MGA",
        "quote_label": "Ariary",
        "assets": converted_assets,
        "usdMgaRate": fx_rate,
        "fxDate": fx.get("date") if fx else None,
        "fxProvider": fx.get("provider") if fx else None,
        "cryptoUpdatedAt": max(timestamps) if timestamps else None,
        "fetchedAt": utc_now(),
        "sources": {
            "crypto": "CoinGecko",
            "fx": fx.get("source", "Frankfurter") if fx else None,
        },
        "notice": "Sélection dynamique des six actifs les mieux classés par capitalisation. Les cours âgés de plus d'une heure ou sans horodatage ne sont pas affichés.",
    }


@app.get("/api/coingecko/status")
async def coingecko_status() -> dict[str, Any]:
    """Report the selected CoinGecko plan without exposing API credentials."""
    config = get_coingecko_config()
    return {
        "provider": "CoinGecko",
        "plan": config.plan,
        "authenticated": config.authenticated,
        "credentials_configured": config.authenticated,
        "api_host": "pro-api.coingecko.com" if config.plan == "pro" else "api.coingecko.com",
        "authentication_header": (
            "x-cg-pro-api-key" if config.plan == "pro"
            else "x-cg-demo-api-key" if config.plan == "demo"
            else None
        ),
        "notice": (
            "Clé Pro configurée : les requêtes REST utilisent le domaine Pro. Sa validité est vérifiée à l'appel."
            if config.plan == "pro"
            else "Clé Demo configurée : les requêtes REST utilisent le domaine Demo. Sa validité est vérifiée à l'appel."
            if config.plan == "demo"
            else "Aucune clé CoinGecko configurée."
        ),
    }


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """Lightweight health endpoint for deployment checks."""
    return {
        "service": "omnia-exchange-api",
        "status": "ok",
        "version": app.version,
        "timestamp": utc_now(),
    }


@app.get("/api/market")
async def market(response: Response) -> dict[str, Any]:
    """Return read-only crypto market information in Malagasy ariary."""
    global _market_cache, _market_cache_expires_at

    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"

    if _market_cache and time.monotonic() < _market_cache_expires_at:
        return _market_cache

    async with _market_cache_lock:
        if _market_cache and time.monotonic() < _market_cache_expires_at:
            return _market_cache

        try:
            timeout = httpx.Timeout(HTTP_TIMEOUT_SECONDS, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                payload = await fetch_market_payload(client)
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Public market providers unavailable: %s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "MARKET_DATA_UNAVAILABLE",
                    "message": "Les cours publics sont temporairement indisponibles.",
                },
            ) from None

        _market_cache = payload
        _market_cache_expires_at = time.monotonic() + MARKET_CACHE_TTL_SECONDS
        return payload


@app.get("/api/news")
async def news() -> dict[str, Any]:
    """Editorial placeholders, explicitly marked as examples until sourced."""
    return {
        "demo": True,
        "source": "CONTENUS ÉDITORIAUX D'EXEMPLE",
        "updated_at": utc_now(),
        "articles": NEWS_EXAMPLES,
    }


app.include_router(history_router)
app.include_router(platform_router)
app.include_router(onchain_router)
app.include_router(assistant_router)
app.include_router(assets_router)
app.include_router(dex_router)
app.include_router(guide_router)


@app.get("/chat", include_in_schema=False)
@app.get("/chat/", include_in_schema=False)
async def visitor_guide_page() -> FileResponse:
    """Serve the dedicated visitor-guide page before the static mount."""
    return FileResponse(FRONTEND_DIR / "chat.html", media_type="text/html")


# The frontend is served by the same FastAPI app. Register the mount last so
# that /api/* and /docs routes remain available.
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
