import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../icons.jsx";
import {
  appLabel,
  displayDistrict,
  displayName,
  docLabel,
  pick,
  statusClass,
  timeLabel,
} from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";
import MessageBlock from "./Blocks.jsx";
import RichText from "./RichText.jsx";
import { Avatar, MeterRing, Pill } from "./Widgets.jsx";

function useCompact() {
  const [compact, setCompact] = useState(
    () => window.matchMedia("(max-width: 760px)").matches,
  );
  useEffect(() => {
    const query = window.matchMedia("(max-width: 760px)");
    const onChange = () => setCompact(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return compact;
}

function Message({ message, lang, worker, ...actions }) {
  const assistant = message.role !== "user";
  const name = worker?.name || pick(lang, "श्रमिक", "worker");
  const blocks = (message.blocks || []).map((block, index) => (
    <MessageBlock
      key={`${block.type || "block"}-${index}`}
      block={block}
      lang={lang}
      worker={worker}
      {...actions}
    />
  ));

  return (
    <article
      className={`message ${assistant ? "message--assistant" : "message--user"}`}
      data-message-id={message.id}
    >
      {assistant ? (
        <span className="msg-avatar" aria-hidden="true">
          श
        </span>
      ) : null}
      <div className="bubble">
        <div className="bubble-text">
          <RichText text={message.content} />
        </div>
        {blocks.length ? <div className="msg-blocks">{blocks}</div> : null}
        <div className="bubble-meta">
          <span className="meta-time">{timeLabel(message.created_at, lang)}</span>
          {assistant ? (
            <button
              className="speak-btn"
              type="button"
              title={pick(lang, "सुनें", "Listen")}
              aria-label={pick(lang, "संदेश सुनें", "Listen to message")}
              onClick={() => actions.speakMessage(message.id)}
            >
              <Icon name="speaker" />
            </button>
          ) : null}
        </div>
      </div>
    </article>
  );
}

function Composer({ lang, compact }) {
  const {
    busy,
    draft,
    setDraft,
    sendMessage,
    startListening,
    listening,
    speechSupported,
    suggestions,
  } = useShramik();
  const textareaRef = useRef(null);

  useEffect(() => {
    const input = textareaRef.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
  }, [draft]);

  const placeholder =
    lang === "hi"
      ? compact
        ? "अपना सवाल लिखें…"
        : "अपना सवाल लिखें… जैसे: मेरे लिए कौन-सी योजना है?"
      : compact
        ? "Type your question…"
        : "Type your question… e.g. Which scheme fits me?";

  const hint =
    lang === "hi"
      ? "हिंदी या English में लिखें · 🎤 से बोलें · शुरुआती पात्रता जाँच, अंतिम स्वीकृति नहीं"
      : "Type in Hindi or English · use 🎤 to speak · initial eligibility check, not final approval";

  return (
    <div className="composer-wrap">
      <div className="suggestions" aria-label={pick(lang, "सुझाए गए सवाल", "Suggested questions")}>
        {!busy
          ? (suggestions || []).slice(0, 5).map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                className="suggestion-chip"
                onClick={() => sendMessage(suggestion)}
              >
                {suggestion}
              </button>
            ))
          : null}
      </div>
      <form
        className="composer"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          sendMessage(draft);
        }}
      >
        {speechSupported ? (
          <button
            type="button"
            className={`mic-btn${listening ? " is-listening" : ""}`}
            aria-label={
              listening
                ? pick(lang, "सुन रहे हैं… रोकें", "Listening… stop")
                : pick(lang, "आवाज़ से बोलें", "Speak")
            }
            title={pick(lang, "आवाज़ से बोलें", "Speak")}
            onClick={startListening}
          >
            <Icon name="mic" />
          </button>
        ) : null}
        <textarea
          ref={textareaRef}
          rows={1}
          maxLength={1000}
          value={draft}
          placeholder={placeholder}
          aria-label={pick(lang, "संदेश", "Message")}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              sendMessage(draft);
            }
          }}
        />
        <button
          type="submit"
          className="send-btn"
          aria-label={pick(lang, "संदेश भेजें", "Send message")}
          disabled={busy}
        >
          <Icon name="send" />
          <span>{pick(lang, "भेजें", "Send")}</span>
        </button>
      </form>
      <p className="composer-hint">{hint}</p>
    </div>
  );
}

function JourneyRail({ lang, worker, demoWorkers, switchWorker, askAssistant }) {
  if (!worker) {
    return (
      <div className="rail-card">
        <p className="rail-empty">
          {pick(lang, "प्रोफ़ाइल लोड हो रही है…", "Loading profile…")}
        </p>
      </div>
    );
  }

  const open = worker.open_application;
  const missing = new Set(open?.missing_documents || []);
  const docs = (worker.documents || [])
    .filter((doc) => missing.has(doc.doc_type) || doc.status !== "missing")
    .slice(0, 6);
  const received = (worker.documents || []).filter((doc) =>
    ["available", "reported"].includes(doc.status),
  ).length;

  const fields = [
    [pick(lang, "जिला", "District"), displayDistrict(worker.district, lang) || "—"],
    [pick(lang, "उम्र", "Age"), worker.age ? `${worker.age}` : "—"],
    [
      pick(lang, "12 माह में काम", "Work in 12 months"),
      worker.days_worked_12m != null
        ? `${worker.days_worked_12m} ${pick(lang, "दिन", "days")}`
        : "—",
    ],
    [
      pick(lang, "लेबर कार्ड", "Labour card"),
      worker.registered_worker == null
        ? "—"
        : worker.registered_worker
          ? worker.registration_active
            ? pick(lang, "सक्रिय", "active")
            : pick(lang, "नवीनीकरण बाकी", "renewal due")
          : pick(lang, "नहीं", "no"),
    ],
  ];

  const schemeName = open
    ? lang === "en"
      ? open.scheme_name_en
      : open.scheme_name_hi
    : "";

  return (
    <>
      <section className="rail-card">
        <div className="rail-profile">
          <Avatar name={displayName(worker.name, lang)} />
          <div className="rail-profile-copy">
            <h3>
              {displayName(worker.name, lang) ||
                pick(lang, "नया श्रमिक", "New worker")}
            </h3>
            <p>
              {displayDistrict(worker.district, lang) ||
                pick(lang, "जिला बाकी", "district pending")}{" "}
              ·{" "}
              {worker.age
                ? `${worker.age} ${pick(lang, "वर्ष", "yrs")}`
                : pick(lang, "उम्र बाकी", "age pending")}
            </p>
          </div>
          <MeterRing percent={worker.profile_completion} status="eligible" />
        </div>
        <dl className="rail-fields">
          {fields.map(([label, value]) => (
            <div className="rail-field" key={label}>
              <dt>{label}</dt>
              <dd title={value}>{value}</dd>
            </div>
          ))}
        </dl>
        <div className="rail-actions">
          <button
            className="btn btn--ghost"
            type="button"
            onClick={() => askAssistant(pick(lang, "मेरी प्रोफ़ाइल", "My profile"))}
          >
            {pick(lang, "प्रोफ़ाइल", "Profile")}
          </button>
          <button
            className="btn btn--ghost"
            type="button"
            onClick={() => askAssistant(pick(lang, "मेरी योजनाएँ", "My schemes"))}
          >
            {pick(lang, "योजनाएँ", "Schemes")}
          </button>
        </div>
      </section>

      <section className="rail-card">
        <div className="rail-title">
          <h4>{pick(lang, "आपकी यात्रा", "Your journey")}</h4>
          {open ? (
            <Pill tone={statusClass(open.status)}>{appLabel(open.status, lang)}</Pill>
          ) : (
            <span className="block-note">
              {pick(lang, "अभी शुरू नहीं", "not started")}
            </span>
          )}
        </div>
        {open ? (
          <>
            <p className="rail-empty" style={{ marginBottom: 8 }}>
              {schemeName}
            </p>
            <div className="rail-mini-steps">
              {(open.steps || []).map((step, index) => {
                const status = step.status || "pending";
                const mark =
                  status === "done" ? "✓" : status === "current" ? "●" : "·";
                return (
                  <div
                    className={`rail-mini-step rail-mini-step--${status}`}
                    key={`${step.key || index}-${index}`}
                  >
                    <span className="step-dot">{mark}</span>
                    <span>{lang === "en" ? step.title_en : step.title_hi}</span>
                  </div>
                );
              })}
            </div>
            <button
              className="btn btn--soft"
              style={{ width: "100%", marginTop: 10 }}
              type="button"
              onClick={() =>
                askAssistant(pick(lang, "आवेदन की स्थिति", "Application status"))
              }
            >
              {pick(lang, "स्थिति देखें", "View status")}
            </button>
          </>
        ) : (
          <>
            <p className="rail-empty-state">
              {pick(
                lang,
                "कोई आवेदन खुला नहीं है। पहले योजना चुनें, फिर आवेदन शुरू करें।",
                "No open application. Pick a scheme, then start an application.",
              )}
            </p>
            <button
              className="btn btn--soft"
              style={{ width: "100%", marginTop: 10 }}
              type="button"
              onClick={() => askAssistant(pick(lang, "मेरी योजनाएँ", "My schemes"))}
            >
              {pick(lang, "योजनाएँ देखें", "Explore schemes")}
            </button>
          </>
        )}
      </section>

      <section className="rail-card">
        <div className="rail-title">
          <h4>{pick(lang, "दस्तावेज़", "Documents")}</h4>
          <span className="profile-score">
            <strong>{received}</strong> {pick(lang, "मिले", "received")}
          </span>
        </div>
        <div className="rail-docs">
          {docs.length ? (
            docs.map((doc) => (
              <div
                className="rail-doc"
                key={doc.doc_type}
                title={docLabel(doc.status, lang)}
              >
                <i
                  className={`dot ${
                    doc.status === "available"
                      ? "dot--met"
                      : doc.status === "missing"
                        ? "dot--unmet"
                        : "dot--unknown"
                  }`}
                />
                <span>{lang === "en" ? doc.name_en : doc.name_hi}</span>
                <span>{docLabel(doc.status, lang)}</span>
              </div>
            ))
          ) : (
            <p className="rail-empty-state">
              {pick(lang, "अभी कोई दस्तावेज़ दर्ज नहीं है।", "No documents recorded yet.")}
            </p>
          )}
        </div>
        <button
          className="rail-docs-more"
          type="button"
          onClick={() =>
            askAssistant(
              pick(lang, "दस्तावेज़ सूची दिखाइए", "Show document checklist"),
            )
          }
        >
          {pick(lang, "सभी दस्तावेज़ देखें →", "View all documents →")}
        </button>
      </section>

      <section className="rail-card">
        <div className="rail-title">
          <h4>{pick(lang, "मेरी याद", "What I remember")}</h4>
          <span className="block-note">{pick(lang, "स्थायी स्मृति", "persistent")}</span>
        </div>
        <p className="rail-memory">
          {worker.memory_summary ||
            pick(
              lang,
              "अभी बातचीत से जानकारी जुट रही है।",
              "Still learning from the conversation.",
            )}
        </p>
        <div className="rail-title" style={{ margin: "13px 0 7px" }}>
          <h4 style={{ fontSize: 11, color: "var(--muted)" }}>
            {pick(lang, "डेमो प्रोफ़ाइल", "Demo profiles")}
          </h4>
        </div>
        <div className="rail-demo">
          {(demoWorkers || []).map((demo) => (
            <button
              type="button"
              key={demo.id}
              onClick={() => switchWorker(demo.id)}
              style={
                demo.id === worker.id
                  ? { borderColor: "var(--green-500)", color: "var(--green-800)" }
                  : undefined
              }
            >
              {displayName(demo.name, lang)}
            </button>
          ))}
        </div>
      </section>
    </>
  );
}

export default function Chat() {
  const {
    lang,
    worker,
    messages,
    busy,
    openScheme,
    markDocument,
    requestUpload,
    speakMessage,
    switchWorker,
    demoWorkers,
    askAssistant,
    speechSupported,
    notify,
  } = useShramik();
  const compact = useCompact();
  const scrollRef = useRef(null);

  useEffect(() => {
    const scroller = scrollRef.current;
    if (!scroller) return;
    const frame = requestAnimationFrame(() => {
      scroller.scrollTop = scroller.scrollHeight;
    });
    return () => cancelAnimationFrame(frame);
  }, [messages.length, busy]);

  const subtitle = useMemo(() => {
    const name = displayName(worker?.name, lang);
    const district =
      displayDistrict(worker?.district, lang) ||
      pick(lang, "जिला बाकी", "district pending");
    if (!worker) return pick(lang, "प्रोफ़ाइल लोड हो रही है…", "Loading profile…");
    return lang === "en" ? `${name} · ${district}` : `${name} जी · ${district}`;
  }, [worker, lang]);

  return (
    <div className="chat-layout">
      <div className="chat-panel">
        <div className="chat-topbar">
          <div className="chat-identity">
            <Avatar name={displayName(worker?.name, lang)} />
            <div>
              <strong>{pick(lang, "श्रमिक साथी AI", "Shramik Saathi AI")}</strong>
              <p>
                <span className="status-dot" /> <span>{subtitle}</span>
              </p>
            </div>
          </div>
          <div className="chat-topbar-actions">
            <span
              className="trust-chip"
              title={pick(
                lang,
                "नियम-आधारित पात्रता, AI केवल समझने और समझाने में मदद करता है",
                "Rule-based eligibility; AI only helps understand and explain",
              )}
            >
              <Icon name="shield" />
              {pick(lang, "नियम-आधारित", "rule-based")}
            </span>
            {speechSupported ? (
              <button
                className="icon-btn"
                type="button"
                title={pick(lang, "आवाज़ से बात करें", "Talk with voice")}
                aria-label={pick(lang, "आवाज़ सहायता", "Voice help")}
                onClick={() =>
                  notify(
                    pick(
                      lang,
                      "माइक दबाकर हिंदी में बोलें। आवाज़ ब्राउज़र में प्रोसेस होती है।",
                      "Tap the mic and speak. Voice is processed in your browser.",
                    ),
                  )
                }
              >
                <Icon name="mic" />
              </button>
            ) : null}
          </div>
        </div>

        <div className="chat-scroll" ref={scrollRef}>
          <div className={`chat-intro${messages.length ? " is-hidden" : ""}`}>
            <p className="eyebrow">श्रमिक साथी AI</p>
            <h1>
              सरकारी योजनाएँ,
              <br />
              <span>आपकी भाषा में।</span>
            </h1>
            <p>पात्रता, दस्तावेज़ और आवेदन की हर जानकारी — बिना भटके।</p>
          </div>
          <div className="message-list" aria-live="polite">
            {messages.map((message) => (
              <Message
                key={message.id}
                message={message}
                lang={lang}
                worker={worker}
                openScheme={openScheme}
                markDocument={markDocument}
                requestUpload={requestUpload}
                speakMessage={speakMessage}
              />
            ))}
          </div>
          {busy ? (
            <div className="typing">
              <span className="avatar avatar--sm">श</span>
              <span className="typing-bubble">
                <i />
                <i />
                <i />
              </span>
            </div>
          ) : null}
        </div>

        <Composer lang={lang} compact={compact} />
      </div>

      <aside className="journey-rail" aria-label={pick(lang, "आपकी यात्रा", "Your journey")}>
        <JourneyRail
          lang={lang}
          worker={worker}
          demoWorkers={demoWorkers}
          switchWorker={switchWorker}
          askAssistant={askAssistant}
        />
      </aside>
    </div>
  );
}
