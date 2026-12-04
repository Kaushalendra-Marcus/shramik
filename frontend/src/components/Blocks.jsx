import { Icon } from "../icons.jsx";
import { docLabel, pick, statusClass } from "../lib.js";
import { CriterionRow, MeterRing, Pill } from "./Widgets.jsx";

function SchemeCards({ block, lang, worker, openScheme }) {
  const cards = (block.schemes || []).map((scheme) => {
    const live =
      (worker?.eligibility || []).find((item) => item.scheme_id === scheme.scheme_id) ||
      scheme;
    const status = live.status || scheme.status;
    const percent = Number(live.percent) || 0;
    const name = lang === "en" ? scheme.name_en : scheme.name_hi;
    const short = lang === "en" ? scheme.short_en : scheme.short_hi;
    return (
      <button
        className="scheme-mini"
        type="button"
        key={scheme.scheme_id}
        onClick={() => openScheme(scheme.scheme_id)}
      >
        <div className="scheme-mini-top">
          <h5>{name}</h5>
          <MeterRing percent={percent} status={status} />
        </div>
        <p>{short || scheme.benefit_hi || ""}</p>
        <div className="scheme-mini-foot">
          <Pill tone={statusClass(status)}>
            {lang === "en" ? live.status_en : live.status_hi}
          </Pill>
          <span className="block-note">{pick(lang, "विवरण", "details")} →</span>
        </div>
      </button>
    );
  });

  return (
    <section className="block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="chat" />{" "}
          {block.title || pick(lang, "आपके लिए संभावित योजनाएँ", "Possible schemes")}
        </div>
        <span className="block-note">{pick(lang, "नियम-आधारित", "rule-based")}</span>
      </div>
      <div className="scheme-carousel">{cards}</div>
    </section>
  );
}

function EligibilityDetail({ block, lang, worker }) {
  const live = (worker?.eligibility || []).find(
    (item) => item.scheme_id === block.scheme_id,
  );
  const percent = live ? live.percent : block.percent;
  const status = live ? live.status : block.status;
  const statusText =
    lang === "en"
      ? live
        ? live.status_en
        : block.status_en
      : live
        ? live.status_hi
        : block.status_hi;

  return (
    <section className="block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="shield" /> {pick(lang, "पात्रता का हिसाब", "Eligibility breakdown")}
        </div>
        <Pill tone={statusClass(status)}>{statusText}</Pill>
      </div>
      <div className="block-body">
        <div className="elig-summary">
          <MeterRing percent={percent} status={status} large />
          <div className="elig-summary-copy">
            <h4>{lang === "en" ? block.name_en : block.name_hi}</h4>
            <p>
              {block.met}/{block.total} {pick(lang, "शर्तें पूरी", "conditions met")} ·{" "}
              {block.unknown} {pick(lang, "जानकारी बाकी", "unknown")}
            </p>
            <div className="elig-legend">
              <span>
                <i className="dot dot--met" />
                {pick(lang, "पूरी", "met")}
              </span>
              <span>
                <i className="dot dot--unmet" />
                {pick(lang, "पूरी नहीं", "not met")}
              </span>
              <span>
                <i className="dot dot--unknown" />
                {pick(lang, "जानकारी बाकी", "unknown")}
              </span>
            </div>
          </div>
        </div>
        <div className="criteria-list">
          {(block.criteria || []).map((criterion, index) => (
            <CriterionRow
              key={`${criterion.id || criterion.field || index}-${index}`}
              criterion={criterion}
              lang={lang}
              value={
                criterion.display_value && criterion.status === "met"
                  ? criterion.display_value
                  : ""
              }
            />
          ))}
        </div>
      </div>
    </section>
  );
}

function Checklist({ block, lang, worker, markDocument, requestUpload }) {
  const items = (block.items || []).map((item, index) => {
    const live = (worker?.documents || []).find(
      (doc) => doc.doc_type === item.doc_type,
    );
    const status = live?.status || item.status;
    const name = lang === "en" ? item.name_en : item.name_hi;
    const where = lang === "en" ? item.where_en : item.where_hi;
    const fallback = lang === "en" ? item.fallback_en : item.fallback_hi;
    const statusText = docLabel(status, lang);
    const mark = status === "available" ? "✓" : status === "missing" ? "•" : "!";
    const canAct = status === "missing" || status === "pending_verification";
    return (
      <div className="check-item" key={`${item.doc_type}-${index}`}>
        <div className="check-row">
          <span className={`check-mark check-mark--${status}`} aria-hidden="true">
            {mark}
          </span>
          <div className="check-copy">
            <div className="check-name">{name}</div>
            <div className="check-status">
              {statusText}
              {live?.file_name ? ` · ${live.file_name}` : ""}
            </div>
            {canAct ? (
              <div className="check-actions">
                <button
                  className="btn btn--soft"
                  type="button"
                  onClick={() => markDocument(item.doc_type, "reported")}
                >
                  {pick(lang, "मिल गया", "I have it")}
                </button>
                <button
                  className="btn btn--ghost"
                  type="button"
                  onClick={() => requestUpload(item.doc_type)}
                >
                  {pick(lang, "फोटो भेजें", "Upload photo")}
                </button>
              </div>
            ) : null}
          </div>
          <Pill tone={statusClass(status)}>{statusText}</Pill>
        </div>
        {where ? (
          <details className="check-where">
            <summary>{pick(lang, "कहाँ से मिलेगा?", "Where do I get it?")}</summary>
            <p>{where}</p>
            {fallback ? (
              <p className="fallback">
                {pick(lang, "विकल्प", "Fallback")}: {fallback}
              </p>
            ) : null}
          </details>
        ) : null}
      </div>
    );
  });

  return (
    <section className="block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="doc" /> {pick(lang, "दस्तावेज़ सूची", "Document checklist")}
        </div>
        <span className="block-note">
          {block.received}/{block.total_required} {pick(lang, "मिले", "received")}
        </span>
      </div>
      <div className="block-body">
        <div className="checklist">{items}</div>
      </div>
    </section>
  );
}

function Tracker({ block, lang, worker }) {
  const live = worker?.open_application;
  const application =
    live && live.scheme_id === block.scheme_id ? live : block;
  const steps = (application.steps || []).map((step, index) => {
    const status = step.status || "pending";
    const mark = status === "done" ? "✓" : status === "current" ? "●" : index + 1;
    return (
      <li className={`step step--${status}`} key={`${step.key || index}-${index}`}>
        <span className="step-dot" aria-hidden="true">
          {mark}
        </span>
        <div>
          <div className="step-title">
            {lang === "en" ? step.title_en : step.title_hi}
          </div>
          {(lang === "en" ? step.detail_en : step.detail_hi) ? (
            <div className="step-detail">
              {lang === "en" ? step.detail_en : step.detail_hi}
            </div>
          ) : null}
        </div>
      </li>
    );
  });
  const name = lang === "en" ? application.scheme_name_en : application.scheme_name_hi;
  const status = application.status;
  const received = application.documents_received || 0;
  const total = application.documents_total || 0;
  const percent = Math.round((received / Math.max(1, total)) * 100);

  return (
    <section className="block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="arrow" /> {pick(lang, "आवेदन की यात्रा", "Application journey")}
        </div>
        <Pill tone={statusClass(status)}>
          {lang === "en" ? application.status_en : application.status_hi}
        </Pill>
      </div>
      <div className="block-body">
        <div className="tracker-head">
          <div>
            <h4>{name}</h4>
            <p>
              {received}/{total} {pick(lang, "दस्तावेज़ मिले", "documents received")}
            </p>
          </div>
        </div>
        <div
          className={`progress ${
            application.missing_documents?.length ? "progress--warn" : ""
          }`}
        >
          <i style={{ width: `${percent}%` }} />
        </div>
        <ol className="stepper" style={{ marginTop: 12 }}>
          {steps}
        </ol>
        {application.note_hi && lang === "hi" ? (
          <p className="tracker-note">{application.note_hi}</p>
        ) : null}
        {application.note_en && lang === "en" ? (
          <p className="tracker-note">{application.note_en}</p>
        ) : null}
      </div>
    </section>
  );
}

function RegistrationGuide({ block, lang }) {
  return (
    <section className="block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="user" />{" "}
          {block.title || pick(lang, "लेबर कार्ड", "Labour card")}
        </div>
      </div>
      <div className="block-body">
        <ol className="guide-steps">
          {(block.steps || []).map((step, index) => (
            <li key={index}>{step}</li>
          ))}
        </ol>
        <div className="guide-docs">
          {(block.documents || []).map((doc, index) => (
            <span
              key={`${doc.doc_type}-${index}`}
              title={lang === "en" ? doc.where_en : doc.where_hi}
            >
              {lang === "en" ? doc.name_en : doc.name_hi}
            </span>
          ))}
        </div>
        {block.note ? <p className="tracker-note">{block.note}</p> : null}
        {block.link ? (
          <p className="tracker-note">
            <a href={block.link} target="_blank" rel="noopener noreferrer">
              {block.link}
            </a>
          </p>
        ) : null}
      </div>
    </section>
  );
}

function MemoryRecap({ block, lang }) {
  const chips = [
    ...(block.received || []).map((item) => `✔ ${item}`),
    ...(block.missing || []).map((item) => `✘ ${item}`),
  ];
  return (
    <section className="block memory-block">
      <div className="block-head">
        <div className="block-title">
          <Icon name="note" />{" "}
          {block.title || pick(lang, "पिछली बातचीत से याद है", "Remembered from last time")}
        </div>
        <span className="block-note">
          {block.days_away} {pick(lang, "दिन बाद", "days later")}
        </span>
      </div>
      <div className="block-body">
        <p className="memory-summary">{block.summary}</p>
        <div className="memory-chips">
          {chips.map((chip, index) => (
            <span key={index}>{chip}</span>
          ))}
        </div>
      </div>
    </section>
  );
}

export default function MessageBlock({ block, lang, worker, openScheme, markDocument, requestUpload }) {
  const shared = { block, lang, worker };
  switch (block.type) {
    case "scheme_cards":
      return <SchemeCards {...shared} openScheme={openScheme} />;
    case "eligibility_detail":
      return <EligibilityDetail {...shared} />;
    case "document_checklist":
      return (
        <Checklist
          {...shared}
          markDocument={markDocument}
          requestUpload={requestUpload}
        />
      );
    case "application_tracker":
      return <Tracker {...shared} />;
    case "registration_guide":
      return <RegistrationGuide {...shared} />;
    case "memory_recap":
      return <MemoryRecap {...shared} />;
    default:
      return null;
  }
}
