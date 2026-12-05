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
    setText("exchangeBalanceNotifications", payload.member_accounts_enabled ? "Comptes sécurisés" : "Non activés");
    setText("exchangeWeeklyReport", payload.weekly_transaction_report_enabled ? "Activé" : "Non activé");
    setText("exchangeNotice", "OMNIA affiche des cours indicatifs d'achat et de vente dérivés de Binance Spot. Les espaces membres donnent accès aux simulations, sans exécuter d'ordre ni confirmer de paiement.");
  }

  document.addEventListener("DOMContentLoaded", async () => {
    try {
      await loadOmniaProfile();
    } catch (error) {
      setText("exchangeDescription", error.message || "La fiche OMNIA est indisponible.");
    }
  });
})();
