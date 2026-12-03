"""OMNIA's own public platform profile.

This describes the current product truthfully: an informational market-data
portal in read-only prototype mode, not an operational trading venue.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/api/platform", tags=["omnia-platform-profile"])


@router.get("/profile")
async def omnia_platform_profile() -> dict[str, Any]:
    """Describe OMNIA itself without fabricating exchange ratings or activity."""
    return {
        "id": "omnia-exchange",
        "name": "OMNIA EXCHANGE",
        "country": "Madagascar",
        "description": (
            "Portail malgache de consultation des marchés numériques, "
            "avec affichage des cours indicatifs en ariary (MGA)."
        ),
        "platform_type": "Portail d'information sur les marchés numériques",
        "operating_status": "Prototype informatif",
        "operating_mode": "Lecture seule",
        "centralized": None,
        "centralization_label": "Sans objet : aucune place de négociation n'est actuellement opérée.",
        "custody_enabled": False,
        "trading_enabled": False,
        "trust_score": None,
        "trust_score_label": "Non évalué / non répertorié par CoinGecko",
        "trust_score_rank": None,
        "coins": None,
        "coins_label": "Catalogue CoinGecko dynamique",
        "catalogue_source": "CoinGecko",
        "pairs": 0,
        "trade_volume_24h_btc": None,
        "tracked_assets": [],
        "source": "Informations produit OMNIA",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": (
            "OMNIA EXCHANGE est actuellement un prototype de consultation en lecture seule. "
            "Les cours et volumes présentés dans le tableau ci-dessous sont des données "
            "mondiales fournies par CoinGecko, et non des transactions ou volumes propres à OMNIA. "
            "OMNIA n'exécute aucun ordre et ne détient aucun actif. Son catalogue est alimenté dynamiquement par CoinGecko; les six actifs du tableau sont une sélection par capitalisation, pas une liste exhaustive."
        ),
    }
