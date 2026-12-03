"""OMNIA EXCHANGE — FastAPI backend.

This API is intentionally read-only in this stage:
- health diagnostics
- public market quotes (CoinMarketCap with CoinGecko fallback + USD/MGA reference rate)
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
from backend.telerivet import router as telerivet_router
from backend.infobip import router as infobip_router
from backend.history import router as history_router
from backend.platform import router as platform_router
from backend.assistant import router as assistant_router
from backend.assets import router as assets_router
from backend.cmc import (
    CmcConfig,
    CmcError,
    cmc_history_limit_days,
    fetch_quotes,
    get_cmc_config,
    normalize_cmc_asset,
)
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

ASSETS: list[dict[str, str]] = [
    {"id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "color": "#f7931a", "icon": "₿"},
    {"id": "ethereum", "symbol": "ETH", "name": "Ethereum", "color": "#a9a9ff", "icon": "◆"},
    {"id": "tether", "symbol": "USDT", "name": "Tether", "color": "#26a17b", "icon": "₮"},
    {"id": "solana", "symbol": "SOL", "name": "Solana", "color": "#9b82ff", "icon": "◎"},
    {"id": "binancecoin", "symbol": "BNB", "name": "BNB", "color": "#f3ba2f", "icon": "◆"},
    {"id": "cardano", "symbol": "ADA", "name": "Cardano", "color": "#3b82f6", "icon": "₳"},
]

# Stable CoinMarketCap IDs for the six assets highlighted on the home page.
FEATURED_CMC_IDS = {
    "BTC": 1,
    "ETH": 1027,
    "USDT": 825,
    "SOL": 5426,
    "BNB": 1839,
    "ADA": 2010,
}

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


async def _safe_fx_reference(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Keep USD quotes visible when the MGA reference rate is unavailable."""
    try:
        return await get_usd_mga_reference(client)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        logger.warning("USD/MGA reference unavailable for the CMC market payload")
        return None


async def fetch_cmc_market_payload(
    client: httpx.AsyncClient,
    cmc: CmcConfig,
) -> dict[str, Any]:
    """Build the highlighted market payload from CoinMarketCap quotes."""
    rows = await fetch_quotes(client, cmc, ids=list(FEATURED_CMC_IDS.values()))
    by_symbol = {
        str(row.get("symbol", "")).upper(): row
        for row in rows
        if isinstance(row.get("symbol"), str)
    }
    missing = [asset["symbol"] for asset in ASSETS if asset["symbol"] not in by_symbol]
    if missing:
        raise CmcError(
            502,
            "CMC_PARTIAL_RESPONSE",
            "CoinMarketCap n'a pas retourné tous les actifs suivis.",
        )

    fx = await _safe_fx_reference(client)
    fx_rate = _finite_float(fx.get("rate")) if fx else None
    if fx_rate is not None and fx_rate <= 0:
        fx_rate = None

    converted_assets: list[dict[str, Any]] = []
    timestamps: list[str] = []
    for asset in ASSETS:
        normalized = normalize_cmc_asset(by_symbol[asset["symbol"]], fx_rate)
        if not normalized or normalized["price_usd"] is None or normalized["price_usd"] <= 0:
            raise CmcError(
                502,
                "CMC_INVALID_QUOTE",
                "CoinMarketCap n'a pas fourni de prix exploitable pour " + asset["symbol"],
            )
        converted_assets.append(
            {
                **asset,
                "cmc_id": normalized["cmc_id"],
                "price_mga": normalized["price_mga"],
                "price_usd": normalized["price_usd"],
                "change_24h": normalized["change_24h"],
                "high_24h": normalized["high_24h"],
                "low_24h": normalized["low_24h"],
                "volume_24h_mga": normalized["volume_24h_mga"],
                "market_cap_mga": normalized["market_cap_mga"],
                "last_updated": normalized["last_updated"],
            }
        )
        if isinstance(normalized["last_updated"], str) and normalized["last_updated"]:
            timestamps.append(normalized["last_updated"])

    return {
        "demo": False,
        "provider": "CoinMarketCap",
        "provider_mode": "cmc",
        "provider_plan": cmc.plan,
        "fallback_provider": "coingecko",
        "coingecko_api_plan": get_coingecko_config().plan,
        "quote_currency": "MGA" if fx_rate is not None else "USD",
        "quote_label": "Ariary" if fx_rate is not None else "USD",
        "assets": converted_assets,
        "usdMgaRate": fx_rate,
        "fxDate": fx.get("date") if fx else None,
        "fxProvider": fx.get("provider") if fx else None,
        "cryptoUpdatedAt": max(timestamps) if timestamps else None,
        "fetchedAt": utc_now(),
        "sources": {
            "crypto": "CoinMarketCap",
            "fx": fx.get("source", "Frankfurter") if fx else None,
        },
        "notice": (
            "Cours fournis par CoinMarketCap. La conversion en ariary utilise un taux "
            "de référence daté Frankfurter, distinct d'un cours de change exécutable."
            if fx_rate is not None
            else "Cours fournis par CoinMarketCap en USD. Le taux USD/MGA est indisponible : "
            "les équivalents en ariary restent vides."
        ),
    }


async def fetch_market_payload(client: httpx.AsyncClient) -> dict[str, Any]:
    """Use CoinMarketCap when configured, otherwise keep the CoinGecko path."""
    cmc = get_cmc_config()
    if cmc.active:
        try:
            return await fetch_cmc_market_payload(client, cmc)
        except CmcError as exc:
            logger.warning(
                "CoinMarketCap market payload unavailable; falling back to CoinGecko code=%s status=%s",
                exc.code,
                exc.status_code,
            )
    return await fetch_coingecko_market_payload(client)


async def fetch_coingecko_market_payload(client: httpx.AsyncClient) -> dict[str, Any]:
    """Fetch crypto prices from CoinGecko and convert them into MGA."""
    coingecko = get_coingecko_config()
    market_url = f"{coingecko.base_url}/coins/markets"
    headers = coingecko.headers

    params = {
        "vs_currency": "usd",
        "ids": ",".join(asset["id"] for asset in ASSETS),
        "order": "market_cap_desc",
        "per_page": "100",
        "page": "1",
        "sparkline": "false",
        "price_change_percentage": "24h",
    }

    crypto_rows, fx = await asyncio.gather(
        request_json(client, market_url, params=params, headers=headers),
        get_usd_mga_reference(client),
    )

    if not isinstance(crypto_rows, list) or not crypto_rows:
        raise ValueError("CoinGecko returned an empty market response.")

    rows_by_id = {row.get("id"): row for row in crypto_rows if isinstance(row, dict)}
    fx_rate = _finite_float(fx.get("rate"))
    if fx_rate is None or fx_rate <= 0:
        raise ValueError("The USD/MGA reference rate is invalid.")
    converted_assets: list[dict[str, Any]] = []

    for asset in ASSETS:
        row = rows_by_id.get(asset["id"])
        if not row:
            raise ValueError("Market data is missing for " + asset["symbol"])

        current_usd = _finite_float(row.get("current_price"))
        if current_usd is None or current_usd <= 0:
            raise ValueError("Invalid market price for " + asset["symbol"])

        high_usd = _finite_float(row.get("high_24h")) or current_usd
        low_usd = _finite_float(row.get("low_24h")) or current_usd
        volume_usd = _finite_float(row.get("total_volume")) or 0.0
        market_cap_usd = _finite_float(row.get("market_cap")) or 0.0
        change_24h = _finite_float(row.get("price_change_percentage_24h")) or 0.0

        converted_assets.append(
            {
                **asset,
                "price_mga": current_usd * fx_rate,
                "price_usd": current_usd,
                "change_24h": change_24h,
                "high_24h": high_usd * fx_rate,
                "low_24h": low_usd * fx_rate,
                "volume_24h_mga": volume_usd * fx_rate,
                "market_cap_mga": market_cap_usd * fx_rate,
                "last_updated": row.get("last_updated"),
            }
        )

    timestamps = [
        row.get("last_updated")
        for row in crypto_rows
        if isinstance(row, dict) and row.get("last_updated")
    ]

    return {
        "demo": False,
        "provider": "CoinGecko",
        "provider_mode": "coingecko",
        "provider_plan": coingecko.plan,
        "fallback_provider": None,
        "coingecko_api_plan": coingecko.plan,
        "quote_currency": "MGA",
        "quote_label": "Ariary",
        "assets": converted_assets,
        "usdMgaRate": fx_rate,
        "fxDate": fx.get("date"),
        "fxProvider": fx.get("provider"),
        "cryptoUpdatedAt": max(timestamps) if timestamps else None,
        "fetchedAt": utc_now(),
        "sources": {
            "crypto": "CoinGecko",
            "fx": fx.get("source", "Frankfurter"),
        },
    }


@app.get("/api/coingecko/status")
async def coingecko_status() -> dict[str, Any]:
    """Report the active market-data provider without exposing credentials."""
    coingecko = get_coingecko_config()
    cmc = get_cmc_config()
    cmc_active = cmc.active
    coingecko_payload = {
        "provider": "CoinGecko",
        "plan": coingecko.plan,
        "authenticated": coingecko.authenticated,
        "credentials_configured": coingecko.authenticated,
        "api_host": "pro-api.coingecko.com" if coingecko.plan == "pro" else "api.coingecko.com",
        "authentication_header": (
            "x-cg-pro-api-key" if coingecko.plan == "pro"
            else "x-cg-demo-api-key" if coingecko.plan == "demo"
            else None
        ),
    }
    cmc_payload = {
        "provider": "CoinMarketCap",
        "configured": bool(cmc.api_key),
        "active": cmc_active,
        "plan": cmc.plan,
        "api_host": cmc.api_host,
        "authentication_header": "X-CMC_PRO_API_KEY",
        "history_limit_days": cmc_history_limit_days(cmc),
    }
    return {
        "provider": "CoinMarketCap" if cmc_active else "CoinGecko",
        "active_provider": "cmc" if cmc_active else "coingecko",
        "mode": "cmc" if cmc_active else "coingecko",
        "plan": cmc.plan if cmc_active else coingecko.plan,
        "authenticated": cmc_active or coingecko.authenticated,
        "credentials_configured": cmc_active or coingecko.authenticated,
        "api_host": cmc.api_host if cmc_active else coingecko_payload["api_host"],
        "authentication_header": (
            "X-CMC_PRO_API_KEY" if cmc_active else coingecko_payload["authentication_header"]
        ),
        "fallback_provider": "coingecko" if cmc_active else None,
        "history_limit_days": (
            cmc_history_limit_days(cmc) if cmc_active
            else None if coingecko.plan == "pro"
            else 365
        ),
        "provider_order": ["coinmarketcap", "coingecko"] if cmc_active else ["coingecko"],
        "coingecko": coingecko_payload,
        "coinmarketcap": cmc_payload,
        "notice": (
            "CoinMarketCap est actif ; CoinGecko reste le repli automatique en cas d'erreur "
            "d'authentification, de quota ou d'indisponibilité."
            if cmc_active
            else (
                "Clé Demo CoinGecko configurée : les requêtes REST utilisent le domaine Demo. "
                "Sa validité est vérifiée à l'appel."
                if coingecko.plan == "demo"
                else "Clé Pro CoinGecko configurée : les requêtes REST utilisent le domaine Pro. "
                "Sa validité est vérifiée à l'appel."
                if coingecko.plan == "pro"
                else "Aucune clé CoinMarketCap ni CoinGecko configurée."
            )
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
app.include_router(assistant_router)
app.include_router(assets_router)
app.include_router(guide_router)
app.include_router(telerivet_router)
app.include_router(infobip_router)


@app.get("/chat", include_in_schema=False)
@app.get("/chat/", include_in_schema=False)
async def visitor_guide_page() -> FileResponse:
    """Serve the dedicated visitor-guide page before the static mount."""
    return FileResponse(FRONTEND_DIR / "chat.html", media_type="text/html")


# The frontend is served by the same FastAPI app. Register the mount last so
# that /api/* and /docs routes remain available.
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
