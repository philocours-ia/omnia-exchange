"""CoinMarketCap-only read-only historical snapshots and chart series for OMNIA EXCHANGE."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import math
import re
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query
from backend.cmc import (
    CmcConfig,
    CmcError,
    cmc_history_limit_days,
    cmc_history_supported,
    fetch_historical,
    fetch_historical_series,
    get_cmc_config,
    resolve_cmc_id,
)

logger = logging.getLogger("omnia.history")
router = APIRouter(prefix="/api/history", tags=["historical-market-data"])
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
COIN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,119}$")


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


async def _fetch_fx_reference(
    client: httpx.AsyncClient,
    snapshot_date: date,
) -> tuple[dict[str, Any] | None, str | None]:
    """Fetch the dated USD/MGA reference, preferring BFM over the blended rate."""
    attempts = (
        ({"providers": "BFM", "date": snapshot_date.isoformat()}, "BFM"),
        ({"date": snapshot_date.isoformat()}, "Frankfurter blend"),
    )
    for params, provider in attempts:
        try:
            response = await client.get(FX_URL, params=params)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            rate = _number(payload.get("rate"))
            if rate is None or rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            return payload, provider
        except (httpx.HTTPError, ValueError):
            continue
    return None, None


async def _cmc_history_snapshot(
    client: httpx.AsyncClient,
    cmc: CmcConfig,
    coin_id: str,
    snapshot_date: date,
) -> dict[str, Any] | None:
    """Build one daily snapshot from CoinMarketCap quotes/historical."""
    cmc_id = await resolve_cmc_id(client, cmc, coin_id)
    if cmc_id is None:
        return None

    coin, quote = await fetch_historical(client, cmc, cmc_id, snapshot_date)
    if not isinstance(quote, dict):
        return None

    quote_block = quote.get("quote")
    usd = quote_block.get("USD") if isinstance(quote_block, dict) else {}
    if not isinstance(usd, dict):
        usd = {}

    price_usd = _number(usd.get("open"))
    basis = "open"
    if price_usd is None or price_usd <= 0:
        price_usd = _number(usd.get("close"))
        basis = "close"
    if price_usd is None or price_usd <= 0:
        price_usd = _number(usd.get("price"))
        basis = "close"
    if price_usd is None or price_usd <= 0:
        return None

    market_cap_usd = _number(usd.get("market_cap"))
    volume_24h_usd = _number(usd.get("volume_24h"))
    fx, fx_provider = await _fetch_fx_reference(client, snapshot_date)
    rate = _number(fx.get("rate")) if fx else None
    if rate is not None and rate <= 0:
        rate = None

    def converted(value: float | None) -> float | None:
        return value * rate if value is not None and rate is not None else None

    metadata = coin if isinstance(coin, dict) else {}
    return {
        "coin": {
            "id": metadata.get("slug") or coin_id,
            "symbol": metadata.get("symbol"),
            "name": metadata.get("name"),
            "image": None,
        },
        "date": snapshot_date.isoformat(),
        "snapshot_time_utc": "00:00:00" if basis == "open" else "23:59:59",
        "price_basis": basis,
        "market_data": {
            "price_usd": price_usd,
            "market_cap_usd": market_cap_usd,
            "volume_24h_usd": volume_24h_usd,
            "price_mga": converted(price_usd),
            "market_cap_mga": converted(market_cap_usd),
            "volume_24h_mga": converted(volume_24h_usd),
        },
        "exchange_rate": {
            "usd_mga": rate,
            "date": fx.get("date") if fx else None,
            "provider": fx_provider,
        },
        "source": "CoinMarketCap API v3 · /v3/cryptocurrency/quotes/historical",
        "provider": "CoinMarketCap",
        "provider_plan": cmc.plan,
        "provider_mode": "cmc",
        "fallback_provider": None,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": (
            "Instantané quotidien informatif issu de CoinMarketCap."
            + (" Valeur d'ouverture à 00:00 UTC." if basis == "open" else " Valeur de clôture de la journée UTC.")
        ),
    }


@router.get("/series/{coin_id}")
async def historical_series(
    coin_id: str,
    days: int = Query(7, ge=2, le=30),
) -> dict[str, Any]:
    """Return a real daily price series from CMC; no synthetic chart points."""
    if not COIN_ID_PATTERN.fullmatch(coin_id):
        raise HTTPException(status_code=404, detail="Identifiant d'actif invalide.")
    cmc = get_cmc_config()
    if not cmc.active:
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_NOT_CONFIGURED", "message": "CoinMarketCap n'est pas configuré."},
        )
    timeout = httpx.Timeout(15.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            cmc_id = await resolve_cmc_id(client, cmc, coin_id)
            if cmc_id is None:
                raise HTTPException(status_code=404, detail="Actif introuvable dans le catalogue CoinMarketCap.")
            coin, quotes = await fetch_historical_series(
                client, cmc, cmc_id, count=days, interval="daily"
            )
        except CmcError as exc:
            logger.warning("CMC series failed code=%s asset=%s", exc.code, coin_id)
            raise HTTPException(
                status_code=503,
                detail={"code": exc.code, "message": exc.message},
            ) from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(
                status_code=503,
                detail="L'historique CoinMarketCap est temporairement indisponible.",
            ) from None

    if not isinstance(coin, dict) or not quotes:
        raise HTTPException(status_code=404, detail="Aucun historique CoinMarketCap disponible pour cet actif.")
    points: list[dict[str, Any]] = []
    for item in quotes:
        quote_block = item.get("quote")
        usd = quote_block.get("USD") if isinstance(quote_block, dict) else {}
        if not isinstance(usd, dict):
            usd = {}
        price = _number(usd.get("price"))
        timestamp = item.get("timestamp") or item.get("time_open") or item.get("time_close")
        if price is None or price <= 0 or not isinstance(timestamp, str):
            continue
        points.append({"timestamp": timestamp, "price_usd": price})
    if not points:
        raise HTTPException(status_code=404, detail="Les prix historiques ne sont pas disponibles.")
    points.sort(key=lambda point: point["timestamp"])
    return {
        "coin": {
            "id": coin.get("slug") or coin_id,
            "cmc_id": coin.get("id") or cmc_id,
            "name": coin.get("name"),
            "symbol": coin.get("symbol"),
        },
        "provider": "CoinMarketCap",
        "provider_mode": "cmc",
        "interval": "daily",
        "count": len(points),
        "points": points,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": "Série quotidienne réelle fournie par CoinMarketCap, en USD. Aucun point n'est simulé.",
    }


@router.get("/{coin_id}")
async def historical_snapshot(
    coin_id: str,
    date_value: str = Query(..., alias="date", description="Date au format YYYY-MM-DD ou DD-MM-YYYY"),
) -> dict[str, Any]:
    """Return a daily UTC snapshot from CoinMarketCap only."""
    if not COIN_ID_PATTERN.fullmatch(coin_id):
        raise HTTPException(status_code=404, detail="Identifiant d'actif invalide.")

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
    if snapshot_date >= today_utc:
        raise HTTPException(
            status_code=422,
            detail="Choisissez une date passée : l'instantané du jour UTC en cours n'est pas encore complet.",
        )

    cmc = get_cmc_config()
    if not cmc.active:
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_NOT_CONFIGURED", "message": "CoinMarketCap n'est pas configuré."},
        )
    if not cmc_history_supported(snapshot_date, today_utc, cmc):
        oldest = today_utc - timedelta(days=cmc_history_limit_days(cmc))
        raise HTTPException(
            status_code=422,
            detail=f"La date dépasse la profondeur historique du forfait CMC. Date la plus ancienne : {oldest.isoformat()}.",
        )

    timeout = httpx.Timeout(15.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            snapshot = await _cmc_history_snapshot(client, cmc, coin_id, snapshot_date)
        except CmcError as exc:
            logger.warning("CMC history failed code=%s asset=%s date=%s", exc.code, coin_id, snapshot_date)
            raise HTTPException(
                status_code=503,
                detail={"code": exc.code, "message": exc.message},
            ) from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(
                status_code=503,
                detail="L'historique CoinMarketCap est temporairement indisponible.",
            ) from None

    if snapshot is None:
        raise HTTPException(status_code=404, detail="Aucun historique CoinMarketCap disponible pour cet actif et cette date.")
    return snapshot
