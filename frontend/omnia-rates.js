(() => {
  "use strict";
  const track = document.getElementById("omniaTickerTrack");
  const status = document.getElementById("omniaTickerStatus");
  if (!track) return;
  const format = (value) => {
    const n = Number(value);
    if (!Number.isFinite(n)) return "—";
    const maximumFractionDigits = n >= 1000 ? 0 : n >= 1 ? 2 : 7;
    return new Intl.NumberFormat("fr-FR", { maximumFractionDigits }).format(n);
  };
  const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  }[c]));
  async function refresh() {
    try {
      const response = await fetch("/api/quotes/omnia-rates", { cache: "no-store", headers: { Accept: "application/json" } });
      const payload = await response.json();
      if (!response.ok) throw new Error((payload.detail && payload.detail.message) || "Cours indisponibles");
      const fx = payload.fx_reference || {};
      const items = [];
      if (Number(fx.usd_mga) > 0) {
        items.push('<span class="ticker-item ticker-fx"><strong>USD / MGA</strong><span>1 USD = ' +
          format(fx.usd_mga) + ' Ar</span><small>' + escape(fx.provider || "BFM") + ' · ' + escape(fx.date || "date non fournie") + '</small></span>');
      }
      (payload.assets || []).forEach((asset) => {
        items.push('<span class="ticker-item"><strong>' + escape(asset.symbol) + '</strong>' +
          '<span class="ticker-buy">OMNIA achète ' + format(asset.buy_price_mga) + ' Ar</span>' +
          '<span class="ticker-sell">OMNIA vend ' + format(asset.sell_price_mga) + ' Ar</span></span>');
      });
      if (!items.length) throw new Error("Aucun cours disponible");
      const content = items.join("");
      track.style.animationDuration = Math.max(90, items.length * 0.7) + "s";
      track.innerHTML = '<div class="ticker-group">' + content + '</div><div class="ticker-group" aria-hidden="true">' + content + '</div>';
      if (status) status.textContent = items.length + " références · actualisation ~15 s · " + new Date(payload.updated_at || Date.now()).toLocaleTimeString("fr-FR");
    } catch (_) {
      if (status) status.textContent = "Cours en cours de chargement ou temporairement indisponibles.";
    }
  }
  refresh();
  window.setInterval(refresh, 15000);
})();