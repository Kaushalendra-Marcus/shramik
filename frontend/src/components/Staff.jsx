import { useState } from "react";
import { Icon } from "../icons.jsx";
import {
  appLabel,
  displayDistrict,
  displayLastActive,
  displayName,
  pick,
  statusClass,
} from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";
import { Avatar, Pill, Progress } from "./Widgets.jsx";

function StaffLogin() {
  const { lang, staff } = useShramik();
  const [key, setKey] = useState("");

  return (
    <div className="staff-login">
      <div className="staff-login-art" aria-hidden="true">
        <span>✓</span>
        <span>✓</span>
        <span>?</span>
      </div>
      <div>
        <h2>{pick(lang, "स्टाफ़ डेमो में प्रवेश", "Staff demo sign-in")}</h2>
        <p>
          {pick(lang, "डेमो स्टाफ़ कुंजी:", "Demo staff key:")}{" "}
          <code>demo-staff</code>
        </p>
        <form
          className="inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            staff.login(key);
          }}
        >
          <label className="sr-only" htmlFor="staffKeyInput">
            {pick(lang, "स्टाफ़ कुंजी", "Staff key")}
          </label>
          <input
            id="staffKeyInput"
            type="password"
            placeholder={pick(lang, "स्टाफ़ कुंजी", "Staff key")}
            autoComplete="current-password"
            value={key}
            onChange={(event) => setKey(event.target.value)}
          />
          <button className="btn btn--primary" type="submit" disabled={staff.loading}>
            {pick(lang, "प्रवेश करें", "Sign in")}
          </button>
        </form>
        <p className="form-error" role="alert">
          {staff.error}
        </p>
      </div>
    </div>
  );
}

function StaffStats({ overview, lang }) {
  if (!overview) return null;
  const cards = [
    [
      pick(lang, "कुल श्रमिक", "Workers"),
      overview.workers,
      pick(lang, "पंजीकृत डेमो प्रोफ़ाइल", "demo profiles"),
      true,
    ],
    [
      pick(lang, "खुले आवेदन", "Open applications"),
      overview.open_applications,
      pick(lang, "सभी योजनाएँ", "all schemes"),
      false,
    ],
    [
      pick(lang, "जाँच बाकी दस्तावेज़", "Docs to verify"),
      overview.pending_verification,
      pick(lang, "स्वयं-घोषित", "self-reported"),
      false,
    ],
    [
      pick(lang, "पात्र श्रमिक", "Eligible workers"),
      overview.eligible_workers,
      pick(lang, "कम से कम एक योजना", "at least one scheme"),
      false,
    ],
    [
      pick(lang, "सक्रिय कार्ड", "Active cards"),
      overview.registered_workers,
      pick(lang, "UPBOCW पंजीकरण", "UPBOCW registration"),
      false,
    ],
  ];
  return (
    <div className="stat-grid">
      {cards.map(([label, value, sub, accent]) => (
        <article
          className={`stat-card${accent ? " stat-card--accent" : ""}`}
          key={label}
        >
          <div className="stat-label">{label}</div>
          <div className="stat-value">{value}</div>
          <div className="stat-sub">{sub}</div>
        </article>
      ))}
    </div>
  );
}

export default function Staff() {
  const { lang, staff, openCase } = useShramik();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const visibleCases = staff.cases || [];
  const filteredCases = visibleCases.filter((item) => {
    const haystack = [
      item.name,
      displayName(item.name, lang),
      item.district,
      displayDistrict(item.district, lang),
      item.phone,
      item.top_scheme?.name_hi,
      item.top_scheme?.name_en,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (query && !haystack.includes(query.toLowerCase())) return false;
    if (statusFilter !== "all") {
      if (!item.application || item.application.status !== statusFilter) return false;
    }
    return true;
  });

  return (
    <div className="page-shell">
      <header className="page-head">
        <div>
          <p className="eyebrow">{pick(lang, "स्टाफ़ केसवर्क", "Staff casework")}</p>
          <h1>{pick(lang, "सत्यापन और सहायता डेस्क", "Verification and support desk")}</h1>
          <p className="page-lead">
            {pick(
              lang,
              "श्रमिक द्वारा भेजे गए दस्तावेज़ों की जाँच करें, आवेदन आगे बढ़ाएँ और केस नोट्स रखें।",
              "Verify documents workers send, move applications forward, and keep case notes.",
            )}
          </p>
        </div>
        {staff.authorized ? (
          <div className="page-head-meta">
            <span className="pill pill--good">
              {pick(lang, "स्टाफ़ सत्र सक्रिय", "Staff session active")}
            </span>
            <button className="btn btn--ghost" type="button" onClick={staff.logout}>
              {pick(lang, "लॉग आउट", "Log out")}
            </button>
          </div>
        ) : null}
      </header>

      {!staff.authorized ? <StaffLogin /> : null}

      {staff.authorized ? (
        <div>
          <StaffStats overview={staff.overview} lang={lang} />
          <div className="panel panel--table">
            <div className="table-toolbar">
              <div className="search-box">
                <Icon name="search" />
                <input
                  type="search"
                  placeholder={pick(lang, "नाम, जिला या फ़ोन खोजें", "Search name, district or phone")}
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
              </div>
              <select
                aria-label={pick(lang, "आवेदन स्थिति फ़िल्टर", "Application status filter")}
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="all">{pick(lang, "सभी केस", "All cases")}</option>
                <option value="documents_pending">{pick(lang, "दस्तावेज़ बाकी", "Documents pending")}</option>
                <option value="ready_to_apply">{pick(lang, "आवेदन के लिए तैयार", "Ready to apply")}</option>
                <option value="submitted">{pick(lang, "जमा", "Submitted")}</option>
                <option value="approved">{pick(lang, "स्वीकृत", "Approved")}</option>
              </select>
              <button
                className="btn btn--ghost"
                type="button"
                onClick={staff.refresh}
                disabled={staff.loading}
              >
                {pick(lang, "रीफ़्रेश", "Refresh")}
              </button>
            </div>
            <div className="table-wrap">
              <table className="cases-table">
                <thead>
                  <tr>
                    <th>{pick(lang, "श्रमिक", "Worker")}</th>
                    <th>{pick(lang, "स्थान", "Location")}</th>
                    <th>{pick(lang, "शीर्ष योजना", "Top scheme")}</th>
                    <th>{pick(lang, "आवेदन", "Application")}</th>
                    <th>{pick(lang, "दस्तावेज़", "Documents")}</th>
                    <th>{pick(lang, "अंतिम सक्रियता", "Last active")}</th>
                    <th>
                      <span className="sr-only">{pick(lang, "कार्रवाई", "Action")}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filteredCases.map((item) => (
                    <StaffRow
                      key={item.id}
                      item={item}
                      lang={lang}
                      openCase={openCase}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            {!filteredCases.length ? (
              <p className="empty-state">
                {pick(lang, "इस फ़िल्टर पर कोई केस नहीं मिला।", "No cases match this filter.")}
              </p>
            ) : null}
          </div>
          <p className="table-note">
            {pick(
              lang,
              "स्वयं-घोषित दस्तावेज़ “जाँच बाकी” दिखते हैं। सत्यापन के बाद ही वे “उपलब्ध” बनते हैं।",
              "Self-reported documents show as “verification pending”. They become “available” only after verification.",
            )}
          </p>
        </div>
      ) : null}
    </div>
  );
}

function StaffRow({ item, lang, openCase }) {
  const app = item.application;
  const top = item.top_scheme;
  const pending = item.missing_documents?.length || 0;
  return (
    <tr
      tabIndex={0}
      onClick={() => openCase(item.id)}
      onKeyDown={(event) => {
        if (event.key === "Enter") openCase(item.id);
      }}
    >
      <td>
        <div className="case-person">
          <Avatar
            name={displayName(item.name, lang)}
            small
            saffron={!item.registered_worker}
          />
          <span className="case-person-copy">
            <strong>
              {displayName(item.name, lang) || pick(lang, "बिना नाम", "Unnamed")}
            </strong>
            <small>{item.phone || ""}</small>
          </span>
        </div>
      </td>
      <td>{displayDistrict(item.district, lang) || "—"}</td>
      <td>
        <div className="case-scheme">
          <div className="case-scheme-name">
            {top ? (lang === "en" ? top.name_en : top.name_hi) : "—"}
          </div>
          {top ? (
            <div className="case-progress">
              <Progress percent={top.percent} status={top.status} />
              <span>{top.percent}%</span>
            </div>
          ) : null}
        </div>
      </td>
      <td>
        {app ? (
          <Pill tone={statusClass(app.status)}>{appLabel(app.status, lang)}</Pill>
        ) : (
          <span className="block-note">{pick(lang, "कोई नहीं", "none")}</span>
        )}
      </td>
      <td className="case-docs">
        {pending ? (
          <>
            <strong>{pending}</strong> {pick(lang, "बाकी", "pending")}
          </>
        ) : (
          <span style={{ color: "var(--green-700)" }}>
            {pick(lang, "पूरे", "complete")}
          </span>
        )}
        {item.documents_pending_verification ? (
          <>
            <br />
            <small>
              {item.documents_pending_verification}{" "}
              {pick(lang, "जाँच बाकी", "to verify")}
            </small>
          </>
        ) : null}
      </td>
      <td style={{ whiteSpace: "nowrap", color: "var(--muted)" }}>
        {displayLastActive(item.last_active_label, lang) || ""}
      </td>
      <td>
        <button
          className="case-open"
          type="button"
          aria-label={pick(lang, "केस खोलें", "Open case")}
          onClick={(event) => {
            event.stopPropagation();
            openCase(item.id);
          }}
        >
          <Icon name="arrow" />
        </button>
      </td>
    </tr>
  );
}
