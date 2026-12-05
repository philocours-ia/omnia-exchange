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
        "operating_status": "Portail informatif avec espaces membres",
        "operating_mode": "Lecture seule",
        "centralized": None,
        "centralization_label": "Sans objet : aucune place de négociation n'est actuellement opérée.",
        "custody_enabled": False,
        "trading_enabled": False,
        "trust_score": None,
        "trust_score_label": "Non évalué / non répertorié comme exchange",
        "trust_score_rank": None,
        "coins": None,
        "pairs": 0,
        "trade_volume_24h_btc": None,
        "transactions_enabled": False,
        "pending_transactions": None,
        "pending_transactions_status": "Non activé : aucun registre transactionnel.",
        "managed_assets_status": "Aucun actif détenu ou administré par OMNIA.",
        "balance_notifications_enabled": False,
        "weekly_transaction_report_enabled": False,
        "quote_simulation_enabled": True,
        "member_accounts_enabled": True,
        "member_roles": ["client", "admin"],
        "tracked_assets": [],
        "source": "Informations produit OMNIA",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notice": (
            "OMNIA EXCHANGE est un portail informatif en lecture seule avec des espaces membres "
            "sécurisés Client et Administrateur. Les cours d'achat et de vente OMNIA sont des "
            "références indicatives calculées à partir des cotations publiques Binance Spot et "
            "d'un taux de change de référence daté. Les simulations ne créent aucun ordre, ne "
            "confirment aucun paiement et ne réservent aucun actif. OMNIA ne détient aucun "
            "portefeuille ni actif propre et ne revendique aucun volume de transactions exécutées."
        ),
    }
