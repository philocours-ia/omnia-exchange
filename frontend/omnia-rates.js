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
  let currentSignature = "";
  let refreshing = false;
  function makeItems(payload) {
    const fx = payload.fx_reference || {};
    const items = [];
    if (Number(fx.usd_mga) > 0) items.push({
      key:"fx",kind:"fx",rate:fx.usd_mga,provider:fx.provider || "BFM",date:fx.date || "date non fournie"
    });
    (payload.assets || []).forEach((asset) => {
      const symbol = String(asset.symbol || "").toUpperCase();
      if (symbol) items.push({key:"asset:"+symbol,kind:"asset",symbol,buy:asset.buy_price_mga,sell:asset.sell_price_mga});
    });
    return items;
  }
  function itemMarkup(item) {
    if (item.kind === "fx") return '<span class="ticker-item ticker-fx" data-key="fx"><strong>USD / MGA</strong><span class="ticker-fx-value"></span><small class="ticker-source"></small></span>';
    return '<span class="ticker-item" data-key="' + escape(item.key) + '"><strong></strong><span class="ticker-buy"></span><span class="ticker-sell"></span></span>';
  }
  function updateGroup(group, items) {
    items.forEach((item,index) => {
      const node = group.children[index];
      if (!node) return;
      if (item.kind === "fx") {
        const value = node.querySelector(".ticker-fx-value");
        const source = node.querySelector(".ticker-source");
        if (value) value.textContent = "1 USD = " + format(item.rate) + " Ar";
        if (source) source.textContent = item.provider + " · " + item.date;
      } else {
        const symbol = node.querySelector("strong");
        const buy = node.querySelector(".ticker-buy");
        const sell = node.querySelector(".ticker-sell");
        if (symbol) symbol.textContent = item.symbol;
        if (buy) buy.textContent = "OMNIA achète " + format(item.buy) + " Ar";
        if (sell) sell.textContent = "OMNIA vend " + format(item.sell) + " Ar";
      }
    });
  }
  function renderItems(items) {
    const signature = items.map(item => item.key).join("|");
    const groups = Array.from(track.querySelectorAll(".ticker-group"));
    if (signature !== currentSignature || groups.length !== 2 || groups[0].children.length !== items.length) {
      const animation = track.getAnimations ? track.getAnimations()[0] : null;
      const oldDuration = animation && animation.effect ? Number(animation.effect.getTiming().duration) : 0;
      const oldTime = animation ? Number(animation.currentTime) : 0;
      const progress = oldDuration > 0 && Number.isFinite(oldTime)
        ? ((oldTime % oldDuration) + oldDuration) % oldDuration / oldDuration : 0;
      const markup = items.map(itemMarkup).join("");
      track.innerHTML = '<div class="ticker-group">' + markup + '</div><div class="ticker-group" aria-hidden="true">' + markup + '</div>';
      const firstGroup = track.querySelector(".ticker-group");
      const distance = firstGroup ? firstGroup.scrollWidth : 0;
      const durationSeconds = Math.max(230, distance / 28);
      track.style.animationDuration = durationSeconds + "s";
      const nextAnimation = track.getAnimations ? track.getAnimations()[0] : null;
      if (nextAnimation) nextAnimation.currentTime = progress * durationSeconds * 1000;
      currentSignature = signature;
    }
    track.querySelectorAll(".ticker-group").forEach(group => updateGroup(group, items));
  }
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      const response = await fetch("/api/quotes/omnia-rates",{cache:"no-store",headers:{Accept:"application/json"}});
      const payload = await response.json();
      if (!response.ok) throw new Error((payload.detail && payload.detail.message) || "Cours indisponibles");
      const items = makeItems(payload);
      if (!items.length) throw new Error("Aucun cours disponible");
      renderItems(items);
      if (status) status.textContent = items.length + " références · défilement ralenti · actualisation toutes les 15 s · " +
        new Date(payload.updated_at || Date.now()).toLocaleTimeString("fr-FR");
    } catch (_) {
      if (status) status.textContent = "Cours en cours de chargement ou temporairement indisponibles.";
    } finally {
      refreshing = false;
    }
  }
  refresh();
  window.setInterval(refresh,15000);
})();