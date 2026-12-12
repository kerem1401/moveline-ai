// MoveLine dashboard: progressive enhancement over server-rendered pages.
//
// Refresh refetches the CURRENT URL (so filters, search and the selected
// reservation are part of the request) and swaps only elements marked
// [data-live]. The toolbar is outside those regions, so typing and focus are
// never interrupted. Rows whose data-rev changed get a brief highlight.
// Nothing here invents data: every update comes from the server's HTML.
(() => {
  "use strict";
  document.documentElement.classList.add("js");

  const INTERVAL_MS = 15000;
  const PREF_KEY = "moveline.autoRefresh"; // UI preference only
  const wrap = document.querySelector("[data-refresh]");
  const statusEl = document.querySelector("[data-refresh-status]");
  const autoBox = document.querySelector("[data-auto-refresh]");
  const refreshBtn = document.querySelector("[data-refresh-now]");
  const tz = document.body.dataset.tz || undefined;
  const fmt = new Intl.DateTimeFormat([], { hour: "numeric", minute: "2-digit", second: "2-digit", timeZone: tz });

  let inflight = null;
  let lastOk = new Date();

  if (localStorage.getItem(PREF_KEY) === "off") autoBox.checked = false;
  autoBox.addEventListener("change", () => {
    localStorage.setItem(PREF_KEY, autoBox.checked ? "on" : "off");
    if (autoBox.checked) refresh();
  });

  function revisions(root) {
    const map = new Map();
    root.querySelectorAll("[data-key]").forEach((el) => map.set(el.dataset.key, el.dataset.rev));
    return map;
  }

  async function refresh({ url = location.href, push = false, highlight = true } = {}) {
    if (inflight) inflight.abort();
    const ctrl = new AbortController();
    inflight = ctrl;
    wrap.classList.add("is-busy");
    wrap.setAttribute("aria-busy", "true");
    try {
      const res = await fetch(url, { signal: ctrl.signal, cache: "no-store", credentials: "same-origin", headers: { Accept: "text/html" } });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const doc = new DOMParser().parseFromString(await res.text(), "text/html");
      const before = revisions(document);

      document.querySelectorAll("[data-live]").forEach((el) => {
        const next = doc.getElementById(el.id);
        if (!next) return;
        const detail = el.querySelector("[data-detail]");
        const scroll = detail ? detail.scrollTop : 0;
        if (el.innerHTML !== next.innerHTML) el.innerHTML = next.innerHTML;
        el.hidden = next.hidden;
        for (const attr of ["aria-label"]) {
          if (next.hasAttribute(attr)) el.setAttribute(attr, next.getAttribute(attr));
        }
        const newDetail = el.querySelector("[data-detail]");
        if (newDetail && push === false) newDetail.scrollTop = scroll;
      });

      if (highlight && before.size) {
        document.querySelectorAll("[data-key]").forEach((el) => {
          const prev = before.get(el.dataset.key);
          if (prev === undefined || prev !== el.dataset.rev) {
            el.classList.remove("is-updated");
            void el.offsetWidth; // restart the animation
            el.classList.add("is-updated");
          }
        });
      }

      if (push) history.pushState({}, "", url);
      document.title = doc.title;
      lastOk = new Date();
      statusEl.classList.remove("is-error");
      statusEl.textContent = `Updated ${fmt.format(lastOk)}`;
    } catch (err) {
      if (err.name === "AbortError") return;
      statusEl.classList.add("is-error");
      statusEl.textContent = `Could not refresh. Showing data from ${fmt.format(lastOk)}.`;
    } finally {
      if (inflight === ctrl) {
        inflight = null;
        wrap.classList.remove("is-busy");
        wrap.removeAttribute("aria-busy");
      }
    }
  }

  refreshBtn.addEventListener("click", () => refresh());

  setInterval(() => {
    if (autoBox.checked && document.visibilityState === "visible") refresh();
  }, INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && autoBox.checked) refresh();
  });
  window.addEventListener("popstate", () => location.reload());

  // ---- Reservations: live filtering and in-place selection -------------
  const form = document.querySelector("[data-filter-form]");
  if (!form) return;
  form.querySelector("[data-selected-input]")?.remove(); // JS keeps selection in the URL instead

  function filterUrl() {
    const params = new URLSearchParams();
    for (const [key, value] of new FormData(form)) {
      if (value && !(key === "sort" && value === "booking")) params.set(key, String(value).trim());
    }
    const selected = new URLSearchParams(location.search).get("selected");
    if (selected) params.set("selected", selected);
    const qs = params.toString();
    return `${form.action}${qs ? `?${qs}` : ""}`;
  }

  let debounce;
  const applyFilters = () => {
    const url = filterUrl();
    history.replaceState({}, "", url);
    refresh({ url, highlight: false });
  };
  form.addEventListener("input", (e) => {
    clearTimeout(debounce);
    debounce = setTimeout(applyFilters, e.target.type === "search" ? 250 : 0);
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); applyFilters(); });

  const navigate = (href) => refresh({ url: href, push: true, highlight: false });

  document.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    const link = e.target.closest("[data-row-links] a.id, .detail__close");
    if (link) { e.preventDefault(); navigate(link.href); return; }
    const row = e.target.closest("[data-row-links] tbody tr");
    if (row && !e.target.closest("a, button, input, select")) {
      const a = row.querySelector("a.id");
      if (a) navigate(a.href);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !new URLSearchParams(location.search).get("selected")) return;
    const close = document.querySelector(".detail__close");
    if (close) navigate(close.href);
  });
})();
