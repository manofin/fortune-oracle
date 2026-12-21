"use strict";
(() => {
  const key = "harujido.theme";
  const system = matchMedia("(prefers-color-scheme: dark)");
  // Restore the stylesheet, favicon and browser bar queries if the preference is cleared.
  const sources = ["light", "dark"].map(mode => {
    const query = `(prefers-color-scheme: ${mode})`;
    return { mode, query, nodes: document.head.querySelectorAll(`[media="${query}"]`) };
  });
  let preference;
  let button;

  function read() {
    try { return localStorage.getItem(key); }
    catch { return preference; }
  }

  function apply(value) {
    preference = value === "dark" || value === "light" ? value : null;
    const theme = preference || (system.matches ? "dark" : "light");
    for (const { mode, query, nodes } of sources) {
      const media = preference ? (mode === theme ? "all" : "not all") : query;
      for (const node of nodes) {
        if (node.media !== media) node.media = media;
      }
    }
    document.documentElement.dataset.theme = theme;
    if (button) {
      button.setAttribute("aria-pressed", String(theme === "dark"));
      button.title = theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환";
    }
  }

  // Apply the preference before paint. Bind as soon as parsing finishes, before deferred scripts.
  apply(read());
  document.addEventListener("readystatechange", () => {
    button = document.querySelector(".theme-toggle");
    apply(preference);
    button.hidden = false;
    button.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      apply(next);
      try { localStorage.setItem(key, next); }
      catch { /* Keep the current page usable without persistent storage. */ }
    });
  }, { once: true });
  system.addEventListener("change", () => {
    if (!preference) apply(null);
  });
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) apply(read());
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) apply(read());
  });
})();
