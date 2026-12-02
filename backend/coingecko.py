"""Shared CoinGecko REST API configuration for Demo and Pro plans."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class CoinGeckoConfig:
    base_url: str
    headers: dict[str, str]
    plan: str
    authenticated: bool


DEMO_API_ROOT = "https://api.coingecko.com/api/v3"
PRO_API_ROOT = "https://pro-api.coingecko.com/api/v3"


def get_coingecko_config() -> CoinGeckoConfig:
    """Prefer a configured Pro key; otherwise keep the working Demo setup."""
    pro_key = os.getenv("COINGECKO_PRO_API_KEY", "").strip()
    if pro_key:
        return CoinGeckoConfig(
            base_url=PRO_API_ROOT,
            headers={"accept": "application/json", "x-cg-pro-api-key": pro_key},
            plan="pro",
            authenticated=True,
        )

    demo_key = os.getenv("COINGECKO_DEMO_API_KEY", "").strip()
    if demo_key:
        return CoinGeckoConfig(
            base_url=DEMO_API_ROOT,
            headers={"accept": "application/json", "x-cg-demo-api-key": demo_key},
            plan="demo",
            authenticated=True,
        )

    return CoinGeckoConfig(
        base_url=DEMO_API_ROOT,
        headers={"accept": "application/json"},
        plan="public",
        authenticated=False,
    )
