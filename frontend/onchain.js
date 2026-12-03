/* OMNIA EXCHANGE — read-only WETH on-chain price card. */
(function () {
  "use strict";
  const statusNode = document.getElementById("wethDataStatus");
  if (!statusNode) return;

  const fmt = (value, options = {}) => {
    if (value == null || !Number.isFinite(Number(value))) return "Indisponible";
    return new Intl.NumberFormat("fr-FR", {
      maximumFractionDigits: options.maximumFractionDigits ?? 2,
      notation: options.compact ? "compact" : "standard"
    }).format(Number(value));
  };
  const money = (value, currency, options = {}) => {
    if (value == null || !Number.isFinite(Number(value))) return "Indisponible";
    return new Intl.NumberFormat("fr-FR", {
      style: "currency",
      currency,
      maximumFractionDigits: options.maximumFractionDigits ?? (currency === "USD" ? 2 : 0),
      notation: options.compact ? "compact" : "standard"
    }).format(Number(value));
  };
  const setText = (id, value) => {
    const element = document.getElementById(id);
    if (element) element.textContent = value;
  };
  const time = value => {
    if (!value) return "Non fourni";
    const date = new Date(Number(value) * 1000);
    return Number.isNaN(date.getTime())
      ? "Non fourni"
      : date.toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
  };
  const isoTime = value => {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? null
      : date.toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
  };
  const signedPercent = value => {
    if (value == null || !Number.isFinite(Number(value))) return "Indisponible";
    const numeric = Number(value);
    return (numeric > 0 ? "+" : "") + fmt(numeric, { maximumFractionDigits: 2 }) + " %";
  };

  async function loadWeth() {
    statusNode.textContent = "Interrogation du flux on-chain…";
    try {
      const response = await fetch("/api/onchain/eth/weth", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = payload.detail;
        throw new Error(
          typeof detail === "string"
            ? detail
            : (detail && detail.message) || "Les données WETH sont momentanément indisponibles."
        );
      }

      const market = payload.market_data || {};
      setText("wethPriceMga", money(market.price_mga, "MGA"));
      setText("wethPriceUsd", "Prix USD : " + money(market.price_usd, "USD", { maximumFractionDigits: 4 }));
      const change = document.getElementById("wethChange24h");
      if (change) {
        change.textContent = signedPercent(market.price_change_24h_percentage);
        change.classList.toggle("positive", Number(market.price_change_24h_percentage) > 0);
        change.classList.toggle("negative", Number(market.price_change_24h_percentage) < 0);
      }

      setText("wethVolumeUsd", money(market.volume_24h_usd, "USD", { compact: true }));
      setText("wethVolumeMga", "En ariary : " + money(market.volume_24h_mga, "MGA", { compact: true }));
      setText("wethMarketCapUsd", money(market.market_cap_usd, "USD", { compact: true }));
      setText("wethMarketCapMga", "En ariary : " + money(market.market_cap_mga, "MGA", { compact: true }));
      setText("wethReserveUsd", money(market.total_reserve_usd, "USD", { compact: true }));
      setText("wethReserveMga", "En ariary : " + money(market.total_reserve_mga, "MGA", { compact: true }));
      if (market.last_trade_timestamp) {
        setText("wethLastTrade", "Dernière transaction du pool : " + time(market.last_trade_timestamp));
      } else {
        setText("wethLastTrade", "Prix daté : " + (isoTime(market.price_timestamp) || "horodatage non fourni"));
      }
      setText("wethNotice", payload.notice || "Données on-chain informatives.");

      const fetched = payload.fetched_at ? new Date(payload.fetched_at).toLocaleString("fr-FR", {
        dateStyle: "medium", timeStyle: "short", timeZone: "UTC"
      }) + " UTC" : "heure inconnue";
      const fx = payload.exchange_rate && payload.exchange_rate.usd_mga
        ? " · USD/MGA " + fmt(payload.exchange_rate.usd_mga, { maximumFractionDigits: 2 }) + " (" + (payload.exchange_rate.provider || "source non précisée") + ")"
        : " · conversion MGA indisponible";
      statusNode.textContent = "Flux reçu de " + (payload.provider || "CoinGecko") + " · " + fetched + fx + " · cache serveur " + (payload.cache_ttl_seconds || 10) + " s.";
    } catch (error) {
      statusNode.textContent = error.message || "Impossible de charger le prix WETH.";
      setText("wethPriceMga", "Indisponible");
      setText("wethPriceUsd", "Aucune donnée affichée");
      setText("wethNotice", "Le prix on-chain n'est pas affiché tant que le fournisseur ne fournit pas une réponse autorisée et exploitable.");
    }
  }

  document.addEventListener("DOMContentLoaded", loadWeth);
}());
