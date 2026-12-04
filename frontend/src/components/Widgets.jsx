import { initials, ringColor, stripPrefix } from "../lib.js";

export function Avatar({ name, small = false, saffron = false, className = "" }) {
  const classes = [
    "avatar",
    small ? "avatar--sm" : "",
    saffron ? "avatar--saffron" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return <span className={classes}>{initials(name)}</span>;
}

export function MeterRing({ percent = 0, status = "needs_info", large = false }) {
  const value = Math.max(0, Math.min(100, Number(percent) || 0));
  return (
    <span
      className={`meter-ring${large ? " meter-ring--lg" : ""}`}
      style={{ "--p": value, "--ring": ringColor(status) }}
    >
      <span>{value}%</span>
    </span>
  );
}

export function Progress({ percent = 0, status = "" }) {
  const value = Math.max(0, Math.min(100, Number(percent) || 0));
  const tone =
    status === "not_eligible"
      ? " progress--bad"
      : status === "needs_info"
        ? " progress--warn"
        : "";
  return (
    <div className={`progress${tone}`}>
      <i style={{ width: `${value}%` }} />
    </div>
  );
}

export function Pill({ tone = "soft", children, className = "", style }) {
  return (
    <span
      className={`pill pill--${tone}${className ? ` ${className}` : ""}`}
      style={style}
    >
      {children}
    </span>
  );
}

export function CriterionRow({ criterion, lang, value = "" }) {
  const status = criterion.status || "unknown";
  const mark = status === "met" ? "✓" : status === "unmet" ? "✕" : "?";
  const label = lang === "en" ? criterion.label_en : criterion.label_hi;
  const detail = lang === "en" ? criterion.detail_en : criterion.detail_hi;
  return (
    <div className={`criterion criterion--${status}`}>
      <span className="criterion-icon" aria-hidden="true">{mark}</span>
      <span className="criterion-label">{label}</span>
      <span className="criterion-value">{value}</span>
      {status !== "met" && detail ? (
        <span className="criterion-detail">{stripPrefix(detail)}</span>
      ) : null}
    </div>
  );
}
