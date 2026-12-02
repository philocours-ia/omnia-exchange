/* OMNIA EXCHANGE — public exchange reference panel. */
(function () {
  "use strict";
  const rows = document.getElementById("exchangeTickerRows");
  if (!rows) return;

  const setText = (id, value) => {
    const node = document.getElementById(id);
    if (node) node.textContent = value == null || value === "" ? "—" : String(value);
  };
  const compact = value => value == null
    ? "—"
    : new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 2 }).format(value);
  const usd = value => value == null
    ? "—"
    : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: value < 1 ? 6 : 2 }).format(value);
  const dateTime = value => {
    if (!value) return "Horodatage indisponible";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? "Horodatage indisponible"
      : date.toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
  };
  const cell = (tr, value, className) => {
    const td = document.createElement("td");
    td.textContent = value == null || value === "" ? "—" : String(value);
    if (className) td.className = className;
    tr.appendChild(td);
  };

  async function loadExchangeProfile() {
    try {
      const response = await fetch("/api/exchanges/binance", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = payload.detail;
        throw new Error(typeof detail === "string" ? detail : "Fiche de plateforme indisponible.");
      }

      const logo = document.getElementById("exchangeLogo");
      if (payload.image) {
        logo.src = payload.image;
        logo.alt = "Logo " + (payload.name || "de la plateforme");
        logo.hidden = false;
      }
      setText("exchangeName", payload.name);
      setText("exchangeMeta", [payload.country, payload.year_established ? "Fondée en " + payload.year_established : null].filter(Boolean).join(" · "));
      setText("exchangeCentralized", payload.centralized === true ? "Plateforme centralisée" : payload.centralized === false ? "Plateforme décentralisée" : "Type non précisé");
      setText("exchangeTrust", payload.trust_score == null ? "Non fourni" : payload.trust_score + " / 10");
      setText("exchangeTrustRank", payload.trust_score_rank == null ? "Rang non fourni" : "Rang CoinGecko : " + payload.trust_score_rank);
      setText("exchangeCoins", payload.coins == null ? "—" : compact(payload.coins));
      setText("exchangePairs", payload.pairs == null ? "—" : compact(payload.pairs));
      setText("exchangeVolume", payload.trade_volume_24h_btc == null ? "—" : compact(payload.trade_volume_24h_btc) + " BTC");
      setText("exchangeFetchedAt", "Données consultées : " + dateTime(payload.fetched_at));
      setText("exchangeNotice", payload.notice || "Indicateurs informatifs, sans garantie.");

      rows.replaceChildren();
      const tickers = Array.isArray(payload.tickers) ? payload.tickers : [];
      if (!tickers.length) {
        const tr = document.createElement("tr");
        cell(tr, "Aucune paire retournée par le fournisseur.");
        tr.firstChild.colSpan = 6;
        tr.firstChild.className = "empty-state";
        rows.appendChild(tr);
        return;
      }

      tickers.forEach(ticker => {
        const tr = document.createElement("tr");
        cell(tr, [ticker.base, ticker.target].filter(Boolean).join(" / "));
        cell(tr, usd(ticker.last_usd));
        cell(tr, usd(ticker.volume_usd));
        cell(tr, ticker.spread_percentage == null ? "—" : Number(ticker.spread_percentage).toLocaleString("fr-FR", { maximumFractionDigits: 4 }) + " %");
        cell(tr, ticker.pair_trust_score || "Non fourni");
        const flags = [];
        if (ticker.is_stale) flags.push("Obsolète");
        if (ticker.is_anomaly) flags.push("Anomalie signalée");
        if (!flags.length) flags.push("Non signalée comme obsolète");
        cell(tr, flags.join(" · "));
        tr.title = "Dernière transaction : " + dateTime(ticker.last_traded_at || ticker.timestamp);
        rows.appendChild(tr);
      });
    } catch (error) {
      rows.replaceChildren();
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "empty-state";
      td.textContent = error.message || "Impossible de charger la fiche CoinGecko.";
      tr.appendChild(td);
      rows.appendChild(tr);
      setText("exchangeMeta", "Les informations publiques sont momentanément indisponibles.");
    }
  }

  document.addEventListener("DOMContentLoaded", loadExchangeProfile);
}());
