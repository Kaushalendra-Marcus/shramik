import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api, apiDownload, staffHeaders } from "./api.js";
import {
  LS_LANG,
  LS_WORKER,
  SS_STAFF,
  defaultSuggestions,
  pick,
  schemeCacheKey,
} from "./lib.js";

const ShramikContext = createContext(null);

export const useShramik = () => {
  const value = useContext(ShramikContext);
  if (!value) throw new Error("useShramik must be used inside ShramikProvider");
  return value;
};

function viewFromHash() {
  if (window.location.hash === "#staff") return "staff";
  if (window.location.hash === "#schemes") return "schemes";
  if (window.location.hash === "#about") return "about";
  return "chat";
}

export function ShramikProvider({ children }) {
  const [view, setView] = useState(viewFromHash);
  const [lang, setLang] = useState(() => localStorage.getItem(LS_LANG) || "hi");
  const [worker, setWorker] = useState(null);
  const [messages, setMessages] = useState([]);
  const [suggestions, setSuggestions] = useState([]);
  const [demoWorkers, setDemoWorkers] = useState([]);
  const [capabilities, setCapabilities] = useState(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");

  const [schemes, setSchemes] = useState(null);
  const [schemesLoading, setSchemesLoading] = useState(false);
  const [schemesError, setSchemesError] = useState("");
  const [schemeFilter, setSchemeFilter] = useState("all");

  const [modal, setModal] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [listening, setListening] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(false);

  const [staffKey, setStaffKey] = useState(() => sessionStorage.getItem(SS_STAFF) || "");
  const [staffAuthorized, setStaffAuthorized] = useState(false);
  const [staffOverview, setStaffOverview] = useState(null);
  const [staffCases, setStaffCases] = useState([]);
  const [staffLoading, setStaffLoading] = useState(false);
  const [staffError, setStaffError] = useState("");

  const workerRef = useRef(worker);
  const langRef = useRef(lang);
  const messagesRef = useRef(messages);
  const busyRef = useRef(false);
  const draftRef = useRef(draft);
  const schemesRef = useRef(schemes);
  const schemesKeyRef = useRef("");
  const modalRef = useRef(modal);
  const staffKeyRef = useRef(staffKey);
  const fileInputRef = useRef(null);
  const pendingDocRef = useRef(null);
  const recognitionRef = useRef(null);
  const sendRef = useRef(null);
  const bootstrappedRef = useRef(false);
  const toastIdRef = useRef(0);

  workerRef.current = worker;
  langRef.current = lang;
  messagesRef.current = messages;
  draftRef.current = draft;
  schemesRef.current = schemes;
  modalRef.current = modal;

  function notify(message, kind = "") {
    const id = ++toastIdRef.current;
    setToasts((current) => [...current, { id, message, kind }]);
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== id));
    }, 3800);
  }

  function setWorkerData(nextWorker) {
    setWorker(nextWorker);
    workerRef.current = nextWorker;
    const nextLang = nextWorker?.language || langRef.current;
    setLang(nextLang);
    langRef.current = nextLang;
    localStorage.setItem(LS_LANG, nextLang);
    if (nextWorker?.id) localStorage.setItem(LS_WORKER, nextWorker.id);
  }

  function appendMessage(message) {
    setMessages((current) => {
      const next = [...current, message];
      messagesRef.current = next;
      return next;
    });
  }

  function rememberStaffKey(key) {
    const clean = String(key || "").trim();
    staffKeyRef.current = clean;
    setStaffKey(clean);
    if (clean) sessionStorage.setItem(SS_STAFF, clean);
    else sessionStorage.removeItem(SS_STAFF);
  }

  async function loadBootstrap(workerId, { silent = false, language } = {}) {
    if (!silent) setBusy(true);
    try {
      const params = new URLSearchParams();
      if (workerId) params.set("worker_id", workerId);
      const requestedLanguage = language || langRef.current;
      if (requestedLanguage) params.set("language", requestedLanguage);
      const data = await api(`/bootstrap?${params.toString()}`);
      const nextLang = data.worker.language || requestedLanguage || "hi";
      setWorkerData(data.worker);
      setLang(nextLang);
      langRef.current = nextLang;

      const nextMessages = [...(data.messages || [])];
      let nextSuggestions = [];
      if (data.greeting?.show && data.greeting.text) {
        nextMessages.push({
          id: `greeting-${Date.now()}`,
          role: "assistant",
          content: data.greeting.text,
          blocks: data.greeting.blocks || [],
          channel: "web",
          created_at: new Date().toISOString(),
          synthetic: true,
        });
        nextSuggestions = data.greeting.suggestions || [];
      }
      if (!nextSuggestions.length) {
        nextSuggestions = defaultSuggestions(data.worker, nextLang);
      }

      const nextDemoWorkers = data.demo_workers || [];
      setDemoWorkers(nextDemoWorkers);
      setCapabilities(data.capabilities || null);
      setMessages(nextMessages);
      messagesRef.current = nextMessages;
      setSuggestions(nextSuggestions);
      setDraft("");
      draftRef.current = "";
    } catch (error) {
      notify(`${pick(langRef.current, "लोड नहीं हो सका: ", "Could not load: ")}${error.message}`, "error");
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }

  async function sendMessage(text) {
    const message = String(text ?? draftRef.current ?? "").trim();
    if (!message || busyRef.current || !workerRef.current) return;

    setDraft("");
    draftRef.current = "";
    setBusy(true);
    busyRef.current = true;
    setSuggestions([]);

    appendMessage({
      id: `local-${Date.now()}`,
      role: "user",
      content: message,
      blocks: [],
      channel: "web",
      created_at: new Date().toISOString(),
    });

    try {
      const data = await api("/chat", {
        method: "POST",
        body: {
          worker_id: workerRef.current.id,
          message,
          language: langRef.current,
        },
      });
      setWorkerData(data.worker);
      appendMessage(data.message);
      const nextSuggestions =
        data.suggestions && data.suggestions.length
          ? data.suggestions
          : defaultSuggestions(data.worker, data.worker.language || langRef.current);
      setSuggestions(nextSuggestions);
    } catch (error) {
      notify(`${pick(langRef.current, "जवाब नहीं मिला: ", "No reply: ")}${error.message}`, "error");
      setSuggestions(defaultSuggestions(workerRef.current, langRef.current));
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }

  sendRef.current = sendMessage;

  async function markDocument(docType, status = "reported") {
    if (!workerRef.current) return;
    try {
      const data = await api(`/workers/${workerRef.current.id}/documents/${docType}`, {
        method: "PATCH",
        body: {
          status,
          note:
            status === "reported"
              ? "Worker self-reported in chat; staff verification pending."
              : "Marked missing by worker.",
        },
      });
      setWorkerData(data.worker);
      notify(
        pick(
          langRef.current,
          "दस्तावेज़ सूची में जोड़ दिया — स्टाफ़ जाँच बाकी।",
          "Added to your documents — staff verification pending.",
        ),
      );
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function uploadDocument(docType, file) {
    if (!workerRef.current || !file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const data = await api(`/workers/${workerRef.current.id}/documents/${docType}/upload`, {
        method: "POST",
        body: form,
      });
      setWorkerData(data.worker);
      appendMessage({
        id: `upload-${Date.now()}`,
        role: "assistant",
        content: pick(
          langRef.current,
          `📎 *${file.name}* अपलोड हो गया। इसे “मिला — जाँच बाकी” के रूप में दर्ज किया गया है। स्टाफ़ सत्यापन के बाद यह उपलब्ध होगा।`,
          `📎 *${file.name}* uploaded. It is recorded as “received — verification pending” and becomes available after staff verification.`,
        ),
        blocks: [],
        channel: "web",
        created_at: new Date().toISOString(),
      });
      notify(
        pick(
          langRef.current,
          "अपलोड सफल — स्टाफ़ जाँच बाकी।",
          "Uploaded — staff verification pending.",
        ),
      );
    } catch (error) {
      notify(
        `${pick(langRef.current, "अपलोड नहीं हो सका: ", "Upload failed: ")}${error.message}`,
        "error",
      );
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
      pendingDocRef.current = null;
    }
  }

  function requestUpload(docType) {
    pendingDocRef.current = docType;
    fileInputRef.current?.click();
  }

  useEffect(() => {
    const input = fileInputRef.current;
    if (!input) return undefined;
    const onChange = (event) => {
      const file = event.target.files?.[0];
      const docType = pendingDocRef.current;
      event.target.value = "";
      pendingDocRef.current = null;
      if (file && docType) uploadDocument(docType, file);
    };
    input.addEventListener("change", onChange);
    return () => input.removeEventListener("change", onChange);
    // The input is stable for the lifetime of the app.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function toggleLanguage() {
    if (!workerRef.current) return;
    const next = langRef.current === "hi" ? "en" : "hi";
    try {
      const data = await api(`/workers/${workerRef.current.id}/language`, {
        method: "PATCH",
        body: { language: next },
      });
      setWorkerData(data.worker);
      setLang(next);
      langRef.current = next;
      localStorage.setItem(LS_LANG, next);
      setSuggestions(defaultSuggestions(data.worker, next));
      setModal(null);
      if (view === "schemes" || view === "about") {
        loadSchemes(true, next, data.worker);
      }
      notify(
        next === "en"
          ? "Assistant replies will now be in English."
          : "सहायक अब हिंदी में उत्तर देगा।",
      );
    } catch (error) {
      notify(error.message, "error");
    }
  }

  function speakMessage(id) {
    const message = messagesRef.current.find((item) => String(item.id) === String(id));
    if (!message) return;
    if (!("speechSynthesis" in window)) {
      notify(
        pick(langRef.current, "इस ब्राउज़र में आवाज़ सुविधा उपलब्ध नहीं है।", "Speech is not available in this browser."),
        "warn",
      );
      return;
    }
    window.speechSynthesis.cancel();
    const text = String(message.content || "")
      .replace(/\*([^*]+)\*/g, "$1")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/[•✔✘]/g, " ");
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = langRef.current === "en" ? "en-IN" : "hi-IN";
    utterance.rate = 0.96;
    window.speechSynthesis.speak(utterance);
  }

  function startListening() {
    const recognition = recognitionRef.current;
    if (!recognition) {
      notify(
        pick(langRef.current, "इस ब्राउज़र में आवाज़ इनपुट उपलब्ध नहीं है।", "Voice input is not available in this browser."),
        "warn",
      );
      return;
    }
    if (listening) {
      recognition.stop();
      return;
    }
    try {
      recognition.lang = langRef.current === "en" ? "en-IN" : "hi-IN";
      recognition.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }

  useEffect(() => {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) return undefined;
    const recognition = new Recognition();
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((result) => result[0].transcript)
        .join(" ")
        .trim();
      if (transcript) {
        setDraft(transcript);
        draftRef.current = transcript;
        sendRef.current?.(transcript);
      }
    };
    recognition.onerror = (event) => {
      if (event.error !== "aborted") {
        notify(
          pick(langRef.current, "आवाज़ नहीं पकड़ पाए। फिर कोशिश करें।", "Could not capture voice. Try again."),
          "warn",
        );
      }
    };
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setSpeechSupported(true);
    return () => {
      try {
        recognition.abort();
      } catch {
        // Recognition was already stopped.
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function loadSchemes(force = false, language, workerOverride) {
    const requestedLang = language || langRef.current;
    const requestedWorker = workerOverride ?? workerRef.current;
    const key = schemeCacheKey(requestedWorker, requestedLang);
    if (!force && schemesRef.current && schemesKeyRef.current === key) {
      return schemesRef.current;
    }

    setSchemesLoading(true);
    setSchemesError("");
    try {
      const params = new URLSearchParams({ language: requestedLang });
      if (requestedWorker) params.set("worker_id", requestedWorker.id);
      const data = await api(`/schemes?${params.toString()}`);
      const list = data.schemes || [];
      schemesRef.current = list;
      schemesKeyRef.current = key;
      setSchemes(list);
      return list;
    } catch (error) {
      setSchemesError(error.message);
      return null;
    } finally {
      setSchemesLoading(false);
    }
  }

  useEffect(() => {
    if (view === "schemes" || view === "about") loadSchemes();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, worker?.id, lang]);

  async function openScheme(schemeId) {
    let list = schemesRef.current;
    if (!list || schemesKeyRef.current !== schemeCacheKey(workerRef.current, langRef.current)) {
      list = await loadSchemes();
    }
    const scheme = (list || []).find((item) => item.id === schemeId);
    if (!scheme) {
      notify(pick(langRef.current, "योजना नहीं मिली।", "Scheme not found."), "error");
      return;
    }
    setModal({ type: "scheme", scheme });
  }

  function closeModal() {
    setModal(null);
  }

  function switchView(nextView) {
    if (!["chat", "schemes", "staff", "about"].includes(nextView)) return;
    setView(nextView);
    closeModal();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function askAssistant(text) {
    closeModal();
    setView("chat");
    sendMessage(text);
  }

  async function switchWorker(workerId) {
    await loadBootstrap(workerId);
    setView("chat");
  }

  async function createNewWorker() {
    try {
      const data = await api("/workers", {
        method: "POST",
        body: { language: langRef.current, source: "web" },
      });
      notify(pick(langRef.current, "नई श्रमिक प्रोफ़ाइल बन गई।", "New worker profile created."));
      await loadBootstrap(data.worker.id);
      setView("chat");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function resetDemo() {
    const confirmed = window.confirm(
      pick(
        langRef.current,
        "डेमो डेटा रीसेट करें? सभी परिवर्तन हट जाएँगे और राम सिंह की 14 दिन बाद वाली स्थिति बहाल होगी।",
        "Reset demo data? Changes will be lost and Ram Singh's returning scenario will be restored.",
      ),
    );
    if (!confirmed) return;
    try {
      await api("/demo/reset", { method: "POST" });
      notify(pick(langRef.current, "डेमो रीसेट हो गया।", "Demo reset."));
      await loadBootstrap("ram-singh-demo", { language: "hi" });
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function preparePack(schemeId) {
    if (!workerRef.current) return null;
    try {
      const pack = await api(
        `/workers/${workerRef.current.id}/applications/${schemeId}/packs`,
        {
          method: "POST",
          body: { confirmed: true, language: langRef.current },
        },
      );
      const { blob, filename } = await apiDownload(
        `/workers/${workerRef.current.id}/packs/${pack.pack_id}`,
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      notify(
        pick(
          langRef.current,
          `आवेदन पैक संस्करण ${pack.version} डाउनलोड हो गया। इसे CSC या श्रम कार्यालय में जमा करें।`,
          `Application pack version ${pack.version} downloaded. Submit it at a CSC or labour office.`,
        ),
      );
      return pack;
    } catch (error) {
      const issue = error.detail?.preflight?.issues?.[0];
      notify(
        issue
          ? pick(langRef.current, issue.message_hi, issue.message_en)
          : error.message,
        "error",
      );
      return null;
    }
  }

  async function fetchStaffData(key, language) {
    const [overview, cases] = await Promise.all([
      api("/staff/overview", { headers: staffHeaders(key) }),
      api("/staff/cases", { headers: staffHeaders(key) }),
    ]);
    return { overview, cases: cases.cases || [], language };
  }

  function handleStaffAuthError(error) {
    if (error.status === 401) {
      rememberStaffKey("");
      setStaffAuthorized(false);
      setStaffOverview(null);
      setStaffCases([]);
      setStaffError(pick(langRef.current, "स्टाफ़ कुंजी सही नहीं है।", "Invalid staff key."));
      setModal(null);
    } else {
      notify(error.message, "error");
    }
  }

  async function loadStaffData(key = staffKeyRef.current, { announce = false, quiet = false } = {}) {
    if (!key) return false;
    if (!quiet) setStaffLoading(true);
    setStaffError("");
    try {
      const data = await fetchStaffData(key, langRef.current);
      setStaffOverview(data.overview);
      setStaffCases(data.cases);
      setStaffAuthorized(true);
      if (announce) {
        notify(pick(langRef.current, "स्टाफ़ डेमो में प्रवेश सफल।", "Staff demo signed in."));
      }
      return true;
    } catch (error) {
      if (error.status === 401) {
        rememberStaffKey("");
        setStaffAuthorized(false);
        setStaffError(pick(langRef.current, "स्टाफ़ कुंजी सही नहीं है।", "Invalid staff key."));
      } else {
        setStaffError(error.message);
        if (!quiet) notify(error.message, "error");
      }
      return false;
    } finally {
      setStaffLoading(false);
    }
  }

  async function staffLogin(key) {
    const clean = String(key || "").trim();
    if (!clean) return;
    rememberStaffKey(clean);
    setStaffError("");
    const ok = await loadStaffData(clean, { announce: true });
    if (!ok) rememberStaffKey("");
  }

  function staffLogout() {
    rememberStaffKey("");
    setStaffAuthorized(false);
    setStaffOverview(null);
    setStaffCases([]);
    setStaffError("");
    setModal(null);
    notify(pick(langRef.current, "स्टाफ़ सत्र समाप्त।", "Staff session ended."));
  }

  async function refreshStaff() {
    return loadStaffData(staffKeyRef.current, { quiet: true });
  }

  async function openCase(workerId) {
    if (!staffKeyRef.current) return;
    try {
      const suffix = langRef.current === "en" ? "?language=en" : "";
      const data = await api(`/staff/workers/${workerId}${suffix}`, {
        headers: staffHeaders(staffKeyRef.current),
      });
      setModal({ type: "case", data });
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  async function refreshStaffCase(workerId) {
    const key = staffKeyRef.current;
    if (!key) return;
    try {
      const suffix = langRef.current === "en" ? "?language=en" : "";
      const [overview, cases, detail] = await Promise.all([
        api("/staff/overview", { headers: staffHeaders(key) }),
        api("/staff/cases", { headers: staffHeaders(key) }),
        api(`/staff/workers/${workerId}${suffix}`, { headers: staffHeaders(key) }),
      ]);
      setStaffOverview(overview);
      setStaffCases(cases.cases || []);
      setModal((current) =>
        current?.type === "case" && current.data?.worker?.id === workerId
          ? { type: "case", data: detail }
          : current,
      );
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  function activeCase() {
    return modalRef.current?.type === "case" ? modalRef.current.data : null;
  }

  async function staffVerifyDocument(docType) {
    const active = activeCase();
    if (!active || !staffKeyRef.current) return;
    const note = window.prompt(
      pick(langRef.current, "सत्यापन नोट (वैकल्पिक):", "Verification note (optional):"),
      pick(langRef.current, "दस्तावेज़ सत्यापित किया गया।", "Document verified."),
    );
    if (note === null) return;
    try {
      await api(`/staff/workers/${active.worker.id}/documents/${docType}/verify`, {
        method: "POST",
        headers: staffHeaders(staffKeyRef.current),
        body: {
          note: note || "Verified by staff.",
          verified_by: "Demo staff",
        },
      });
      notify(pick(langRef.current, "दस्तावेज़ सत्यापित हो गया।", "Document verified."));
      await refreshStaffCase(active.worker.id);
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  async function staffRejectDocument(docType) {
    const active = activeCase();
    if (!active || !staffKeyRef.current) return;
    const note = window.prompt(
      pick(langRef.current, "अस्वीकार का कारण लिखें:", "Reason for rejection:"),
      pick(langRef.current, "दस्तावेज़ अस्पष्ट या अधूरा है।", "Document is unclear or incomplete."),
    );
    if (note === null) return;
    if (!note.trim()) {
      notify(pick(langRef.current, "कारण ज़रूरी है।", "A reason is required."), "warn");
      return;
    }
    try {
      await api(`/staff/workers/${active.worker.id}/documents/${docType}/reject`, {
        method: "POST",
        headers: staffHeaders(staffKeyRef.current),
        body: { note: note.trim() },
      });
      notify(pick(langRef.current, "दस्तावेज़ अस्वीकार दर्ज हुआ।", "Document rejection recorded."), "warn");
      await refreshStaffCase(active.worker.id);
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  async function staffAddNote(note) {
    const active = activeCase();
    if (!active || !staffKeyRef.current || !String(note || "").trim()) return;
    try {
      await api(`/staff/workers/${active.worker.id}/notes`, {
        method: "POST",
        headers: staffHeaders(staffKeyRef.current),
        body: { note: String(note).trim(), author: "Demo staff" },
      });
      notify(pick(langRef.current, "नोट सहेजा गया।", "Note saved."));
      await refreshStaffCase(active.worker.id);
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  async function staffAdvance(schemeId) {
    const active = activeCase();
    if (!active || !staffKeyRef.current) return;
    try {
      await api(`/staff/workers/${active.worker.id}/applications/${schemeId}/advance`, {
        method: "POST",
        headers: staffHeaders(staffKeyRef.current),
      });
      notify(pick(langRef.current, "अगला कदम पूरा दर्ज हुआ।", "Next step marked complete."));
      await refreshStaffCase(active.worker.id);
    } catch (error) {
      handleStaffAuthError(error);
    }
  }

  useEffect(() => {
    if (bootstrappedRef.current) return;
    bootstrappedRef.current = true;
    const storedWorker = localStorage.getItem(LS_WORKER);
    loadBootstrap(storedWorker || undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    // Validate a remembered staff key once, when the console is opened.
    // Retrying on every failed request would loop when the API is offline.
    if (view !== "staff" || staffAuthorized) return;
    const key = staffKeyRef.current;
    if (!key) return;
    loadStaffData(key, { quiet: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  useEffect(() => {
    const onHashChange = () => {
      if (window.location.hash === "#sources") {
        setView("about");
        return;
      }
      const next = viewFromHash();
      setView((current) => (current === next ? current : next));
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const value = {
    view,
    switchView,
    lang,
    toggleLanguage,
    worker,
    messages,
    suggestions,
    demoWorkers,
    capabilities,
    busy,
    draft,
    setDraft,
    sendMessage,
    markDocument,
    requestUpload,
    speakMessage,
    startListening,
    listening,
    speechSupported,
    schemes,
    schemesLoading,
    schemesError,
    schemeFilter,
    setSchemeFilter,
    openScheme,
    switchWorker,
    createNewWorker,
    resetDemo,
    preparePack,
    modal,
    closeModal,
    openCase,
    askAssistant,
    notify,
    toasts,
    staff: {
      authorized: staffAuthorized,
      overview: staffOverview,
      cases: staffCases,
      loading: staffLoading,
      error: staffError,
      login: staffLogin,
      logout: staffLogout,
      refresh: refreshStaff,
      verifyDocument: staffVerifyDocument,
      rejectDocument: staffRejectDocument,
      addNote: staffAddNote,
      advance: staffAdvance,
    },
  };

  return (
    <ShramikContext.Provider value={value}>
      {children}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*,.pdf"
        hidden
        aria-hidden="true"
        tabIndex={-1}
      />
    </ShramikContext.Provider>
  );
}
