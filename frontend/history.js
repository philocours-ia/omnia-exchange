/* OMNIA EXCHANGE — read-only historical snapshot viewer. */
(function () {
  "use strict";
  const form = document.getElementById("historyForm");
  if (!form) return;

  const dateInput = document.getElementById("historyDate");
  const message = document.getElementById("historyMessage");
  const results = document.getElementById("historyResults");
  // CoinMarketCap's daily snapshot is keyed to UTC, not the visitor's local timezone.
  const now = new Date();
  const utcToday = now.toISOString().slice(0, 10);
  const yesterday = new Date(now.getTime() - 24 * 60 * 60 * 1000);
  const yesterdayUtc = yesterday.toISOString().slice(0, 10);
  const oldestDemo = new Date(now.getTime());
  oldestDemo.setUTCDate(oldestDemo.getUTCDate() - 365);
  const oldestDemoUtc = oldestDemo.toISOString().slice(0, 10);

  // The server reports the active provider history window in days.
  dateInput.min = oldestDemoUtc;
  dateInput.max = yesterdayUtc;
  dateInput.value = yesterdayUtc;

  if (window.location.protocol === "http:" || window.location.protocol === "https:") {
    fetch("/api/market/status", { headers: { Accept: "application/json" }, cache: "no-store" })
      .then(response => response.ok ? response.json() : null)
      .then(status => {
        if (!status) {
          dateInput.min = oldestDemoUtc;
          return;
        }
        const limit = status.history_limit_days;
        if (limit == null) {
          dateInput.removeAttribute("min");
        } else {
          const limitDate = new Date(now.getTime());
          limitDate.setUTCDate(limitDate.getUTCDate() - Number(limit));
          dateInput.min = limitDate.toISOString().slice(0, 10);
        }
      })
      .catch(() => { dateInput.min = oldestDemoUtc; });
  }

  const number = (value, suffix) => value == null
    ? "Indisponible"
    : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(value) + (suffix || "");
  const mga = value => value == null ? "Indisponible" : number(value, " Ar");
  const usd = value => value == null ? "Non fourni" : number(value, " USD");

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const coin = document.getElementById("historyCoin").value;
    const selectedDate = dateInput.value;
    if (!selectedDate || selectedDate > yesterdayUtc || selectedDate >= utcToday) {
      message.textContent = "Veuillez choisir une date passée.";
      results.hidden = true;
      return;
    }
    if (dateInput.min && selectedDate < dateInput.min) {
      message.textContent = "La date demandée dépasse la profondeur historique autorisée par le fournisseur de données.";
      results.hidden = true;
      return;
    }

    message.textContent = "Récupération de l'instantané historique…";
    results.hidden = true;
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const response = await fetch("/api/history/" + encodeURIComponent(coin) + "?date=" + encodeURIComponent(selectedDate), {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = payload.detail;
        throw new Error(typeof detail === "string" ? detail : (detail && detail.message) || "Données historiques indisponibles.");
      }
      const data = payload.market_data || {};
      const image = document.getElementById("historyImage");
      if (payload.coin && payload.coin.image) {
        image.src = payload.coin.image;
        image.hidden = false;
      } else {
        image.removeAttribute("src");
        image.hidden = true;
      }
      document.getElementById("historyName").textContent = payload.coin.name || coin;
      document.getElementById("historySymbol").textContent = String(payload.coin.symbol || "").toUpperCase();
      document.getElementById("historySnapshotDate").textContent = "Instantané au " + new Date(payload.date + "T00:00:00Z").toLocaleDateString("fr-FR", { dateStyle: "long", timeZone: "UTC" }) + " · 00:00 UTC";
      document.getElementById("historyPrice").textContent = mga(data.price_mga);
      document.getElementById("historyPriceUsd").textContent = usd(data.price_usd);
      document.getElementById("historyCap").textContent = mga(data.market_cap_mga);
      document.getElementById("historyCapUsd").textContent = usd(data.market_cap_usd);
      document.getElementById("historyVolume").textContent = mga(data.volume_24h_mga);
      document.getElementById("historyVolumeUsd").textContent = usd(data.volume_24h_usd);
      const fx = payload.exchange_rate || {};
      const fxLine = fx.usd_mga
        ? " Conversion MGA selon le taux USD/MGA du " + (fx.date || payload.date) + " (" + (fx.provider || "source non précisée") + ")."
        : " Taux historique USD/MGA indisponible : montants affichés en USD uniquement.";
      document.getElementById("historyDisclaimer").textContent = (payload.notice || "") + fxLine;
      results.hidden = false;
      message.textContent = "Instantané reçu depuis " + (payload.provider || "CoinMarketCap") + ". Ces chiffres décrivent une date passée et ne constituent pas une recommandation.";
    } catch (error) {
      message.textContent = error.message || "La consultation historique a échoué.";
    } finally {
      button.disabled = false;
    }
  });
}());
