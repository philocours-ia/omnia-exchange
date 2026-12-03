/* OMNIA EXCHANGE — public DEX pool search and read-only OHLCV explorer. */
(function () {
  "use strict";
  const searchForm = document.getElementById("dexSearchForm");
  const ohlcvForm = document.getElementById("dexOhlcvForm");
  if (!searchForm || !ohlcvForm) return;

  const searchInput = document.getElementById("dexSearch");
  const searchStatus = document.getElementById("dexSearchStatus");
  const resultsNode = document.getElementById("dexPoolResults");
  const networkInput = document.getElementById("dexNetwork");
  const poolInput = document.getElementById("dexPoolAddress");
  const timeframeInput = document.getElementById("dexTimeframe");
  const ohlcvStatus = document.getElementById("dexOhlcvStatus");
  const rowsNode = document.getElementById("dexOhlcvRows");

  function setStatus(node, message) {
    if (node) node.textContent = message;
  }

  function formatNumber(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 6 }).format(Number(value));
  }

  function formatMoney(value) {
    return value == null || !Number.isFinite(Number(value))
      ? "—"
      : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 4 }).format(Number(value)) + " USD";
  }

  function makeText(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text == null ? "" : String(text);
    return node;
  }

  function renderPools(items) {
    resultsNode.replaceChildren();
    if (!items.length) {
      resultsNode.appendChild(makeText("p", "empty-state", "Aucune pool trouvée pour cette recherche."));
      return;
    }
    items.forEach((pool) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "dex-pool-card";
      const title = makeText("strong", "", pool.name || "Pool sans nom");
      const tokens = [pool.base_token && pool.base_token.symbol, pool.quote_token && pool.quote_token.symbol]
        .filter(Boolean).join(" / ");
      const subtitle = makeText("span", "", (tokens || "Paire non précisée") + " · " + (pool.network || "réseau inconnu") + " · " + (pool.dex_id || "DEX"));
      const metrics = makeText("small", "", "Prix indicatif : " + formatMoney(pool.price_usd) + " · Réserves : " + formatMoney(pool.reserve_usd));
      button.append(title, subtitle, metrics);
      button.addEventListener("click", () => {
        networkInput.value = pool.network || "";
        poolInput.value = pool.address || "";
        setStatus(ohlcvStatus, "Pool sélectionnée. Lancez le chargement OHLCV pour consulter ses chandeliers.");
        ohlcvForm.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      resultsNode.appendChild(button);
    });
  }

  searchForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = searchInput.value.trim();
    if (query.length < 2) {
      setStatus(searchStatus, "Saisissez au moins deux caractères.");
      return;
    }
    const button = searchForm.querySelector("button[type=submit]");
    button.disabled = true;
    setStatus(searchStatus, "Recherche des pools publics sur GeckoTerminal…");
    resultsNode.replaceChildren();
    try {
      const response = await fetch("/api/dex/search/pools?q=" + encodeURIComponent(query) + "&limit=20", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "Recherche DEX indisponible.");
      const items = Array.isArray(payload.items) ? payload.items : [];
      renderPools(items);
      setStatus(searchStatus, items.length + " pool(s) trouvée(s) · Source : GeckoTerminal · " + (payload.fetched_at || "horodatage non fourni"));
    } catch (error) {
      setStatus(searchStatus, error.message || "Impossible de rechercher les pools.");
    } finally {
      button.disabled = false;
    }
  });

  ohlcvForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const network = networkInput.value.trim().toLowerCase();
    const pool = poolInput.value.trim();
    if (!network || !pool) {
      setStatus(ohlcvStatus, "Renseignez le réseau et l'adresse de la pool.");
      return;
    }
    const button = ohlcvForm.querySelector("button[type=submit]");
    button.disabled = true;
    setStatus(ohlcvStatus, "Chargement des chandeliers OHLCV…");
    rowsNode.replaceChildren();
    try {
      const url = "/api/dex/pools/" + encodeURIComponent(network) + "/" + encodeURIComponent(pool)
        + "/ohlcv?timeframe=" + encodeURIComponent(timeframeInput.value) + "&aggregate=1&limit=100";
      const response = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "Historique OHLCV indisponible.");
      const candles = Array.isArray(payload.candles) ? payload.candles : [];
      if (!candles.length) {
        const emptyRow = document.createElement("tr");
        emptyRow.appendChild(makeText("td", "empty-state", "Aucun chandelier disponible pour cette pool et cette période."));
        rowsNode.appendChild(emptyRow);
        setStatus(ohlcvStatus, "Aucun chandelier disponible pour cette pool et cette période.");
        return;
      }
      candles.forEach((candle) => {
        const row = document.createElement("tr");
        const date = new Date(Number(candle.timestamp) * 1000);
        const dateLabel = Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("fr-FR", { timeZone: "UTC" }) + " UTC";
        [dateLabel, formatNumber(candle.open), formatNumber(candle.high), formatNumber(candle.low),
          formatNumber(candle.close), formatMoney(candle.volume)].forEach((value) => row.appendChild(makeText("td", "", value)));
        rowsNode.appendChild(row);
      });
      setStatus(ohlcvStatus, candles.length + " chandelier(s) · GeckoTerminal · " + payload.timeframe + " · " + payload.fetched_at);
    } catch (error) {
      setStatus(ohlcvStatus, error.message || "Impossible de charger les chandeliers.");
    } finally {
      button.disabled = false;
    }
  });
}());
