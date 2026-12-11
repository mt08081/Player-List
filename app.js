/* Chessedicts PlayerBase — Interactive Directory Controller */
(function () {
  "use strict";

  const THEME_KEY = "chessedicts-theme";
  const MOBILE_BREAKPOINT = 768;

  const state = {
    players: [],
    updatedAt: null,
    query: "",
    filter: "all",
    sortKey: "best",
    sortDir: "desc",
    animateNextRender: true,
    topPlayerId: null,
    showFed: false,
  };

  const els = {
    html: document.documentElement,
    navbar: document.getElementById("navbar"),
    hero: document.getElementById("hero"),
    navSearchBtn: document.getElementById("nav-search-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    themeToggleText: document.getElementById("theme-toggle-text"),
    searchInput: document.getElementById("search-input"),
    searchKbd: document.getElementById("search-kbd"),
    clearSearch: document.getElementById("clear-search"),
    filterPills: Array.from(document.querySelectorAll(".filter-pill")),
    sortSelect: document.getElementById("sort-select"),
    resultsMeta: document.getElementById("results-meta"),
    tableShell: document.getElementById("table-shell"),
    tableBody: document.getElementById("table-body"),
    cardsList: document.getElementById("cards-list"),
    loadingState: document.getElementById("loading-state"),
    errorState: document.getElementById("error-state"),
    errorMessage: document.getElementById("error-message"),
    retryBtn: document.getElementById("retry-btn"),
    emptyState: document.getElementById("empty-state"),
    resetFiltersBtn: document.getElementById("reset-filters-btn"),
    statTotal: document.getElementById("stat-total"),
    statRated: document.getElementById("stat-rated"),
    statTopRating: document.getElementById("stat-top-rating"),
    statTopName: document.getElementById("stat-top-name"),
    statTopBtn: document.getElementById("stat-top-btn"),
    countAll: document.getElementById("count-all"),
    countRated: document.getElementById("count-rated"),
    countStd: document.getElementById("count-std"),
    countRapid: document.getElementById("count-rapid"),
    countBlitz: document.getElementById("count-blitz"),
    footerUpdated: document.getElementById("footer-updated"),
    backToTop: document.getElementById("back-to-top"),
    toast: document.getElementById("toast"),
    toastText: document.getElementById("toast-text"),
    sortableHeaders: Array.from(document.querySelectorAll("th.sortable")),
  };

  let toastTimer = null;
  let lastViewportMobile = window.innerWidth < MOBILE_BREAKPOINT;

  /* ---------- Utilities ---------- */
  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toRating(val) {
    return typeof val === "number" && Number.isFinite(val) ? val : null;
  }

  function bestRating(player) {
    const vals = [player.std, player.rapid, player.blitz].filter((v) => v !== null);
    return vals.length ? Math.max(...vals) : null;
  }

  function isRated(player) {
    return player.std !== null || player.rapid !== null || player.blitz !== null;
  }

  function normalizePlayer(raw) {
    const std = toRating(raw.std);
    const rapid = toRating(raw.rapid);
    const blitz = toRating(raw.blitz);
    const inactive = Array.isArray(raw.inactive) ? raw.inactive : [];
    const name = String(raw.name || "Unknown Player").trim();
    const fideId = raw.fide_id !== undefined && raw.fide_id !== null ? Number(raw.fide_id) : null;

    return {
      name,
      nameLower: name.toLowerCase(),
      fide_id: Number.isFinite(fideId) ? fideId : null,
      fideIdStr: Number.isFinite(fideId) ? String(fideId) : "",
      title: raw.title ? String(raw.title).trim() : null,
      fed: raw.fed ? String(raw.fed).trim() : null,
      std,
      rapid,
      blitz,
      best: Math.max(std ?? 0, rapid ?? 0, blitz ?? 0) || null,
      inactiveSet: new Set(inactive),
    };
  }

  /* ---------- Theme Handling ---------- */
  function applyTheme(theme) {
    const mode = theme === "light" ? "light" : "dark";
    els.html.setAttribute("data-theme", mode);

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute("content", mode === "light" ? "#F6F2EA" : "#0A0B0F");
    }

    document.querySelectorAll(".theme-asset").forEach((img) => {
      const nextSrc = mode === "light" ? img.dataset.lightSrc : img.dataset.darkSrc;
      if (nextSrc && img.getAttribute("src") !== nextSrc) {
        img.setAttribute("src", nextSrc);
      }
    });

    if (els.themeToggle && els.themeToggleText) {
      if (mode === "light") {
        els.themeToggleText.textContent = "Obsidian";
        els.themeToggle.setAttribute("aria-label", "Switch to Obsidian dark theme");
      } else {
        els.themeToggleText.textContent = "Ivory";
        els.themeToggle.setAttribute("aria-label", "Switch to Ivory light theme");
      }
    }

    try {
      localStorage.setItem(THEME_KEY, mode);
    } catch (e) {}
  }

  function toggleTheme() {
    const current = els.html.getAttribute("data-theme") === "light" ? "light" : "dark";
    applyTheme(current === "light" ? "dark" : "light");
  }

  /* ---------- Count-up Animation ---------- */
  function animateValue(el, target, durationMs) {
    if (!el) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || target === 0) {
      el.textContent = String(target);
      return;
    }

    const startTime = performance.now();
    const startVal = Math.max(0, Math.floor(target * 0.65));

    function frame(now) {
      const progress = Math.min(1, (now - startTime) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      const val = Math.round(startVal + (target - startVal) * eased);
      el.textContent = String(val);
      if (progress < 1) {
        requestAnimationFrame(frame);
      }
    }
    requestAnimationFrame(frame);
  }

  /* ---------- Stats & Counts ---------- */
  function updateClubStats() {
    const total = state.players.length;
    const uniqueFeds = new Set(state.players.map((p) => p.fed).filter(Boolean));
    state.showFed = uniqueFeds.size > 1;
    const ratedList = state.players.filter(isRated);
    const stdCount = state.players.filter((p) => p.std !== null).length;
    const rapidCount = state.players.filter((p) => p.rapid !== null).length;
    const blitzCount = state.players.filter((p) => p.blitz !== null).length;

    els.countAll.textContent = String(total);
    els.countRated.textContent = String(ratedList.length);
    els.countStd.textContent = String(stdCount);
    els.countRapid.textContent = String(rapidCount);
    els.countBlitz.textContent = String(blitzCount);

    animateValue(els.statTotal, total, 550);
    animateValue(els.statRated, ratedList.length, 620);

    let topPlayer = null;
    let topScore = -1;
    for (const p of state.players) {
      const b = bestRating(p);
      if (b !== null && b > topScore) {
        topScore = b;
        topPlayer = p;
      }
    }

    if (topPlayer) {
      state.topPlayerId = topPlayer.fideIdStr;
      animateValue(els.statTopRating, topScore, 680);
      els.statTopName.textContent = topPlayer.name;
    } else {
      els.statTopRating.textContent = "—";
      els.statTopName.textContent = "";
    }

    if (state.updatedAt && els.footerUpdated) {
      const d = new Date(state.updatedAt);
      if (!Number.isNaN(d.getTime())) {
        const formatted = d.toLocaleDateString(undefined, {
          year: "numeric",
          month: "short",
          day: "numeric",
        });
        els.footerUpdated.textContent = `FIDE ratings synced ${formatted}`;
      }
    }
  }

  /* ---------- Filtering & Sorting ---------- */
  function matchesQuery(player, tokens) {
    if (!tokens.length) return true;
    return tokens.every(
      (tok) => player.nameLower.includes(tok) || player.fideIdStr.includes(tok)
    );
  }

  function matchesFilter(player, filter) {
    if (filter === "rated") return isRated(player);
    if (filter === "std") return player.std !== null;
    if (filter === "rapid") return player.rapid !== null;
    if (filter === "blitz") return player.blitz !== null;
    return true;
  }

  function compareNumericWithNullsBottom(aVal, bVal, asc) {
    if (aVal === null && bVal === null) return 0;
    if (aVal === null) return 1;
    if (bVal === null) return -1;
    return asc ? aVal - bVal : bVal - aVal;
  }

  function sortPlayers(list) {
    const key = state.sortKey;
    const asc = state.sortDir === "asc";

    return list.slice().sort((a, b) => {
      let cmp = 0;

      if (key === "name") {
        cmp = a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
        return asc ? cmp : -cmp;
      }

      if (key === "fide_id") {
        cmp = compareNumericWithNullsBottom(a.fide_id, b.fide_id, asc);
        return cmp !== 0 ? cmp : a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
      }

      if (key === "std" || key === "rapid" || key === "blitz" || key === "best") {
        cmp = compareNumericWithNullsBottom(a[key], b[key], asc);
        if (cmp !== 0) return cmp;

        // Deterministic tie-breakers
        cmp = compareNumericWithNullsBottom(a.best, b.best, false);
        if (cmp !== 0) return cmp;
        return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
      }

      return 0;
    });
  }

  function syncSortUI() {
    const combo = `${state.sortKey}:${state.sortDir}`;
    if (els.sortSelect && Array.from(els.sortSelect.options).some((o) => o.value === combo)) {
      els.sortSelect.value = combo;
    }

    els.sortableHeaders.forEach((th) => {
      const k = th.dataset.sortKey;
      if (k === state.sortKey) {
        th.setAttribute("aria-sort", state.sortDir === "asc" ? "ascending" : "descending");
      } else {
        th.setAttribute("aria-sort", "none");
      }
    });
  }

  /* ---------- Rendering ---------- */
  function renderTcIcon(tc) {
    if (tc === "std") {
      return '<svg class="tc-icon tc-icon-std" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 22h14"></path><path d="M5 2h14"></path><path d="M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22"></path><path d="M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2"></path></svg>';
    }
    if (tc === "rapid") {
      return '<svg class="tc-icon tc-icon-rapid" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="10" x2="14" y1="2" y2="2"></line><line x1="12" x2="15" y1="14" y2="11"></line><circle cx="12" cy="14" r="8"></circle></svg>';
    }
    return '<svg class="tc-icon tc-icon-blitz" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>';
  }

  function renderRatingBadge(val, tc, isInactive) {
    if (val === null) {
      return '<span class="rating-unrated" aria-label="Unrated">—</span>';
    }
    const masterCls = val >= 2000 ? " is-master" : "";
    const inactiveHtml = isInactive
      ? '<span class="inactive-pill" title="Inactive in FIDE rating period" aria-label="Inactive">i</span>'
      : "";
    return `<span class="rating-badge rating-${tc}${masterCls}">${val}${inactiveHtml}</span>`;
  }

  function renderCopyIcon(copied) {
    if (copied) {
      return '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>';
    }
    return '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"></rect><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"></path></svg>';
  }

  function renderExternalIcon() {
    return '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>';
  }

  function renderIdentityHtml(player) {
    const titleHtml = player.title
      ? `<span class="title-badge">${escapeHtml(player.title)}</span>`
      : "";
    const fedHtml = state.showFed && player.fed
      ? `<span class="fed-tag">${escapeHtml(player.fed)}</span>`
      : "";
    return `<span class="player-name">${escapeHtml(player.name)}</span>${titleHtml}${fedHtml}`;
  }

  function rankClass(index) {
    const isRatingSort = ["best", "std", "rapid", "blitz"].includes(state.sortKey) && state.sortDir === "desc";
    if (!isRatingSort || state.query.trim() !== "") return "";
    if (index === 0) return "top-1";
    if (index === 1) return "top-2";
    if (index === 2) return "top-3";
    return "";
  }

  function renderDesktopRows(list, animate) {
    els.tableBody.innerHTML = list
      .map((p, idx) => {
        const stagger = animate && idx < 18;
        const cls = stagger ? "player-row is-stagger" : "player-row";
        const styleAttr = stagger ? ` style="--row-i:${idx}"` : "";
        const rCls = rankClass(idx);

        const idCellHtml = p.fide_id
          ? `<div class="id-cell">
              <a class="fide-link" href="https://ratings.fide.com/profile/${encodeURIComponent(p.fideIdStr)}" target="_blank" rel="noopener noreferrer" title="Open FIDE profile for ${escapeHtml(p.name)}">
                <span>${escapeHtml(p.fideIdStr)}</span>
                ${renderExternalIcon()}
              </a>
              <button type="button" class="copy-id-btn" data-copy-id="${escapeHtml(p.fideIdStr)}" aria-label="Copy FIDE ID ${escapeHtml(p.fideIdStr)}" title="Copy FIDE ID">
                ${renderCopyIcon(false)}
              </button>
            </div>`
          : '<span class="rating-unrated">N/A</span>';

        return `<tr class="${cls}"${styleAttr}>
          <td class="col-rank"><span class="rank-num ${rCls}">${idx + 1}</span></td>
          <td><div class="player-cell">${renderIdentityHtml(p)}</div></td>
          <td>${idCellHtml}</td>
          <td class="tc-cell">${renderRatingBadge(p.std, "std", p.inactiveSet.has("std"))}</td>
          <td class="tc-cell">${renderRatingBadge(p.rapid, "rapid", p.inactiveSet.has("rapid"))}</td>
          <td class="tc-cell">${renderRatingBadge(p.blitz, "blitz", p.inactiveSet.has("blitz"))}</td>
        </tr>`;
      })
      .join("");
  }

  function renderMobileTile(label, val, tc, isInactive) {
    const hasCls = val !== null ? ` has-${tc}` : "";
    const inactiveHtml =
      val !== null && isInactive
        ? '<span class="inactive-pill" title="Inactive" aria-label="Inactive">i</span>'
        : "";
    return `<div class="tc-tile${hasCls}">
      <span class="tc-tile-label">${renderTcIcon(tc)}${label}</span>
      <span class="tc-tile-value">${val !== null ? val : "—"}${inactiveHtml}</span>
    </div>`;
  }

  function renderMobileCards(list, animate) {
    els.cardsList.innerHTML = list
      .map((p, idx) => {
        const stagger = animate && idx < 14;
        const cls = stagger ? "player-card is-stagger" : "player-card";
        const styleAttr = stagger ? ` style="--row-i:${idx}"` : "";
        const rCls = rankClass(idx);

        const idRowHtml = p.fide_id
          ? `<div class="card-id-row">
              <a class="fide-link" href="https://ratings.fide.com/profile/${encodeURIComponent(p.fideIdStr)}" target="_blank" rel="noopener noreferrer">
                <span>FIDE ${escapeHtml(p.fideIdStr)}</span>
                ${renderExternalIcon()}
              </a>
              <button type="button" class="copy-id-btn card-copy-btn" data-copy-id="${escapeHtml(p.fideIdStr)}" data-card-copy="1" aria-label="Copy FIDE ID ${escapeHtml(p.fideIdStr)}">
                ${renderCopyIcon(false)}
                <span>Copy ID</span>
              </button>
            </div>`
          : "";

        return `<article class="${cls}"${styleAttr}>
          <div class="card-header">
            <div class="card-title-group">
              <span class="rank-num ${rCls}">#${idx + 1}</span>
              <div class="card-name-wrap">${renderIdentityHtml(p)}</div>
            </div>
          </div>
          ${idRowHtml}
          <div class="card-ratings-grid">
            ${renderMobileTile("Classical", p.std, "std", p.inactiveSet.has("std"))}
            ${renderMobileTile("Rapid", p.rapid, "rapid", p.inactiveSet.has("rapid"))}
            ${renderMobileTile("Blitz", p.blitz, "blitz", p.inactiveSet.has("blitz"))}
          </div>
        </article>`;
      })
      .join("");
  }

  function render() {
    const tokens = state.query
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .filter(Boolean);

    const filtered = state.players.filter(
      (p) => matchesQuery(p, tokens) && matchesFilter(p, state.filter)
    );
    const sorted = sortPlayers(filtered);

    const total = state.players.length;
    els.resultsMeta.textContent =
      sorted.length === total
        ? `Showing all ${total} players`
        : `Showing ${sorted.length} of ${total} players`;

    els.loadingState.hidden = true;
    els.errorState.hidden = true;

    if (sorted.length === 0) {
      els.tableShell.hidden = true;
      els.cardsList.hidden = true;
      els.emptyState.hidden = false;
      state.animateNextRender = false;
      return;
    }

    els.emptyState.hidden = true;
    const animate = state.animateNextRender;
    state.animateNextRender = false;

    if (window.innerWidth < MOBILE_BREAKPOINT) {
      els.tableShell.hidden = true;
      els.cardsList.hidden = false;
      renderMobileCards(sorted, animate);
    } else {
      els.cardsList.hidden = true;
      els.tableShell.hidden = false;
      renderDesktopRows(sorted, animate);
    }
  }

  /* ---------- Toast & Clipboard ---------- */
  function showToast(message) {
    if (!els.toast || !els.toastText) return;
    els.toastText.textContent = message;
    els.toast.hidden = false;
    requestAnimationFrame(() => {
      els.toast.classList.add("is-open");
    });

    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      els.toast.classList.remove("is-open");
      setTimeout(() => {
        if (!els.toast.classList.contains("is-open")) {
          els.toast.hidden = true;
        }
      }, 200);
    }, 2100);
  }

  async function handleCopyClick(btn) {
    const id = btn.dataset.copyId;
    if (!id) return;

    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(id);
      } else {
        const tmp = document.createElement("textarea");
        tmp.value = id;
        tmp.style.position = "fixed";
        tmp.style.opacity = "0";
        document.body.appendChild(tmp);
        tmp.select();
        document.execCommand("copy");
        document.body.removeChild(tmp);
      }

      const isCard = btn.dataset.cardCopy === "1";
      btn.classList.add("is-copied");
      btn.innerHTML = isCard ? `${renderCopyIcon(true)}<span>Copied</span>` : renderCopyIcon(true);
      showToast(`Copied FIDE ID ${id}`);

      setTimeout(() => {
        btn.classList.remove("is-copied");
        btn.innerHTML = isCard ? `${renderCopyIcon(false)}<span>Copy ID</span>` : renderCopyIcon(false);
      }, 1500);
    } catch (err) {
      showToast(`FIDE ID: ${id}`);
    }
  }

  /* ---------- Data Fetching ---------- */
  async function loadPlayers() {
    els.loadingState.hidden = false;
    els.errorState.hidden = true;
    els.emptyState.hidden = true;
    els.tableShell.hidden = true;
    els.cardsList.hidden = true;

    try {
      const res = await fetch("players.json", { cache: "no-cache" });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} while fetching players.json`);
      }
      const data = await res.json();
      const rawList = Array.isArray(data) ? data : Array.isArray(data.players) ? data.players : [];

      state.updatedAt = !Array.isArray(data) && data.updated_at ? data.updated_at : null;
      state.players = rawList.map(normalizePlayer);
      state.animateNextRender = true;

      updateClubStats();
      syncSortUI();
      render();
    } catch (err) {
      els.loadingState.hidden = true;
      els.errorState.hidden = false;
      els.errorMessage.textContent = err && err.message ? err.message : "Could not load players.json";
      els.resultsMeta.textContent = "Failed to load directory";
    }
  }

  /* ---------- Event Wiring ---------- */
  function updateSearchControls() {
    const hasVal = els.searchInput.value.length > 0;
    els.clearSearch.hidden = !hasVal;
    if (els.searchKbd) {
      els.searchKbd.hidden = hasVal;
    }
  }

  function resetAllFilters() {
    state.query = "";
    state.filter = "all";
    els.searchInput.value = "";
    updateSearchControls();

    els.filterPills.forEach((pill) => {
      const active = pill.dataset.filter === "all";
      pill.classList.toggle("is-active", active);
      pill.setAttribute("aria-selected", active ? "true" : "false");
    });

    render();
  }

  function focusSearchBar() {
    els.searchInput.focus({ preventScroll: false });
    els.searchInput.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function initEvents() {
    els.themeToggle.addEventListener("click", toggleTheme);

    els.navSearchBtn.addEventListener("click", focusSearchBar);

    els.searchInput.addEventListener("input", () => {
      state.query = els.searchInput.value;
      updateSearchControls();
      render();
    });

    els.clearSearch.addEventListener("click", () => {
      state.query = "";
      els.searchInput.value = "";
      updateSearchControls();
      els.searchInput.focus();
      render();
    });

    els.filterPills.forEach((pill) => {
      pill.addEventListener("click", () => {
        const nextFilter = pill.dataset.filter || "all";
        state.filter = nextFilter;
        els.filterPills.forEach((p) => {
          const active = p === pill;
          p.classList.toggle("is-active", active);
          p.setAttribute("aria-selected", active ? "true" : "false");
        });
        render();
      });
    });

    els.sortSelect.addEventListener("change", () => {
      const [key, dir] = els.sortSelect.value.split(":");
      state.sortKey = key || "best";
      state.sortDir = dir === "asc" ? "asc" : "desc";
      syncSortUI();
      render();
    });

    els.sortableHeaders.forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sortKey;
        if (!key) return;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortKey = key;
          state.sortDir = key === "name" || key === "fide_id" ? "asc" : "desc";
        }
        syncSortUI();
        render();
      });
    });

    if (els.statTopBtn) {
      els.statTopBtn.addEventListener("click", () => {
        state.sortKey = "best";
        state.sortDir = "desc";
        syncSortUI();
        resetAllFilters();

        const directory = document.getElementById("directory");
        if (directory) {
          directory.scrollIntoView({ behavior: "smooth", block: "start" });
        }

        const firstEl = window.innerWidth < MOBILE_BREAKPOINT
          ? els.cardsList.querySelector(".player-card")
          : els.tableBody.querySelector(".player-row");
        if (firstEl) {
          firstEl.classList.remove("is-flash");
          void firstEl.offsetWidth;
          firstEl.classList.add("is-flash");
        }
      });
    }

    document.addEventListener("click", (e) => {
      const copyBtn = e.target.closest(".copy-id-btn");
      if (copyBtn) {
        handleCopyClick(copyBtn);
      }
    });

    els.resetFiltersBtn.addEventListener("click", resetAllFilters);
    els.retryBtn.addEventListener("click", loadPlayers);

    els.backToTop.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    window.addEventListener("keydown", (e) => {
      if (
        e.key === "/" &&
        document.activeElement !== els.searchInput &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey
      ) {
        const tag = (document.activeElement && document.activeElement.tagName) || "";
        if (!["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
          e.preventDefault();
          focusSearchBar();
        }
      } else if (e.key === "Escape" && document.activeElement === els.searchInput) {
        if (els.searchInput.value) {
          els.clearSearch.click();
        } else {
          els.searchInput.blur();
        }
      }
    });

    window.addEventListener(
      "scroll",
      () => {
        const y = window.scrollY;
        const heroBottom = els.hero ? els.hero.offsetTop + els.hero.offsetHeight - 70 : 180;
        els.navbar.classList.toggle("is-scrolled", y > Math.max(80, heroBottom));
        els.backToTop.classList.toggle("is-visible", y > 400);
      },
      { passive: true }
    );

    window.addEventListener("resize", () => {
      const nowMobile = window.innerWidth < MOBILE_BREAKPOINT;
      if (nowMobile !== lastViewportMobile) {
        lastViewportMobile = nowMobile;
        if (state.players.length > 0) {
          render();
        }
      }
    });
  }

  /* ---------- Init ---------- */
  applyTheme(els.html.getAttribute("data-theme") || "dark");
  updateSearchControls();
  initEvents();
  loadPlayers();
})();
