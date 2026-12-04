import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { ShramikProvider } from "./ShramikContext.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ShramikProvider>
      <App />
    </ShramikProvider>
  </StrictMode>,
);
