import { Icon } from "../icons.jsx";
import { categoryLabel, pick } from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";
import { MeterRing, Progress } from "./Widgets.jsx";

export default function Schemes() {
  const {
    lang,
    schemes,
    schemesLoading,
    schemesError,
    schemeFilter,
    setSchemeFilter,
    openScheme,
    askAssistant,
  } = useShramik();

  const categories = [
    "all",
    ...new Set((schemes || []).map((scheme) => scheme.category).filter(Boolean)),
  ];

  const filtered = (schemes || [])
    .filter(
      (scheme) => schemeFilter === "all" || scheme.category === schemeFilter,
    )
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

  const stamp = schemes?.[0]?.last_verified;

  return (
    <div className="page-shell">
      <header className="page-head">
        <div>
          <p className="eyebrow">{pick(lang, "योजना पुस्तकालय", "Scheme library")}</p>
          <h1>
            {pick(lang, "छह सत्यापित UPBOCW योजनाएँ", "Six verified UPBOCW schemes")}
          </h1>
          <p className="page-lead">
            {pick(
              lang,
              "हर योजना के नियम JSON में संस्करणबद्ध हैं। नीचे की जाँच आपकी प्रोफ़ाइल से जोड़कर दिखाई गई है।",
              "Each scheme's rules are versioned in JSON. The checks below are joined to your profile.",
            )}
          </p>
        </div>
        <div className="page-head-meta">
          <span className="pill pill--soft">
            {stamp
              ? `${pick(lang, "अंतिम सत्यापन", "last verified")} ${stamp}`
              : "v1.0 · 04 दिसंबर 2026"}
          </span>
          <button
            className="btn btn--ghost"
            type="button"
            onClick={() => askAssistant(pick(lang, "मेरी योजनाएँ", "My schemes"))}
          >
            {pick(lang, "सहायक से पूछें", "Ask the assistant")}
          </button>
        </div>
      </header>

      <div className="filter-row" role="group" aria-label={pick(lang, "श्रेणी फ़िल्टर", "Category filters")}>
        {categories.map((category) => (
          <button
            key={category}
            type="button"
            className={`filter-chip${schemeFilter === category ? " is-active" : ""}`}
            onClick={() => setSchemeFilter(category)}
          >
            {category === "all"
              ? pick(lang, "सभी योजनाएँ", "All schemes")
              : categoryLabel(category, lang)}
          </button>
        ))}
      </div>

      {schemesLoading && !schemes ? (
        <div className="loading-card">
          {pick(lang, "योजनाएँ लोड हो रही हैं…", "Loading schemes…")}
        </div>
      ) : null}

      {schemesError ? <div className="loading-card">{schemesError}</div> : null}

      <div className="scheme-grid" aria-live="polite">
        {filtered.map((scheme) => {
          const match = scheme.match;
          const status = match?.status;
          const percent = match?.percent ?? 0;
          const name = lang === "en" ? scheme.name_en : scheme.name_hi;
          const short = lang === "en" ? scheme.short_en : scheme.short_hi;
          const benefit = lang === "en" ? scheme.benefit_en : scheme.benefit_hi;
          return (
            <article className="scheme-card" key={scheme.id}>
              <div className="scheme-card-top">
                <span className="scheme-icon">
                  <Icon name={scheme.icon || "doc"} />
                </span>
                <div className="scheme-card-head-copy">
                  <h3>{name}</h3>
                  <p>
                    {categoryLabel(scheme.category, lang)} ·{" "}
                    {pick(lang, "संस्करण", "version")} {scheme.version || "1.0"}
                  </p>
                </div>
                {match ? (
                  <MeterRing percent={percent} status={status} />
                ) : null}
              </div>
              <p className="scheme-card-benefit">{short || benefit}</p>
              {match ? (
                <div className="scheme-match">
                  <div className="scheme-match-top">
                    <strong>
                      {lang === "en" ? match.status_en : match.status_hi}
                    </strong>
                    <span>
                      {match.met}/{match.total} {pick(lang, "शर्तें", "conditions")}
                    </span>
                  </div>
                  <Progress percent={percent} status={status} />
                </div>
              ) : null}
              <div className="scheme-card-foot">
                <span className="scheme-docs">
                  <Icon name="doc" /> {scheme.required_documents.length}{" "}
                  {pick(lang, "दस्तावेज़", "documents")}
                </span>
                <button
                  className="btn btn--soft btn--sm"
                  type="button"
                  onClick={() => openScheme(scheme.id)}
                >
                  {pick(lang, "विवरण देखें", "View details")}
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <div className="callout callout--warm">
        <strong>{pick(lang, "ज़रूरी बात:", "Important:")}</strong>{" "}
        {pick(
          lang,
          "यह शुरुआती पात्रता जाँच है। अंतिम स्वीकृति विभाग की सत्यापन प्रक्रिया पर निर्भर करती है। श्रमिक साथी स्वयं कोई सरकारी आवेदन जमा नहीं करता।",
          "This is an initial eligibility check. Final approval depends on the department's verification. Shramik Saathi does not submit any government application itself.",
        )}
      </div>
    </div>
  );
}
