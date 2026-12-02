"""Read-only Ethereum on-chain price snapshot for WETH via CoinGecko Pro.

This endpoint exposes market reference data only. It does not interact with a
wallet, sign transactions, connect to a DEX for execution, or submit orders.
"""
from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Response

router = APIRouter(prefix="/api/onchain", tags=["onchain-market-data"])

NETWORK_ID = "eth"
NETWORK_LABEL = "Ethereum"
TOKEN_SYMBOL = "WETH"
TOKEN_NAME = "Wrapped Ether"
TOKEN_ADDRESS = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
COINGECKO_URL = (
    "https://pro-api.coingecko.com/api/v3/onchain/simple/networks/"
    + NETWORK_ID
    + "/token_price/"
    + TOKEN_ADDRESS
)
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
CACHE_TTL_SECONDS = 10
HTTP_TIMEOUT = httpx.Timeout(12.0, connect=5.0)

_cache: dict[str, Any] | None = None
_cache_expires_at = 0.0
_cache_lock = asyncio.Lock()


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


async def _fetch_fx(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Try the BFM USD/MGA reference first, then Frankfurter's blended rate."""
    for params, provider in (
        ({"providers": "BFM"}, "BFM"),
        ({}, "Frankfurter blend"),
    ):
        try:
            response = await client.get(FX_URL, params=params)
            response.raise_for_status()
            payload = response.json()
            rate = _number(payload.get("rate"))
            if rate and rate > 0:
                return {
                    "usd_mga": rate,
                    "date": payload.get("date"),
                    "provider": provider,
                }
        except (httpx.HTTPError, ValueError, AttributeError):
            continue
    return None


@router.get("/eth/weth")
async def weth_onchain_price(response: Response) -> dict[str, Any]:
    """Return a current, read-only WETH price snapshot from Ethereum DEX liquidity."""
    global _cache, _cache_expires_at

    response.headers["Cache-Control"] = "public, s-maxage=10, stale-while-revalidate=10"

    if _cache and time.monotonic() < _cache_expires_at:
        return _cache

    async with _cache_lock:
        if _cache and time.monotonic() < _cache_expires_at:
            return _cache

        api_key = os.getenv("COINGECKO_PRO_API_KEY", "").strip()
        if not api_key:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "COINGECKO_PRO_KEY_REQUIRED",
                    "message": (
                        "Cette donnée on-chain nécessite une clé CoinGecko Pro. "
                        "Configurez COINGECKO_PRO_API_KEY dans les variables serveur Vercel."
                    ),
                },
            )

        params = {
            "include_market_cap": "true",
            "include_24hr_vol": "true",
            "include_24hr_price_change": "true",
            "include_total_reserve_in_usd": "true",
            "mcap_fdv_fallback": "false",
        }
        headers = {
            "accept": "application/json",
            "x-cg-pro-api-key": api_key,
        }

        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
                cg_response, fx = await asyncio.gather(
                    client.get(COINGECKO_URL, params=params, headers=headers),
                    _fetch_fx(client),
                )
                cg_response.raise_for_status()
                payload = cg_response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (401, 403):
                raise HTTPException(
                    status_code=503,
                    detail="CoinGecko a refusé l'accès : vérifiez la clé Pro et les droits du forfait.",
                ) from None
            if status == 404:
                raise HTTPException(
                    status_code=404,
                    detail="CoinGecko n'a retourné aucune donnée pour ce contrat sur Ethereum.",
                ) from None
            if status == 429:
                raise HTTPException(
                    status_code=503,
                    detail="La limite de requêtes CoinGecko est temporairement atteinte.",
                ) from None
            raise HTTPException(
                status_code=502,
                detail="Le fournisseur CoinGecko est momentanément indisponible.",
            ) from None
        except (httpx.HTTPError, ValueError):
            raise HTTPException(
                status_code=502,
                detail="Impossible de récupérer le prix on-chain auprès de CoinGecko.",
            ) from None

        attributes = ((payload.get("data") or {}).get("attributes") or {})
        price_map = attributes.get("token_prices") or {}
        key = TOKEN_ADDRESS.lower()
        price_usd = _number(price_map.get(key))

        if price_usd is None:
            raise HTTPException(
                status_code=404,
                detail="Aucun prix USD n'a été retourné pour le contrat WETH demandé.",
            )

        def from_map(field: str) -> float | None:
            return _number((attributes.get(field) or {}).get(key))

        fx_rate = _number((fx or {}).get("usd_mga"))
        def to_mga(value: float | None) -> float | None:
            return value * fx_rate if value is not None and fx_rate else None

        last_trade = (attributes.get("last_trade_timestamp") or {}).get(key)
        try:
            last_trade_timestamp = int(last_trade) if last_trade is not None else None
        except (TypeError, ValueError):
            last_trade_timestamp = None

        market_cap_usd = from_map("market_cap_usd")
        volume_24h_usd = from_map("h24_volume_usd")
        reserve_usd = from_map("total_reserve_in_usd")
        change_24h = from_map("h24_price_change_percentage")

        result = {
            "token": {
                "name": TOKEN_NAME,
                "symbol": TOKEN_SYMBOL,
                "network": NETWORK_LABEL,
                "network_id": NETWORK_ID,
                "contract_address": TOKEN_ADDRESS,
                "token_type": "Wrapped Ether (ERC-20)",
            },
            "market_data": {
                "price_usd": price_usd,
                "price_mga": to_mga(price_usd),
                "price_change_24h_percentage": change_24h,
                "market_cap_usd": market_cap_usd,
                "market_cap_mga": to_mga(market_cap_usd),
                "volume_24h_usd": volume_24h_usd,
                "volume_24h_mga": to_mga(volume_24h_usd),
                "total_reserve_usd": reserve_usd,
                "total_reserve_mga": to_mga(reserve_usd),
                "last_trade_timestamp": last_trade_timestamp,
            },
            "exchange_rate": fx,
            "source": "CoinGecko Onchain Simple API · GeckoTerminal",
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cache_ttl_seconds": CACHE_TTL_SECONDS,
            "notice": (
                "WETH est Wrapped Ether, un jeton ERC-20 du réseau Ethereum, "
                "à distinguer de l'actif natif ETH. CoinGecko/GeckoTerminal sélectionne "
                "le pool jugé le plus pertinent selon la liquidité et l'activité ; "
                "la source de prix peut donc changer. Le prix est un indicateur USD/MGA "
                "et non un prix d'exécution."
            ),
        }

        _cache = result
        _cache_expires_at = time.monotonic() + CACHE_TTL_SECONDS
        return result
