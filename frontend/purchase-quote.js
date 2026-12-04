/* OMNIA EXCHANGE — non-executable 6% sell-price simulation. */
(function () {
  "use strict";

  const form = document.getElementById("purchaseSimulationForm");
  if (!form) return;

  const message = document.getElementById("purchaseSimulationMessage");
  const results = document.getElementById("purchaseSimulationResults");
  const amountInput = document.getElementById("purchaseUsdAmount");
  const symbolSelect = document.getElementById("purchaseAssetSymbol");
  const button = form.querySelector('button[type="submit"]');

  const number = value => value == null
    ? "—"
    : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(Number(value)) + " Ar";
  const usd = value => value == null
    ? "—"
    : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(Number(value));

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const amount = Number(amountInput.value);
    const symbol = String(symbolSelect.value || "USD").toUpperCase();
    if (!Number.isFinite(amount) || amount <= 0 || amount > 1000000) {
      message.textContent = "Saisissez un budget USD valide, supérieur à zéro.";
      results.hidden = true;
      return;
    }

    message.textContent = "Calcul du cours indicatif en cours…";
    results.hidden = true;
    button.disabled = true;
    try {
      const url = "/api/quotes/purchase-simulation?amount_usd=" +
        encodeURIComponent(amount) + "&symbol=" + encodeURIComponent(symbol);
      const response = await fetch(url, {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = payload && payload.detail;
        throw new Error(typeof detail === "string" ? detail : (detail && detail.message) || "Simulation indisponible.");
      }

      const asset = payload.asset || {};
      document.getElementById("purchaseAssetResult").textContent =
        (asset.name || asset.symbol || symbol) + " (" + (asset.symbol || symbol) + ")";
      document.getElementById("purchaseQuantityResult").textContent =
        new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 8 }).format(payload.estimated_asset_quantity) +
        " " + (asset.symbol || symbol) + " pour " + usd(payload.budget_usd);
      document.getElementById("purchaseQuoteExpiry").textContent =
        "Calculé à " + new Date(payload.calculated_at).toLocaleTimeString("fr-FR");
      document.getElementById("purchaseBaseMGA").textContent = number(payload.market_value_mga);
      document.getElementById("purchaseFxDate").textContent =
        "1 USD = " + number(payload.reference_usd_mga) + " · " + (payload.reference_date || "date non fournie");
      document.getElementById("purchaseMarginMGA").textContent = number(payload.platform_margin_mga);
      document.getElementById("purchaseTotalMGA").textContent = number(payload.estimated_total_mga);
      document.getElementById("purchaseTotalUSD").textContent =
        usd(payload.budget_usd) + " + marge de " + Number(payload.platform_sell_margin_percent).toLocaleString("fr-FR") + " %";
      document.getElementById("purchaseQuoteNotice").textContent = payload.notice || "";
      message.textContent = "Simulation calculée. Le montant est indicatif et ne constitue pas un ordre.";
      results.hidden = false;
    } catch (error) {
      message.textContent = error.message || "La simulation ne peut pas être calculée pour le moment.";
      results.hidden = true;
    } finally {
      button.disabled = false;
    }
  });
}());
