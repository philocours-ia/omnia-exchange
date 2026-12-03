"""Read-only Ethereum WETH price snapshot.

DefiLlama provides the keyless on-chain price first; the CoinGecko Onchain
(GeckoTerminal) endpoint remains the fallback. This route exposes public
price-reference data only. It never connects to a wallet, signs transactions,
or submits financial operations.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Response
from backend.coingecko import get_coingecko_config

router = APIRouter(prefix="/api/onchain", tags=["onchain-market-data"])

NETWORK_ID = "eth"
NETWORK_LABEL = "Ethereum"
TOKEN_SYMBOL = "WETH"
TOKEN_NAME = "Wrapped Ether"
TOKEN_ADDRESS = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
COINGECKO_PATH = (
    "/onchain/simple/networks/"
    + NETWORK_ID
    + "/token_price/"
    + TOKEN_ADDRESS
)
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
DEFILLAMA_URL = f"https://coins.llama.fi/prices/current/ethereum:{TOKEN_ADDRESS}"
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


async def _fetch_defillama(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Fetch the keyless DefiLlama price for WETH, or None when unavailable."""
    try:
        response = await client.get(DEFILLAMA_URL)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    coins = payload.get("coins")
    if not isinstance(coins, dict):
        return None
    coin = coins.get(f"ethereum:{TOKEN_ADDRESS}")
    if not isinstance(coin, dict):
        return None
    price = _number(coin.get("price"))
    if price is None or price <= 0:
        return None
    return coin


def _defillama_result(coin: dict[str, Any], fx: dict[str, Any] | None) -> dict[str, Any]:
    price_usd = _number(coin.get("price"))
    fx_rate = _number((fx or {}).get("usd_mga"))

    def to_mga(value: float | None) -> float | None:
        return value * fx_rate if value is not None and fx_rate else None

    timestamp = coin.get("timestamp")
    try:
        price_timestamp = int(timestamp) if timestamp is not None else None
    except (TypeError, ValueError):
        price_timestamp = None
    price_timestamp_iso = (
        datetime.fromtimestamp(price_timestamp, tz=timezone.utc).isoformat(timespec="seconds")
        if price_timestamp
        else None
    )

    return {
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
            "price_change_24h_percentage": None,
            "market_cap_usd": None,
            "market_cap_mga": None,
            "volume_24h_usd": None,
            "volume_24h_mga": None,
            "total_reserve_usd": None,
            "total_reserve_mga": None,
            "last_trade_timestamp": price_timestamp,
            "price_timestamp": price_timestamp_iso,
            "price_confidence": _number(coin.get("confidence")),
        },
        "exchange_rate": fx,
        "provider": "DefiLlama",
        "provider_mode": "defillama",
        "fallback_provider": "coingecko",
        "coingecko_api_plan": get_coingecko_config().plan,
        "source": "DefiLlama Coins API · /prices/current",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "notice": (
            "WETH est Wrapped Ether, un jeton ERC-20 du réseau Ethereum, "
            "à distinguer de l'actif natif ETH. Le prix provient de DefiLlama, "
            "agrégateur de liquidité on-chain, et non d'un prix d'exécution. "
            "Définition du contrat : "
            + TOKEN_ADDRESS
            + "."
        ),
    }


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

        # DefiLlama is keyless and preferred. CoinGecko Onchain (GeckoTerminal)
        # stays available as the fallback for price, market cap and volume.
        coingecko = get_coingecko_config()

        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False) as client:
            llama, fx = await asyncio.gather(
                _fetch_defillama(client),
                _fetch_fx(client),
            )

            if llama is not None:
                result = _defillama_result(llama, fx)
                _cache = result
                _cache_expires_at = time.monotonic() + CACHE_TTL_SECONDS
                return result

            if not coingecko.authenticated:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "MARKET_DATA_UNAVAILABLE",
                        "message": (
                            "DefiLlama est momentanément indisponible et aucune clé "
                            "CoinGecko (Pro ou Demo) n'est configurée pour le repli."
                        ),
                    },
                )

            coingecko_url = coingecko.base_url + COINGECKO_PATH

            params = {
                "include_market_cap": "true",
                "include_24hr_vol": "true",
                "include_24hr_price_change": "true",
                "include_total_reserve_in_usd": "true",
                "mcap_fdv_fallback": "false",
            }
            headers = coingecko.headers

            try:
                cg_response = await client.get(coingecko_url, params=params, headers=headers)
                cg_response.raise_for_status()
                payload = cg_response.json()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status in (401, 403):
                    raise HTTPException(
                        status_code=503,
                        detail=(
                            "CoinGecko a refusé l'accès : vérifiez le type de clé et le domaine API correspondant."
                        ),
                    ) from None
                if status == 404:
                    raise HTTPException(
                        status_code=404,
                        detail="CoinGecko n'a retourné aucune donnée pour ce contrat sur Ethereum.",
                    ) from None
                if status == 429:
                    raise HTTPException(
                        status_code=503,
                        detail="La limite de requêtes du forfait CoinGecko sélectionné est temporairement atteinte.",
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

        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=502,
                detail="CoinGecko a retourné une réponse on-chain invalide.",
            )

        data = payload.get("data")
        if not isinstance(data, dict):
            data = {}
        attributes = data.get("attributes")
        if not isinstance(attributes, dict):
            attributes = {}
        price_map = attributes.get("token_prices")
        if not isinstance(price_map, dict):
            price_map = {}
        key = TOKEN_ADDRESS.lower()
        price_usd = _number(price_map.get(key))

        if price_usd is None:
            raise HTTPException(
                status_code=404,
                detail="Aucun prix USD n'a été retourné pour le contrat WETH demandé.",
            )

        def from_map(field: str) -> float | None:
            values = attributes.get(field)
            return _number(values.get(key)) if isinstance(values, dict) else None

        fx_rate = _number((fx or {}).get("usd_mga"))

        def to_mga(value: float | None) -> float | None:
            return value * fx_rate if value is not None and fx_rate else None

        last_trade_values = attributes.get("last_trade_timestamp")
        last_trade = last_trade_values.get(key) if isinstance(last_trade_values, dict) else None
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
                "price_timestamp": (
                    datetime.fromtimestamp(last_trade_timestamp, tz=timezone.utc).isoformat(timespec="seconds")
                    if last_trade_timestamp
                    else None
                ),
                "price_confidence": None,
            },
            "exchange_rate": fx,
            "provider": "CoinGecko",
            "provider_mode": "coingecko",
            "fallback_provider": None,
            "source": "CoinGecko Onchain API · GeckoTerminal",
            "coingecko_api_plan": coingecko.plan,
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
