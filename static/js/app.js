/* Shramik Saathi AI — single-page app (vanilla JS) */
(() => {
  "use strict";

  const API = "/api";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const LS_WORKER = "shramik.worker";
  const LS_LANG = "shramik.lang";
  const SS_STAFF = "shramik.staffKey";

  const state = {
    view: "chat",
    lang: localStorage.getItem(LS_LANG) || "hi",
    worker: null,
    messages: [],
    suggestions: [],
    demoWorkers: [],
    busy: false,
    schemes: null,
    schemesKey: "",
    schemeFilter: "all",
    staffKey: sessionStorage.getItem(SS_STAFF) || "",
    staff: { overview: null, cases: [], activeId: null },
    staffLoaded: false,
    pendingDoc: null,
    listening: false,
    speech: null,
    lastFocus: null,
  };

  /* ---------------------------------------------------------------------- */
  /* Utilities                                                              */
  /* ---------------------------------------------------------------------- */

  const escapeHtml = (value) =>
    String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const pick = (hi, en) => (state.lang === "en" ? en : hi);

  // Demo data is stored in Hindi. English mode needs readable labels for the
  // seeded workers/districts; user-entered names are always shown as typed.
  const EN_DEMO_NAMES = {
    "राम सिंह": "Ram Singh",
    "सुनीता देवी": "Sunita Devi",
    "अर्जुन कुमार": "Arjun Kumar",
    "मीना देवी": "Meena Devi",
  };
  const EN_DISTRICTS = {
    "कानपुर": "Kanpur",
    "कानपुर देहात": "Kanpur Dehat",
    "लखनऊ": "Lucknow",
    "वाराणसी": "Varanasi",
  };
  const EN_DEMO_TAGS = {
    "14 दिन बाद लौटे": "Back after 14 days",
    "कार्ड नवीनीकरण": "Card renewal",
    "लेबर कार्ड नहीं": "No labour card",
    "मातृत्व सहायता": "Maternity support",
  };
  const displayName = (name) => (state.lang === "en" ? EN_DEMO_NAMES[name] || name : name);
  const displayDistrict = (district) => (state.lang === "en" ? EN_DISTRICTS[district] || district : district);
  const displayTag = (tag) => (state.lang === "en" ? EN_DEMO_TAGS[tag] || tag : tag);
  const displayLastActive = (label) => {
    if (state.lang !== "en" || !label) return label;
    if (label === "अभी") return "just now";
    const match = String(label).match(/^(\d+)\s*(मिनट|घंटे|दिन)\s*पहले$/);
    if (!match) return label;
    const unit = { "मिनट": "min ago", "घंटे": "hr ago", "दिन": "days ago" }[match[2]];
    return `${match[1]} ${unit}`;
  };

  const formatText = (text) => {
    let safe = escapeHtml(text || "");
    safe = safe.replace(/\*([^*\n]+)\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\n/g, "<br>");
    safe = safe.replace(
      /(https?:\/\/[^\s<]+)/g,
      '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    return safe;
  };

  const initials = (name) => {
    const clean = String(name || "श्रमिक").trim();
    const first = clean.split(/\s+/).filter(Boolean)[0] || "श";
    return Array.from(first).slice(0, 2).join("") || "श";
  };

  const timeLabel = (iso) => {
    if (!iso) return "";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleTimeString(state.lang === "en" ? "en-IN" : "hi-IN", { hour: "2-digit", minute: "2-digit" });
  };

  const statusClass = (status) => {
    if (["available", "eligible", "approved", "done"].includes(status)) return "good";
    if (["reported", "pending_verification", "needs_info", "documents_pending", "ready_to_apply"].includes(status)) return "warn";
    if (["missing", "not_eligible"].includes(status)) return "bad";
    return "info";
  };

  const DOC_STATUS = {
    available: ["उपलब्ध", "Available"],
    reported: ["मिला — जाँच बाकी", "Received — verification pending"],
    pending_verification: ["जाँच बाकी", "Verification pending"],
    missing: ["नहीं है", "Missing"],
  };

  const APP_STATUS = {
    documents_pending: ["दस्तावेज़ बाकी", "Documents pending"],
    ready_to_apply: ["आवेदन के लिए तैयार", "Ready to apply"],
    submitted: ["आवेदन जमा", "Submitted"],
    approved: ["स्वीकृत", "Approved"],
  };

  const docLabel = (status) => (DOC_STATUS[status] || [status, status])[state.lang === "en" ? 1 : 0];
  const appLabel = (status) => (APP_STATUS[status] || [status, status])[state.lang === "en" ? 1 : 0];
  const sourceLabel = (source) =>
    ({
      web: pick("वेब", "web"),
      whatsapp: pick("व्हाट्सऐप", "WhatsApp"),
      voice: pick("आवाज़", "voice"),
      staff: pick("स्टाफ़", "staff"),
    }[source] || source || "—");

  const categoryLabel = (category) =>
    ({
      education: pick("शिक्षा", "Education"),
      marriage: pick("विवाह", "Marriage"),
      health: pick("स्वास्थ्य", "Health"),
      family: pick("परिवार", "Family"),
      security: pick("सुरक्षा", "Security"),
    }[category] || category || pick("अन्य", "Other"));

  const ICONS = {
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5v-16Zm3 .5v11.2c.47-.13.97-.2 1.5-.2H18V6H7Z"/>',
    heart: '<path d="M12 21s-7.5-4.7-9.4-9.2C1 8 3.4 4.5 7 4.5c2 0 3.4 1.1 5 3 1.6-1.9 3-3 5-3 3.6 0 6 3.5 4.4 7.3C19.5 16.3 12 21 12 21Z"/>',
    shield: '<path d="M12 2 4 5v6c0 5 3.4 9.7 8 11 4.6-1.3 8-6 8-11V5l-8-3Zm-1 15-4-4 1.4-1.4L11 14.2l4.6-4.6L17 11l-6 6Z"/>',
    baby: '<path d="M12 2a5 5 0 0 1 5 5c0 1.3-.5 2.5-1.3 3.4A7 7 0 0 1 19 17v4h-2v-4a5 5 0 0 0-10 0v4H5v-4a7 7 0 0 1 3.3-6.6A5 5 0 0 1 7 7a5 5 0 0 1 5-5Zm0 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z"/>',
    school: '<path d="M12 3 2 8l10 5 8-4v6h2V8L12 3Zm-6 8.5V16c0 2 2.7 3.5 6 3.5s6-1.5 6-3.5v-4.5l-6 3-6-3Z"/>',
    stethoscope: '<path d="M6 3v6a4 4 0 0 0 8 0V3h2v6a6 6 0 0 1-5 5.9V17a4 4 0 0 0 8 0v-1.2a3 3 0 1 1 2 0V17a6 6 0 0 1-12 0v-2.1A6 6 0 0 1 4 9V3h2Zm11 11.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2Z"/>',
    doc: '<path d="M6 2h8l4 4v16H6V2Zm7 1.5V7h3.5L13 3.5ZM8 11h8v2H8v-2Zm0 4h8v2H8v-2Z"/>',
    chat: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H9l-4.2 3.36A.75.75 0 0 1 3.6 18.7V5.5Z"/>',
    arrow: '<path d="M12 4 5 11h5v9h4v-9h5l-7-7Z"/>',
    check: '<path d="m9.5 17.6-5.1-5.1 1.4-1.4 3.7 3.7 9-9L19.9 7l-10.4 10.6Z"/>',
    close: '<path d="m6.4 5 5.6 5.6L17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4 6.4 5Z"/>',
    upload: '<path d="M12 3 6.5 9h3.5v6h4V9h3.5L12 3ZM4 17h16v3H4v-3Z"/>',
    speaker: '<path d="M4 9v6h4l5 4V5L8 9H4Zm12.5 3a4.5 4.5 0 0 0-2-3.7v7.4a4.5 4.5 0 0 0 2-3.7Z"/>',
    note: '<path d="M5 3h14v18H5V3Zm3 4v2h8V7H8Zm0 4v2h8v-2H8Zm0 4v2h5v-2H8Z"/>',
    refresh: '<path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7Z"/>',
    user: '<path d="M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9Zm0 2c-4.4 0-8 2.2-8 5v2h16v-2c0-2.8-3.6-5-8-5Z"/>',
  };

  const icon = (name, cls = "icon") =>
    `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.doc}</svg>`;

  const toast = (message, kind = "") => {
    const root = $("#toastRoot");
    const node = document.createElement("div");
    node.className = `toast${kind ? ` toast--${kind}` : ""}`;
    node.textContent = message;
    root.appendChild(node);
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transform = "translateY(6px)";
      setTimeout(() => node.remove(), 250);
    }, 3600);
  };

  /* ---------------------------------------------------------------------- */
  /* API                                                                    */
  /* ---------------------------------------------------------------------- */

  async function api(path, options = {}) {
    const opts = { ...options };
    const headers = { ...(opts.headers || {}) };
    if (opts.body && !(opts.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    opts.headers = headers;
    const response = await fetch(`${API}${path}`, opts);
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") detail = body.detail;
        else if (Array.isArray(body.detail)) detail = body.detail.map((d) => d.msg).join(", ");
      } catch {
        /* ignore */
      }
      const error = new Error(detail);
      error.status = response.status;
      throw error;
    }
    if (response.status === 204) return null;
    return response.json();
  }

  const staffHeaders = (extra = {}) => ({ "X-Staff-Key": state.staffKey, ...extra });

  /* ---------------------------------------------------------------------- */
  /* Bootstrap                                                              */
  /* ---------------------------------------------------------------------- */

  async function loadBootstrap(workerId, { silent = false } = {}) {
    if (!silent) setBusy(true);
    try {
      const params = new URLSearchParams();
      if (workerId) params.set("worker_id", workerId);
      if (state.lang) params.set("language", state.lang);
      const data = await api(`/bootstrap?${params.toString()}`);
      state.worker = data.worker;
      state.lang = data.worker.language || state.lang;
      localStorage.setItem(LS_LANG, state.lang);
      localStorage.setItem(LS_WORKER, state.worker.id);
      state.messages = data.messages || [];
      state.demoWorkers = data.demo_workers || [];
      state.suggestions = [];

      if (data.greeting && data.greeting.show && data.greeting.text) {
        state.messages.push({
          id: `greeting-${Date.now()}`,
          role: "assistant",
          content: data.greeting.text,
          blocks: data.greeting.blocks || [],
          channel: "web",
          created_at: new Date().toISOString(),
          synthetic: true,
        });
        state.suggestions = data.greeting.suggestions || [];
      }
      if (!state.suggestions.length) state.suggestions = defaultSuggestions();
      closeWorkerMenu();
      renderAll();
      if (state.view === "schemes") loadSchemes(true);
    } catch (error) {
      toast(`${pick("लोड नहीं हो सका: ", "Could not load: ")}${error.message}`, "error");
    } finally {
      setBusy(false);
    }
  }

  function defaultSuggestions() {
    const open = state.worker && state.worker.open_application;
    if (state.lang === "en") {
      if (open) return ["Application status", "Document checklist", "My schemes", "My profile"];
      return ["Show my schemes", "Document checklist", "My profile", "How do I get a labour card?"];
    }
    if (open) return ["आवेदन की स्थिति", "दस्तावेज़ सूची", "मेरी योजनाएँ", "मेरी प्रोफ़ाइल"];
    return ["मेरी योजनाएँ", "दस्तावेज़ सूची", "मेरी प्रोफ़ाइल", "लेबर कार्ड कैसे बनवाएँ?"];
  }

  function setBusy(value) {
    state.busy = value;
    $("#sendBtn").disabled = value;
    $("#typing").hidden = !value;
    if (value) $("#suggestions").innerHTML = "";
    else renderSuggestions();
  }

  /* ---------------------------------------------------------------------- */
  /* Render: shell, chat, rail                                              */
  /* ---------------------------------------------------------------------- */

  function renderAll() {
    renderHeader();
    renderLang();
    renderChat();
    renderSuggestions();
    renderRail();
  }

  function renderHeader() {
    const worker = state.worker;
    if (!worker) return;
    const name = displayName(worker.name) || pick("नया श्रमिक", "New worker");
    $("#headerWorkerName").textContent = name;
    $("#headerAvatar").textContent = initials(name);
    $("#chatAvatar").textContent = initials(name);
    $("#chatName").textContent = pick("श्रमिक साथी AI", "Shramik Saathi AI");
    const metaParts = [displayDistrict(worker.district), worker.returning ? pick("लौटते श्रमिक", "returning") : `${worker.profile_completion}% ${pick("प्रोफ़ाइल", "profile")}`].filter(Boolean);
    $("#headerWorkerMeta").textContent = metaParts.join(" · ");
    $("#chatSub").textContent = `${name}${pick(" जी", "")} · ${displayDistrict(worker.district) || pick("जिला बाकी", "district pending")}`;
  }

  function renderLang() {
    $("#langLabel").textContent = state.lang === "hi" ? "EN" : "हिं";
    $("#langToggle").title = state.lang === "hi" ? "Switch to English" : "हिंदी में बदलें";
    const compact = window.matchMedia("(max-width: 760px)").matches;
    $("#messageInput").placeholder =
      state.lang === "hi"
        ? (compact ? "अपना सवाल लिखें…" : "अपना सवाल लिखें… जैसे: मेरे लिए कौन-सी योजना है?")
        : (compact ? "Type your question…" : "Type your question… e.g. Which scheme fits me?");
    $("#composerHint").textContent =
      state.lang === "hi"
        ? "हिंदी या English में लिखें · 🎤 से बोलें · शुरुआती पात्रता जाँच, अंतिम स्वीकृति नहीं"
        : "Type in Hindi or English · use 🎤 to speak · initial eligibility check, not final approval";
  }

  function renderChat() {
    const intro = $("#chatIntro");
    if (intro) intro.classList.toggle("is-hidden", state.messages.length > 0);
    $("#messageList").innerHTML = state.messages.map(renderMessage).join("");
    scrollChat();
  }

  function renderMessage(message) {
    const assistant = message.role !== "user";
    const name = state.worker?.name || pick("श्रमिक", "worker");
    const avatar = assistant ? "श" : initials(name);
    const blocks = (message.blocks || []).map((block) => renderBlock(block)).join("");
    return `
      <article class="message ${assistant ? "message--assistant" : "message--user"}" data-message-id="${escapeHtml(message.id)}">
        ${assistant ? `<span class="msg-avatar" aria-hidden="true">${avatar}</span>` : ""}
        <div class="bubble">
          <div class="bubble-text">${formatText(message.content)}</div>
          ${blocks ? `<div class="msg-blocks">${blocks}</div>` : ""}
          <div class="bubble-meta">
            <span class="meta-time">${escapeHtml(timeLabel(message.created_at))}</span>
            ${
              assistant
                ? `<button class="speak-btn" type="button" data-action="speak" data-id="${escapeHtml(message.id)}" title="${pick("सुनें", "Listen")}" aria-label="${pick("संदेश सुनें", "Listen to message")}">${icon("speaker")}</button>`
                : ""
            }
          </div>
        </div>
      </article>`;
  }

  function liveDoc(docType) {
    return (state.worker?.documents || []).find((doc) => doc.doc_type === docType) || null;
  }

  function liveEligibility(schemeId) {
    return (state.worker?.eligibility || []).find((item) => item.scheme_id === schemeId) || null;
  }

  function ringClass(status) {
    if (status === "eligible" || status === "approved" || status === "available") return "var(--green-600)";
    if (status === "not_eligible" || status === "missing") return "#d9584b";
    return "var(--saffron-500)";
  }

  function renderBlock(block) {
    switch (block.type) {
      case "scheme_cards":
        return renderSchemeCards(block);
      case "eligibility_detail":
        return renderEligibilityDetail(block);
      case "document_checklist":
        return renderChecklist(block);
      case "application_tracker":
        return renderTracker(block);
      case "registration_guide":
        return renderGuide(block);
      case "memory_recap":
        return renderMemory(block);
      default:
        return "";
    }
  }

  function renderSchemeCards(block) {
    const cards = (block.schemes || [])
      .map((scheme) => {
        const live = liveEligibility(scheme.scheme_id) || scheme;
        const status = live.status || scheme.status;
        const name = state.lang === "en" ? scheme.name_en : scheme.name_hi;
        const short = state.lang === "en" ? scheme.short_en : scheme.short_hi;
        return `
          <button class="scheme-mini" type="button" data-action="open-scheme" data-scheme="${escapeHtml(scheme.scheme_id)}">
            <div class="scheme-mini-top">
              <h5>${escapeHtml(name)}</h5>
              <span class="meter-ring" style="--p:${Number(live.percent) || 0};--ring:${ringClass(status)}"><span>${Number(live.percent) || 0}%</span></span>
            </div>
            <p>${escapeHtml(short || scheme.benefit_hi || "")}</p>
            <div class="scheme-mini-foot">
              <span class="pill pill--${statusClass(status)}">${escapeHtml(state.lang === "en" ? live.status_en : live.status_hi)}</span>
              <span class="block-note">${pick("विवरण", "details")} →</span>
            </div>
          </button>`;
      })
      .join("");
    return `
      <section class="block">
        <div class="block-head">
          <div class="block-title">${icon("chat")} ${escapeHtml(block.title || pick("आपके लिए संभावित योजनाएँ", "Possible schemes"))}</div>
          <span class="block-note">${pick("नियम-आधारित", "rule-based")}</span>
        </div>
        <div class="scheme-carousel">${cards}</div>
      </section>`;
  }

  function renderEligibilityDetail(block) {
    const live = liveEligibility(block.scheme_id);
    const percent = live ? live.percent : block.percent;
    const status = live ? live.status : block.status;
    const statusText = state.lang === "en"
      ? (live ? live.status_en : block.status_en)
      : (live ? live.status_hi : block.status_hi);
    const criteria = (block.criteria || [])
      .map((criterion) => {
        const mark = criterion.status === "met" ? "✓" : criterion.status === "unmet" ? "✕" : "?";
        const label = state.lang === "en" ? criterion.label_en : criterion.label_hi;
        const detail = state.lang === "en" ? criterion.detail_en : criterion.detail_hi;
        const value = criterion.display_value && criterion.status === "met" ? criterion.display_value : "";
        return `
          <div class="criterion criterion--${criterion.status}">
            <span class="criterion-icon" aria-hidden="true">${mark}</span>
            <span class="criterion-label">${escapeHtml(label)}</span>
            <span class="criterion-value">${escapeHtml(value)}</span>
            ${
              criterion.status !== "met" && detail
                ? `<span class="criterion-detail">${escapeHtml(stripPrefix(detail))}</span>`
                : ""
            }
          </div>`;
      })
      .join("");
    return `
      <section class="block">
        <div class="block-head">
          <div class="block-title">${icon("shield")} ${pick("पात्रता का हिसाब", "Eligibility breakdown")}</div>
          <span class="pill pill--${statusClass(status)}">${escapeHtml(statusText)}</span>
        </div>
        <div class="block-body">
          <div class="elig-summary">
            <span class="meter-ring meter-ring--lg" style="--p:${percent};--ring:${ringClass(status)}"><span>${percent}%</span></span>
            <div class="elig-summary-copy">
              <h4>${escapeHtml(state.lang === "en" ? block.name_en : block.name_hi)}</h4>
              <p>${block.met}/${block.total} ${pick("शर्तें पूरी", "conditions met")} · ${block.unknown} ${pick("जानकारी बाकी", "unknown")}</p>
              <div class="elig-legend">
                <span><i class="dot dot--met"></i>${pick("पूरी", "met")}</span>
                <span><i class="dot dot--unmet"></i>${pick("पूरी नहीं", "not met")}</span>
                <span><i class="dot dot--unknown"></i>${pick("जानकारी बाकी", "unknown")}</span>
              </div>
            </div>
          </div>
          <div class="criteria-list">${criteria}</div>
        </div>
      </section>`;
  }

  const stripPrefix = (detail) => String(detail || "").replace(/^[^:]+:\s*/, "");

  function renderChecklist(block) {
    const items = (block.items || []).map((item) => {
      const live = liveDoc(item.doc_type);
      const status = live?.status || item.status;
      const name = state.lang === "en" ? item.name_en : item.name_hi;
      const where = state.lang === "en" ? item.where_en : item.where_hi;
      const fallback = state.lang === "en" ? item.fallback_en : item.fallback_hi;
      const statusText = docLabel(status);
      const mark = status === "available" ? "✓" : status === "missing" ? "•" : "!";
      const canAct = status === "missing" || status === "pending_verification";
      return `
        <div class="check-item">
          <div class="check-row">
            <span class="check-mark check-mark--${status}" aria-hidden="true">${mark}</span>
            <div class="check-copy">
              <div class="check-name">${escapeHtml(name)}</div>
              <div class="check-status">${escapeHtml(statusText)}${live?.file_name ? ` · ${escapeHtml(live.file_name)}` : ""}</div>
              ${
                canAct
                  ? `<div class="check-actions">
                       <button class="btn btn--soft" type="button" data-action="mark-doc" data-doc="${escapeHtml(item.doc_type)}">${pick("मिल गया", "I have it")}</button>
                       <button class="btn btn--ghost" type="button" data-action="upload-doc" data-doc="${escapeHtml(item.doc_type)}">${pick("फोटो भेजें", "Upload photo")}</button>
                     </div>`
                  : ""
              }
            </div>
            <span class="pill pill--${statusClass(status)}">${escapeHtml(statusText)}</span>
          </div>
          ${
            where
              ? `<details class="check-where">
                   <summary>${pick("कहाँ से मिलेगा?", "Where do I get it?")}</summary>
                   <p>${escapeHtml(where)}</p>
                   ${fallback ? `<p class="fallback">${pick("विकल्प", "Fallback")}: ${escapeHtml(fallback)}</p>` : ""}
                 </details>`
              : ""
          }
        </div>`;
    }).join("");

    return `
      <section class="block">
        <div class="block-head">
          <div class="block-title">${icon("doc")} ${pick("दस्तावेज़ सूची", "Document checklist")}</div>
          <span class="block-note">${block.received}/${block.total_required} ${pick("मिले", "received")}</span>
        </div>
        <div class="block-body"><div class="checklist">${items}</div></div>
      </section>`;
  }

  function renderTracker(block) {
    const live = state.worker?.open_application;
    const application = live && live.scheme_id === block.scheme_id ? live : block;
    const steps = (application.steps || []).map((step, index) => {
      const title = state.lang === "en" ? step.title_en : step.title_hi;
      const detail = state.lang === "en" ? step.detail_en : step.detail_hi;
      const status = step.status || "pending";
      const mark = status === "done" ? "✓" : status === "current" ? "●" : index + 1;
      return `
        <li class="step step--${status}">
          <span class="step-dot" aria-hidden="true">${mark}</span>
          <div>
            <div class="step-title">${escapeHtml(title)}</div>
            ${detail ? `<div class="step-detail">${escapeHtml(detail)}</div>` : ""}
          </div>
        </li>`;
    }).join("");
    const name = state.lang === "en" ? application.scheme_name_en : application.scheme_name_hi;
    const status = application.status;
    return `
      <section class="block">
        <div class="block-head">
          <div class="block-title">${icon("arrow")} ${pick("आवेदन की यात्रा", "Application journey")}</div>
          <span class="pill pill--${statusClass(status)}">${escapeHtml(state.lang === "en" ? application.status_en : application.status_hi)}</span>
        </div>
        <div class="block-body">
          <div class="tracker-head">
            <div><h4>${escapeHtml(name)}</h4><p>${application.documents_received}/${application.documents_total} ${pick("दस्तावेज़ मिले", "documents received")}</p></div>
          </div>
          <div class="progress ${application.missing_documents?.length ? "progress--warn" : ""}"><i style="width:${Math.round((application.documents_received / Math.max(1, application.documents_total)) * 100)}%"></i></div>
          <ol class="stepper" style="margin-top:12px">${steps}</ol>
          ${application.note_hi && state.lang === "hi" ? `<p class="tracker-note">${escapeHtml(application.note_hi)}</p>` : ""}
          ${application.note_en && state.lang === "en" ? `<p class="tracker-note">${escapeHtml(application.note_en)}</p>` : ""}
        </div>
      </section>`;
  }

  function renderGuide(block) {
    const steps = (block.steps || []).map((step) => `<li>${escapeHtml(step)}</li>`).join("");
    const docs = (block.documents || [])
      .map((doc) => `<span title="${escapeHtml(state.lang === "en" ? doc.where_en : doc.where_hi)}">${escapeHtml(state.lang === "en" ? doc.name_en : doc.name_hi)}</span>`)
      .join("");
    return `
      <section class="block">
        <div class="block-head"><div class="block-title">${icon("user")} ${escapeHtml(block.title || pick("लेबर कार्ड", "Labour card"))}</div></div>
        <div class="block-body">
          <ol class="guide-steps">${steps}</ol>
          <div class="guide-docs">${docs}</div>
          ${block.note ? `<p class="tracker-note">${escapeHtml(block.note)}</p>` : ""}
          ${block.link ? `<p class="tracker-note"><a href="${escapeHtml(block.link)}" target="_blank" rel="noopener noreferrer">${escapeHtml(block.link)}</a></p>` : ""}
        </div>
      </section>`;
  }

  function renderMemory(block) {
    const chips = [...(block.received || []).map((item) => `✔ ${item}`), ...(block.missing || []).map((item) => `✘ ${item}`)];
    return `
      <section class="block memory-block">
        <div class="block-head"><div class="block-title">${icon("note")} ${escapeHtml(block.title || pick("पिछली बातचीत से याद है", "Remembered from last time"))}</div><span class="block-note">${block.days_away} ${pick("दिन बाद", "days later")}</span></div>
        <div class="block-body">
          <p class="memory-summary">${escapeHtml(block.summary)}</p>
          <div class="memory-chips">${chips.map((chip) => `<span>${escapeHtml(chip)}</span>`).join("")}</div>
        </div>
      </section>`;
  }

  function renderSuggestions() {
    const root = $("#suggestions");
    if (state.busy) {
      root.innerHTML = "";
      return;
    }
    root.innerHTML = (state.suggestions || [])
      .slice(0, 5)
      .map(
        (suggestion) =>
          `<button type="button" class="suggestion-chip" data-action="send" data-message="${escapeHtml(suggestion)}">${escapeHtml(suggestion)}</button>`
      )
      .join("");
  }

  function renderRail() {
    const worker = state.worker;
    if (!worker) {
      $("#journeyRail").innerHTML = `<div class="rail-card"><p class="rail-empty">${pick("प्रोफ़ाइल लोड हो रही है…", "Loading profile…")}</p></div>`;
      return;
    }
    const open = worker.open_application;
    const missing = new Set(open?.missing_documents || []);
    const docs = (worker.documents || [])
      .filter((doc) => missing.has(doc.doc_type) || doc.status !== "missing")
      .slice(0, 6);
    const received = (worker.documents || []).filter((doc) => ["available", "reported"].includes(doc.status)).length;
    const fields = [
      [pick("जिला", "District"), displayDistrict(worker.district) || "—"],
      [pick("उम्र", "Age"), worker.age ? `${worker.age}` : "—"],
      [pick("12 माह में काम", "Work in 12 months"), worker.days_worked_12m != null ? `${worker.days_worked_12m} ${pick("दिन", "days")}` : "—"],
      [pick("लेबर कार्ड", "Labour card"), worker.registered_worker == null ? "—" : worker.registered_worker ? (worker.registration_active ? pick("सक्रिय", "active") : pick("नवीनीकरण बाकी", "renewal due")) : pick("नहीं", "no")],
    ];
    const miniSteps = (open?.steps || []).map((step) => {
      const status = step.status || "pending";
      const mark = status === "done" ? "✓" : status === "current" ? "●" : "·";
      const title = state.lang === "en" ? step.title_en : step.title_hi;
      return `<div class="rail-mini-step rail-mini-step--${status}"><span class="step-dot">${mark}</span><span>${escapeHtml(title)}</span></div>`;
    }).join("");

    const demoButtons = state.demoWorkers
      .map((demo) => {
        const active = demo.id === worker.id ? " style=\"border-color:var(--green-500);color:var(--green-800)\"" : "";
        return `<button type="button" data-action="switch-worker" data-worker="${escapeHtml(demo.id)}"${active}>${escapeHtml(displayName(demo.name))}</button>`;
      })
      .join("");

    $("#journeyRail").innerHTML = `
      <section class="rail-card">
        <div class="rail-profile">
          <span class="avatar">${escapeHtml(initials(displayName(worker.name)))}</span>
          <div class="rail-profile-copy">
            <h3>${escapeHtml(displayName(worker.name) || pick("नया श्रमिक", "New worker"))}</h3>
            <p>${escapeHtml(displayDistrict(worker.district) || pick("जिला बाकी", "district pending"))} · ${worker.age ? `${worker.age} ${pick("वर्ष", "yrs")}` : pick("उम्र बाकी", "age pending")}</p>
          </div>
          <span class="meter-ring" style="--p:${worker.profile_completion};--ring:var(--green-600)"><span>${worker.profile_completion}%</span></span>
        </div>
        <dl class="rail-fields">
          ${fields.map(([label, value]) => `<div class="rail-field"><dt>${escapeHtml(label)}</dt><dd title="${escapeHtml(value)}">${escapeHtml(value)}</dd></div>`).join("")}
        </dl>
        <div class="rail-actions">
          <button class="btn btn--ghost" type="button" data-action="send" data-message="${pick("मेरी प्रोफ़ाइल", "My profile")}">${pick("प्रोफ़ाइल", "Profile")}</button>
          <button class="btn btn--ghost" type="button" data-action="send" data-message="${pick("मेरी योजनाएँ", "My schemes")}">${pick("योजनाएँ", "Schemes")}</button>
        </div>
      </section>

      <section class="rail-card">
        <div class="rail-title">
          <h4>${pick("आपकी यात्रा", "Your journey")}</h4>
          ${open ? `<span class="pill pill--${statusClass(open.status)}">${escapeHtml(appLabel(open.status))}</span>` : `<span class="block-note">${pick("अभी शुरू नहीं", "not started")}</span>`}
        </div>
        ${
          open
            ? `<p class="rail-empty" style="margin-bottom:8px">${escapeHtml(state.lang === "en" ? open.scheme_name_en : open.scheme_name_hi)}</p>
               <div class="rail-mini-steps">${miniSteps}</div>
               <button class="btn btn--soft" style="width:100%;margin-top:10px" type="button" data-action="send" data-message="${pick("आवेदन की स्थिति", "Application status")}">${pick("स्थिति देखें", "View status")}</button>`
            : `<p class="rail-empty-state">${pick("कोई आवेदन खुला नहीं है। पहले योजना चुनें, फिर आवेदन शुरू करें।", "No open application. Pick a scheme, then start an application.")}</p>
               <button class="btn btn--soft" style="width:100%;margin-top:10px" type="button" data-action="send" data-message="${pick("मेरी योजनाएँ", "My schemes")}">${pick("योजनाएँ देखें", "Explore schemes")}</button>`
        }
      </section>

      <section class="rail-card">
        <div class="rail-title">
          <h4>${pick("दस्तावेज़", "Documents")}</h4>
          <span class="profile-score"><strong>${received}</strong> ${pick("मिले", "received")}</span>
        </div>
        <div class="rail-docs">
          ${
            docs.length
              ? docs.map((doc) => {
                  const name = state.lang === "en" ? doc.name_en : doc.name_hi;
                  return `<div class="rail-doc" title="${escapeHtml(docLabel(doc.status))}">
                    <i class="dot ${doc.status === "available" ? "dot--met" : doc.status === "missing" ? "dot--unmet" : "dot--unknown"}"></i>
                    <span>${escapeHtml(name)}</span>
                    <span>${escapeHtml(docLabel(doc.status))}</span>
                  </div>`;
                }).join("")
              : `<p class="rail-empty-state">${pick("अभी कोई दस्तावेज़ दर्ज नहीं है।", "No documents recorded yet.")}</p>`
          }
        </div>
        <button class="rail-docs-more" type="button" data-action="send" data-message="${pick("दस्तावेज़ सूची दिखाइए", "Show document checklist")}">${pick("सभी दस्तावेज़ देखें →", "View all documents →")}</button>
      </section>

      <section class="rail-card">
        <div class="rail-title"><h4>${pick("मेरी याद", "What I remember")}</h4><span class="block-note">${pick("स्थायी स्मृति", "persistent")}</span></div>
        <p class="rail-memory">${escapeHtml(worker.memory_summary || pick("अभी बातचीत से जानकारी जुट रही है।", "Still learning from the conversation."))}</p>
        <div class="rail-title" style="margin:13px 0 7px"><h4 style="font-size:11px;color:var(--muted)">${pick("डेमो प्रोफ़ाइल", "Demo profiles")}</h4></div>
        <div class="rail-demo">${demoButtons}</div>
      </section>`;
  }

  function scrollChat() {
    const scroller = $("#chatScroll");
    if (!scroller) return;
    requestAnimationFrame(() => {
      scroller.scrollTop = scroller.scrollHeight;
    });
  }

  /* ---------------------------------------------------------------------- */
  /* Chat actions                                                           */
  /* ---------------------------------------------------------------------- */

  async function sendMessage(text) {
    const message = String(text || "").trim();
    if (!message || state.busy || !state.worker) return;
    const input = $("#messageInput");
    input.value = "";
    autoResize();
    state.busy = true;
    state.suggestions = [];
    state.messages.push({
      id: `local-${Date.now()}`,
      role: "user",
      content: message,
      blocks: [],
      channel: "web",
      created_at: new Date().toISOString(),
    });
    renderChat();
    renderSuggestions();
    setBusy(true);
    scrollChat();

    try {
      const data = await api("/chat", {
        method: "POST",
        body: { worker_id: state.worker.id, message, language: state.lang },
      });
      state.worker = data.worker;
      state.lang = data.worker.language || state.lang;
      localStorage.setItem(LS_LANG, state.lang);
      state.messages.push(data.message);
      state.suggestions = data.suggestions && data.suggestions.length ? data.suggestions : defaultSuggestions();
      renderAll();
    } catch (error) {
      toast(`${pick("जवाब नहीं मिला: ", "No reply: ")}${error.message}`, "error");
      state.suggestions = defaultSuggestions();
      renderSuggestions();
    } finally {
      state.busy = false;
      setBusy(false);
      renderSuggestions();
      scrollChat();
    }
  }

  async function markDocument(docType, status = "reported") {
    if (!state.worker) return;
    try {
      const data = await api(`/workers/${state.worker.id}/documents/${docType}`, {
        method: "PATCH",
        body: { status, note: status === "reported" ? "Worker self-reported in chat; staff verification pending." : "Marked missing by worker." },
      });
      state.worker = data.worker;
      renderChat();
      renderRail();
      renderHeader();
      toast(pick("दस्तावेज़ सूची में जोड़ दिया — स्टाफ़ जाँच बाकी।", "Added to your documents — staff verification pending."));
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function uploadDocument(docType, file) {
    if (!state.worker || !file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const data = await api(`/workers/${state.worker.id}/documents/${docType}/upload`, {
        method: "POST",
        body: form,
      });
      state.worker = data.worker;
      state.messages.push({
        id: `upload-${Date.now()}`,
        role: "assistant",
        content: pick(
          `📎 *${file.name}* अपलोड हो गया। इसे “मिला — जाँच बाकी” के रूप में दर्ज किया गया है। स्टाफ़ सत्यापन के बाद यह उपलब्ध होगा।`,
          `📎 *${file.name}* uploaded. It is recorded as “received — verification pending” and becomes available after staff verification.`
        ),
        blocks: [],
        channel: "web",
        created_at: new Date().toISOString(),
      });
      renderChat();
      renderRail();
      renderHeader();
      toast(pick("अपलोड सफल — स्टाफ़ जाँच बाकी।", "Uploaded — staff verification pending."));
    } catch (error) {
      toast(`${pick("अपलोड नहीं हो सका: ", "Upload failed: ")}${error.message}`, "error");
    } finally {
      $("#docFileInput").value = "";
      state.pendingDoc = null;
    }
  }

  async function toggleLanguage() {
    if (!state.worker) return;
    const next = state.lang === "hi" ? "en" : "hi";
    try {
      const data = await api(`/workers/${state.worker.id}/language`, {
        method: "PATCH",
        body: { language: next },
      });
      state.worker = data.worker;
      state.lang = next;
      localStorage.setItem(LS_LANG, next);
      state.suggestions = defaultSuggestions();
      renderAll();
      if (state.view === "schemes" || state.view === "about") loadSchemes(true);
      if (state.view === "staff" && state.staff.overview) {
        renderStaffStats();
        renderCases();
        renderStaffCasesFilter();
      }
      toast(next === "en" ? "Assistant replies will now be in English." : "सहायक अब हिंदी में उत्तर देगा।");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function speakMessage(id) {
    const message = state.messages.find((item) => String(item.id) === String(id));
    if (!message) return;
    if (!("speechSynthesis" in window)) {
      toast(pick("इस ब्राउज़र में आवाज़ सुविधा उपलब्ध नहीं है।", "Speech is not available in this browser."), "warn");
      return;
    }
    window.speechSynthesis.cancel();
    const text = String(message.content || "")
      .replace(/\*([^*]+)\*/g, "$1")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/[•✔✘]/g, " ");
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = state.lang === "en" ? "en-IN" : "hi-IN";
    utterance.rate = 0.96;
    window.speechSynthesis.speak(utterance);
  }

  function initSpeechRecognition() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      $("#micBtn").hidden = true;
      $("#voiceHelpBtn").hidden = true;
      return;
    }
    const recognition = new Recognition();
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results).map((result) => result[0].transcript).join(" ");
      if (transcript.trim()) {
        $("#messageInput").value = transcript.trim();
        autoResize();
        sendMessage(transcript.trim());
      }
    };
    recognition.onerror = (event) => {
      if (event.error !== "aborted") toast(pick("आवाज़ नहीं पकड़ पाए। फिर कोशिश करें।", "Could not capture voice. Try again."), "warn");
    };
    recognition.onend = () => {
      state.listening = false;
      $("#micBtn").classList.remove("is-listening");
      $("#micBtn").setAttribute("aria-label", pick("आवाज़ से बोलें", "Speak"));
    };
    state.speech = recognition;
  }

  function startListening() {
    if (!state.speech) {
      toast(pick("इस ब्राउज़र में आवाज़ इनपुट उपलब्ध नहीं है।", "Voice input is not available in this browser."), "warn");
      return;
    }
    if (state.listening) {
      state.speech.stop();
      return;
    }
    try {
      state.speech.lang = state.lang === "en" ? "en-IN" : "hi-IN";
      state.speech.start();
      state.listening = true;
      $("#micBtn").classList.add("is-listening");
      $("#micBtn").setAttribute("aria-label", pick("सुन रहे हैं… रोकें", "Listening… stop"));
    } catch {
      state.listening = false;
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Worker switching                                                       */
  /* ---------------------------------------------------------------------- */

  function toggleWorkerMenu() {
    const menu = $("#workerMenu");
    const open = menu.hidden;
    menu.hidden = !open;
    $("#workerMenuBtn").setAttribute("aria-expanded", String(open));
    if (open) renderWorkerMenu();
  }

  function closeWorkerMenu() {
    $("#workerMenu").hidden = true;
    $("#workerMenuBtn").setAttribute("aria-expanded", "false");
  }

  function renderWorkerMenu() {
    const worker = state.worker;
    $("#workerMenuList").innerHTML = state.demoWorkers
      .map(
        (demo) => `
        <button type="button" class="dropdown-item ${demo.id === worker?.id ? "is-active" : ""}" data-action="switch-worker" data-worker="${escapeHtml(demo.id)}">
          <span class="avatar">${escapeHtml(initials(displayName(demo.name)))}</span>
          <span class="dropdown-item-copy"><strong>${escapeHtml(displayName(demo.name))}</strong><small>${escapeHtml(displayTag(demo.tag) || displayDistrict(demo.district) || "")} · ${escapeHtml(displayLastActive(demo.last_active_label) || "")}</small></span>
        </button>`
      )
      .join("");
  }

  async function switchWorker(workerId) {
    closeWorkerMenu();
    await loadBootstrap(workerId);
  }

  async function createNewWorker() {
    closeWorkerMenu();
    try {
      const data = await api("/workers", { method: "POST", body: { language: state.lang, source: "web" } });
      toast(pick("नई श्रमिक प्रोफ़ाइल बन गई।", "New worker profile created."));
      await loadBootstrap(data.worker.id);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function resetDemo() {
    closeWorkerMenu();
    if (!window.confirm(pick("डेमो डेटा रीसेट करें? सभी परिवर्तन हट जाएँगे और राम सिंह की 14 दिन बाद वाली स्थिति बहाल होगी।", "Reset demo data? Changes will be lost and Ram Singh's returning scenario will be restored."))) return;
    try {
      await api("/demo/reset", { method: "POST" });
      state.lang = "hi";
      localStorage.setItem(LS_LANG, "hi");
      toast(pick("डेमो रीसेट हो गया।", "Demo reset."));
      await loadBootstrap("ram-singh-demo");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Navigation                                                             */
  /* ---------------------------------------------------------------------- */

  function switchView(view) {
    if (!["chat", "schemes", "staff", "about"].includes(view)) return;
    state.view = view;
    $$(".view").forEach((section) => {
      const active = section.dataset.view === view;
      section.classList.toggle("is-active", active);
      section.hidden = !active;
    });
    $$(".nav-btn").forEach((button) => button.classList.toggle("is-active", button.dataset.viewTarget === view));
    closeModal();
    if (view === "schemes" || view === "about") loadSchemes();
    if (view === "staff") ensureStaff();
    if (view === "chat") setTimeout(scrollChat, 40);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* ---------------------------------------------------------------------- */
  /* Scheme library                                                         */
  /* ---------------------------------------------------------------------- */

  const schemeCacheKey = () => `${state.worker?.id || "guest"}:${state.lang}`;

  async function loadSchemes(force = false) {
    const grid = $("#schemeGrid");
    if (!grid) return;
    if (!force && state.schemes && state.schemesKey === schemeCacheKey()) {
      renderSchemes();
      return;
    }
    grid.innerHTML = `<div class="loading-card">${pick("योजनाएँ लोड हो रही हैं…", "Loading schemes…")}</div>`;
    try {
      const params = new URLSearchParams({ language: state.lang });
      if (state.worker) params.set("worker_id", state.worker.id);
      const data = await api(`/schemes?${params.toString()}`);
      state.schemes = data.schemes || [];
      state.schemesKey = schemeCacheKey();
      renderSchemes();
    } catch (error) {
      grid.innerHTML = `<div class="loading-card">${escapeHtml(error.message)}</div>`;
    }
  }

  function renderSchemes() {
    if (!state.schemes) return;
    const categories = ["all", ...new Set(state.schemes.map((scheme) => scheme.category).filter(Boolean))];
    $("#schemeFilters").innerHTML = categories
      .map(
        (category) =>
          `<button type="button" class="filter-chip ${state.schemeFilter === category ? "is-active" : ""}" data-action="filter-schemes" data-category="${escapeHtml(category)}">${
            category === "all" ? pick("सभी योजनाएँ", "All schemes") : escapeHtml(categoryLabel(category))
          }</button>`
      )
      .join("");

    const filtered = state.schemes
      .filter((scheme) => state.schemeFilter === "all" || scheme.category === state.schemeFilter)
      .sort((a, b) => {
        if (!a.match && !b.match) return (a.priority ?? 100) - (b.priority ?? 100);
        if (!a.match) return 1;
        if (!b.match) return -1;
        const rank = { eligible: 0, needs_info: 1, not_eligible: 2 };
        return (
          (rank[a.match.status] ?? 3) - (rank[b.match.status] ?? 3) ||
          b.match.percent - a.match.percent ||
          (a.priority ?? 100) - (b.priority ?? 100)
        );
      });
    $("#schemeGrid").innerHTML = filtered
      .map((scheme) => {
        const match = scheme.match;
        const status = match?.status;
        const percent = match?.percent ?? 0;
        const name = state.lang === "en" ? scheme.name_en : scheme.name_hi;
        const short = state.lang === "en" ? scheme.short_en : scheme.short_hi;
        const benefit = state.lang === "en" ? scheme.benefit_en : scheme.benefit_hi;
        return `
          <article class="scheme-card">
            <div class="scheme-card-top">
              <span class="scheme-icon">${icon(scheme.icon || "doc")}</span>
              <div class="scheme-card-head-copy">
                <h3>${escapeHtml(name)}</h3>
                <p>${escapeHtml(categoryLabel(scheme.category))} · ${pick("संस्करण", "version")} ${escapeHtml(scheme.version || "1.0")}</p>
              </div>
              ${match ? `<span class="meter-ring" style="--p:${percent};--ring:${ringClass(status)}"><span>${percent}%</span></span>` : ""}
            </div>
            <p class="scheme-card-benefit">${escapeHtml(short || benefit)}</p>
            ${
              match
                ? `<div class="scheme-match">
                     <div class="scheme-match-top"><strong>${escapeHtml(state.lang === "en" ? match.status_en : match.status_hi)}</strong><span>${match.met}/${match.total} ${pick("शर्तें", "conditions")}</span></div>
                     <div class="progress ${status === "not_eligible" ? "progress--bad" : status === "needs_info" ? "progress--warn" : ""}"><i style="width:${percent}%"></i></div>
                   </div>`
                : ""
            }
            <div class="scheme-card-foot">
              <span class="scheme-docs">${icon("doc")} ${scheme.required_documents.length} ${pick("दस्तावेज़", "documents")}</span>
              <button class="btn btn--soft btn--sm" type="button" data-action="open-scheme" data-scheme="${escapeHtml(scheme.id)}">${pick("विवरण देखें", "View details")}</button>
            </div>
          </article>`;
      })
      .join("");

    const stamp = state.schemes[0]?.last_verified;
    if (stamp) $("#schemeVersionPill").textContent = `${pick("अंतिम सत्यापन", "last verified")} ${stamp}`;
    if (state.view === "about") renderAboutSchemes();
  }

  async function openScheme(schemeId, { fromChat = false } = {}) {
    if (!state.schemes || state.schemesKey !== schemeCacheKey()) {
      await loadSchemes();
    }
    const scheme = (state.schemes || []).find((item) => item.id === schemeId);
    if (!scheme) {
      toast(pick("योजना नहीं मिली।", "Scheme not found."), "error");
      return;
    }
    const match = scheme.match;
    const name = state.lang === "en" ? scheme.name_en : scheme.name_hi;
    const description = state.lang === "en" ? scheme.description_en : scheme.description_hi;
    const benefit = state.lang === "en" ? scheme.benefit_en : scheme.benefit_hi;
    const note = state.lang === "en" ? scheme.application_note_en : scheme.application_note_hi;

    const criteria = match
      ? match.criteria
          .map((criterion) => {
            const mark = criterion.status === "met" ? "✓" : criterion.status === "unmet" ? "✕" : "?";
            return `<div class="criterion criterion--${criterion.status}">
              <span class="criterion-icon">${mark}</span>
              <span class="criterion-label">${escapeHtml(state.lang === "en" ? criterion.label_en : criterion.label_hi)}</span>
              <span class="criterion-value">${escapeHtml(criterion.status === "met" ? criterion.display_value : docLabel(criterion.status))}</span>
            </div>`;
          })
          .join("")
      : scheme.eligibility.map((criterion) => `<div class="criterion criterion--unknown"><span class="criterion-icon">?</span><span class="criterion-label">${escapeHtml(state.lang === "en" ? criterion.label_en : criterion.label_hi)}</span></div>`).join("");

    const steps = scheme.application_steps
      .map(
        (step) => `<li><div><strong style="font-size:11.5px">${escapeHtml(state.lang === "en" ? step.title_en : step.title_hi)}</strong>${
          (state.lang === "en" ? step.detail_en : step.detail_hi)
            ? `<div class="step-detail">${escapeHtml(state.lang === "en" ? step.detail_en : step.detail_hi)}</div>`
            : ""
        }</div></li>`
      )
      .join("");

    const documents = scheme.required_documents
      .map((doc) => {
        const live = liveDoc(doc.doc_type);
        const status = live?.status || "missing";
        return `<div class="doc-admin">
          <span class="check-mark check-mark--${status}">${status === "available" ? "✓" : status === "missing" ? "•" : "!"}</span>
          <div class="doc-admin-copy"><strong>${escapeHtml(state.lang === "en" ? doc.name_en : doc.name_hi)}</strong><small>${escapeHtml(docLabel(status))}</small></div>
        </div>`;
      })
      .join("");

    openModal(
      `<div class="modal-head">
        <span class="scheme-icon">${icon(scheme.icon || "doc")}</span>
        <div class="modal-head-copy">
          <h2>${escapeHtml(name)}</h2>
          <p>${escapeHtml(categoryLabel(scheme.category))} · ${pick("संस्करण", "version")} ${escapeHtml(scheme.version || "1.0")} · ${pick("अंतिम सत्यापन", "last verified")} ${escapeHtml(scheme.last_verified || "—")}</p>
        </div>
        <button class="modal-close" type="button" data-action="close-modal" aria-label="${pick("बंद करें", "Close")}">${icon("close")}</button>
      </div>
      <div class="modal-body">
        <div class="modal-grid">
          <div>
            <div class="modal-section"><h3>${pick("लाभ", "Benefit")}</h3><p>${escapeHtml(benefit)}</p></div>
            <div class="modal-section"><h3>${pick("योजना के बारे में", "About the scheme")}</h3><p>${escapeHtml(description)}</p></div>
            <div class="modal-section">
              <h3>${pick("आपकी पात्रता", "Your eligibility")} ${match ? `<span class="pill pill--${statusClass(match.status)}">${escapeHtml(state.lang === "en" ? match.status_en : match.status_hi)}</span>` : ""}</h3>
              ${match ? `<div class="elig-summary" style="margin-bottom:6px"><span class="meter-ring" style="--p:${match.percent};--ring:${ringClass(match.status)}"><span>${match.percent}%</span></span><p class="block-note" style="flex:1">${match.met}/${match.total} ${pick("शर्तें पूरी", "conditions met")} · ${match.unknown} ${pick("जानकारी बाकी", "unknown")}</p></div>` : ""}
              <div class="criteria-list">${criteria}</div>
            </div>
            <div class="modal-section"><h3>${pick("आवेदन के कदम", "Application steps")}</h3><ol class="guide-steps">${steps}</ol></div>
            ${note ? `<div class="modal-section"><p class="callout callout--warm">${escapeHtml(note)}</p></div>` : ""}
          </div>
          <div>
            <div class="modal-section">
              <h3>${pick("ज़रूरी दस्तावेज़", "Required documents")}</h3>
              <div>${documents}</div>
            </div>
            <div class="modal-section">
              <h3>${pick("स्रोत और पारदर्शिता", "Source & transparency")}</h3>
              <dl class="modal-kv">
                <dt>${pick("स्रोत", "Source")}</dt><dd>${scheme.source_label ? escapeHtml(scheme.source_label) : "—"}</dd>
                <dt>${pick("वेबसाइट", "Website")}</dt><dd>${scheme.source_url ? `<a href="${escapeHtml(scheme.source_url)}" target="_blank" rel="noopener noreferrer">${pick("स्रोत देखें", "view source")}</a>` : "—"}</dd>
                <dt>${pick("आवेदन", "Apply")}</dt><dd>${scheme.official_url ? `<a href="${escapeHtml(scheme.official_url)}" target="_blank" rel="noopener noreferrer">${pick("आधिकारिक पोर्टल", "official portal")}</a>` : "—"}</dd>
              </dl>
              <p class="source-note" style="margin-top:8px">${pick("यह प्रारंभिक पात्रता जाँच है, अंतिम स्वीकृति नहीं। नियम सार्वजनिक स्रोतों से लिए गए हैं; विभाग से पुष्टि करें।", "This is an initial eligibility check, not final approval. Rules are taken from public sources; confirm with the department.")}</p>
            </div>
            <div class="modal-foot">
              <button class="btn btn--primary" type="button" data-action="ask-scheme" data-scheme="${escapeHtml(scheme.id)}">${pick("सहायक से पूछें", "Ask the assistant")}</button>
              ${match?.status !== "not_eligible" ? `<button class="btn btn--ghost" type="button" data-action="apply-scheme" data-scheme="${escapeHtml(scheme.id)}">${pick("आवेदन शुरू करें", "Start application")}</button>` : ""}
            </div>
          </div>
        </div>
      </div>`
    );
    $("#modalRoot .modal").classList.add("scheme-modal");
  }

  function renderAboutSchemes() {
    const root = $("#aboutSchemes");
    if (!root || !state.schemes) return;
    root.innerHTML = state.schemes
      .map(
        (scheme) => `
        <article class="source-item">
          <div>
            <h4>${escapeHtml(state.lang === "en" ? scheme.name_en : scheme.name_hi)}</h4>
            <p>${escapeHtml(scheme.source_label || "")} · ${pick("संस्करण", "version")} ${escapeHtml(scheme.version || "1.0")}</p>
          </div>
          <div class="source-item-meta">
            <span class="source-version">${pick("सत्यापित", "verified")} ${escapeHtml(scheme.last_verified || "—")}</span>
            ${scheme.source_url ? `<a href="${escapeHtml(scheme.source_url)}" target="_blank" rel="noopener noreferrer">${pick("स्रोत", "source")} ↗</a>` : ""}
            ${scheme.official_url ? `<a href="${escapeHtml(scheme.official_url)}" target="_blank" rel="noopener noreferrer">${pick("पोर्टल", "portal")} ↗</a>` : ""}
          </div>
        </article>`
      )
      .join("");
  }

  /* ---------------------------------------------------------------------- */
  /* Modal                                                                  */
  /* ---------------------------------------------------------------------- */

  function openModal(innerHtml, { wide = false } = {}) {
    state.lastFocus = document.activeElement;
    $("#modalRoot").innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop"><div class="modal ${wide ? "case-drawer" : ""}" role="dialog" aria-modal="true">${innerHtml}</div></div>`;
    document.body.style.overflow = "hidden";
    const focusable = $("#modalRoot").querySelector("button, a, input, textarea, select");
    if (focusable) focusable.focus({ preventScroll: true });
  }

  function closeModal() {
    $("#modalRoot").innerHTML = "";
    document.body.style.overflow = "";
    if (state.lastFocus && typeof state.lastFocus.focus === "function") {
      state.lastFocus.focus({ preventScroll: true });
    }
    state.lastFocus = null;
  }

  /* ---------------------------------------------------------------------- */
  /* Staff console                                                          */
  /* ---------------------------------------------------------------------- */

  function ensureStaff() {
    if (state.staffKey) {
      validateStaff();
    } else {
      showStaffLogin();
    }
  }

  function showStaffLogin() {
    $("#staffLogin").hidden = false;
    $("#staffDashboard").hidden = true;
    $("#staffSessionMeta").hidden = true;
  }

  async function validateStaff() {
    try {
      await loadStaff(false);
    } catch (error) {
      if (error.status === 401) {
        state.staffKey = "";
        sessionStorage.removeItem(SS_STAFF);
        showStaffLogin();
        $("#staffLoginError").textContent = pick("स्टाफ़ कुंजी सही नहीं है।", "Invalid staff key.");
      } else {
        toast(error.message, "error");
      }
    }
  }

  async function loadStaff(initial = false) {
    const [overview, cases] = await Promise.all([
      api("/staff/overview", { headers: staffHeaders() }),
      api("/staff/cases", { headers: staffHeaders() }),
    ]);
    state.staff.overview = overview;
    state.staff.cases = cases.cases || [];
    state.staffLoaded = true;
    $("#staffLogin").hidden = true;
    $("#staffDashboard").hidden = false;
    $("#staffSessionMeta").hidden = false;
    $("#staffLoginError").textContent = "";
    renderStaffStats();
    renderCases();
    renderStaffCasesFilter();
    if (initial) toast(pick("स्टाफ़ डेमो में प्रवेश सफल।", "Staff demo signed in."));
  }

  function renderStaffStats() {
    const overview = state.staff.overview;
    if (!overview) return;
    const cards = [
      [pick("कुल श्रमिक", "Workers"), overview.workers, pick("पंजीकृत डेमो प्रोफ़ाइल", "demo profiles"), true],
      [pick("खुले आवेदन", "Open applications"), overview.open_applications, pick("सभी योजनाएँ", "all schemes"), false],
      [pick("जाँच बाकी दस्तावेज़", "Docs to verify"), overview.pending_verification, pick("स्वयं-घोषित", "self-reported"), false],
      [pick("पात्र श्रमिक", "Eligible workers"), overview.eligible_workers, pick("कम से कम एक योजना", "at least one scheme"), false],
      [pick("सक्रिय कार्ड", "Active cards"), overview.registered_workers, pick("UPBOCW पंजीकरण", "UPBOCW registration"), false],
    ];
    $("#staffStats").innerHTML = cards
      .map(
        ([label, value, sub, accent]) => `
        <article class="stat-card ${accent ? "stat-card--accent" : ""}">
          <div class="stat-label">${escapeHtml(label)}</div>
          <div class="stat-value">${value}</div>
          <div class="stat-sub">${escapeHtml(sub)}</div>
        </article>`
      )
      .join("");
  }

  function filteredCases() {
    const query = $("#caseSearch")?.value.trim().toLowerCase() || "";
    const filter = $("#caseStatusFilter")?.value || "all";
    return state.staff.cases.filter((item) => {
      const haystack = [item.name, displayName(item.name), item.district, displayDistrict(item.district), item.phone, item.top_scheme?.name_hi, item.top_scheme?.name_en].filter(Boolean).join(" ").toLowerCase();
      if (query && !haystack.includes(query)) return false;
      if (filter !== "all") {
        if (!item.application || item.application.status !== filter) return false;
      }
      return true;
    });
  }

  function renderCases() {
    const rows = filteredCases();
    $("#casesBody").innerHTML = rows
      .map((item) => {
        const app = item.application;
        const top = item.top_scheme;
        const pending = item.missing_documents?.length || 0;
        return `
          <tr data-action="open-case" data-case="${escapeHtml(item.id)}" tabindex="0">
            <td>
              <div class="case-person">
                <span class="avatar avatar--sm ${item.registered_worker ? "" : "avatar--saffron"}">${escapeHtml(initials(displayName(item.name)))}</span>
                <span class="case-person-copy"><strong>${escapeHtml(displayName(item.name) || pick("बिना नाम", "Unnamed"))}</strong><small>${escapeHtml(item.phone || "")}</small></span>
              </div>
            </td>
            <td>${escapeHtml(displayDistrict(item.district) || "—")}</td>
            <td>
              <div class="case-scheme">
                <div class="case-scheme-name">${escapeHtml(top ? (state.lang === "en" ? top.name_en : top.name_hi) : "—")}</div>
                ${top ? `<div class="case-progress"><div class="progress ${top.status === "eligible" ? "" : top.status === "needs_info" ? "progress--warn" : "progress--bad"}"><i style="width:${top.percent}%"></i></div><span>${top.percent}%</span></div>` : ""}
              </div>
            </td>
            <td>${app ? `<span class="pill pill--${statusClass(app.status)}">${escapeHtml(appLabel(app.status))}</span>` : `<span class="block-note">${pick("कोई नहीं", "none")}</span>`}</td>
            <td class="case-docs">${pending ? `<strong>${pending}</strong> ${pick("बाकी", "pending")}` : `<span style="color:var(--green-700)">${pick("पूरे", "complete")}</span>`}${item.documents_pending_verification ? `<br><small>${item.documents_pending_verification} ${pick("जाँच बाकी", "to verify")}</small>` : ""}</td>
            <td style="white-space:nowrap;color:var(--muted)">${escapeHtml(displayLastActive(item.last_active_label) || "")}</td>
            <td><button class="case-open" type="button" aria-label="${pick("केस खोलें", "Open case")}" data-action="open-case" data-case="${escapeHtml(item.id)}">${icon("arrow")}</button></td>
          </tr>`;
      })
      .join("");
    $("#casesEmpty").hidden = rows.length > 0;
  }

  function renderStaffCasesFilter() {
    const count = filteredCases().length;
    const total = state.staff.cases.length;
    $("#casesEmpty").textContent =
      count === 0
        ? pick("इस फ़िल्टर पर कोई केस नहीं मिला।", "No cases match this filter.")
        : `${count} / ${total} ${pick("केस", "cases")}`;
  }

  async function openCase(workerId) {
    try {
      const suffix = state.lang === "en" ? "?language=en" : "";
      const data = await api(`/staff/workers/${workerId}${suffix}`, { headers: staffHeaders() });
      state.staff.activeId = workerId;
      renderCaseDrawer(data);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function renderCaseDrawer(data) {
    const worker = data.worker;
    const application = data.application;
    const documents = data.documents || [];
    const pending = new Set(documents.filter((doc) => ["reported", "pending_verification"].includes(doc.status)).map((doc) => doc.doc_type));
    const notes = (data.notes || [])
      .map((note) => `<div class="note-item"><p>${escapeHtml(note.note)}</p><small>${escapeHtml(note.author)} · ${escapeHtml(note.created_at || "")}</small></div>`)
      .join("");
    const transcript = (data.messages || [])
      .map(
        (message) => `<div class="transcript-msg transcript-msg--${message.role}">${escapeHtml(message.content).replace(/\n/g, "<br>")}<small>${message.role === "user" ? pick("श्रमिक", "worker") : "AI"} · ${escapeHtml(timeLabel(message.created_at))}</small></div>`
      )
      .join("");
    const eligibility = (worker.eligibility || [])
      .map(
        (item) => `
        <div class="doc-admin">
          <div class="doc-admin-copy" style="flex:1">
            <strong style="font-weight:600">${escapeHtml(state.lang === "en" ? item.name_en : item.name_hi)}</strong>
            <div class="progress ${item.status === "not_eligible" ? "progress--bad" : item.status === "needs_info" ? "progress--warn" : ""}" style="margin-top:4px"><i style="width:${item.percent}%"></i></div>
          </div>
          <span class="pill pill--${statusClass(item.status)}" style="font-size:9px">${item.percent}%</span>
        </div>`
      )
      .join("");
    const steps = application
      ? application.steps
          .map((step) => {
            const mark = step.status === "done" ? "✓" : step.status === "current" ? "●" : "·";
            return `<div class="rail-mini-step rail-mini-step--${step.status}"><span class="step-dot">${mark}</span><span>${escapeHtml(state.lang === "en" ? step.title_en : step.title_hi)}</span></div>`;
          })
          .join("")
      : "";

    openModal(
      `<div class="modal-head">
        <span class="avatar">${escapeHtml(initials(displayName(worker.name)))}</span>
        <div class="modal-head-copy">
          <h2>${escapeHtml(displayName(worker.name) || pick("बिना नाम", "Unnamed"))}</h2>
          <p>${escapeHtml(displayDistrict(worker.district) || "—")} · ${escapeHtml(worker.phone || "")} · ${pick("पिछली सक्रियता", "last active")}: ${escapeHtml(displayLastActive(worker.last_active_label) || "—")}</p>
        </div>
        <button class="modal-close" type="button" data-action="close-modal" aria-label="${pick("बंद करें", "Close")}">${icon("close")}</button>
      </div>
      <div class="modal-body">
        <div class="drawer-grid">
          <div>
            <section class="drawer-card">
              <h3>${pick("प्रोफ़ाइल", "Profile")} <span class="pill pill--soft">${worker.profile_completion}%</span></h3>
              <div class="drawer-kv">
                <div><dt>${pick("उम्र", "Age")}</dt><dd>${worker.age ?? "—"}</dd></div>
                <div><dt>${pick("लिंग", "Gender")}</dt><dd>${worker.gender ? (worker.gender === "female" ? pick("महिला", "female") : pick("पुरुष", "male")) : "—"}</dd></div>
                <div><dt>${pick("12 माह में काम", "Work in 12 months")}</dt><dd>${worker.days_worked_12m ?? "—"}</dd></div>
                <div><dt>${pick("लेबर कार्ड", "Labour card")}</dt><dd>${worker.registered_worker == null ? "—" : worker.registered_worker ? (worker.registration_active ? pick("सक्रिय", "active") : pick("नवीनीकरण बाकी", "renewal due")) : pick("नहीं", "no")}</dd></div>
                <div><dt>${pick("बच्चे", "Children")}</dt><dd>${(worker.children || []).length || "—"}</dd></div>
                <div><dt>${pick("स्रोत", "Source")}</dt><dd>${escapeHtml(sourceLabel(worker.source))}</dd></div>
              </div>
              <p class="tracker-note">${escapeHtml(worker.memory_summary || "")}</p>
            </section>

            <section class="drawer-card">
              <h3>${pick("योजना पात्रता", "Scheme eligibility")}</h3>
              ${eligibility}
            </section>

            <section class="drawer-card">
              <h3>${pick("आवेदन", "Application")} ${application ? `<span class="pill pill--${statusClass(application.status)}">${escapeHtml(appLabel(application.status))}</span>` : ""}</h3>
              ${
                application
                  ? `<p style="font-size:11px;color:var(--muted);margin-bottom:8px">${escapeHtml(state.lang === "en" ? application.scheme_name_en : application.scheme_name_hi)} · ${application.documents_received}/${application.documents_total} ${pick("दस्तावेज़", "documents")}</p>
                     <div class="rail-mini-steps">${steps}</div>
                     <button class="btn btn--soft" style="width:100%;margin-top:10px" type="button" data-action="advance-case" data-scheme="${escapeHtml(application.scheme_id)}">${pick("अगला कदम पूरा करें", "Complete next step")}</button>`
                  : `<p class="rail-empty-state">${pick("कोई खुला आवेदन नहीं।", "No open application.")}</p>`
              }
            </section>

            <section class="drawer-card">
              <h3>${pick("केस नोट्स", "Case notes")}</h3>
              <div class="note-list">${notes || `<p class="rail-empty-state">${pick("अभी कोई नोट नहीं।", "No notes yet.")}</p>`}</div>
              <form class="note-form" data-form="case-note">
                <textarea name="note" placeholder="${pick("नोट जोड़ें… जैसे: स्कूल प्रमाण पत्र का इंतज़ार", "Add a note… e.g. waiting for school certificate")}" required maxlength="2000"></textarea>
                <button class="btn btn--primary btn--sm" type="submit">${pick("नोट सहेजें", "Save note")}</button>
              </form>
            </section>
          </div>

          <div>
            <section class="drawer-card">
              <h3>${pick("दस्तावेज़ और सत्यापन", "Documents & verification")} <span class="pill pill--${pending.size ? "warn" : "good"}">${pending.size} ${pick("जाँच बाकी", "to verify")}</span></h3>
              <div class="doc-admin-list">
                ${documents
                  .map((doc) => {
                    const canVerify = ["reported", "pending_verification"].includes(doc.status);
                    const canReject = ["available", "reported", "pending_verification"].includes(doc.status);
                    return `
                    <div class="doc-admin">
                      <span class="check-mark check-mark--${doc.status}">${doc.status === "available" ? "✓" : doc.status === "missing" ? "•" : "!"}</span>
                      <div class="doc-admin-copy"><strong>${escapeHtml(state.lang === "en" ? doc.name_en : doc.name_hi)}</strong><small>${escapeHtml(state.lang === "en" ? doc.status_en : doc.status_hi)}${doc.file_name ? ` · ${escapeHtml(doc.file_name)}` : ""}</small></div>
                      <div class="doc-admin-actions">
                        ${canVerify ? `<button class="btn btn--soft" type="button" data-action="verify-doc" data-doc="${escapeHtml(doc.doc_type)}">${pick("सत्यापित", "Verify")}</button>` : ""}
                        ${canReject ? `<button class="btn btn--danger" type="button" data-action="reject-doc" data-doc="${escapeHtml(doc.doc_type)}">${pick("अस्वीकार", "Reject")}</button>` : ""}
                        ${doc.status === "missing" ? `<span class="block-note">${pick("अभी नहीं मिला", "not received")}</span>` : ""}
                      </div>
                    </div>`;
                  })
                  .join("")}
              </div>
              <p class="tracker-note">${pick("केवल सत्यापित दस्तावेज़ “उपलब्ध” बनते हैं। अस्वीकार करने पर श्रमिक को दोबारा अपलोड करना होगा।", "Only verified documents become “available”. Rejection asks the worker to upload again.")}</p>
            </section>

            <section class="drawer-card">
              <h3>${pick("बातचीत का अंश", "Conversation transcript")} <span class="block-note">${(data.messages || []).length}</span></h3>
              <div class="transcript">${transcript || `<p class="rail-empty-state">${pick("कोई संदेश नहीं।", "No messages.")}</p>`}</div>
            </section>
          </div>
        </div>
      </div>`,
      { wide: true }
    );
  }

  async function staffVerifyDocument(docType) {
    const workerId = state.staff.activeId;
    if (!workerId) return;
    const note = window.prompt(pick("सत्यापन नोट (वैकल्पिक):", "Verification note (optional):"), "दस्तावेज़ सत्यापित किया गया।");
    if (note === null) return;
    try {
      await api(`/staff/workers/${workerId}/documents/${docType}/verify`, {
        method: "POST",
        headers: staffHeaders(),
        body: { note: note || "Verified by staff.", verified_by: "Demo staff" },
      });
      toast(pick("दस्तावेज़ सत्यापित हो गया।", "Document verified."));
      await refreshStaffCase(workerId);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function staffRejectDocument(docType) {
    const workerId = state.staff.activeId;
    if (!workerId) return;
    const note = window.prompt(pick("अस्वीकार का कारण लिखें:", "Reason for rejection:"), pick("दस्तावेज़ अस्पष्ट या अधूरा है।", "Document is unclear or incomplete."));
    if (note === null) return;
    if (!note.trim()) {
      toast(pick("कारण ज़रूरी है।", "A reason is required."), "warn");
      return;
    }
    try {
      await api(`/staff/workers/${workerId}/documents/${docType}/reject`, {
        method: "POST",
        headers: staffHeaders(),
        body: { note: note.trim() },
      });
      toast(pick("दस्तावेज़ अस्वीकार दर्ज हुआ।", "Document rejection recorded."), "warn");
      await refreshStaffCase(workerId);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function staffAddNote(workerId, note) {
    try {
      await api(`/staff/workers/${workerId}/notes`, {
        method: "POST",
        headers: staffHeaders(),
        body: { note, author: "Demo staff" },
      });
      toast(pick("नोट सहेजा गया।", "Note saved."));
      await refreshStaffCase(workerId);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function staffAdvance(schemeId) {
    const workerId = state.staff.activeId;
    if (!workerId) return;
    try {
      await api(`/staff/workers/${workerId}/applications/${schemeId}/advance`, {
        method: "POST",
        headers: staffHeaders(),
      });
      toast(pick("अगला कदम पूरा दर्ज हुआ।", "Next step marked complete."));
      await refreshStaffCase(workerId);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function refreshStaffCase(workerId) {
    const suffix = state.lang === "en" ? "?language=en" : "";
    const [overview, cases, detail] = await Promise.all([
      api("/staff/overview", { headers: staffHeaders() }),
      api("/staff/cases", { headers: staffHeaders() }),
      api(`/staff/workers/${workerId}${suffix}`, { headers: staffHeaders() }),
    ]);
    state.staff.overview = overview;
    state.staff.cases = cases.cases || [];
    renderStaffStats();
    renderCases();
    renderStaffCasesFilter();
    renderCaseDrawer(detail);
  }

  async function staffLogin(event) {
    event.preventDefault();
    const key = $("#staffKeyInput").value.trim();
    if (!key) return;
    state.staffKey = key;
    sessionStorage.setItem(SS_STAFF, key);
    $("#staffLoginError").textContent = "";
    try {
      await loadStaff(true);
    } catch (error) {
      state.staffKey = "";
      sessionStorage.removeItem(SS_STAFF);
      showStaffLogin();
      $("#staffLoginError").textContent = error.status === 401 ? pick("स्टाफ़ कुंजी सही नहीं है।", "Invalid staff key.") : error.message;
    }
  }

  function staffLogout() {
    state.staffKey = "";
    state.staffLoaded = false;
    sessionStorage.removeItem(SS_STAFF);
    showStaffLogin();
    toast(pick("स्टाफ़ सत्र समाप्त।", "Staff session ended."));
  }

  /* ---------------------------------------------------------------------- */
  /* Event wiring                                                           */
  /* ---------------------------------------------------------------------- */

  function autoResize() {
    const input = $("#messageInput");
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
  }

  function bindEvents() {
    document.addEventListener("click", (event) => {
      const viewButton = event.target.closest("[data-view-target]");
      if (viewButton) {
        event.preventDefault();
        switchView(viewButton.dataset.viewTarget);
        return;
      }

      const actionEl = event.target.closest("[data-action]");
      if (!actionEl) return;
      const action = actionEl.dataset.action;

      if (action === "modal-backdrop" && event.target === actionEl) {
        closeModal();
        return;
      }
      if (action === "close-modal") {
        closeModal();
        return;
      }
      if (action === "send") {
        sendMessage(actionEl.dataset.message || "");
        return;
      }
      if (action === "open-scheme") {
        openScheme(actionEl.dataset.scheme);
        return;
      }
      if (action === "filter-schemes") {
        state.schemeFilter = actionEl.dataset.category || "all";
        renderSchemes();
        return;
      }
      if (action === "ask-scheme") {
        const scheme = (state.schemes || []).find((item) => item.id === actionEl.dataset.scheme);
        closeModal();
        switchView("chat");
        const name = scheme ? (state.lang === "en" ? scheme.name_en : scheme.name_hi) : "";
        setTimeout(() => sendMessage(pick(`${name} के बारे में और बताइए`, `Tell me more about ${name}`)), 80);
        return;
      }
      if (action === "apply-scheme") {
        const scheme = (state.schemes || []).find((item) => item.id === actionEl.dataset.scheme);
        closeModal();
        switchView("chat");
        setTimeout(() => sendMessage(pick(`${scheme ? scheme.name_hi : "इस योजना"} के लिए आवेदन शुरू करें`, `Start the application for ${scheme ? scheme.name_en : "this scheme"}`)), 80);
        return;
      }
      if (action === "upload-doc") {
        state.pendingDoc = actionEl.dataset.doc;
        $("#docFileInput").click();
        return;
      }
      if (action === "mark-doc") {
        markDocument(actionEl.dataset.doc, "reported");
        return;
      }
      if (action === "speak") {
        speakMessage(actionEl.dataset.id);
        return;
      }
      if (action === "switch-worker") {
        switchWorker(actionEl.dataset.worker);
        return;
      }
      if (action === "open-case") {
        event.preventDefault();
        openCase(actionEl.dataset.case);
        return;
      }
      if (action === "verify-doc") {
        staffVerifyDocument(actionEl.dataset.doc);
        return;
      }
      if (action === "reject-doc") {
        staffRejectDocument(actionEl.dataset.doc);
        return;
      }
      if (action === "advance-case") {
        staffAdvance(actionEl.dataset.scheme);
        return;
      }
    });

    document.addEventListener("submit", (event) => {
      const form = event.target;
      if (form.id === "staffLoginForm") {
        staffLogin(event);
        return;
      }
      if (form.dataset.form === "case-note") {
        event.preventDefault();
        const note = form.querySelector("textarea[name=note]").value.trim();
        if (!note || !state.staff.activeId) return;
        staffAddNote(state.staff.activeId, note);
      }
    });

    $("#composer").addEventListener("submit", (event) => {
      event.preventDefault();
      sendMessage($("#messageInput").value);
    });

    $("#messageInput").addEventListener("input", autoResize);
    $("#messageInput").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage($("#messageInput").value);
      }
    });

    $("#micBtn").addEventListener("click", startListening);
    $("#voiceHelpBtn").addEventListener("click", () => {
      toast(pick("माइक दबाकर हिंदी में बोलें। आवाज़ ब्राउज़र में प्रोसेस होती है।", "Tap the mic and speak. Voice is processed in your browser."));
    });
    $("#langToggle").addEventListener("click", toggleLanguage);
    window.addEventListener("resize", () => {
      renderLang();
      autoResize();
    });

    $("#workerMenuBtn").addEventListener("click", (event) => {
      event.stopPropagation();
      toggleWorkerMenu();
    });
    $("#workerMenu").addEventListener("click", (event) => event.stopPropagation());
    document.addEventListener("click", () => closeWorkerMenu());

    $("#newWorkerBtn").addEventListener("click", createNewWorker);
    $("#resetDemoBtn").addEventListener("click", resetDemo);
    $("#askSchemesBtn").addEventListener("click", () => {
      switchView("chat");
      sendMessage(pick("मेरी योजनाएँ", "My schemes"));
    });

    $("#staffLogoutBtn").addEventListener("click", staffLogout);
    $("#caseSearch").addEventListener("input", () => {
      renderCases();
      renderStaffCasesFilter();
    });
    $("#caseStatusFilter").addEventListener("change", renderCases);
    $("#refreshCasesBtn").addEventListener("click", () => validateStaff());

    $("#docFileInput").addEventListener("change", (event) => {
      const file = event.target.files?.[0];
      if (file && state.pendingDoc) uploadDocument(state.pendingDoc, file);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeModal();
        closeWorkerMenu();
      }
      if (event.key === "Enter" && event.target.matches(".cases-table tbody tr")) {
        openCase(event.target.dataset.case);
      }
    });

    window.addEventListener("hashchange", () => {
      if (location.hash === "#sources" && state.view !== "about") switchView("about");
    });
  }

  /* ---------------------------------------------------------------------- */
  /* Start                                                                  */
  /* ---------------------------------------------------------------------- */

  async function init() {
    bindEvents();
    initSpeechRecognition();
    if (location.hash === "#staff") switchView("staff");
    else if (location.hash === "#schemes") switchView("schemes");
    else if (location.hash === "#about") switchView("about");
    const storedWorker = localStorage.getItem(LS_WORKER);
    await loadBootstrap(storedWorker || undefined);
    if (state.view === "schemes") loadSchemes(true);
    if (state.view === "staff") ensureStaff();
    if (state.view === "about") loadSchemes(true);
  }

  init();
})();
