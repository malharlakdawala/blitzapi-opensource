import React from "react";
import { createRoot } from "react-dom/client";
import AuthGate from "./Auth.jsx";
import { applyTheme, getInitialTheme } from "./theme.jsx";
import "./styles.css";

applyTheme(getInitialTheme()); // set before first paint so there's no light/dark flash

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <AuthGate />
  </React.StrictMode>
);
