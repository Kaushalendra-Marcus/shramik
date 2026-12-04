import { useEffect } from "react";
import About from "./components/About.jsx";
import Chat from "./components/Chat.jsx";
import Header from "./components/Header.jsx";
import Modals, { Toasts } from "./components/Modals.jsx";
import Schemes from "./components/Schemes.jsx";
import Staff from "./components/Staff.jsx";
import { useShramik } from "./ShramikContext.jsx";

const VIEWS = {
  chat: Chat,
  schemes: Schemes,
  staff: Staff,
  about: About,
};

export default function App() {
  const { view, closeModal } = useShramik();

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === "Escape") closeModal();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
    // closeModal is stable for this shell-level handler.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <a className="skip-link" href="#main">
        मुख्य सामग्री पर जाएँ
      </a>

      <Header />

      <main id="main">
        {Object.entries(VIEWS).map(([name, View]) => {
          const active = view === name;
          return (
            <section
              key={name}
              className={`view${active ? " is-active" : ""}`}
              data-view={name}
              aria-label={
                {
                  chat: "सहायक चैट",
                  schemes: "योजना पुस्तकालय",
                  staff: "स्टाफ़ केसवर्क",
                  about: "परियोजना जानकारी",
                }[name]
              }
              hidden={!active}
            >
              <View />
            </section>
          );
        })}
      </main>

      <footer className="app-footer">
        <p>
          <strong>श्रमिक साथी AI</strong> · डेमो परियोजना, कोई सरकारी संबद्धता नहीं
        </p>
        <p>पात्रता नियम संस्करणबद्ध JSON · अंतिम स्वीकृति विभाग पर निर्भर</p>
      </footer>

      <Modals />
      <Toasts />
    </>
  );
}
