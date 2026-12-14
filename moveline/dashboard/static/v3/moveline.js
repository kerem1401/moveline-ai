// MoveLine dashboard (v3): progressive enhancement over server-rendered pages.
//
// Refresh refetches the CURRENT URL (so filters, search and the selected
// reservation are part of the request) and swaps only elements marked
// [data-live]. The toolbar is outside those regions, so typing and focus are
// never interrupted. Rows whose data-rev changed get a brief highlight.
// Nothing here invents data: every update comes from the server's HTML.
// Open <details> (by id) and the scroll position of [data-keep-scroll]
// elements survive a swap, so a refresh never collapses what you opened.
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

  async function refresh({ url = location.href, push = false, highlight = true, after = null } = {}) {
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

      hideTip();
      const opened = [...document.querySelectorAll("details[id][open]")].map((d) => d.id);
      const scrolls = [...document.querySelectorAll("[data-keep-scroll][id]")].map((el) => [el.id, el.scrollLeft, el.scrollTop]);
      const focusedId = document.activeElement?.closest?.("[data-live]") ? document.activeElement.id : "";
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

      for (const id of opened) document.getElementById(id)?.setAttribute("open", "");
      for (const [id, left, top] of scrolls) {
        const el = document.getElementById(id);
        if (el && !push) { el.scrollLeft = left; el.scrollTop = top; }
      }
      if (focusedId) document.getElementById(focusedId)?.focus({ preventScroll: true });
      initChart();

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
      after?.();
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

  // ---- Chart tooltips ---------------------------------------------------
  // Marks carry data-tip-title and data-tip-rows ("Label|value;Label|value").
  // Text is inserted with textContent only. The same values are in the
  // "View as table" section, so the tooltip never gates information.
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("aria-hidden", "true");
  document.body.appendChild(tip);

  function showTip(el, x, y) {
    tip.replaceChildren();
    const title = document.createElement("p");
    title.className = "tooltip__title";
    title.textContent = el.dataset.tipTitle || "";
    tip.appendChild(title);
    for (const pair of (el.dataset.tipRows || "").split(";")) {
      if (!pair) continue;
      const [label, value] = pair.split("|");
      const row = document.createElement("p");
      row.className = "tooltip__row";
      const name = document.createElement("span");
      name.textContent = label;
      const val = document.createElement("strong");
      val.textContent = value;
      row.append(name, val);
      tip.appendChild(row);
    }
    const box = tip.getBoundingClientRect();
    const left = Math.min(Math.max(8, x - box.width / 2), window.innerWidth - box.width - 8);
    const top = y - box.height - 14 < 8 ? y + 18 : y - box.height - 14;
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
    tip.classList.add("is-visible");
  }
  const hideTip = () => tip.classList.remove("is-visible");

  document.addEventListener("pointermove", (e) => {
    const el = e.target.closest?.("[data-tip]");
    if (el) showTip(el, e.clientX, e.clientY); else hideTip();
  });
  document.addEventListener("focusin", (e) => {
    const el = e.target.closest?.("[data-tip]");
    if (!el) return hideTip();
    const r = el.getBoundingClientRect();
    showTip(el, r.left + r.width / 2, r.top + 24);
  });
  document.addEventListener("focusout", hideTip);
  window.addEventListener("scroll", hideTip, { passive: true });

  // ---- Chart keyboard: one tab stop, arrow keys move between days --------
  function initChart() {
    document.querySelectorAll("[data-chart]").forEach((chart) => {
      if (chart.dataset.bound) return;
      chart.dataset.bound = "1";
      chart.addEventListener("keydown", (e) => {
        const cols = [...chart.querySelectorAll(".chart__col")];
        const i = cols.indexOf(document.activeElement);
        if (i < 0) return;
        const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        const jump = e.key === "Home" ? 0 : e.key === "End" ? cols.length - 1 : null;
        if (step === undefined && jump === null) return;
        e.preventDefault();
        const next = cols[jump ?? Math.min(Math.max(i + step, 0), cols.length - 1)];
        cols.forEach((c) => c.setAttribute("tabindex", c === next ? "0" : "-1"));
        next.focus();
      });
    });
  }
  initChart();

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

  const navigate = (href, after) => refresh({ url: href, push: true, highlight: false, after });
  // After closing the panel, put focus back on the row that was open.
  const closeDetail = (href) => {
    const id = new URLSearchParams(location.search).get("selected");
    navigate(href, () => {
      const link = [...document.querySelectorAll("[data-row-links] a.id")].find((a) => a.textContent.trim() === id);
      link?.focus();
    });
  };
  // After opening one, move focus into the panel so keyboard users land on it.
  const openDetail = (href) => navigate(href, () => document.querySelector("[data-detail]")?.focus({ preventScroll: true }));

  document.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    const close = e.target.closest(".detail__close");
    if (close) { e.preventDefault(); closeDetail(close.href); return; }
    const link = e.target.closest("[data-row-links] a.id");
    if (link) { e.preventDefault(); openDetail(link.href); return; }
    const row = e.target.closest("[data-row-links] tbody tr");
    if (row && !e.target.closest("a, button, input, select")) {
      const a = row.querySelector("a.id");
      if (a) openDetail(a.href);
    }
  });

  const search = form.querySelector("[data-search]");
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && search && !e.target.closest("input, select, textarea")) {
      e.preventDefault();
      search.focus();
      search.select();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !new URLSearchParams(location.search).get("selected")) return;
    if (e.target.closest("input, select, textarea")) return;
    const close = document.querySelector(".detail__close");
    if (close) closeDetail(close.href);
  });
})();
