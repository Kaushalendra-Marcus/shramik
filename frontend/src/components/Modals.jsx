import { useEffect, useRef, useState } from "react";
import { Icon } from "../icons.jsx";
import {
  appLabel,
  categoryLabel,
  displayDistrict,
  displayLastActive,
  displayName,
  docLabel,
  pick,
  sourceLabel,
  statusClass,
  timeLabel,
} from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";
import { Avatar, MeterRing, Pill, Progress } from "./Widgets.jsx";

function SchemeModal({ scheme }) {
  const { lang, worker, capabilities, closeModal, askAssistant, preparePack } =
    useShramik();
  const [packConfirm, setPackConfirm] = useState(false);
  const [packBusy, setPackBusy] = useState(false);
  const match = scheme.match;
  const submission = capabilities?.submission;
  const name = lang === "en" ? scheme.name_en : scheme.name_hi;
  const description =
    lang === "en" ? scheme.description_en : scheme.description_hi;
  const benefit = lang === "en" ? scheme.benefit_en : scheme.benefit_hi;
  const note =
    lang === "en" ? scheme.application_note_en : scheme.application_note_hi;

  const criteria = match
    ? match.criteria.map((criterion, index) => {
        const mark =
          criterion.status === "met" ? "✓" : criterion.status === "unmet" ? "✕" : "?";
        return (
          <div
            className={`criterion criterion--${criterion.status}`}
            key={`${criterion.id || criterion.field || index}-${index}`}
          >
            <span className="criterion-icon">{mark}</span>
            <span className="criterion-label">
              {lang === "en" ? criterion.label_en : criterion.label_hi}
            </span>
            <span className="criterion-value">
              {criterion.status === "met"
                ? criterion.display_value
                : docLabel(criterion.status, lang)}
            </span>
          </div>
        );
      })
    : scheme.eligibility.map((criterion, index) => (
        <div className="criterion criterion--unknown" key={index}>
          <span className="criterion-icon">?</span>
          <span className="criterion-label">
            {lang === "en" ? criterion.label_en : criterion.label_hi}
          </span>
        </div>
      ));

  return (
    <>
      <div className="modal-head">
        <span className="scheme-icon">
          <Icon name={scheme.icon || "doc"} />
        </span>
        <div className="modal-head-copy">
          <h2>{name}</h2>
          <p>
            {categoryLabel(scheme.category, lang)} ·{" "}
            {pick(lang, "संस्करण", "version")} {scheme.version || "1.0"} ·{" "}
            {pick(lang, "अंतिम सत्यापन", "last verified")}{" "}
            {scheme.last_verified || "—"}
          </p>
        </div>
        <button
          className="modal-close"
          type="button"
          onClick={closeModal}
          aria-label={pick(lang, "बंद करें", "Close")}
        >
          <Icon name="close" />
        </button>
      </div>
      <div className="modal-body">
        <div className="modal-grid">
          <div>
            <div className="modal-section">
              <h3>{pick(lang, "लाभ", "Benefit")}</h3>
              <p>{benefit}</p>
            </div>
            <div className="modal-section">
              <h3>{pick(lang, "योजना के बारे में", "About the scheme")}</h3>
              <p>{description}</p>
            </div>
            <div className="modal-section">
              <h3>
                {pick(lang, "आपकी पात्रता", "Your eligibility")}{" "}
                {match ? (
                  <Pill tone={statusClass(match.status)}>
                    {lang === "en" ? match.status_en : match.status_hi}
                  </Pill>
                ) : null}
              </h3>
              {match ? (
                <div className="elig-summary" style={{ marginBottom: 6 }}>
                  <MeterRing percent={match.percent} status={match.status} />
                  <p className="block-note" style={{ flex: 1 }}>
                    {match.met}/{match.total}{" "}
                    {pick(lang, "शर्तें पूरी", "conditions met")} ·{" "}
                    {match.unknown} {pick(lang, "जानकारी बाकी", "unknown")}
                  </p>
                </div>
              ) : null}
              <div className="criteria-list">{criteria}</div>
            </div>
            <div className="modal-section">
              <h3>{pick(lang, "आवेदन के कदम", "Application steps")}</h3>
              <ol className="guide-steps">
                {scheme.application_steps.map((step, index) => (
                  <li key={`${step.key || index}-${index}`}>
                    <div>
                      <strong style={{ fontSize: 11.5 }}>
                        {lang === "en" ? step.title_en : step.title_hi}
                      </strong>
                      {(lang === "en" ? step.detail_en : step.detail_hi) ? (
                        <div className="step-detail">
                          {lang === "en" ? step.detail_en : step.detail_hi}
                        </div>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ol>
            </div>
            {note ? (
              <div className="modal-section">
                <p className="callout callout--warm">{note}</p>
              </div>
            ) : null}
            {submission ? (
              <div className="modal-section">
                <h3>{pick(lang, "आवेदन कैसे जमा होगा", "How submission works")}</h3>
                <p className={`callout ${submission.available ? "" : "callout--warm"}`}>
                  {pick(lang, submission.reason_hi, submission.reason_en)}
                  {submission.available
                    ? ""
                    : ` ${pick(lang, submission.fallback_hi, submission.fallback_en)}`}
                </p>
                <p className="block-note" style={{ marginTop: 6 }}>
                  {pick(lang, submission.label_hi, submission.label_en)}
                  {submission.last_verified
                    ? ` · ${pick(lang, "अंतिम सत्यापन", "last verified")} ${submission.last_verified}`
                    : ""}
                </p>
                {!submission.available ? (
                  <div style={{ marginTop: 10 }}>
                    {packConfirm ? (
                      <div className="callout callout--warm">
                        <strong>
                          {pick(
                            lang,
                            "पैक बनाने से पहले जानकारी जाँच लें",
                            "Check these details before generating the pack",
                          )}
                        </strong>
                        <ul style={{ margin: "6px 0", paddingLeft: 18 }}>
                          <li>
                            {pick(lang, "नाम", "Name")}: {worker?.name || "—"}
                          </li>
                          <li>
                            {pick(lang, "जिला", "District")}: {worker?.district || "—"}
                          </li>
                          <li>
                            {pick(lang, "आयु", "Age")}: {worker?.age ?? "—"}
                          </li>
                          <li>
                            {pick(lang, "श्रमिक कार्ड", "Labour card")}:{" "}
                            {worker?.labour_card_no || "—"}
                          </li>
                        </ul>
                        <p className="block-note">
                          {pick(
                            lang,
                            "पुष्टि करने पर एक डाउनलोड योग्य JSON पैक बनेगा। यह सरकारी आवेदन जमा नहीं करता।",
                            "Confirming generates a downloadable JSON pack. It does not submit a government application.",
                          )}
                        </p>
                        <div className="modal-actions" style={{ marginTop: 8 }}>
                          <button
                            className="btn btn--primary"
                            type="button"
                            disabled={packBusy}
                            onClick={async () => {
                              if (!worker?.id) return;
                              setPackBusy(true);
                              const pack = await preparePack(scheme.id);
                              setPackBusy(false);
                              if (pack) setPackConfirm(false);
                            }}
                          >
                            {packBusy
                              ? pick(lang, "पैक बन रहा है…", "Generating pack…")
                              : pick(lang, "पुष्टि करें और डाउनलोड करें", "Confirm and download")}
                          </button>
                          <button
                            className="btn btn--ghost"
                            type="button"
                            disabled={packBusy}
                            onClick={() => setPackConfirm(false)}
                          >
                            {pick(lang, "रद्द करें", "Cancel")}
                          </button>
                        </div>
                      </div>
                    ) : (
                      <button
                        className="btn btn--primary"
                        type="button"
                        disabled={!worker?.id}
                        onClick={() => setPackConfirm(true)}
                      >
                        {pick(lang, "मैनुअल आवेदन पैक तैयार करें", "Prepare manual application pack")}
                      </button>
                    )}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
          <div>
            <div className="modal-section">
              <h3>{pick(lang, "ज़रूरी दस्तावेज़", "Required documents")}</h3>
              <div>
                {scheme.required_documents.map((doc) => {
                  const live = (worker?.documents || []).find(
                    (item) => item.doc_type === doc.doc_type,
                  );
                  const status = live?.status || "missing";
                  return (
                    <div className="doc-admin" key={doc.doc_type}>
                      <span className={`check-mark check-mark--${status}`}>
                        {status === "available" ? "✓" : status === "missing" ? "•" : "!"}
                      </span>
                      <div className="doc-admin-copy">
                        <strong>
                          {lang === "en" ? doc.name_en : doc.name_hi}
                        </strong>
                        <small>{docLabel(status, lang)}</small>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
            <div className="modal-section">
              <h3>{pick(lang, "स्रोत और पारदर्शिता", "Source & transparency")}</h3>
              <dl className="modal-kv">
                <dt>{pick(lang, "स्रोत", "Source")}</dt>
                <dd>{scheme.source_label || "—"}</dd>
                <dt>{pick(lang, "वेबसाइट", "Website")}</dt>
                <dd>
                  {scheme.source_url ? (
                    <a href={scheme.source_url} target="_blank" rel="noopener noreferrer">
                      {pick(lang, "स्रोत देखें", "view source")}
                    </a>
                  ) : (
                    "—"
                  )}
                </dd>
                <dt>{pick(lang, "आवेदन", "Apply")}</dt>
                <dd>
                  {scheme.official_url ? (
                    <a href={scheme.official_url} target="_blank" rel="noopener noreferrer">
                      {pick(lang, "आधिकारिक पोर्टल", "official portal")}
                    </a>
                  ) : (
                    "—"
                  )}
                </dd>
              </dl>
              <p className="source-note" style={{ marginTop: 8 }}>
                {pick(
                  lang,
                  "यह प्रारंभिक पात्रता जाँच है, अंतिम स्वीकृति नहीं। नियम सार्वजनिक स्रोतों से लिए गए हैं; विभाग से पुष्टि करें।",
                  "This is an initial eligibility check, not final approval. Rules are taken from public sources; confirm with the department.",
                )}
              </p>
            </div>
            <div className="modal-foot">
              <button
                className="btn btn--primary"
                type="button"
                onClick={() =>
                  askAssistant(
                    pick(
                      lang,
                      `${scheme.name_hi} के बारे में और बताइए`,
                      `Tell me more about ${scheme.name_en}`,
                    ),
                  )
                }
              >
                {pick(lang, "सहायक से पूछें", "Ask the assistant")}
              </button>
              {match?.status !== "not_eligible" ? (
                <button
                  className="btn btn--ghost"
                  type="button"
                  onClick={() =>
                    askAssistant(
                      pick(
                        lang,
                        `${scheme.name_hi} के लिए आवेदन शुरू करें`,
                        `Start the application for ${scheme.name_en}`,
                      ),
                    )
                  }
                >
                  {pick(lang, "आवेदन शुरू करें", "Start application")}
                </button>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

function CaseDrawer({ data }) {
  const { lang, staff, closeModal } = useShramik();
  const worker = data.worker;
  const application = data.application;
  const documents = data.documents || [];
  const pending = new Set(
    documents
      .filter((doc) => ["reported", "pending_verification"].includes(doc.status))
      .map((doc) => doc.doc_type),
  );
  const [note, setNote] = useState("");

  return (
    <>
      <div className="modal-head">
        <Avatar name={displayName(worker.name, lang)} />
        <div className="modal-head-copy">
          <h2>{displayName(worker.name, lang) || pick(lang, "बिना नाम", "Unnamed")}</h2>
          <p>
            {displayDistrict(worker.district, lang) || "—"} · {worker.phone || ""} ·{" "}
            {pick(lang, "पिछली सक्रियता", "last active")}:{" "}
            {displayLastActive(worker.last_active_label, lang) || "—"}
          </p>
        </div>
        <button
          className="modal-close"
          type="button"
          onClick={closeModal}
          aria-label={pick(lang, "बंद करें", "Close")}
        >
          <Icon name="close" />
        </button>
      </div>
      <div className="modal-body">
        <div className="drawer-grid">
          <div>
            <section className="drawer-card">
              <h3>
                {pick(lang, "प्रोफ़ाइल", "Profile")}{" "}
                <span className="pill pill--soft">{worker.profile_completion}%</span>
              </h3>
              <div className="drawer-kv">
                <div>
                  <dt>{pick(lang, "उम्र", "Age")}</dt>
                  <dd>{worker.age ?? "—"}</dd>
                </div>
                <div>
                  <dt>{pick(lang, "लिंग", "Gender")}</dt>
                  <dd>
                    {worker.gender
                      ? worker.gender === "female"
                        ? pick(lang, "महिला", "female")
                        : pick(lang, "पुरुष", "male")
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>{pick(lang, "12 माह में काम", "Work in 12 months")}</dt>
                  <dd>{worker.days_worked_12m ?? "—"}</dd>
                </div>
                <div>
                  <dt>{pick(lang, "लेबर कार्ड", "Labour card")}</dt>
                  <dd>
                    {worker.registered_worker == null
                      ? "—"
                      : worker.registered_worker
                        ? worker.registration_active
                          ? pick(lang, "सक्रिय", "active")
                          : pick(lang, "नवीनीकरण बाकी", "renewal due")
                        : pick(lang, "नहीं", "no")}
                  </dd>
                </div>
                <div>
                  <dt>{pick(lang, "बच्चे", "Children")}</dt>
                  <dd>{(worker.children || []).length || "—"}</dd>
                </div>
                <div>
                  <dt>{pick(lang, "स्रोत", "Source")}</dt>
                  <dd>{sourceLabel(worker.source, lang)}</dd>
                </div>
              </div>
              <p className="tracker-note">{worker.memory_summary || ""}</p>
            </section>

            <section className="drawer-card">
              <h3>{pick(lang, "योजना पात्रता", "Scheme eligibility")}</h3>
              {(worker.eligibility || []).map((item) => (
                <div className="doc-admin" key={item.scheme_id}>
                  <div className="doc-admin-copy" style={{ flex: 1 }}>
                    <strong style={{ fontWeight: 600 }}>
                      {lang === "en" ? item.name_en : item.name_hi}
                    </strong>
                    <div style={{ marginTop: 4 }}>
                      <Progress percent={item.percent} status={item.status} />
                    </div>
                  </div>
                  <Pill tone={statusClass(item.status)} style={{ fontSize: 9 }}>
                    {item.percent}%
                  </Pill>
                </div>
              ))}
            </section>

            <section className="drawer-card">
              <h3>
                {pick(lang, "आवेदन", "Application")}{" "}
                {application ? (
                  <Pill tone={statusClass(application.status)}>
                    {appLabel(application.status, lang)}
                  </Pill>
                ) : null}
              </h3>
              {application ? (
                <>
                  <p style={{ fontSize: 11, color: "var(--muted)", marginBottom: 8 }}>
                    {lang === "en"
                      ? application.scheme_name_en
                      : application.scheme_name_hi}{" "}
                    · {application.documents_received}/{application.documents_total}{" "}
                    {pick(lang, "दस्तावेज़", "documents")}
                  </p>
                  <div className="rail-mini-steps">
                    {(application.steps || []).map((step, index) => {
                      const mark =
                        step.status === "done" ? "✓" : step.status === "current" ? "●" : "·";
                      return (
                        <div
                          className={`rail-mini-step rail-mini-step--${step.status}`}
                          key={`${step.key || index}-${index}`}
                        >
                          <span className="step-dot">{mark}</span>
                          <span>
                            {lang === "en" ? step.title_en : step.title_hi}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                  <button
                    className="btn btn--soft"
                    style={{ width: "100%", marginTop: 10 }}
                    type="button"
                    onClick={() => staff.advance(application.scheme_id)}
                  >
                    {pick(lang, "अगला कदम पूरा करें", "Complete next step")}
                  </button>
                </>
              ) : (
                <p className="rail-empty-state">
                  {pick(lang, "कोई खुला आवेदन नहीं।", "No open application.")}
                </p>
              )}
            </section>

            <section className="drawer-card">
              <h3>{pick(lang, "केस नोट्स", "Case notes")}</h3>
              <div className="note-list">
                {(data.notes || []).length ? (
                  data.notes.map((item, index) => (
                    <div className="note-item" key={`${item.created_at || "note"}-${index}`}>
                      <p>{item.note}</p>
                      <small>
                        {item.author} · {item.created_at || ""}
                      </small>
                    </div>
                  ))
                ) : (
                  <p className="rail-empty-state">
                    {pick(lang, "अभी कोई नोट नहीं।", "No notes yet.")}
                  </p>
                )}
              </div>
              <form
                className="note-form"
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (!note.trim()) return;
                  await staff.addNote(note);
                  setNote("");
                }}
              >
                <textarea
                  name="note"
                  placeholder={pick(
                    lang,
                    "नोट जोड़ें… जैसे: स्कूल प्रमाण पत्र का इंतज़ार",
                    "Add a note… e.g. waiting for school certificate",
                  )}
                  required
                  maxLength={2000}
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                />
                <button className="btn btn--primary btn--sm" type="submit">
                  {pick(lang, "नोट सहेजें", "Save note")}
                </button>
              </form>
            </section>
          </div>

          <div>
            <section className="drawer-card">
              <h3>
                {pick(lang, "दस्तावेज़ और सत्यापन", "Documents & verification")}{" "}
                <Pill tone={pending.size ? "warn" : "good"}>
                  {pending.size} {pick(lang, "जाँच बाकी", "to verify")}
                </Pill>
              </h3>
              <div className="doc-admin-list">
                {documents.map((doc) => {
                  const canVerify = ["reported", "pending_verification"].includes(doc.status);
                  const canReject = ["available", "reported", "pending_verification"].includes(
                    doc.status,
                  );
                  return (
                    <div className="doc-admin" key={doc.doc_type}>
                      <span className={`check-mark check-mark--${doc.status}`}>
                        {doc.status === "available" ? "✓" : doc.status === "missing" ? "•" : "!"}
                      </span>
                      <div className="doc-admin-copy">
                        <strong>{lang === "en" ? doc.name_en : doc.name_hi}</strong>
                        <small>
                          {lang === "en" ? doc.status_en : doc.status_hi}
                          {doc.file_name ? ` · ${doc.file_name}` : ""}
                        </small>
                      </div>
                      <div className="doc-admin-actions">
                        {canVerify ? (
                          <button
                            className="btn btn--soft"
                            type="button"
                            onClick={() => staff.verifyDocument(doc.doc_type)}
                          >
                            {pick(lang, "सत्यापित", "Verify")}
                          </button>
                        ) : null}
                        {canReject ? (
                          <button
                            className="btn btn--danger"
                            type="button"
                            onClick={() => staff.rejectDocument(doc.doc_type)}
                          >
                            {pick(lang, "अस्वीकार", "Reject")}
                          </button>
                        ) : null}
                        {doc.status === "missing" ? (
                          <span className="block-note">
                            {pick(lang, "अभी नहीं मिला", "not received")}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
              <p className="tracker-note">
                {pick(
                  lang,
                  "केवल सत्यापित दस्तावेज़ “उपलब्ध” बनते हैं। अस्वीकार करने पर श्रमिक को दोबारा अपलोड करना होगा।",
                  "Only verified documents become “available”. Rejection asks the worker to upload again.",
                )}
              </p>
            </section>

            <section className="drawer-card">
              <h3>
                {pick(lang, "बातचीत का अंश", "Conversation transcript")}{" "}
                <span className="block-note">{(data.messages || []).length}</span>
              </h3>
              <div className="transcript">
                {(data.messages || []).length ? (
                  data.messages.map((message, index) => (
                    <div
                      className={`transcript-msg transcript-msg--${message.role}`}
                      key={`${message.id || index}-${index}`}
                    >
                      {String(message.content || "")
                        .split("\n")
                        .map((line, lineIndex) => (
                          <span key={lineIndex}>
                            {lineIndex > 0 ? <br /> : null}
                            {line}
                          </span>
                        ))}
                      <small>
                        {message.role === "user"
                          ? pick(lang, "श्रमिक", "worker")
                          : "AI"}{" "}
                        · {timeLabel(message.created_at, lang)}
                      </small>
                    </div>
                  ))
                ) : (
                  <p className="rail-empty-state">
                    {pick(lang, "कोई संदेश नहीं।", "No messages.")}
                  </p>
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </>
  );
}

export default function Modals() {
  const { modal, closeModal } = useShramik();
  const rootRef = useRef(null);

  useEffect(() => {
    if (!modal) return undefined;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusable = rootRef.current?.querySelector(
      "button, a, input, textarea, select",
    );
    if (focusable) focusable.focus({ preventScroll: true });
    return () => {
      document.body.style.overflow = previous;
    };
  }, [modal]);

  if (!modal) return null;

  const wide = modal.type === "case";

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) closeModal();
      }}
    >
      <div
        className={`modal${wide ? " case-drawer" : " scheme-modal"}`}
        role="dialog"
        aria-modal="true"
        ref={rootRef}
      >
        {modal.type === "scheme" ? (
          <SchemeModal scheme={modal.scheme} />
        ) : (
          <CaseDrawer data={modal.data} />
        )}
      </div>
    </div>
  );
}

export function Toasts() {
  const { toasts } = useShramik();
  return (
    <div className="toast-root" aria-live="polite">
      {toasts.map((toast) => (
        <div className={`toast${toast.kind ? ` toast--${toast.kind}` : ""}`} key={toast.id}>
          {toast.message}
        </div>
      ))}
    </div>
  );
}
