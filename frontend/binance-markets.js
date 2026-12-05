/* OMNIA EXCHANGE — Binance Spot public market view (read-only). */
(() => {
  "use strict";

  const API = "/api/binance";
  const STREAM_BASE = "wss://data-stream.binance.vision/stream?streams=";
  const LIVE_STREAM_COUNT = 30;
  const $ = (id) => document.getElementById(id);
  const state = {
    markets: [],
    quoteAsset: "USDT",
    selected: "",
    interval: "1h",
    candles: [],
    socket: null,
    reconnectTimer: null,
    reconnectAttempt: 0,
    loading: false,
    search: "",
    stableQuoteMGA: null,
    fxDate: null,
    fxProvider: null
  };

  const number = (value) => {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  };

  function price(value) {
    const n = number(value);
    if (n === null) return "—";
    const digits = n >= 1000 ? 2 : n >= 1 ? 4 : n >= 0.01 ? 6 : 9;
    return n.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: digits });
  }

  function formatMGA(value) {
    const n = number(value);
    if (n === null) return "—";
    return "≈ " + new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 2 }).format(n) + " Ar";
  }

  function localMGA(item) {
    if (!item || !["USDT", "USDC"].includes(item.quote_asset) || state.stableQuoteMGA === null) return "—";
    return formatMGA(item.last_price * state.stableQuoteMGA);
  }

  function compact(value) {
    const n = number(value);
    if (n === null) return "—";
    return new Intl.NumberFormat("fr-FR", {
      notation: "compact", maximumFractionDigits: 2
    }).format(n);
  }

  function pct(value) {
    const n = number(value);
    if (n === null) return "—";
    return (n > 0 ? "+" : "") + n.toLocaleString("fr-FR", {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    }) + " %";
  }

  function signedClass(value) {
    const n = number(value);
    return n === null || n === 0 ? "neutral" : n > 0 ? "positive" : "negative";
  }

  function escape(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
  }

  function marketUrl(path, params) {
    const query = new URLSearchParams(params);
    return API + path + "?" + query.toString();
  }

  async function getJson(url) {
    const response = await fetch(url, {
      headers: { Accept: "application/json" },
      cache: "no-store"
    });
    let payload;
    try { payload = await response.json(); }
    catch (_) { throw new Error("Réponse Binance illisible."); }
    if (!response.ok) {
      const detail = payload && payload.detail;
      throw new Error(typeof detail === "string" ? detail : (detail && detail.message) || "Données Binance momentanément indisponibles.");
    }
    return payload;
  }

  function setConnectionStatus(mode, message) {
    const stateEl = $("binanceLiveState");
    if (!stateEl) return;
    stateEl.className = "binance-connection " + mode;
    stateEl.innerHTML = '<span class="binance-connection-dot"></span>' + escape(message);
  }

  function renderSummary() {
    const total = $("binanceMarketCount");
    const volume = $("binanceMarketVolume");
    const gainers = $("binanceMarketMovers");
    if (total) total.textContent = state.markets.length.toLocaleString("fr-FR");
    if (volume) volume.textContent = compact(state.markets.reduce((sum, item) => sum + (item.quote_volume || 0), 0)) + " " + state.quoteAsset;
    if (gainers) {
      const up = state.markets.filter((item) => (item.price_change_percent || 0) > 0).length;
      gainers.textContent = up.toLocaleString("fr-FR") + " / " + state.markets.length.toLocaleString("fr-FR");
    }
  }

  function renderMarketRows() {
    const body = $("binanceMarketRows");
    if (!body) return;
    const filtered = state.markets.filter((item) => {
      const query = state.search.toLowerCase();
      return !query || item.symbol.toLowerCase().includes(query) ||
        item.base_asset.toLowerCase().includes(query);
    });
    if (!filtered.length) {
      body.innerHTML = '<tr><td colspan="7" class="binance-empty">Aucune paire ne correspond à cette recherche.</td></tr>';
      return;
    }
    body.innerHTML = filtered.map((item) => {
      const selected = item.symbol === state.selected ? " selected" : "";
      return '<tr class="binance-market-row' + selected + '" data-symbol="' + escape(item.symbol) + '" tabindex="0" role="button" aria-label="Afficher ' + escape(item.symbol) + '">' +
        '<td><div class="binance-pair"><span class="binance-pair-icon"><img src="' + escape(item.icon_url || ("https://raw.githubusercontent.com/spothq/cryptocurrency-icons/master/128/color/" + item.base_asset.toLowerCase() + ".png")) + '" alt="" loading="lazy" onerror="this.hidden=true"><span>' + escape(item.icon_fallback || item.base_asset.slice(0, 1)) + '</span></span><span><strong>' + escape(item.base_asset) + '</strong><small>/' + escape(item.quote_asset) + '</small></span></div></td>' +
        '<td class="binance-price-cell">' + price(item.last_price) + '</td>' +
        '<td class="binance-mga-cell">' + localMGA(item) + '</td>' +
        '<td class="' + signedClass(item.price_change_percent) + ' binance-change-cell">' + pct(item.price_change_percent) + '</td>' +
        '<td>' + price(item.high_price) + '</td><td>' + price(item.low_price) + '</td>' +
        '<td>' + compact(item.quote_volume) + ' ' + escape(item.quote_asset) + '</td></tr>';
    }).join("");
    const summary = $("binanceTableSummary");
    if (summary) summary.textContent = filtered.length + " paire(s) affichée(s) · volume 24 h · équivalent MGA indicatif via CMC / BFM";
  }

  function renderSelectedHeader(item) {
    if (!item) return;
    $("binanceSelectedPair").textContent = item.base_asset + " / " + item.quote_asset;
    $("binanceSelectedSymbol").textContent = item.symbol;
    $("binanceSelectedPrice").textContent = price(item.last_price) + " " + item.quote_asset;
    const localPrice = $("binanceSelectedPriceMGA");
    if (localPrice) localPrice.textContent = "Équivalent en ariary : " + localMGA(item) + (state.fxDate ? " · référence " + state.fxDate + " (" + (state.fxProvider || "BFM") + ")" : " · conversion CMC / BFM");
    const change = $("binanceSelectedChange");
    change.textContent = pct(item.price_change_percent) + " · 24 h";
    change.className = "binance-selected-change " + signedClass(item.price_change_percent);
    $("binanceSelectedHigh").textContent = price(item.high_price);
    $("binanceSelectedLow").textContent = price(item.low_price);
    $("binanceSelectedVolume").textContent = compact(item.quote_volume) + " " + item.quote_asset;
    const bid = $("binanceBestBid");
    const ask = $("binanceBestAsk");
    const spread = $("binanceSpread");
    if (bid) bid.textContent = price(item.bid_price);
    if (ask) ask.textContent = price(item.ask_price);
    if (spread) {
      const gap = number(item.ask_price) !== null && number(item.bid_price) !== null
        ? number(item.ask_price) - number(item.bid_price) : null;
      spread.textContent = gap === null ? "—" : price(gap) + " " + item.quote_asset;
    }
  }

  function patchTicker(ticker) {
    if (!ticker || !ticker.s) return;
    const symbol = String(ticker.s).toUpperCase();
    const item = state.markets.find((row) => row.symbol === symbol);
    if (!item) return;
    item.last_price = number(ticker.c) ?? item.last_price;
    item.price_change = number(ticker.p) ?? item.price_change;
    item.price_change_percent = number(ticker.P) ?? item.price_change_percent;
    item.high_price = number(ticker.h) ?? item.high_price;
    item.low_price = number(ticker.l) ?? item.low_price;
    item.quote_volume = number(ticker.q) ?? item.quote_volume;
    item.base_volume = number(ticker.v) ?? item.base_volume;
    item.bid_price = number(ticker.b) ?? item.bid_price;
    item.bid_quantity = number(ticker.B) ?? item.bid_quantity;
    item.ask_price = number(ticker.a) ?? item.ask_price;
    item.ask_quantity = number(ticker.A) ?? item.ask_quantity;
    item.trade_count = number(ticker.n) ?? item.trade_count;

    const row = document.querySelector('.binance-market-row[data-symbol="' + symbol + '"]');
    if (row) {
      const cells = row.children;
      if (cells[1]) cells[1].textContent = price(item.last_price);
      if (cells[2]) cells[2].textContent = localMGA(item);
      if (cells[3]) {
        cells[3].textContent = pct(item.price_change_percent);
        cells[3].className = "binance-change-cell " + signedClass(item.price_change_percent);
      }
      if (cells[4]) cells[4].textContent = price(item.high_price);
      if (cells[5]) cells[5].textContent = price(item.low_price);
      if (cells[6]) cells[6].textContent = compact(item.quote_volume) + " " + item.quote_asset;
    }
    if (symbol === state.selected) renderSelectedHeader(item);
  }

  function drawCandles() {
    const canvas = $("binanceCandleChart");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.floor(rect.width);
    const height = Math.floor(rect.height);
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(ratio, ratio);
    ctx.clearRect(0, 0, width, height);

    const bars = state.candles.filter((c) =>
      [c.open, c.high, c.low, c.close].every((v) => number(v) !== null)
    );
    if (bars.length < 2) {
      ctx.fillStyle = "rgba(255,255,255,.55)";
      ctx.font = "12px system-ui";
      ctx.fillText("Historique des chandeliers en attente…", 18, 28);
      return;
    }

    const pad = { top: 14, right: 72, bottom: 20, left: 12 };
    const max = Math.max(...bars.map((c) => c.high));
    const min = Math.min(...bars.map((c) => c.low));
    const margin = (max - min || Math.abs(max) * 0.01 || 1) * 0.06;
    const top = max + margin;
    const bottom = min - margin;
    const plotHeight = height - pad.top - pad.bottom;
    const plotWidth = width - pad.left - pad.right;
    const y = (v) => pad.top + (top - v) / (top - bottom) * plotHeight;

    ctx.strokeStyle = "rgba(255,255,255,.075)";
    ctx.lineWidth = 1;
    ctx.fillStyle = "rgba(255,255,255,.5)";
    ctx.font = "10px system-ui";
    for (let i = 0; i <= 4; i += 1) {
      const yy = pad.top + plotHeight * i / 4;
      ctx.beginPath(); ctx.moveTo(pad.left, yy); ctx.lineTo(width - pad.right + 4, yy); ctx.stroke();
      const value = top - (top - bottom) * i / 4;
      ctx.fillText(price(value), width - pad.right + 9, yy + 3);
    }

    const step = plotWidth / bars.length;
    const candleWidth = Math.max(2, Math.min(10, step * 0.64));
    bars.forEach((c, index) => {
      const x = pad.left + step * index + step / 2;
      const rising = c.close >= c.open;
      const color = rising ? "#36c98b" : "#ef3037";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(x, y(c.high)); ctx.lineTo(x, y(c.low)); ctx.stroke();
      const topBody = Math.min(y(c.open), y(c.close));
      const bodyHeight = Math.max(1.4, Math.abs(y(c.open) - y(c.close)));
      ctx.fillRect(x - candleWidth / 2, topBody, candleWidth, bodyHeight);
    });
    const last = bars[bars.length - 1];
    const label = $("binanceCandleLast");
    if (label) label.textContent = price(last.close) + " " + (state.quoteAsset || "USDT");
  }

  function normalizeCandle(k) {
    return {
      open_time: Number(k.t), open: number(k.o), high: number(k.h),
      low: number(k.l), close: number(k.c), base_volume: number(k.v),
      close_time: Number(k.T), quote_volume: number(k.q), trade_count: Number(k.n || 0)
    };
  }

  function patchKline(message) {
    if (!message || message.e !== "kline" || !message.k || message.s !== state.selected) return;
    const candle = normalizeCandle(message.k);
    const last = state.candles[state.candles.length - 1];
    if (last && last.open_time === candle.open_time) state.candles[state.candles.length - 1] = candle;
    else state.candles.push(candle);
    if (state.candles.length > 160) state.candles.shift();
    drawCandles();
  }

  function renderDepth(payload) {
    const bids = Array.isArray(payload.bids) ? payload.bids : [];
    const asks = Array.isArray(payload.asks) ? payload.asks : [];
    const bidEl = $("binanceBidLevels");
    const askEl = $("binanceAskLevels");
    const format = (levels, klass) => levels.slice(0, 8).map((level) =>
      '<div class="binance-depth-row ' + klass + '"><strong>' + price(level[0]) + '</strong><span>' + compact(level[1]) + '</span></div>'
    ).join("");
    bidEl.innerHTML = bids.length ? format(bids, "bid") : '<div class="binance-empty">Indisponible</div>';
    askEl.innerHTML = asks.length ? format(asks, "ask") : '<div class="binance-empty">Indisponible</div>';
    const status = $("binanceDepthStatus");
    if (status) status.textContent = "Instantané du carnet · mise à jour à la sélection";
  }

  function renderTrades(payload) {
    const rows = $("binanceTradeRows");
    const trades = Array.isArray(payload.trades) ? payload.trades.slice().reverse() : [];
    if (!trades.length) {
      rows.innerHTML = '<div class="binance-empty">Aucune transaction récente disponible.</div>';
      return;
    }
    rows.innerHTML = trades.slice(0, 12).map((trade) => {
      const sell = Boolean(trade.is_buyer_maker);
      const time = trade.time ? new Date(Number(trade.time)).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "—";
      return '<div class="binance-trade-row ' + (sell ? "negative" : "positive") + '"><time>' + time + '</time><strong>' + price(trade.price) + '</strong><span>' + compact(trade.quantity) + '</span></div>';
    }).join("");
  }

  async function loadDetail(symbol) {
    state.selected = symbol;
    const item = state.markets.find((row) => row.symbol === symbol);
    renderMarketRows();
    if (item) renderSelectedHeader(item);
    $("binanceSelectedPair").textContent = symbol.replace(/([A-Z0-9]+)(USDT|USDC|FDUSD|BTC|BNB|EUR|TRY)$/, "$1 / $2");
    $("binanceSelectedSymbol").textContent = symbol;
    $("binanceCandleLast").textContent = "Chargement…";
    $("binanceBidLevels").innerHTML = '<div class="binance-empty">Chargement…</div>';
    $("binanceAskLevels").innerHTML = '<div class="binance-empty">Chargement…</div>';
    $("binanceTradeRows").innerHTML = '<div class="binance-empty">Chargement…</div>';

    const params = { symbol };
    const requests = await Promise.allSettled([
      getJson(marketUrl("/klines", { ...params, interval: state.interval, limit: "120" })),
      getJson(marketUrl("/depth", { ...params, limit: "10" })),
      getJson(marketUrl("/trades", { ...params, limit: "20" }))
    ]);
    if (state.selected !== symbol) return;
    if (requests[0].status === "fulfilled") {
      state.candles = requests[0].value.candles || [];
      drawCandles();
    } else {
      $("binanceCandleLast").textContent = "Historique indisponible";
    }
    if (requests[1].status === "fulfilled") renderDepth(requests[1].value);
    else {
      $("binanceBidLevels").innerHTML = '<div class="binance-empty">Carnet momentanément indisponible.</div>';
      $("binanceAskLevels").innerHTML = "";
    }
    if (requests[2].status === "fulfilled") renderTrades(requests[2].value);
    else $("binanceTradeRows").innerHTML = '<div class="binance-empty">Transactions momentanément indisponibles.</div>';
    connectStreams();
  }

  function connectStreams() {
    if (state.socket) {
      state.socket.onclose = null;
      try { state.socket.close(); } catch (_) {}
      state.socket = null;
    }
    window.clearTimeout(state.reconnectTimer);
    if (!state.markets.length || !state.selected || document.hidden) return;
    const symbols = state.markets.slice(0, LIVE_STREAM_COUNT).map((item) => item.symbol.toLowerCase());
    if (!symbols.includes(state.selected.toLowerCase())) symbols[symbols.length - 1] = state.selected.toLowerCase();
    const streams = [...new Set(symbols.map((symbol) => symbol + "@ticker"))];
    streams.push(state.selected.toLowerCase() + "@kline_" + state.interval);
    const url = STREAM_BASE + streams.join("/");
    try {
      const socket = new WebSocket(url);
      state.socket = socket;
      setConnectionStatus("connecting", "Connexion au flux Binance…");
      socket.onopen = () => {
        if (state.socket !== socket) return;
        state.reconnectAttempt = 0;
        setConnectionStatus("live", "BINANCE SPOT · TEMPS RÉEL");
      };
      socket.onmessage = (event) => {
        try {
          const envelope = JSON.parse(event.data);
          const payload = envelope && envelope.data ? envelope.data : envelope;
          if (payload && payload.e === "24hrTicker") patchTicker(payload);
          else if (payload && payload.e === "kline") patchKline(payload);
        } catch (_) { /* Ignore malformed stream frames without breaking the UI. */ }
      };
      socket.onerror = () => setConnectionStatus("snapshot", "Données Binance · flux direct en reprise");
      socket.onclose = () => {
        if (state.socket !== socket) return;
        state.socket = null;
        setConnectionStatus("snapshot", "Instantané REST · reconnexion du flux");
        const delay = Math.min(30000, 1500 * Math.pow(2, state.reconnectAttempt++));
        state.reconnectTimer = window.setTimeout(connectStreams, delay);
      };
    } catch (_) {
      setConnectionStatus("snapshot", "Instantané REST · WebSocket indisponible");
    }
  }

  async function loadMarkets(preserveSelection = true) {
    if (state.loading) return;
    state.loading = true;
    if (!state.markets.length) setConnectionStatus("connecting", "Chargement des marchés Binance…");
    try {
      const payload = await getJson(marketUrl("/markets", {
        quote_asset: state.quoteAsset, limit: "40"
      }));
      if (payload.provider !== "Binance Spot" || payload.market_type !== "SPOT" || !Array.isArray(payload.markets)) {
        throw new Error("La réponse ne correspond pas aux marchés Binance Spot.");
      }
      state.markets = payload.markets;
      try {
        const globalMarket = await getJson("/api/market");
        if (globalMarket && globalMarket.provider === "CoinMarketCap" && Array.isArray(globalMarket.assets)) {
          const stable = globalMarket.assets.find((asset) => asset.symbol === state.quoteAsset && asset.price_mga != null);
          state.stableQuoteMGA = stable ? number(stable.price_mga) : null;
          state.fxDate = globalMarket.fxDate || null;
          state.fxProvider = globalMarket.fxProvider || null;
        } else {
          state.stableQuoteMGA = null;
        }
      } catch (_) {
        state.stableQuoteMGA = null;
        state.fxDate = null;
        state.fxProvider = null;
      }
      const selectedExists = state.markets.some((item) => item.symbol === state.selected);
      if (!preserveSelection || !selectedExists) {
        const preferred = state.markets.find((item) => item.symbol === "BTCUSDT") || state.markets[0];
        state.selected = preferred ? preferred.symbol : "";
      }
      renderSummary();
      renderMarketRows();
      const selected = state.markets.find((item) => item.symbol === state.selected);
      if (selected) renderSelectedHeader(selected);
      if (!state.selected) throw new Error("Aucune paire Spot disponible pour cette devise de cotation.");
      setConnectionStatus("snapshot", "Instantané Binance · connexion au flux");
      if (!preserveSelection || !selectedExists || !state.candles.length) {
        await loadDetail(state.selected);
      } else {
        connectStreams();
      }
    } catch (error) {
      if (!state.markets.length) {
        $("binanceMarketRows").innerHTML = '<tr><td colspan="7" class="binance-empty">' + escape(error.message || "Marchés Binance indisponibles.") + '</td></tr>';
        setConnectionStatus("error", "Marchés Binance indisponibles");
      } else {
        setConnectionStatus("snapshot", "Dernier instantané conservé · actualisation échouée");
      }
    } finally {
      state.loading = false;
    }
  }


  // The converter uses Binance last-traded prices for the asset itself.
  // CoinMarketCap is queried only for the USDT/USDC-to-MGA reference values.
  const converterState = { assets: [], availableCount: 0, quoteMga: {}, fxDate: null, fxProvider: null, updatedAt: null };
  const iconBase = "https://raw.githubusercontent.com/spothq/cryptocurrency-icons/master/128/color";

  function converterNumber(value) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function converterMGA(value) {
    const n = converterNumber(value);
    if (n === null) return "—";
    return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: n < 100 ? 4 : 0 }).format(n) + " Ar";
  }

  function selectedConverterAsset() {
    const select = $("cryptoSelect");
    return select ? converterState.assets.find((asset) => asset.symbol === select.value) : null;
  }

  function updateConverterIcon(asset) {
    const img = $("cryptoSelectIcon");
    const fallback = $("cryptoSelectFallback");
    if (!img || !fallback || !asset) return;
    fallback.textContent = asset.icon_fallback || asset.symbol.slice(0, 1);
    img.hidden = true;
    img.onerror = () => { img.hidden = true; };
    img.onload = () => { img.hidden = false; };
    img.src = asset.icon_url || (iconBase + "/" + encodeURIComponent(asset.symbol.toLowerCase()) + ".png");
  }

  function renderConverterValue() {
    const output = $("cryptoAmount");
    const rateLabel = $("conversionRate");
    const amountInput = $("mgaAmount");
    if (!output || !rateLabel || !amountInput) return;
    const rawAmount = amountInput.value.trim();
    const amount = converterNumber(rawAmount);
    const asset = selectedConverterAsset();
    if (!asset || rawAmount === "" || amount === null || amount < 0) {
      output.textContent = "—";
      rateLabel.textContent = "Saisissez un montant et sélectionnez un actif Binance Spot.";
      return;
    }

    const quoteMga = converterNumber(converterState.quoteMga[asset.quote_asset]);
    const priceQuote = converterNumber(asset.price_quote);
    if (quoteMga === null || quoteMga <= 0 || priceQuote === null || priceQuote <= 0) {
      output.textContent = "—";
      rateLabel.textContent = "Cours Binance ou référence de change USDT/USDC indisponible.";
      updateConverterIcon(asset);
      return;
    }

    const unitPriceMga = priceQuote * quoteMga;
    output.textContent = (amount / unitPriceMga).toLocaleString("fr-FR", { maximumFractionDigits: 10 });
    const quoteText = asset.is_quote_reference
      ? "référence USDT"
      : asset.pair_symbol + " · dernier prix Binance Spot";
    rateLabel.textContent = "1 " + asset.symbol + " ≈ " + converterMGA(unitPriceMga) + " · " + quoteText;

    const source = $("converterSourceStatus");
    if (source) {
      source.textContent = "Cours crypto : Binance Spot · Référence " + asset.quote_asset +
        "/MGA : CoinMarketCap + USD/MGA " + (converterState.fxProvider || "BFM") +
        (converterState.fxDate ? " (" + converterState.fxDate + ")" : "") +
        (converterState.updatedAt ? " · mise à jour " + new Date(converterState.updatedAt).toLocaleTimeString("fr-FR") : "");
    }
    updateConverterIcon(asset);
  }

  function populateConverterAssets(assets, availableCount) {
    const select = $("cryptoSelect");
    if (!select || !assets.length) return;
    const current = select.value;
    converterState.assets = assets;
    const available = Number(availableCount);
    converterState.availableCount = Number.isFinite(available) && available > 0 ? available : assets.length;
    select.innerHTML = assets.map((asset) => {
      const name = String(asset.name || asset.symbol);
      const shortName = name.length > 22 ? name.slice(0, 19) + "…" : name;
      return '<option value="' + escape(asset.symbol) + '">' +
        escape(asset.symbol) + " — " + escape(shortName) + "</option>";
    }).join("");
    const caption = $("converterAssetCaption");
    if (caption) {
      caption.textContent = "TOP " + assets.length.toLocaleString("fr-FR") + " · BINANCE SPOT";
      caption.title = assets.length + " actifs affichés sur " + converterState.availableCount + " actifs Binance Spot disponibles.";
    }
    const preferred = assets.some((asset) => asset.symbol === current)
      ? current
      : (assets.some((asset) => asset.symbol === "USDT") ? "USDT" : assets[0].symbol);
    select.value = preferred;
    renderConverterValue();
  }

  async function refreshConverterPrices() {
    const payload = await getJson("/api/binance/converter-assets");
    if (payload.provider !== "Binance Spot" || payload.market_type !== "SPOT" || !Array.isArray(payload.assets) || !payload.assets.length) {
      throw new Error("La liste des actifs Binance Spot est indisponible.");
    }
    converterState.updatedAt = payload.updated_at || null;
    populateConverterAssets(payload.assets, payload.available_count);
  }

  async function refreshConverterFx() {
    const payload = await getJson("/api/market");
    if (payload.provider !== "CoinMarketCap" || !Array.isArray(payload.assets)) {
      throw new Error("La référence USDT/USDC de CoinMarketCap est indisponible.");
    }
    const rates = {};
    payload.assets.forEach((asset) => {
      if (["USDT", "USDC"].includes(asset.symbol) && converterNumber(asset.price_mga) > 0) {
        rates[asset.symbol] = Number(asset.price_mga);
      }
    });
    converterState.quoteMga = rates;
    converterState.fxDate = payload.fxDate || null;
    converterState.fxProvider = payload.fxProvider || null;
    renderConverterValue();
  }

  function initConverter() {
    const select = $("cryptoSelect");
    const amountInput = $("mgaAmount");
    if (!select || !amountInput || !$("cryptoAmount")) return;
    select.addEventListener("change", renderConverterValue);
    amountInput.addEventListener("input", renderConverterValue);

    Promise.allSettled([refreshConverterPrices(), refreshConverterFx()]).then((results) => {
      const failure = results.find((result) => result.status === "rejected");
      if (failure && !converterState.assets.length) {
        $("conversionRate").textContent = failure.reason.message || "Les données de conversion sont indisponibles.";
      } else {
        renderConverterValue();
      }
    });

    window.setInterval(() => {
      if (!document.hidden) refreshConverterPrices().catch(() => renderConverterValue());
    }, 15000);
    window.setInterval(() => {
      if (!document.hidden) refreshConverterFx().catch(() => renderConverterValue());
    }, 90000);
  }

  function init() {
    if (!$("binanceMarketRows")) return;
    $("binancePairSearch").addEventListener("input", (event) => {
      state.search = event.target.value.trim();
      renderMarketRows();
    });
    $("binanceQuoteAsset").addEventListener("change", (event) => {
      state.quoteAsset = event.target.value;
      state.markets = [];
      state.candles = [];
      loadMarkets(false);
    });
    $("binanceMarketRows").addEventListener("click", (event) => {
      const row = event.target.closest("[data-symbol]");
      if (row && row.dataset.symbol !== state.selected) loadDetail(row.dataset.symbol);
    });
    $("binanceMarketRows").addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const row = event.target.closest("[data-symbol]");
      if (row) {
        event.preventDefault();
        loadDetail(row.dataset.symbol);
      }
    });
    document.querySelectorAll("[data-binance-interval]").forEach((button) => {
      button.addEventListener("click", () => {
        const interval = button.dataset.binanceInterval;
        if (!interval || interval === state.interval) return;
        state.interval = interval;
        document.querySelectorAll("[data-binance-interval]").forEach((item) =>
          item.classList.toggle("active", item === button)
        );
        loadDetail(state.selected);
      });
    });
    $("binanceRefresh").addEventListener("click", () => loadMarkets(true));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (state.socket) state.socket.close();
      } else {
        loadMarkets(true);
      }
    });
    window.addEventListener("resize", () => drawCandles());
    loadMarkets(false);
    initConverter();
    window.setInterval(() => {
      if (!document.hidden) loadMarkets(true);
    }, 30000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
