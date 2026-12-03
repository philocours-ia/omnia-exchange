"""Read-only historical snapshot endpoint for OMNIA EXCHANGE.

CoinMarketCap serves the daily snapshot when configured; CoinGecko remains the
automatic fallback. No trading, wallet, account, or custody operations are exposed.
"""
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
    cmc_history_supported,
    fetch_historical,
    get_cmc_config,
    resolve_cmc_id,
)
from backend.coingecko import get_coingecko_config

logger = logging.getLogger("omnia.history")
router = APIRouter(prefix="/api/history", tags=["historical-market-data"])
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
COIN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,119}$")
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
        "fallback_provider": "coingecko",
        "coingecko_api_plan": get_coingecko_config().plan,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": (
            "Instantané quotidien informatif issu de CoinMarketCap."
            + (" Valeur d'ouverture à 00:00 UTC." if basis == "open" else " Valeur de clôture de la journée UTC.")
        ),
    }


@router.get("/{coin_id}")
async def historical_snapshot(
    coin_id: str,
    date_value: str = Query(..., alias="date", description="Date au format YYYY-MM-DD ou DD-MM-YYYY"),
) -> dict[str, Any]:
    """Return a daily UTC snapshot (price, market cap and volume), converted to MGA."""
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

    coingecko = get_coingecko_config()
    cmc = get_cmc_config()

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
        if cmc.active and cmc_history_supported(snapshot_date, today_utc, cmc):
            try:
                snapshot = await _cmc_history_snapshot(client, cmc, coin_id, snapshot_date)
            except CmcError as exc:
                logger.warning(
                    "CoinMarketCap history failed status=%s code=%s coin_id=%s date=%s plan=%s",
                    exc.status_code,
                    exc.code,
                    coin_id,
                    snapshot_date.isoformat(),
                    cmc.plan,
                )
                snapshot = None
            if snapshot is not None:
                return snapshot

        _validate_snapshot_date(snapshot_date, today_utc, coingecko.plan)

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

        fx, fx_provider = await _fetch_fx_reference(client, snapshot_date)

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
        "provider": "CoinGecko",
        "provider_mode": "coingecko",
        "provider_plan": coingecko.plan,
        "fallback_provider": None,
        "coingecko_api_plan": coingecko.plan,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": "Instantané historique informatif à 00:00 UTC. Les valeurs peuvent être révisées pendant deux jours.",
    }
