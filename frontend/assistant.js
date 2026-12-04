/* OMNIA EXCHANGE — Julio with persistent Agents API sessions. */
(function () {
  "use strict";

  const form = document.getElementById("assistantForm");
  if (!form) return;

  const input = document.getElementById("assistantInput");
  const sendButton = document.getElementById("assistantSend");
  const messagesNode = document.getElementById("assistantMessages");
  const statusNode = document.getElementById("assistantStatus");
  const statusDot = document.getElementById("assistantStatusDot");
  const SESSION_KEY = "omnia_julio_agent_session_v1";
  let sessionId = "";
  let sessionToken = "";
  let busy = false;
  let assistantConfigured = false;

  function restoreSession() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(SESSION_KEY) || "{}");
      sessionId = typeof saved.session_id === "string" ? saved.session_id : "";
      sessionToken = typeof saved.session_token === "string" ? saved.session_token : "";
      if (!sessionId || !sessionToken) {
        sessionId = "";
        sessionToken = "";
        sessionStorage.removeItem(SESSION_KEY);
      }
    } catch (_) {
      sessionId = "";
      sessionToken = "";
    }
  }

  function persistSession() {
    if (!sessionId || !sessionToken) return;
    try {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({
        session_id: sessionId,
        session_token: sessionToken
      }));
    } catch (_) {
      /* The active page can still continue in memory. */
    }
  }

  restoreSession();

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
    label.textContent = role === "user" ? "VOUS" : "JULIO";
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
    sendButton.textContent = value ? "Julio analyse…" : "Envoyer ↗";
    form.setAttribute("aria-busy", String(value));
  }

  function responseMessage(payload) {
    const detail = payload && payload.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail.message === "string") return detail.message;
    return "Le service Julio est momentanément indisponible.";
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
      setAvailability(Boolean(data.available), data.notice || "Assistant Julio");
      if (data.available) {
        const count = Array.isArray(data.skills) ? data.skills.length : 0;
        statusNode.textContent = "Julio configuré · " + count + " Skills CMC prévues · test réel à la première question";
      }
    } catch (_) {
      setAvailability(false, "Statut du moteur Julio indisponible.");
    }
  }

  async function sendMessage(message) {
    if (busy || input.disabled) return;
    const clean = message.trim();
    if (!clean) return;

    appendMessage("user", clean);
    const pending = appendMessage("assistant", "Connexion à Julio et préparation de l'analyse…", { pending: true });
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
          session_id: sessionId || null,
          session_token: sessionToken || null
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
        const data = parsed.data || {};

        if (parsed.event === "session" && typeof data.session_id === "string") {
          sessionId = data.session_id;
          sessionToken = typeof data.session_token === "string" ? data.session_token : sessionToken;
          persistSession();
        } else if (parsed.event === "progress" && typeof data.message === "string") {
          statusNode.textContent = data.message;
        } else if (parsed.event === "delta" && typeof data.delta === "string") {
          answer += data.delta;
          pendingText.textContent = answer;
          messagesNode.scrollTop = messagesNode.scrollHeight;
        } else if (parsed.event === "final_text" && typeof data.text === "string" && !answer) {
          answer = data.text;
          pendingText.textContent = answer;
        } else if (parsed.event === "done") {
          completion = data;
          if (typeof data.session_id === "string") {
            sessionId = data.session_id;
            sessionToken = typeof data.session_token === "string" ? data.session_token : sessionToken;
            persistSession();
          }
        } else if (parsed.event === "error") {
          if (typeof data.session_id === "string") {
            sessionId = data.session_id;
            sessionToken = typeof data.session_token === "string" ? data.session_token : sessionToken;
            persistSession();
          }
          throw new Error(data.message || "Julio a rencontré une erreur.");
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

      if (!completion) throw new Error("La session s'est terminée sans confirmation de Julio.");
      if (!answer.trim()) throw new Error("Julio n'a retourné aucun texte exploitable.");

      pending.classList.remove("is-pending");
      pendingText.textContent = answer;
      setIndicator("ready");
      statusNode.textContent = "Julio · MCP CoinMarketCap · " + (completion.created_at || "");
      messagesNode.scrollTop = messagesNode.scrollHeight;
    } catch (error) {
      pending.classList.remove("is-pending");
      pendingText.textContent = error.message || "Une erreur est survenue.";
      pending.classList.add("is-error");
      setIndicator(assistantConfigured ? "configured" : "offline");
      if (assistantConfigured) statusNode.textContent = "Julio configuré · dernière requête non aboutie";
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
