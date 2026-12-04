/* OMNIA EXCHANGE — visitor guide chat (floating bubble + dedicated /chat page). */
(function () {
  "use strict";

  const API_BASE = "/api/guide";
  const MAX_HISTORY = 6;
  const MAX_MESSAGE = 800;

  const TEXT = {
    fr: {
      title: "Guide OMNIA",
      subtitle: "Objectifs & fonctionnement · FR / MG / EN",
      greeting: "Bonjour, je suis le guide OMNIA. Je peux expliquer la plateforme, analyser les cryptomonnaies et consulter les données CoinMarketCap. Posez votre question en français, en malagasy ou en anglais.",
      placeholder: "Écrivez en français, malagasy ou anglais…",
      offlinePlaceholder: "Guide indisponible sur ce déploiement.",
      send: "Envoyer",
      sending: "Réponse…",
      pending: "Connexion au guide…",
      interrupted: "Réponse interrompue.",
      statusChecking: "Vérification du guide…",
      statusCheckingShort: "Vérification…",
      statusReady: "Configuration présente · test réel à l'envoi",
      statusReadyShort: "Configuré",
      statusAnswer: "Réponse produite · conversation non enregistrée",
      statusAnswerShort: "Réponse reçue",
      statusOffline: "Guide indisponible sur ce déploiement.",
      statusOfflineShort: "Indisponible",
      launcher: "Une question ?",
      open: "Ouvrir le guide OMNIA",
      close: "Fermer le guide",
      fullPage: "Ouvrir en pleine page →",
      you: "VOUS",
      guide: "GUIDE OMNIA",
      suggestions: [
        "Quel est l’état actuel du marché crypto ?",
        "Faites une analyse approfondie de Bitcoin.",
        "D'où viennent les prix et le taux USD/MGA ?",
        "Comment fonctionne l’analyse technique d’un actif ?"
      ],
      disclaimer: "Réponses informatives et pédagogiques. Aucun conseil financier, aucune recommandation d'achat ou de vente, aucune opération."
    }
  };

  const ERROR_TEXT = {
    fr: {
      GUIDE_NOT_CONFIGURED: "Le guide n'est pas encore activé sur ce déploiement. Un administrateur doit configurer GEMINI_API_KEY côté serveur.",
      GUIDE_RATE_LIMIT: "Trop de questions rapprochées. Patientez une minute avant de réessayer.",
      GUIDE_TIMEOUT: "Le guide met trop de temps à répondre. Réessayez.",
      GUIDE_QUOTA_EXCEEDED: "Le quota du fournisseur est atteint. Réessayez plus tard.",
      GUIDE_AUTH_FAILED: "Le guide n'a pas pu s'authentifier. Vérifiez la configuration serveur.",
      GUIDE_PROVIDER_UNAVAILABLE: "Le service du guide est momentanément indisponible. Réessayez dans un instant.",
      GUIDE_PROVIDER_ERROR: "La connexion au guide a échoué. Réessayez.",
      GUIDE_STREAM_INTERRUPTED: "La réponse s'est interrompue avant la fin. Réessayez.",
      GUIDE_EMPTY_RESPONSE: "Le guide n'a retourné aucun texte exploitable. Réessayez.",
      default: "Le guide est momentanément indisponible. Réessayez dans un instant."
    },
    en: {
      GUIDE_NOT_CONFIGURED: "The guide is not enabled on this deployment yet. An administrator must configure GEMINI_API_KEY on the server.",
      GUIDE_RATE_LIMIT: "Too many questions in a short time. Please wait a minute and try again.",
      GUIDE_TIMEOUT: "The guide is taking too long to answer. Please try again.",
      GUIDE_QUOTA_EXCEEDED: "The provider quota has been reached. Please try again later.",
      GUIDE_AUTH_FAILED: "The guide could not authenticate. Please check the server configuration.",
      GUIDE_PROVIDER_UNAVAILABLE: "The guide service is temporarily unavailable. Please try again shortly.",
      GUIDE_PROVIDER_ERROR: "The connection to the guide failed. Please try again.",
      GUIDE_STREAM_INTERRUPTED: "The answer stopped before it was complete. Please try again.",
      GUIDE_EMPTY_RESPONSE: "The guide returned no usable text. Please try again.",
      default: "The guide is temporarily unavailable. Please try again shortly."
    },
    mg: {
      GUIDE_NOT_CONFIGURED: "Tsy mbola voarindra amin'ity famoahana ity ny mpitari-dalana. Mila ampifandraisina ao amin'ny serveur ny GEMINI_API_KEY.",
      GUIDE_RATE_LIMIT: "Be loatra ny fanontaniana ao anatin'ny fotoana fohy. Miandrasa minitra iray vao manandrana indray.",
      GUIDE_TIMEOUT: "Mihalava loatra ny valiny. Andramo indray.",
      GUIDE_QUOTA_EXCEEDED: "Vita ny fetra ampiasain'ny mpamatsy. Andramo indray any aoriana.",
      GUIDE_AUTH_FAILED: "Tsy afaka nifandray tamin'ny mpamatsy ny mpitari-dalana. Hamarino ny fanamboarana ao amin'ny serveur.",
      GUIDE_PROVIDER_UNAVAILABLE: "Tsy misy vonjimaika ny serivisy. Andramo indray.",
      GUIDE_PROVIDER_ERROR: "Tsy nahomby ny fifandraisana tamin'ny mpitari-dalana. Andramo indray.",
      GUIDE_STREAM_INTERRUPTED: "Tapaka ny valiny talohan'ny farany. Andramo indray.",
      GUIDE_EMPTY_RESPONSE: "Tsy nisy valiny azo ampiasaina. Andramo indray.",
      default: "Tsy misy vonjimaika ny mpitari-dalana. Andramo indray."
    }
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function detectLang(value) {
    const text = String(value || "").toLowerCase();
    if (/^(mg)(-|$)/.test(text)) return "mg";
    if (/^(en)(-|$)/.test(text)) return "en";
    if (/\b(ny|sy|amin'ny|momba|inona|aho|ve|izany|atsika|malagasy|manao|mila)\b/.test(text)) return "mg";
    if (/\b(the|what|how|why|is|are|can|does|about|please|hello|hi|buy|sell|deposit)\b/.test(text)) return "en";
    return "fr";
  }

  function makeError(code, message) {
    const error = new Error(message || code || "Guide error");
    error.code = code || "GUIDE_ERROR";
    return error;
  }

  function parseFrame(frame) {
    let eventName = "message";
    const dataLines = [];
    frame.split(/\r?\n/).forEach(function (line) {
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    });
    if (!dataLines.length) return null;
    try {
      return { event: eventName, data: JSON.parse(dataLines.join("\n")) };
    } catch (_) {
      return null;
    }
  }

  function scrollToEnd(node) {
    node.scrollTop = node.scrollHeight;
  }

  function buildChat(container, options) {
    const isPage = Boolean(options && options.isPage);
    const statusLabels = isPage ? {
      checking: TEXT.fr.statusChecking,
      ready: TEXT.fr.statusReady,
      offline: TEXT.fr.statusOffline,
      answer: TEXT.fr.statusAnswer
    } : {
      checking: TEXT.fr.statusCheckingShort,
      ready: TEXT.fr.statusReadyShort,
      offline: TEXT.fr.statusOfflineShort,
      answer: TEXT.fr.statusAnswerShort
    };
    container.classList.add("guide-chat");

    const header = el("div", "guide-header");
    const avatar = el("div", "guide-avatar", "O");
    avatar.setAttribute("aria-hidden", "true");
    const headerCopy = el("div", "guide-header-copy");
    const title = el("strong", "guide-header-title", TEXT.fr.title);
    title.id = (options && options.titleId) || "guideTitle";
    const subtitle = el("small", "guide-header-sub", TEXT.fr.subtitle);
    headerCopy.append(title, subtitle);

    const statusWrap = el("div", "guide-status");
    const statusDot = el("span", "guide-status-dot is-offline");
    statusDot.setAttribute("aria-hidden", "true");
    const statusText = el("span", "", statusLabels.checking);
    statusText.setAttribute("role", "status");
    statusText.setAttribute("aria-live", "polite");
    statusWrap.append(statusDot, statusText);
    header.append(avatar, headerCopy, statusWrap);

    if (options && typeof options.onClose === "function") {
      const closeButton = el("button", "guide-close", "×");
      closeButton.type = "button";
      closeButton.setAttribute("aria-label", TEXT.fr.close);
      closeButton.addEventListener("click", options.onClose);
      header.append(closeButton);
    }

    const messages = el("div", "guide-messages");
    messages.setAttribute("role", "log");
    messages.setAttribute("aria-live", "polite");
    messages.setAttribute("aria-relevant", "additions text");

    const suggestions = el("div", "guide-suggestions");
    suggestions.setAttribute("aria-label", "Questions proposées");
    const chips = TEXT.fr.suggestions.map(function (question) {
      const chip = el("button", "guide-chip", question);
      chip.type = "button";
      chip.addEventListener("click", function () {
        if (busy || available !== true) return;
        input.value = question;
        sendMessage(question);
      });
      suggestions.append(chip);
      return chip;
    });

    const form = el("form", "guide-form");
    const label = el("label", "sr-only", "Votre question au guide OMNIA");
    label.htmlFor = "guideInput";
    const input = el("textarea", "guide-input");
    input.id = "guideInput";
    input.name = "message";
    input.rows = 2;
    input.maxLength = MAX_MESSAGE;
    input.placeholder = TEXT.fr.placeholder;
    input.required = true;
    input.disabled = true;
    input.setAttribute("aria-label", "Votre question au guide OMNIA");
    const sendButton = el("button", "guide-send", TEXT.fr.send);
    sendButton.type = "submit";
    sendButton.disabled = true;
    form.append(label, input, sendButton);

    const disclaimer = el("p", "guide-disclaimer", TEXT.fr.disclaimer);

    container.append(header, messages, suggestions, form, disclaimer);
    if (!isPage) {
      const fullPage = el("a", "guide-full-link", TEXT.fr.fullPage);
      fullPage.href = "/chat";
      container.append(fullPage);
    }

    let available = null;
    let statusChecked = false;
    let busy = false;
    let abortController = null;
    const history = [];
    let lastUserText = "";

    function setStatus(state, text) {
      statusDot.className = "guide-status-dot " + (
        state === "ready" ? "is-ready" : state === "configured" ? "is-configured" : "is-offline"
      );
      statusText.textContent = text;
    }

    function setBusy(value) {
      busy = value;
      sendButton.disabled = value || available !== true;
      sendButton.textContent = value ? TEXT.fr.sending : TEXT.fr.send;
      form.setAttribute("aria-busy", String(value));
    }

    function setAvailable(value) {
      available = value;
      chips.forEach(function (chip) { chip.disabled = value !== true; });
      if (value === true) {
        input.disabled = false;
        input.placeholder = TEXT.fr.placeholder;
        sendButton.disabled = busy;
      } else {
        input.disabled = true;
        input.placeholder = TEXT.fr.offlinePlaceholder;
        sendButton.disabled = true;
      }
    }

    async function checkStatus() {
      if (statusChecked) return available;
      statusChecked = true;
      setStatus("offline", statusLabels.checking);
      try {
        const response = await fetch(API_BASE + "/status", {
          headers: { Accept: "application/json" },
          cache: "no-store"
        });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const data = await response.json();
        if (data && data.available) {
          setAvailable(true);
          const isVerified = data.readiness === "verified";
          setStatus(isVerified ? "ready" : "configured", statusLabels.ready);
        } else {
          setAvailable(false);
          setStatus("offline", statusLabels.offline);
        }
      } catch (_) {
        setAvailable(false);
        setStatus("offline", statusLabels.offline);
        statusChecked = false;
      }
      return available;
    }

    function renderMessageBody(node, text) {
      const value = String(text == null ? "" : text);
      node.replaceChildren();
      const pattern = /https:\/\/[^\s<>"']+/g;
      let cursor = 0;
      let match;
      while ((match = pattern.exec(value)) !== null) {
        const raw = match[0];
        const clean = raw.replace(/[),.;!?]+$/, "");
        const trailing = raw.slice(clean.length);
        if (!clean) continue;
        node.append(document.createTextNode(value.slice(cursor, match.index)));
        try {
          const parsed = new URL(clean);
          if (parsed.protocol !== "https:") {
            node.append(document.createTextNode(clean));
          } else {
            const link = document.createElement("a");
            link.href = parsed.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = clean;
            node.append(link);
          }
        } catch (_) {
          node.append(document.createTextNode(clean));
        }
        if (trailing) node.append(document.createTextNode(trailing));
        cursor = match.index + raw.length;
      }
      node.append(document.createTextNode(value.slice(cursor)));
    }

    function appendMessage(role, text, pending) {
      const article = el("article", "guide-message " + (role === "user" ? "from-user" : "from-guide"));
      const labelNode = el("span", "guide-message-label", role === "user" ? TEXT.fr.you : TEXT.fr.guide);
      const body = el("p", "");
      renderMessageBody(body, text);
      article.append(labelNode, body);
      if (pending) article.classList.add("is-pending");
      messages.append(article);
      scrollToEnd(messages);
      return { article: article, body: body };
    }

    function errorText(code, fallback) {
      const lang = detectLang(lastUserText || navigator.language || "fr");
      const table = ERROR_TEXT[lang] || ERROR_TEXT.fr;
      return table[code] || table.default || fallback || ERROR_TEXT.fr.default;
    }

    async function sendMessage(raw) {
      if (busy) return;
      const text = String(raw == null ? input.value : raw).trim();
      if (!text) return;
      if (available !== true) {
        await checkStatus();
        if (available !== true) return;
      }

      lastUserText = text;
      appendMessage("user", text);
      const pending = appendMessage("assistant", TEXT.fr.pending, true);
      input.value = "";
      setBusy(true);

      if (abortController) abortController.abort();
      abortController = new AbortController();
      let answer = "";
      let completion = null;

      try {
        const response = await fetch(API_BASE + "/chat", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream"
          },
          body: JSON.stringify({
            message: text,
            history: history.slice(-MAX_HISTORY)
          }),
          signal: abortController.signal
        });

        if (!response.ok) {
          let payload = {};
          try { payload = await response.json(); } catch (_) { /* keep fallback */ }
          const detail = payload && payload.detail;
          throw makeError(
            detail && detail.code ? detail.code : "HTTP_" + response.status,
            detail && detail.message ? detail.message : ERROR_TEXT.fr.default
          );
        }
        if (!response.body) throw makeError("GUIDE_NO_STREAM", "Le navigateur ne permet pas de lire le flux.");

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        function handleFrame(frame) {
          const parsed = parseFrame(frame);
          if (!parsed) return;
          if (parsed.event === "delta" && parsed.data && typeof parsed.data.delta === "string") {
            answer += parsed.data.delta;
            pending.body.textContent = answer;
            scrollToEnd(messages);
          } else if (parsed.event === "done") {
            completion = parsed.data;
          } else if (parsed.event === "error") {
            throw makeError(
              parsed.data && parsed.data.code ? parsed.data.code : "GUIDE_ERROR",
              parsed.data && parsed.data.message ? parsed.data.message : ""
            );
          }
        }

        while (true) {
          const chunk = await reader.read();
          buffer += decoder.decode(chunk.value || new Uint8Array(), { stream: !chunk.done });
          const frames = buffer.split(/\r?\n\r?\n/);
          buffer = frames.pop() || "";
          frames.forEach(handleFrame);
          if (chunk.done) break;
        }
        if (buffer.trim()) handleFrame(buffer);

        if (!completion) throw makeError("GUIDE_STREAM_INTERRUPTED", "");
        if (!answer.trim()) throw makeError("GUIDE_EMPTY_RESPONSE", "");

        pending.article.classList.remove("is-pending");
        renderMessageBody(pending.body, answer);
        history.push({ role: "user", content: text });
        history.push({ role: "assistant", content: answer.slice(0, 1200) });
        while (history.length > MAX_HISTORY) history.shift();

        setStatus("ready", statusLabels.answer);
        scrollToEnd(messages);
      } catch (error) {
        pending.article.classList.remove("is-pending");
        if (error && error.name === "AbortError") {
          pending.body.textContent = TEXT.fr.interrupted;
        } else {
          pending.body.textContent = errorText(error && error.code, error && error.message);
          if (error && (error.code === "GUIDE_NOT_CONFIGURED" || error.code === "GUIDE_AUTH_FAILED")) {
            setAvailable(false);
            setStatus("offline", statusLabels.offline);
          }
        }
        pending.article.classList.add("is-error");
      } finally {
        setBusy(false);
        if (available === true) input.focus();
      }
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      sendMessage();
    });

    function abort() {
      if (abortController) abortController.abort();
    }

    // The greeting is already visible in the conversation. Send it with the
    // first request so the model knows it must not greet the visitor again.
    appendMessage("assistant", TEXT.fr.greeting);
    history.push({ role: "assistant", content: TEXT.fr.greeting });

    return {
      checkStatus: checkStatus,
      focus: function () { if (available === true) input.focus(); },
      abort: abort
    };
  }

  function initWidget() {
    if (document.getElementById("omniaGuideLauncher")) return;

    const launcher = el("button", "guide-launcher");
    launcher.type = "button";
    launcher.id = "omniaGuideLauncher";
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-controls", "omniaGuidePanel");
    launcher.setAttribute("aria-label", TEXT.fr.open);
    launcher.append(el("span", "guide-launcher-icon", "O"), el("span", "guide-launcher-label", TEXT.fr.launcher));

    const panel = el("section", "guide-panel");
    panel.id = "omniaGuidePanel";
    panel.hidden = true;
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "false");
    panel.setAttribute("aria-labelledby", "guideTitle");

    function close() {
      panel.hidden = true;
      launcher.setAttribute("aria-expanded", "false");
      launcher.classList.remove("is-open");
      chat.abort();
      launcher.focus();
    }

    const chat = buildChat(panel, { isPage: false, titleId: "guideTitle", onClose: close });

    function open() {
      panel.hidden = false;
      launcher.setAttribute("aria-expanded", "true");
      launcher.classList.add("is-open");
      chat.checkStatus();
      chat.focus();
    }

    launcher.addEventListener("click", function () {
      if (panel.hidden) open();
      else close();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !panel.hidden) {
        event.preventDefault();
        close();
      }
    });

    document.body.append(launcher, panel);
  }

  function initPage() {
    const root = document.querySelector("[data-guide-page='chat']");
    if (!root || root.dataset.guideReady === "true") return;
    root.dataset.guideReady = "true";
    const chat = buildChat(root, { isPage: true, titleId: "guidePageTitle" });
    chat.checkStatus();
    if (window.matchMedia("(min-width: 900px)").matches) chat.focus();
  }

  if (document.querySelector("[data-guide-page='chat']")) initPage();
  else initWidget();
}());
