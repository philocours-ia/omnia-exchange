/* OMNIA EXCHANGE — stateless conversation UI with browser-held Interactions steps. */
(function () {
  "use strict";

  const form = document.getElementById("assistantForm");
  if (!form) return;

  const input = document.getElementById("assistantInput");
  const sendButton = document.getElementById("assistantSend");
  const messagesNode = document.getElementById("assistantMessages");
  const statusNode = document.getElementById("assistantStatus");
  const statusDot = document.getElementById("assistantStatusDot");
  const historyTurns = [];
  let busy = false;
  let assistantConfigured = false;
  const MAX_HISTORY_TURNS = 4;
  const MAX_HISTORY_STEPS = 48;

  function setIndicator(state) {
    statusDot.classList.toggle("is-ready", state === "ready");
    statusDot.classList.toggle("is-configured", state === "configured");
    statusDot.classList.toggle("is-offline", state === "offline");
  }

  function setAvailability(available, message) {
    assistantConfigured = available;
    input.disabled = !available;
    sendButton.disabled = !available || busy;
    statusNode.textContent = message;
    setIndicator(available ? "configured" : "offline");
  }

  function appendMessage(role, text, options = {}) {
    const article = document.createElement("article");
    article.className = "assistant-message " + (role === "user" ? "from-user" : "from-assistant");
    const label = document.createElement("span");
    label.className = "assistant-message-label";
    label.textContent = role === "user" ? "VOUS" : "OMNIA IA";
    const body = document.createElement("p");
    body.textContent = text;
    article.append(label, body);
    if (options.pending) article.classList.add("is-pending");
    messagesNode.appendChild(article);
    messagesNode.scrollTop = messagesNode.scrollHeight;
    return article;
  }

  function setBusy(value) {
    busy = value;
    sendButton.disabled = value || input.disabled;
    sendButton.textContent = value ? "Analyse…" : "Envoyer ↗";
    form.setAttribute("aria-busy", String(value));
  }

  function responseMessage(payload) {
    const detail = payload && payload.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail.message === "string") return detail.message;
    return "Le service conversationnel est momentanément indisponible.";
  }

  function parseSseFrame(frame) {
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

  async function checkStatus() {
    try {
      const response = await fetch("/api/assistant/status", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      setAvailability(Boolean(data.available), data.notice || "Assistant OMNIA");
      if (data.available) {
        statusNode.textContent = "Gemini configuré · CoinGecko et GeckoTerminal en lecture seule";
      }
    } catch (_) {
      setAvailability(false, "Statut du moteur conversationnel indisponible.");
    }
  }

  async function sendMessage(message) {
    if (busy || input.disabled) return;
    const clean = message.trim();
    if (!clean) return;

    appendMessage("user", clean);
    const pending = appendMessage("assistant", "Connexion au moteur conversationnel…", { pending: true });
    const pendingText = pending.querySelector("p");
    input.value = "";
    setBusy(true);

    try {
      const response = await fetch("/api/assistant/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream"
        },
        body: JSON.stringify({
          message: clean,
          history: historyTurns.slice(-MAX_HISTORY_TURNS).flat()
        })
      });

      if (!response.ok) {
        let payload = {};
        try { payload = await response.json(); } catch (_) { /* keep fallback */ }
        throw new Error(responseMessage(payload));
      }
      if (!response.body) throw new Error("Le navigateur ne permet pas de lire le flux de réponse.");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let answer = "";
      let completion = null;

      function handleFrame(frame) {
        const parsed = parseSseFrame(frame);
        if (!parsed) return;
        if (parsed.event === "delta" && typeof parsed.data.delta === "string") {
          answer += parsed.data.delta;
          pendingText.textContent = answer;
          messagesNode.scrollTop = messagesNode.scrollHeight;
        } else if (parsed.event === "done") {
          completion = parsed.data;
        } else if (parsed.event === "error") {
          throw new Error(parsed.data.message || "Le moteur conversationnel a rencontré une erreur.");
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

      if (!completion) throw new Error("Le flux s'est terminé sans confirmation de réponse.");
      if (!answer.trim()) throw new Error("Le moteur n'a retourné aucun texte exploitable.");

      pending.classList.remove("is-pending");
      pendingText.textContent = answer;
      if (Array.isArray(completion.history_steps) && completion.history_steps.length) {
        historyTurns.push(completion.history_steps);
        while (
          historyTurns.length > MAX_HISTORY_TURNS ||
          historyTurns.flat().length > MAX_HISTORY_STEPS
        ) {
          historyTurns.shift();
        }
      }

      setIndicator("ready");
      if (Number(completion.data_source_failures) > 0) {
        statusNode.textContent = "Réponse produite · une ressource CoinGecko n'a pas répondu";
      } else if (Array.isArray(completion.tools_used) && completion.tools_used.length) {
        statusNode.textContent = "Réponse assistée par les données de marché · " + completion.created_at;
      } else {
        statusNode.textContent = "Réponse produite par " + (completion.model || "Gemini") + " · mode sans stockage";
      }
      messagesNode.scrollTop = messagesNode.scrollHeight;
    } catch (error) {
      pending.classList.remove("is-pending");
      pendingText.textContent = error.message || "Une erreur est survenue.";
      pending.classList.add("is-error");
      setIndicator(assistantConfigured ? "configured" : "offline");
      if (assistantConfigured) {
        statusNode.textContent = "Clé configurée · dernière requête non aboutie";
      }
    } finally {
      setBusy(false);
      input.focus();
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    sendMessage(input.value);
  });

  document.querySelectorAll("[data-assistant-prompt]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (input.disabled) return;
      input.value = button.getAttribute("data-assistant-prompt") || "";
      input.focus();
    });
  });

  checkStatus();
}());
