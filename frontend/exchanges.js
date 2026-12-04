/* OMNIA EXCHANGE — display of the platform's own profile only. */
(function () {
  "use strict";
  const setText = (id, value) => {
    const node = document.getElementById(id);
    if (node) node.textContent = value == null || value === "" ? "—" : String(value);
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
    setText("exchangeNotice", "OMNIA reste un portail informatif. Les cours Binance Spot affichés ailleurs sur la page ne constituent pas des transactions exécutées par OMNIA.");
  }

  document.addEventListener("DOMContentLoaded", async () => {
    try {
      await loadOmniaProfile();
    } catch (error) {
      setText("exchangeDescription", error.message || "La fiche OMNIA est indisponible.");
    }
  });
})();
