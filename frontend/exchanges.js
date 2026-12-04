/* OMNIA EXCHANGE — display of our own platform profile and global market coverage.
 * Market prices/volumes shown here belong to the worldwide market data provider,
 * not to OMNIA. OMNIA currently has no executable trading pairs or trade volume.
 */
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
  const usd = value => value == null ? "—" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: Number(value) < 0.01 ? 8 : 2 }).format(value);
  const mga = value => value == null
    ? "—"
    : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: value < 100 ? 4 : 0 }).format(value) + " Ar";
  const percent = value => value == null
    ? "—"
    : (Number(value) >= 0 ? "+" : "") + Number(value).toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " %";
  const dateTime = value => {
    if (!value) return "Non fourni";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? "Non fourni"
      : date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short", timeZone: "UTC" }) + " UTC";
  };
  const makeCell = (row, value, className) => {
    const td = document.createElement("td");
    td.textContent = value == null || value === "" ? "—" : String(value);
    if (className) td.className = className;
    row.appendChild(td);
  };
  const showMessage = message => {
    rows.replaceChildren();
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 7;
    cell.className = "empty-state";
    cell.textContent = message;
    row.appendChild(cell);
    rows.appendChild(row);
  };

  async function loadOmniaProfile() {
    const response = await fetch("/api/platform/profile", {
      headers: { Accept: "application/json" },
      cache: "no-store"
    });
    const payload = await response.json();
    if (!response.ok) {
      const detail = payload.detail;
      throw new Error(typeof detail === "string" ? detail : "La fiche OMNIA est momentanément indisponible.");
    }

    setText("exchangeName", payload.name);
    setText("exchangeMeta", payload.country + " · " + payload.platform_type);
    setText("exchangeCentralized", payload.operating_status);
    setText("exchangeDescription", payload.description);
    setText("exchangeStatus", payload.operating_mode);
    setText("exchangeTrust", payload.trust_score_label);
    setText("exchangeTrustRank", "Aucun classement d'exchange attribué à OMNIA.");
    setText("exchangeCoins", payload.coins == null ? "Aucun" : payload.coins);
    setText("exchangePairs", payload.pairs === 0 ? "Aucune paire active" : payload.pairs);
    setText("exchangePending", payload.pending_transactions_status || "Non activé");
    setText("exchangeManagedAssets", payload.managed_assets_status || "Aucun actif détenu");
    setText("exchangeBalanceNotifications", payload.balance_notifications_enabled ? "Activées" : "Non activées");
    setText("exchangeWeeklyReport", payload.weekly_transaction_report_enabled ? "Activé" : "Non activé");
    setText("exchangeNotice", payload.notice);
  }

  async function loadGlobalMarketCoverage() {
    try {
      const response = await fetch("/api/market", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const market = await response.json();
      if (!response.ok || market.demo !== false || !Array.isArray(market.assets)) {
        throw new Error("Les données mondiales sont momentanément indisponibles. Aucun chiffre fictif n'est affiché ici.");
      }

      setText("exchangeFetchedAt", "Cours consultés : " + dateTime(market.fetchedAt));
      rows.replaceChildren();
      market.assets.forEach(asset => {
        const row = document.createElement("tr");
        makeCell(row, asset.name + " (" + asset.symbol + ")");
        makeCell(row, usd(asset.price_usd));
        makeCell(row, mga(asset.price_mga));
        makeCell(row, percent(asset.change_24h), Number(asset.change_24h) >= 0 ? "positive" : "negative");
        makeCell(row, mga(asset.volume_24h_mga));
        makeCell(row, mga(asset.market_cap_mga));
        makeCell(row, dateTime(asset.last_updated));
        rows.appendChild(row);
      });
      if (!market.assets.length) showMessage("Aucun actif ne figure actuellement dans les données reçues.");
    } catch (error) {
      showMessage(error.message || "Impossible de charger les indicateurs mondiaux.");
    }
  }

  document.addEventListener("DOMContentLoaded", async function () {
    try {
      await loadOmniaProfile();
    } catch (error) {
      setText("exchangeDescription", error.message || "La fiche OMNIA est indisponible.");
    }
    await loadGlobalMarketCoverage();
  });
}());
