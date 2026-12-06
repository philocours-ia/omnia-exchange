import express from "express";
import { utcNow } from "./utils.js";

export const platformRouter = express.Router();

platformRouter.get("/profile", (_req, res) => {
  res.json({
    id: "omnia-exchange",
    name: "OMNIA EXCHANGE",
    country: "Madagascar",
    description:
      "Portail malgache de consultation des marchés numériques, " +
      "avec affichage des cours indicatifs en ariary (MGA).",
    platform_type: "Portail d'information sur les marchés numériques",
    operating_status: "Portail informatif avec espaces membres",
    operating_mode: "Lecture seule",
    centralized: null,
    centralization_label: "Sans objet : aucune place de négociation n'est actuellement opérée.",
    custody_enabled: false,
    trading_enabled: false,
    trust_score: null,
    trust_score_label: "Non évalué / non répertorié comme exchange",
    trust_score_rank: null,
    coins: null,
    pairs: 0,
    trade_volume_24h_btc: null,
    transactions_enabled: false,
    pending_transactions: null,
    pending_transactions_status: "Non activé : aucun registre transactionnel.",
    managed_assets_status: "Aucun actif détenu ou administré par OMNIA.",
    balance_notifications_enabled: false,
    weekly_transaction_report_enabled: false,
    quote_simulation_enabled: true,
    member_accounts_enabled: true,
    member_roles: ["client", "admin"],
    tracked_assets: [],
    source: "Informations produit OMNIA",
    fetched_at: utcNow(),
    notice:
      "OMNIA EXCHANGE est un portail informatif en lecture seule avec des espaces membres " +
      "sécurisés Client et Administrateur. Les cours d'achat et de vente OMNIA sont des " +
      "références indicatives calculées à partir des cotations publiques Binance Spot et " +
      "d'un taux de change de référence daté. Les simulations ne créent aucun ordre, ne " +
      "confirment aucun paiement et ne réservent aucun actif. OMNIA ne détient aucun " +
      "portefeuille ni actif propre et ne revendique aucun volume de transactions exécutées.",
  });
});
