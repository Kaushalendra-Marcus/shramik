import { pick } from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";

export default function About() {
  const { lang, schemes, askAssistant } = useShramik();

  return (
    <div className="page-shell about-shell">
      <div className="about-hero">
        <p className="eyebrow">{pick(lang, "परियोजना के बारे में", "About the project")}</p>
        <h1>
          {pick(lang, "AI समझता है।", "AI understands.")}
          <br />
          <span>{pick(lang, "नियम निर्णय लेते हैं।", "Rules decide.")}</span>
        </h1>
        <p className="page-lead">
          {pick(
            lang,
            "श्रमिक साथी AI उत्तर प्रदेश के निर्माण श्रमिकों के लिए एक द्विभाषी कल्याण सहायक है। पात्रता का हर फ़ैसला पारदर्शी, संस्करणबद्ध JSON नियमों से होता है — भाषा मॉडल से नहीं।",
            "Shramik Saathi AI is a bilingual welfare assistant for construction workers in Uttar Pradesh. Every eligibility decision comes from transparent, versioned JSON rules — not from a language model.",
          )}
        </p>
        <div className="hero-actions">
          <button
            className="btn btn--primary"
            type="button"
            onClick={() => askAssistant(pick(lang, "मेरी योजनाएँ", "Show my schemes"))}
          >
            {pick(lang, "सहायक से बात करें", "Talk to the assistant")}
          </button>
          <a className="btn btn--ghost" href="#sources">
            {pick(lang, "योजना स्रोत देखें", "View scheme sources")}
          </a>
        </div>
      </div>

      <div className="principle-grid">
        <article className="principle-card">
          <span className="principle-icon">01</span>
          <h3>{pick(lang, "तीन-अवस्था पात्रता", "Three-state eligibility")}</h3>
          <p>
            {pick(
              lang,
              "हर शर्त पूरी, पूरी नहीं या जानकारी बाकी होती है। जानकारी बाकी को कभी पूरा नहीं माना जाता।",
              "Every condition is met, not met, or unknown. Unknown is never treated as satisfied.",
            )}
          </p>
        </article>
        <article className="principle-card">
          <span className="principle-icon">02</span>
          <h3>{pick(lang, "स्पष्ट दस्तावेज़ अंतराल", "Clear document gaps")}</h3>
          <p>
            {pick(
              lang,
              "कौन-सा कागज़ बाकी है, कहाँ से मिलेगा और न मिले तो विकल्प क्या है — हर कदम पर साफ़।",
              "Which paper is missing, where to get it, and what to do if it is unavailable — clear at every step.",
            )}
          </p>
        </article>
        <article className="principle-card">
          <span className="principle-icon">03</span>
          <h3>{pick(lang, "लौटते श्रमिक की स्मृति", "Returning-worker memory")}</h3>
          <p>
            {pick(
              lang,
              "बातचीत, आवेदन की स्थिति और बाकी दस्तावेज़ सुरक्षित रहते हैं, ताकि अगली बार वहीं से शुरू हो सके।",
              "Conversation, application status, and missing documents persist so the next visit starts where the last one ended.",
            )}
          </p>
        </article>
      </div>

      <h2 className="section-title">{pick(lang, "सिस्टम कैसे चलता है", "How the system works")}</h2>
      <div className="arch-flow" aria-label={pick(lang, "सिस्टम प्रवाह", "System flow")}>
        <div className="arch-node">
          <span>{pick(lang, "चैनल", "Channels")}</span>
          <strong>WhatsApp · Web · Voice</strong>
          <small>{pick(lang, "हिंदी / English", "Hindi / English")}</small>
        </div>
        <div className="arch-arrow" aria-hidden="true">→</div>
        <div className="arch-node arch-node--accent">
          <span>{pick(lang, "LangGraph एजेंट", "LangGraph agent")}</span>
          <strong>{pick(lang, "समझना · स्लॉट भरना · उत्तर", "Understand · fill slots · reply")}</strong>
          <small>{pick(lang, "वैकल्पिक LLM केवल भाषा के लिए", "Optional LLM only for language")}</small>
        </div>
        <div className="arch-arrow" aria-hidden="true">→</div>
        <div className="arch-node">
          <span>{pick(lang, "नियम इंजन", "Rules engine")}</span>
          <strong>{pick(lang, "पात्रता % · दस्तावेज़ · कदम", "Eligibility % · documents · steps")}</strong>
          <small>{pick(lang, "शुद्ध Python, संस्करणबद्ध JSON", "Pure Python, versioned JSON")}</small>
        </div>
        <div className="arch-arrow" aria-hidden="true">→</div>
        <div className="arch-node">
          <span>{pick(lang, "डेटा", "Data")}</span>
          <strong>PostgreSQL / SQLite</strong>
          <small>{pick(lang, "प्रोफ़ाइल · स्मृति · आवेदन", "Profile · memory · applications")}</small>
        </div>
      </div>

      <h2 className="section-title" id="sources">
        {pick(lang, "योजना स्रोत और संस्करण", "Scheme sources and versions")}
      </h2>
      <div className="source-list">
        {(schemes || []).map((scheme) => (
          <article className="source-item" key={scheme.id}>
            <div>
              <h4>{lang === "en" ? scheme.name_en : scheme.name_hi}</h4>
              <p>
                {scheme.source_label || ""} ·{" "}
                {pick(lang, "संस्करण", "version")} {scheme.version || "1.0"}
              </p>
            </div>
            <div className="source-item-meta">
              <span className="source-version">
                {pick(lang, "सत्यापित", "verified")} {scheme.last_verified || "—"}
              </span>
              {scheme.source_url ? (
                <a href={scheme.source_url} target="_blank" rel="noopener noreferrer">
                  {pick(lang, "स्रोत", "source")} ↗
                </a>
              ) : null}
              {scheme.official_url ? (
                <a href={scheme.official_url} target="_blank" rel="noopener noreferrer">
                  {pick(lang, "पोर्टल", "portal")} ↗
                </a>
              ) : null}
            </div>
          </article>
        ))}
      </div>

      <h2 className="section-title">
        {pick(lang, "ईमानदार उपयोग की सीमाएँ", "Honest limits of use")}
      </h2>
      <div className="notice-grid">
        <article className="notice-card">
          <h3>{pick(lang, "सरकारी संबद्धता नहीं", "No government affiliation")}</h3>
          <p>
            {pick(
              lang,
              "यह एक डेमो परियोजना है। इसका किसी सरकारी विभाग, UPBOCW या UPLMIS से कोई आधिकारिक संबंध नहीं है।",
              "This is a demo project. It has no official relationship with any government department, UPBOCW, or UPLMIS.",
            )}
          </p>
        </article>
        <article className="notice-card">
          <h3>{pick(lang, "कोई स्वतः जमा नहीं", "No automatic submission")}</h3>
          <p>
            {pick(
              lang,
              "सहायक सरकारी पोर्टल पर आपकी ओर से फ़ॉर्म जमा नहीं करता। वह कदम, दस्तावेज़ और आधिकारिक लिंक देता है।",
              "The assistant does not submit forms on your behalf. It provides steps, documents, and official links.",
            )}
          </p>
        </article>
        <article className="notice-card">
          <h3>{pick(lang, "सिंथेटिक डेमो डेटा", "Synthetic demo data")}</h3>
          <p>
            {pick(
              lang,
              "राम सिंह और अन्य प्रोफ़ाइल काल्पनिक हैं। असली नागरिक डेटा का उपयोग न करें; डेमो रीसेट उपलब्ध है।",
              "Ram Singh and the other profiles are fictional. Do not use real citizen data; demo reset is available.",
            )}
          </p>
        </article>
        <article className="notice-card">
          <h3>{pick(lang, "प्रारंभिक पात्रता", "Initial eligibility")}</h3>
          <p>
            {pick(
              lang,
              "योजना नियम सार्वजनिक स्रोतों से लिए गए हैं, पर अंतिम पात्रता और राशि की पुष्टि संबंधित विभाग से करें।",
              "Scheme rules come from public sources; confirm final eligibility and amounts with the relevant department.",
            )}
          </p>
        </article>
      </div>

      <div className="tech-strip">
        <span>FastAPI</span>
        <span>LangGraph</span>
        <span>PostgreSQL</span>
        <span>WhatsApp Cloud API</span>
        <span>Web Speech</span>
        <span>{pick(lang, "JSON नियम v1.0", "JSON rules v1.0")}</span>
      </div>
      <p className="about-foot">
        {pick(lang, "संस्करण", "Version")} <span>1.0.0</span> ·{" "}
        {pick(lang, "अंतिम सत्यापन 04 दिसंबर 2026", "last verified 04 December 2026")} ·{" "}
        {pick(lang, "डेमो स्टाफ़ कुंजी", "demo staff key")} <code>demo-staff</code>
      </p>
    </div>
  );
}
