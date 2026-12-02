"""Read-only exchange profile data from CoinGecko.

Only non-actionable metadata and selected ticker-quality indicators are returned.
Trading URLs, account links, and execution functionality are deliberately omitted.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/exchanges", tags=["exchange-information"])
COINGECKO_EXCHANGE_URL = "https://api.coingecko.com/api/v3/exchanges/{exchange_id}"
ALLOWED_EXCHANGE_IDS = {"binance"}


def _optional_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


@router.get("/{exchange_id}")
async def exchange_profile(exchange_id: str) -> dict[str, Any]:
    """Return a public exchange profile and selected, read-only pair indicators."""
    if exchange_id not in ALLOWED_EXCHANGE_IDS:
        raise HTTPException(status_code=404, detail="Fiche d'information non disponible pour cette plateforme.")

    api_key = (
        os.getenv("COINGECKO_DEMO_API_KEY", "").strip()
        or os.getenv("COIN_GECKO_DEMO_API", "").strip()
    )
    headers = {"accept": "application/json"}
    if api_key:
        headers["x-cg-demo-api-key"] = api_key

    timeout = httpx.Timeout(12.0, connect=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.get(
                COINGECKO_EXCHANGE_URL.format(exchange_id=exchange_id),
                params={"dex_pair_format": "symbol"},
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (401, 403):
            raise HTTPException(status_code=503, detail="Accès CoinGecko refusé : vérifiez la clé Demo et les droits du forfait.") from None
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Aucune fiche trouvée pour cet identifiant CoinGecko.") from None
        if exc.response.status_code == 429:
            raise HTTPException(status_code=503, detail="Limite temporaire de requêtes CoinGecko atteinte.") from None
        raise HTTPException(status_code=502, detail="Le fournisseur de données est momentanément indisponible.") from None
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Impossible de récupérer la fiche de la plateforme.") from None

    tickers: list[dict[str, Any]] = []
    for ticker in (payload.get("tickers") or [])[:8]:
        if not isinstance(ticker, dict):
            continue
        converted_last = ticker.get("converted_last") or {}
        converted_volume = ticker.get("converted_volume") or {}
        tickers.append({
            "base": ticker.get("base"),
            "target": ticker.get("target"),
            "last": _optional_float(ticker.get("last")),
            "volume": _optional_float(ticker.get("volume")),
            "last_usd": _optional_float(converted_last.get("usd")),
            "volume_usd": _optional_float(converted_volume.get("usd")),
            "spread_percentage": _optional_float(ticker.get("bid_ask_spread_percentage")),
            "pair_trust_score": ticker.get("trust_score"),
            "timestamp": ticker.get("timestamp"),
            "last_traded_at": ticker.get("last_traded_at"),
            "is_anomaly": bool(ticker.get("is_anomaly", False)),
            "is_stale": bool(ticker.get("is_stale", False)),
        })

    # Deliberately do not return url, social links, trade_url or token_info_url.
    return {
        "id": exchange_id,
        "name": payload.get("name"),
        "image": payload.get("image"),
        "year_established": payload.get("year_established"),
        "country": payload.get("country"),
        "centralized": payload.get("centralized"),
        "trust_score": payload.get("trust_score"),
        "trust_score_rank": payload.get("trust_score_rank"),
        "coins": payload.get("coins"),
        "pairs": payload.get("pairs"),
        "trade_volume_24h_btc": _optional_float(payload.get("trade_volume_24h_btc")),
        "tickers": tickers,
        "source": "CoinGecko API v3 · exchange profile",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": (
            "Fiche descriptive informative. Le Trust Score est une évaluation CoinGecko, "
            "pas une garantie de sécurité ni une recommandation. Les indicateurs de paires "
            "peuvent être variables, retardés ou signalés comme obsolètes/anormaux."
        ),
    }
