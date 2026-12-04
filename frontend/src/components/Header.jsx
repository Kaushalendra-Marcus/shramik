import { useEffect, useRef, useState } from "react";
import { Icon } from "../icons.jsx";
import {
  displayDistrict,
  displayLastActive,
  displayName,
  displayTag,
  districtLabel,
  pick,
  workerLabel,
} from "../lib.js";
import { useShramik } from "../ShramikContext.jsx";
import { Avatar } from "./Widgets.jsx";

const NAV = [
  { view: "chat", icon: "chat", hi: "सहायक", en: "Assistant" },
  { view: "schemes", icon: "book", hi: "योजनाएँ", en: "Schemes" },
  { view: "staff", icon: "users", hi: "स्टाफ़", en: "Staff" },
  { view: "about", icon: "info", hi: "जानकारी", en: "About" },
];

export default function Header() {
  const {
    view,
    switchView,
    lang,
    toggleLanguage,
    worker,
    demoWorkers,
    switchWorker,
    createNewWorker,
    resetDemo,
  } = useShramik();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const closeOnOutside = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) setMenuOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", closeOnOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", closeOnOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuOpen]);

  const name = workerLabel(worker, lang);
  const meta = worker
    ? [
        districtLabel(worker, lang),
        worker.returning
          ? pick(lang, "लौटते श्रमिक", "returning")
          : `${worker.profile_completion}% ${pick(lang, "प्रोफ़ाइल", "profile")}`,
      ]
        .filter(Boolean)
        .join(" · ")
    : pick(lang, "प्रोफ़ाइल लोड हो रही है…", "Loading profile…");

  return (
    <header className="app-header">
      <button
        className="brand"
        type="button"
        onClick={() => switchView("chat")}
        aria-label="श्रमिक साथी AI होम"
      >
        <span className="brand-mark" aria-hidden="true">श</span>
        <span className="brand-copy">
          <span className="brand-name">श्रमिक साथी <em>AI</em></span>
          <span className="brand-tag">आपका AI कल्याण सहायक</span>
        </span>
      </button>

      <nav className="main-nav" aria-label="मुख्य नेविगेशन">
        {NAV.map((item) => (
          <button
            key={item.view}
            className={`nav-btn${view === item.view ? " is-active" : ""}`}
            type="button"
            onClick={() => switchView(item.view)}
            aria-current={view === item.view ? "page" : undefined}
          >
            <Icon name={item.icon} />
            <span>{pick(lang, item.hi, item.en)}</span>
          </button>
        ))}
      </nav>

      <div className="header-actions" ref={menuRef}>
        <button
          className="icon-btn lang-btn"
          type="button"
          onClick={toggleLanguage}
          aria-label={pick(lang, "भाषा बदलें", "Switch language")}
          title={lang === "hi" ? "Switch to English" : "हिंदी में बदलें"}
        >
          <span>{lang === "hi" ? "EN" : "हिं"}</span>
        </button>

        <button
          className="worker-chip"
          type="button"
          aria-haspopup="true"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Avatar name={name} small />
          <span className="worker-chip-copy">
            <strong>{name}</strong>
            <small>{meta}</small>
          </span>
          <Icon name="chevron" />
        </button>

        {menuOpen ? (
          <div className="dropdown">
            <p className="dropdown-title">
              {pick(lang, "डेमो प्रोफ़ाइल चुनें", "Choose a demo profile")}
            </p>
            <div>
              {demoWorkers.map((demo) => (
                <button
                  key={demo.id}
                  type="button"
                  className={`dropdown-item${demo.id === worker?.id ? " is-active" : ""}`}
                  onClick={() => {
                    setMenuOpen(false);
                    switchWorker(demo.id);
                  }}
                >
                  <Avatar name={displayName(demo.name, lang)} />
                  <span className="dropdown-item-copy">
                    <strong>{displayName(demo.name, lang)}</strong>
                    <small>
                      {[
                        displayTag(demo.tag, lang) || displayDistrict(demo.district, lang),
                        displayLastActive(demo.last_active_label, lang),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </small>
                  </span>
                </button>
              ))}
            </div>
            <div className="dropdown-sep" />
            <button
              type="button"
              className="dropdown-action"
              onClick={() => {
                setMenuOpen(false);
                createNewWorker();
              }}
            >
              ＋ {pick(lang, "नई श्रमिक शुरुआत", "New worker journey")}
            </button>
            <button
              type="button"
              className="dropdown-action"
              onClick={() => {
                setMenuOpen(false);
                resetDemo();
              }}
            >
              ↺ {pick(lang, "डेमो डेटा रीसेट करें", "Reset demo data")}
            </button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
