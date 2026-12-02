"""Read-only historical snapshot endpoint for OMNIA EXCHANGE.

Requires a CoinGecko Pro API key. No trading, wallet, account, or custody
operations are exposed by this module.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/history", tags=["historical-market-data"])
COINGECKO_HISTORY_URL = "https://pro-api.coingecko.com/api/v3/coins/{coin_id}/history"
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
ALLOWED_COIN_IDS = {"bitcoin", "ethereum", "tether", "solana", "binancecoin", "cardano"}


@router.get("/{coin_id}")
async def historical_snapshot(
    coin_id: str,
    date_value: str = Query(..., alias="date", description="Date au format YYYY-MM-DD"),
) -> dict[str, Any]:
    """Return a daily UTC snapshot (price, market cap and volume), converted to MGA."""
    if coin_id not in ALLOWED_COIN_IDS:
        raise HTTPException(status_code=404, detail="Actif non disponible dans cette démonstration.")

    try:
        snapshot_date = date.fromisoformat(date_value)
    except ValueError:
        raise HTTPException(status_code=422, detail="La date doit respecter le format YYYY-MM-DD.") from None

    if snapshot_date >= datetime.now(timezone.utc).date():
        raise HTTPException(status_code=422, detail="Choisissez une date passée.")

    api_key = os.getenv("COINGECKO_PRO_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "HISTORY_API_KEY_REQUIRED",
                "message": "La consultation historique nécessite une clé CoinGecko Pro configurée côté serveur.",
            },
        )

    timeout = httpx.Timeout(12.0, connect=5.0)
    headers = {"x-cg-pro-api-key": api_key, "accept": "application/json"}
    params = {"date": snapshot_date.isoformat(), "localization": "false"}

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        try:
            response = await client.get(
                COINGECKO_HISTORY_URL.format(coin_id=coin_id),
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (401, 403):
                raise HTTPException(
                    status_code=503,
                    detail="La clé CoinGecko ne possède pas les droits requis pour les données historiques.",
                ) from None
            if status == 404:
                raise HTTPException(status_code=404, detail="Aucune donnée historique trouvée pour cet actif et cette date.") from None
            if status == 429:
                raise HTTPException(status_code=503, detail="Limite temporaire de requêtes CoinGecko atteinte.") from None
            raise HTTPException(status_code=502, detail="Le fournisseur historique est momentanément indisponible.") from None
        except (httpx.HTTPError, ValueError):
            raise HTTPException(status_code=502, detail="Impossible de joindre CoinGecko pour le moment.") from None

        try:
            fx_response = await client.get(FX_URL, params={"providers": "BFM", "date": snapshot_date.isoformat()})
            fx_response.raise_for_status()
            fx = fx_response.json()
            fx_provider = "BFM"
        except (httpx.HTTPError, ValueError):
            try:
                fx_response = await client.get(FX_URL, params={"date": snapshot_date.isoformat()})
                fx_response.raise_for_status()
                fx = fx_response.json()
                fx_provider = "Frankfurter blend"
            except (httpx.HTTPError, ValueError):
                fx = None
                fx_provider = None

    market = payload.get("market_data") or {}
    price_usd = (market.get("current_price") or {}).get("usd")
    cap_usd = (market.get("market_cap") or {}).get("usd")
    volume_usd = (market.get("total_volume") or {}).get("usd")
    rate = float(fx["rate"]) if fx and fx.get("rate") else None

    def converted(value: Any) -> float | None:
        return float(value) * rate if value is not None and rate else None

    return {
        "coin": {
            "id": payload.get("id"),
            "symbol": payload.get("symbol"),
            "name": payload.get("name"),
            "image": (payload.get("image") or {}).get("small"),
        },
        "date": snapshot_date.isoformat(),
        "snapshot_time_utc": "00:00:00",
        "market_data": {
            "price_usd": price_usd,
            "market_cap_usd": cap_usd,
            "volume_24h_usd": volume_usd,
            "price_mga": converted(price_usd),
            "market_cap_mga": converted(cap_usd),
            "volume_24h_mga": converted(volume_usd),
        },
        "exchange_rate": {
            "usd_mga": rate,
            "date": fx.get("date") if fx else None,
            "provider": fx_provider,
        },
        "source": "CoinGecko",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": "Instantané historique informatif à 00:00 UTC. Les valeurs peuvent être révisées pendant deux jours.",
    }
