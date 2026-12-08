import { Component, StrictMode, Suspense, type ReactNode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import "./index.css";
import "./modern.css";

class RouteBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="page-shell">
        <p role="alert">This page could not be opened.</p>
        <button className="secondary-button" type="button" onClick={() => window.location.reload()}>
          Reload page
        </button>
      </main>
    );
  }
}

const rootElement = document.getElementById("root");
if (rootElement === null) {
  throw new Error("The frontend root element was not found.");
}

createRoot(rootElement).render(
  <StrictMode>
    <RouteBoundary>
      <Suspense fallback={<main className="page-shell"><p role="status">Loading page…</p></main>}>
        <App />
      </Suspense>
    </RouteBoundary>
  </StrictMode>,
);