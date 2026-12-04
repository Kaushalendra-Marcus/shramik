export const LS_WORKER = "shramik.worker";
export const LS_LANG = "shramik.lang";
export const SS_STAFF = "shramik.staffKey";

export const pick = (lang, hi, en) => (lang === "en" ? en : hi);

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

export const displayName = (name, lang) =>
  lang === "en" ? EN_DEMO_NAMES[name] || name : name;

export const displayDistrict = (district, lang) =>
  lang === "en" ? EN_DISTRICTS[district] || district : district;

export const displayTag = (tag, lang) =>
  lang === "en" ? EN_DEMO_TAGS[tag] || tag : tag;

export const displayLastActive = (label, lang) => {
  if (lang !== "en" || !label) return label;
  if (label === "अभी") return "just now";
  const match = String(label).match(/^(\d+)\s*(मिनट|घंटे|दिन)\s*पहले$/);
  if (!match) return label;
  const unit = { "मिनट": "min ago", "घंटे": "hr ago", "दिन": "days ago" }[match[2]];
  return `${match[1]} ${unit}`;
};

export const initials = (name) => {
  const clean = String(name || "श्रमिक").trim();
  const first = clean.split(/\s+/).filter(Boolean)[0] || "श";
  return Array.from(first).slice(0, 2).join("") || "श";
};

export const timeLabel = (iso, lang) => {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString(lang === "en" ? "en-IN" : "hi-IN", {
    hour: "2-digit",
    minute: "2-digit",
  });
};

export const statusClass = (status) => {
  if (["available", "eligible", "approved", "done"].includes(status)) return "good";
  if (
    [
      "reported",
      "pending_verification",
      "needs_info",
      "documents_pending",
      "ready_to_apply",
    ].includes(status)
  ) {
    return "warn";
  }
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

export const docLabel = (status, lang) =>
  (DOC_STATUS[status] || [status, status])[lang === "en" ? 1 : 0];

export const appLabel = (status, lang) =>
  (APP_STATUS[status] || [status, status])[lang === "en" ? 1 : 0];

export const categoryLabel = (category, lang) =>
  ({
    education: pick(lang, "शिक्षा", "Education"),
    marriage: pick(lang, "विवाह", "Marriage"),
    health: pick(lang, "स्वास्थ्य", "Health"),
    family: pick(lang, "परिवार", "Family"),
    security: pick(lang, "सुरक्षा", "Security"),
  })[category] || category || pick(lang, "अन्य", "Other");

export const sourceLabel = (source, lang) =>
  ({
    web: pick(lang, "वेब", "web"),
    whatsapp: pick(lang, "व्हाट्सऐप", "WhatsApp"),
    voice: pick(lang, "आवाज़", "voice"),
    staff: pick(lang, "स्टाफ़", "staff"),
  })[source] || source || "—";

export const ringColor = (status) => {
  if (status === "eligible" || status === "approved" || status === "available") {
    return "var(--green-600)";
  }
  if (status === "not_eligible" || status === "missing") return "#d9584b";
  return "var(--saffron-500)";
};

export const stripPrefix = (detail) =>
  String(detail || "").replace(/^[^:]+:\s*/, "");

export const defaultSuggestions = (worker, lang) => {
  const open = worker?.open_application;
  if (lang === "en") {
    if (open) {
      return ["Application status", "Document checklist", "My schemes", "My profile"];
    }
    return [
      "Show my schemes",
      "Document checklist",
      "My profile",
      "How do I get a labour card?",
    ];
  }
  if (open) {
    return ["आवेदन की स्थिति", "दस्तावेज़ सूची", "मेरी योजनाएँ", "मेरी प्रोफ़ाइल"];
  }
  return [
    "मेरी योजनाएँ",
    "दस्तावेज़ सूची",
    "मेरी प्रोफ़ाइल",
    "लेबर कार्ड कैसे बनवाएँ?",
  ];
};

export const schemeCacheKey = (worker, lang) =>
  `${worker?.id || "guest"}:${lang}`;

export const workerLabel = (worker, lang) =>
  displayName(worker?.name, lang) || pick(lang, "नया श्रमिक", "New worker");

export const districtLabel = (worker, lang) =>
  displayDistrict(worker?.district, lang) || pick(lang, "जिला बाकी", "district pending");
