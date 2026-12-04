"""CoinMarketCap AI coin insights API adapter.

The CMC AI endpoints are Enterprise-plan gated according to the current
CoinMarketCap API reference. No data is fabricated when access is unavailable.
"""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query

from backend.cmc import CmcError, _request, get_cmc_config

router = APIRouter(prefix="/api/cmc-ai", tags=["coinmarketcap-ai"])
logger = logging.getLogger("omnia.cmc_ai")
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")


def citation_line(insight: dict[str, Any]) -> str:
    """Build the source-count line from sources_count, never len(sources)."""
    sources = insight.get("sources")
    shown = len(sources) if isinstance(sources, list) else 0
    try:
        total = max(0, int(insight.get("sources_count") or 0))
    except (TypeError, ValueError):
        total = shown

    if not insight.get("sources_truncated"):
        return f"{total} source{'s' if total != 1 else ''}"
    return f"Affichage de {shown} source(s) sur {total}"


async def fetch_coin_insights(
    client: httpx.AsyncClient,
    *,
    slug: str,
    sources_limit: int = 0,
) -> list[dict[str, Any]]:
    """Fetch structured CMC AI insights for a single supported coin slug."""
    config = get_cmc_config()
    if not config.active:
        raise CmcError(503, "CMC_NOT_CONFIGURED", "CoinMarketCap n'est pas configuré.")
    if config.plan != "enterprise":
        raise CmcError(
            403,
            "CMC_AI_PLAN_RESTRICTED",
            "Les informations CMC AI par cryptomonnaie nécessitent actuellement un forfait CoinMarketCap Enterprise.",
        )

    payload = await _request(
        client,
        config,
        "/v5/cmc-ai/coins/latest",
        {"slug": slug, "sources_limit": sources_limit},
    )
    data = payload.get("data")
    coins = data.get("coins", []) if isinstance(data, dict) else []
    results: list[dict[str, Any]] = []
    if not isinstance(coins, list):
        return results

    for coin in coins:
        if not isinstance(coin, dict):
            continue
        copied = dict(coin)
        insights = coin.get("insights")
        normalized_insights: list[dict[str, Any]] = []
        if isinstance(insights, list):
            for insight in insights:
                if not isinstance(insight, dict):
                    continue
                item = dict(insight)
                item["citation_line"] = citation_line(item)
                normalized_insights.append(item)
        copied["insights"] = normalized_insights
        results.append(copied)
    return results


@router.get("/coins/latest")
async def coin_insights_latest(
    slug: str = Query(..., min_length=1, max_length=100),
    sources_limit: int = Query(0, ge=0, le=100),
) -> dict[str, Any]:
    """Return latest CMC AI insights; sources_limit=0 retains true source counts."""
    clean_slug = slug.strip().lower()
    if not SLUG_PATTERN.fullmatch(clean_slug):
        raise HTTPException(status_code=422, detail="Slug CMC invalide.")
    config = get_cmc_config()
    if not config.active:
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_NOT_CONFIGURED", "message": "CoinMarketCap n'est pas configuré."},
        )
    if config.plan != "enterprise":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "CMC_AI_PLAN_RESTRICTED",
                "message": "Les informations CMC AI nécessitent actuellement un forfait CoinMarketCap Enterprise.",
            },
        )

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=5.0), follow_redirects=False) as client:
            coins = await fetch_coin_insights(client, slug=clean_slug, sources_limit=sources_limit)
    except CmcError as exc:
        logger.warning("CMC AI request failed code=%s status=%s", exc.code, exc.status_code)
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from None

    return {
        "provider": "CoinMarketCap AI",
        "slug": clean_slug,
        "sources_limit": sources_limit,
        "coins": coins,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": "Les réponses CMC AI sont des contenus générés et datés par CoinMarketCap, pas des prévisions garanties.",
    }
