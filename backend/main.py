"""API de démonstration OMNIA EXCHANGE.

Les valeurs retournées sont fictives. Aucun endpoint de trading, de dépôt,
de retrait, d'authentification ou de conservation d'actifs n'est exposé.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(
    title="OMNIA EXCHANGE — Demo API",
    description="API publique de démonstration, sans opérations financières réelles.",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

DEMO_ASSETS: list[dict[str, Any]] = [
    {
        "symbol": "BTC", "name": "Bitcoin", "price_mga": 421_500_000,
        "change_24h": 2.84, "high_24h": 426_100_000, "low_24h": 409_800_000,
        "volume_24h": 18_420, "color": "#f7931a", "icon": "₿",
    },
    {
        "symbol": "ETH", "name": "Ethereum", "price_mga": 14_280_000,
        "change_24h": 1.26, "high_24h": 14_610_000, "low_24h": 13_970_000,
        "volume_24h": 9_840, "color": "#a9a9ff", "icon": "◆",
    },
    {
        "symbol": "USDT", "name": "Tether", "price_mga": 4_620,
        "change_24h": -0.18, "high_24h": 4_650, "low_24h": 4_590,
        "volume_24h": 32_500, "color": "#26a17b", "icon": "₮",
    },
    {
        "symbol": "SOL", "name": "Solana", "price_mga": 965_000,
        "change_24h": 4.12, "high_24h": 988_000, "low_24h": 921_000,
        "volume_24h": 7_210, "color": "#9b82ff", "icon": "◎",
    },
    {
        "symbol": "BNB", "name": "BNB", "price_mga": 2_840_000,
        "change_24h": -0.74, "high_24h": 2_910_000, "low_24h": 2_805_000,
        "volume_24h": 2_960, "color": "#f3ba2f", "icon": "◆",
    },
    {
        "symbol": "ADA", "name": "Cardano", "price_mga": 2_180,
        "change_24h": 0.92, "high_24h": 2_240, "low_24h": 2_120,
        "volume_24h": 1_180, "color": "#3b82f6", "icon": "₳",
    },
]

DEMO_NEWS: list[dict[str, str]] = [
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


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@app.get("/", include_in_schema=False)
def homepage() -> FileResponse:
    """Serve the public demo interface."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str | bool]:
    return {
        "service": "omnia-exchange-demo",
        "status": "ok",
        "demo": True,
        "timestamp": utc_now(),
    }


@app.get("/api/market")
def market() -> dict[str, Any]:
    """Return fictional asset values for interface testing only."""
    return {
        "quote_currency": "MGA",
        "quote_label": "Ariary",
        "demo": True,
        "source": "DONNÉES FICTIVES — PROTOTYPE",
        "updated_at": utc_now(),
        "assets": DEMO_ASSETS,
    }


@app.get("/api/news")
def news() -> dict[str, Any]:
    """Return sample editorial cards; these are not live news."""
    return {
        "demo": True,
        "source": "CONTENUS ÉDITORIAUX D'EXEMPLE",
        "updated_at": utc_now(),
        "articles": DEMO_NEWS,
    }
