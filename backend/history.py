"""Read-only historical snapshot endpoint for OMNIA EXCHANGE.

Uses the CoinGecko public/Demo API host. A Demo API key is optional but recommended.
No trading, wallet, account, or custody operations are exposed by this module.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import math
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query
from backend.coingecko import get_coingecko_config

logger = logging.getLogger("omnia.history")
router = APIRouter(prefix="/api/history", tags=["historical-market-data"])
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
ALLOWED_COIN_IDS = {"bitcoin", "ethereum", "tether", "solana", "binancecoin", "cardano"}
DEMO_HISTORY_DAYS = 365


def _validate_snapshot_date(snapshot_date: date, today_utc: date, plan: str) -> None:
    """Reject future dates and dates outside the selected CoinGecko plan window."""
    if snapshot_date >= today_utc:
        raise HTTPException(
            status_code=422,
            detail="Choisissez une date passée : l'instantané du jour UTC en cours n'est pas encore complet.",
        )

    if plan in {"demo", "public"}:
        oldest_demo_date = today_utc - timedelta(days=DEMO_HISTORY_DAYS)
        if snapshot_date < oldest_demo_date:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Le forfait CoinGecko Demo limite l'historique aux 365 derniers jours. "
                    f"La date la plus ancienne disponible est le {oldest_demo_date.isoformat()}."
                ),
            )


@router.get("/{coin_id}")
async def historical_snapshot(
    coin_id: str,
    date_value: str = Query(..., alias="date", description="Date au format YYYY-MM-DD ou DD-MM-YYYY"),
) -> dict[str, Any]:
    """Return a daily UTC snapshot (price, market cap and volume), converted to MGA."""
    if coin_id not in ALLOWED_COIN_IDS:
        raise HTTPException(status_code=404, detail="Actif non disponible dans cette démonstration.")

    try:
        try:
            snapshot_date = date.fromisoformat(date_value)
        except ValueError:
            snapshot_date = datetime.strptime(date_value, "%d-%m-%Y").date()
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="La date doit respecter le format YYYY-MM-DD ou DD-MM-YYYY.",
        ) from None

    today_utc = datetime.now(timezone.utc).date()
    coingecko = get_coingecko_config()
    _validate_snapshot_date(snapshot_date, today_utc, coingecko.plan)

    # Prefer the Pro endpoint only when a Pro key is explicitly configured.
    # Otherwise retain the current Demo endpoint and its Demo authentication.
    history_url = f"{coingecko.base_url}/coins/{coin_id}/history"
    timeout = httpx.Timeout(12.0, connect=5.0)
    headers = coingecko.headers
    params = {
        "date": snapshot_date.strftime("%d-%m-%Y"),
        "localization": "false",
    }

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            response = await client.get(
                history_url,
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.warning(
                "CoinGecko history request failed status=%s coin_id=%s date=%s plan=%s",
                status,
                coin_id,
                snapshot_date.isoformat(),
                coingecko.plan,
            )
            if status == 401:
                raise HTTPException(
                    status_code=503,
                    detail="CoinGecko a refusé l'authentification : vérifiez la clé Demo/Pro et son domaine API.",
                ) from None
            if status == 403:
                raise HTTPException(
                    status_code=503,
                    detail="CoinGecko refuse cet accès historique pour le forfait ou les autorisations de la clé configurée.",
                ) from None
            if status == 404:
                raise HTTPException(status_code=404, detail="Aucune donnée historique trouvée pour cet actif et cette date.") from None
            if status == 429:
                raise HTTPException(status_code=503, detail="Limite temporaire de requêtes CoinGecko atteinte.") from None
            if status == 400:
                raise HTTPException(status_code=422, detail="CoinGecko n'accepte pas cette date pour l'historique demandé.") from None
            raise HTTPException(status_code=502, detail="Le fournisseur historique est momentanément indisponible.") from None
        except (httpx.HTTPError, ValueError):
            raise HTTPException(status_code=502, detail="Impossible de joindre CoinGecko pour le moment.") from None

        try:
            fx_response = await client.get(FX_URL, params={"providers": "BFM", "date": snapshot_date.isoformat()})
            fx_response.raise_for_status()
            fx = fx_response.json()
            if not isinstance(fx, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            fx_rate = float(fx.get("rate"))
            if not math.isfinite(fx_rate) or fx_rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            fx_provider = "BFM"
        except (httpx.HTTPError, ValueError):
            try:
                fx_response = await client.get(FX_URL, params={"date": snapshot_date.isoformat()})
                fx_response.raise_for_status()
                fx = fx_response.json()
                if not isinstance(fx, dict):
                    raise ValueError("Invalid USD/MGA provider response.")
                fx_rate = float(fx.get("rate"))
                if not math.isfinite(fx_rate) or fx_rate <= 0:
                    raise ValueError("Invalid USD/MGA reference rate.")
                fx_provider = "Frankfurter blend"
            except (httpx.HTTPError, ValueError):
                fx = None
                fx_provider = None

    if not isinstance(payload, dict):
        raise HTTPException(status_code=502, detail="CoinGecko a retourné une réponse historique invalide.")

    market = payload.get("market_data")
    if not isinstance(market, dict):
        market = {}

    def numeric(value: Any) -> float | None:
        try:
            parsed = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return parsed if math.isfinite(parsed) else None

    def usd_value(field: str) -> float | None:
        values = market.get(field)
        return numeric(values.get("usd")) if isinstance(values, dict) else None

    price_usd = usd_value("current_price")
    cap_usd = usd_value("market_cap")
    volume_usd = usd_value("total_volume")
    if price_usd is None or price_usd <= 0:
        raise HTTPException(status_code=502, detail="Le prix historique n'est pas présent dans la réponse CoinGecko.")

    rate = numeric(fx.get("rate")) if isinstance(fx, dict) else None
    if rate is not None and rate <= 0:
        rate = None

    def converted(value: float | None) -> float | None:
        return value * rate if value is not None and rate is not None else None

    image = payload.get("image")
    if not isinstance(image, dict):
        image = {}

    return {
        "coin": {
            "id": payload.get("id"),
            "symbol": payload.get("symbol"),
            "name": payload.get("name"),
            "image": image.get("small") or image.get("thumb"),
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
        "source": "CoinGecko API v3 · endpoint /coins/{id}/history",
        "coingecko_api_plan": coingecko.plan,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": "Instantané historique informatif à 00:00 UTC. Les valeurs peuvent être révisées pendant deux jours.",
    }
