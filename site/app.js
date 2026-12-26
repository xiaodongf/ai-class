(() => {
  "use strict";

  const state = {
    manifest: null,
    filter: "all",
    query: "",
    activeViewerUrl: "",
  };

  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  const systemDarkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  function getRenderedTheme() {
    const content = metaScheme ? metaScheme.content : "light dark";
    if (content === "dark" || content === "light") return content;
    return systemDarkQuery.matches ? "dark" : "light";
  }

  function syncIframeTheme() {
    const frame = document.getElementById("viewer-frame");
    if (!frame || !frame.contentWindow) return;
    try {
      frame.contentWindow.postMessage(
        { type: "aiclass-theme", theme: getRenderedTheme() },
        window.location.origin
      );
    } catch (_) {}
  }

  function applyColorScheme(value) {
    if (!metaScheme) return;
    metaScheme.content = value === "light" || value === "dark" ? value : "light dark";
    syncIframeTheme();
  }

  function toggleTheme() {
    const target = getRenderedTheme() === "dark" ? "light" : "dark";
    const systemPref = systemDarkQuery.matches ? "dark" : "light";
    if (target === systemPref) {
      try {
        localStorage.removeItem("color-scheme");
      } catch (_) {}
      applyColorScheme("light dark");
    } else {
      try {
        localStorage.setItem("color-scheme", target);
      } catch (_) {}
      applyColorScheme(target);
    }
  }

  systemDarkQuery.addEventListener("change", () => {
    syncIframeTheme();
  });

  window.addEventListener("storage", (event) => {
    if (event.key === "color-scheme") {
      applyColorScheme(event.newValue || "light dark");
    }
  });

  function formatDate(isoString) {
    if (!isoString) return "Not synced yet";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return isoString;
    return new Intl.DateTimeFormat(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    }).format(parsed);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function setupDialogLightDismiss(dialog) {
    if ("closedBy" in HTMLDialogElement.prototype) return;
    const isOutside = (event) => {
      const rect = dialog.getBoundingClientRect();
      return (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      );
    };
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (event) => {
      pressedOutside = isOutside(event);
    });
    dialog.addEventListener("pointerup", (event) => {
      if (pressedOutside && isOutside(event)) {
        dialog.close();
      }
      pressedOutside = false;
    });
  }

  function openViewer({ kind, title, url, fullUrl, colabUrl, downloadUrl }) {
    const dialog = document.getElementById("viewer-dialog");
    const frame = document.getElementById("viewer-frame");
    const badgeEl = document.getElementById("viewer-badge");
    const titleEl = document.getElementById("viewer-title");
    const fullEl = document.getElementById("viewer-fullscreen");
    const colabEl = document.getElementById("viewer-colab");
    const dlEl = document.getElementById("viewer-download");
    const copyBtn = document.getElementById("viewer-copy-link");

    badgeEl.textContent = kind === "notebook" ? "Notebook Preview" : "Slide Deck";
    titleEl.textContent = title;

    let frameSrc = url;
    if (kind === "notebook") {
      const sep = url.includes("?") ? "&" : "?";
      frameSrc = `${url}${sep}theme=${encodeURIComponent(getRenderedTheme())}`;
    }

    frame.src = frameSrc;
    fullEl.href = fullUrl || url;
    state.activeViewerUrl = new URL(fullUrl || url, window.location.origin).href;

    if (colabUrl) {
      colabEl.href = colabUrl;
      colabEl.hidden = false;
    } else {
      colabEl.hidden = true;
    }

    if (downloadUrl) {
      dlEl.href = downloadUrl;
      dlEl.hidden = false;
    } else {
      dlEl.hidden = true;
    }

    copyBtn.textContent = "Copy Link";
    dialog.showModal();
  }

  function matchesFilters(lesson) {
    const hasDecks = lesson.decks && lesson.decks.length > 0;
    const hasNotebooks = lesson.notebooks && lesson.notebooks.length > 0;

    if (state.filter === "decks" && !hasDecks) return false;
    if (state.filter === "notebooks" && !hasNotebooks) return false;

    const q = state.query.trim().toLowerCase();
    if (!q) return true;

    const haystack = [
      lesson.id,
      lesson.title,
      lesson.description || "",
      ...(lesson.decks || []).map((d) => `${d.title} ${d.summary || ""} ${d.filename}`),
      ...(lesson.notebooks || []).map((n) => `${n.title} ${n.summary || ""} ${n.filename}`),
    ]
      .join(" ")
      .toLowerCase();

    return haystack.includes(q);
  }

  function renderLessons() {
    const listEl = document.getElementById("lessons-list");
    const navEl = document.getElementById("lesson-nav");
    if (!listEl || !navEl) return;

    const lessons = (state.manifest && state.manifest.lessons) || [];
    const filtered = lessons.filter(matchesFilters);

    navEl.replaceChildren();
    listEl.replaceChildren();

    if (lessons.length === 0) {
      navEl.appendChild(el("li", "sidebar-placeholder", "No lessons synced yet."));
      const empty = el("div", "empty-state");
      empty.innerHTML =
        "<p><strong>No class materials synced yet.</strong></p>" +
        "<p>Drop <code>.html</code> slide decks and <code>.ipynb</code> Colab notebooks into your Google Drive folder and run <code>python3 sync.py --publish</code>.</p>";
      listEl.appendChild(empty);
      return;
    }

    if (filtered.length === 0) {
      navEl.appendChild(el("li", "sidebar-placeholder", "No matching lessons."));
      const empty = el("div", "empty-state");
      empty.appendChild(el("p", "", "No lessons match your current search or filter."));
      listEl.appendChild(empty);
      return;
    }

    for (const lesson of filtered) {
      const anchorId = `lesson-${lesson.id}`;

      // Sidebar item
      const navLi = el("li");
      const navLink = el("a");
      navLink.href = `#${anchorId}`;
      if (lesson.number !== null && lesson.number !== undefined) {
        navLink.appendChild(el("span", "lesson-nav-num", String(lesson.number).padStart(2, "0")));
      }
      navLink.appendChild(el("span", "", lesson.title));
      navLi.appendChild(navLink);
      navEl.appendChild(navLi);

      // Lesson card
      const card = el("article", "lesson-card");
      card.id = anchorId;

      const cardHeader = el("div", "lesson-card-header");
      const titleWrap = el("div");
      const metaRow = el("div", "lesson-meta-row");
      const badgeLabel =
        lesson.number !== null && lesson.number !== undefined
          ? `Lesson ${String(lesson.number).padStart(2, "0")}`
          : "Module";
      metaRow.appendChild(el("span", "lesson-badge", badgeLabel));
      if (lesson.date) {
        metaRow.appendChild(el("span", "lesson-date", lesson.date));
      }
      titleWrap.appendChild(metaRow);
      titleWrap.appendChild(el("h3", "lesson-title", lesson.title));
      cardHeader.appendChild(titleWrap);

      const copyLessonBtn = el("button", "btn btn-subtle btn-sm", "Link");
      copyLessonBtn.type = "button";
      copyLessonBtn.title = "Copy direct link to this lesson";
      copyLessonBtn.addEventListener("click", async () => {
        const directUrl = `${window.location.origin}${window.location.pathname}#${anchorId}`;
        try {
          await navigator.clipboard.writeText(directUrl);
          copyLessonBtn.textContent = "Copied";
          window.setTimeout(() => {
            copyLessonBtn.textContent = "Link";
          }, 1500);
        } catch (_) {
          window.location.hash = anchorId;
        }
      });
      cardHeader.appendChild(copyLessonBtn);
      card.appendChild(cardHeader);

      if (lesson.description) {
        card.appendChild(el("p", "lesson-description", lesson.description));
      }

      const resources = el("div", "resource-list");
      const showDecks = state.filter === "all" || state.filter === "decks";
      const showNotebooks = state.filter === "all" || state.filter === "notebooks";

      // Decks
      for (const deck of showDecks ? lesson.decks || [] : []) {
        const row = el("div", "resource-row");
        const info = el("div", "resource-info");
        info.appendChild(el("span", "resource-type resource-type-deck", "Slides"));

        const nameWrap = el("div");
        nameWrap.appendChild(el("span", "resource-name", deck.title));
        const deckSummary = deck.summary || (deck.multi_file ? "Interactive multi-file slide deck" : "Interactive HTML slide deck");
        nameWrap.appendChild(el("span", "resource-meta", deckSummary));
        info.appendChild(nameWrap);
        row.appendChild(info);

        const actions = el("div", "resource-actions");
        const viewBtn = el("button", "btn btn-primary btn-sm", "View Deck");
        viewBtn.type = "button";
        viewBtn.addEventListener("click", () => {
          openViewer({
            kind: "deck",
            title: deck.title === lesson.title ? lesson.title : `${lesson.title} — ${deck.title}`,
            url: deck.url,
            fullUrl: deck.url,
          });
        });
        actions.appendChild(viewBtn);

        const fullLink = el("a", "btn btn-secondary btn-sm", "Full Screen");
        fullLink.href = deck.url;
        fullLink.target = "_blank";
        fullLink.rel = "noopener noreferrer";
        actions.appendChild(fullLink);

        row.appendChild(actions);
        resources.appendChild(row);
      }

      // Notebooks
      for (const nb of showNotebooks ? lesson.notebooks || [] : []) {
        const row = el("div", "resource-row");
        const info = el("div", "resource-info");
        info.appendChild(el("span", "resource-type resource-type-notebook", "Colab"));

        const nameWrap = el("div");
        nameWrap.appendChild(el("span", "resource-name", nb.title));
        const nbSummary = nb.summary || "Hands-on Google Colab Python notebook";
        nameWrap.appendChild(el("span", "resource-meta", nbSummary));
        info.appendChild(nameWrap);
        row.appendChild(info);

        const actions = el("div", "resource-actions");
        if (nb.colab_url) {
          const colabLink = el("a", "btn btn-colab btn-sm", "Open in Colab");
          colabLink.href = nb.colab_url;
          colabLink.target = "_blank";
          colabLink.rel = "noopener noreferrer";
          actions.appendChild(colabLink);
        }

        if (nb.preview_url) {
          const previewBtn = el("button", "btn btn-secondary btn-sm", "Preview");
          previewBtn.type = "button";
          previewBtn.addEventListener("click", () => {
            openViewer({
              kind: "notebook",
              title: nb.title === lesson.title ? lesson.title : `${lesson.title} — ${nb.title}`,
              url: nb.preview_url,
              fullUrl: nb.preview_url,
              colabUrl: nb.colab_url,
              downloadUrl: nb.download_url,
            });
          });
          actions.appendChild(previewBtn);
        }

        if (nb.github_url) {
          const ghLink = el("a", "btn btn-subtle btn-sm", "GitHub");
          ghLink.href = nb.github_url;
          ghLink.target = "_blank";
          ghLink.rel = "noopener noreferrer";
          actions.appendChild(ghLink);
        }

        if (nb.download_url) {
          const dlLink = el("a", "btn btn-subtle btn-sm", "Download");
          dlLink.href = nb.download_url;
          dlLink.setAttribute("download", "");
          actions.appendChild(dlLink);
        }

        row.appendChild(actions);
        resources.appendChild(row);
      }

      card.appendChild(resources);
      listEl.appendChild(card);
    }
  }

  function hydrateStats(manifest) {
    const stats = manifest.stats || {};
    const lessonsEl = document.querySelector('[data-stat="lessons"]');
    const decksEl = document.querySelector('[data-stat="decks"]');
    const nbEl = document.querySelector('[data-stat="notebooks"]');
    const updatedEl = document.querySelector('[data-stat="updated"]');

    if (lessonsEl) lessonsEl.textContent = String(stats.lessons ?? 0);
    if (decksEl) decksEl.textContent = String(stats.decks ?? 0);
    if (nbEl) nbEl.textContent = String(stats.notebooks ?? 0);
    if (updatedEl) {
      updatedEl.textContent = formatDate(manifest.synced_at);
      if (manifest.synced_at) updatedEl.setAttribute("datetime", manifest.synced_at);
    }
  }

  async function init() {
    const toggleBtn = document.getElementById("theme-toggle");
    if (toggleBtn) toggleBtn.addEventListener("click", toggleTheme);

    const searchInput = document.getElementById("lesson-search");
    if (searchInput) {
      searchInput.addEventListener("input", (event) => {
        state.query = event.target.value;
        renderLessons();
      });
    }

    for (const chip of document.querySelectorAll(".filter-chip")) {
      chip.addEventListener("click", () => {
        state.filter = chip.dataset.filter || "all";
        for (const other of document.querySelectorAll(".filter-chip")) {
          const active = other === chip;
          other.classList.toggle("is-active", active);
          other.setAttribute("aria-pressed", String(active));
        }
        renderLessons();
      });
    }

    for (const btn of document.querySelectorAll("[data-open-deck-url]")) {
      btn.addEventListener("click", () => {
        const deckUrl = btn.getAttribute("data-open-deck-url");
        const deckTitle = btn.getAttribute("data-open-deck-title") || "Slide Deck";
        if (deckUrl) {
          openViewer({ kind: "deck", title: deckTitle, url: deckUrl, fullUrl: deckUrl });
        }
      });
    }

    const dialog = document.getElementById("viewer-dialog");
    const frame = document.getElementById("viewer-frame");
    const copyBtn = document.getElementById("viewer-copy-link");
    if (dialog) {
      setupDialogLightDismiss(dialog);
      dialog.addEventListener("close", () => {
        dialog.returnValue = "";
        if (frame) frame.src = "about:blank";
      });
    }
    if (frame) {
      frame.addEventListener("load", syncIframeTheme);
    }
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        if (!state.activeViewerUrl) return;
        try {
          await navigator.clipboard.writeText(state.activeViewerUrl);
          copyBtn.textContent = "Copied!";
          window.setTimeout(() => {
            copyBtn.textContent = "Copy Link";
          }, 1500);
        } catch (_) {}
      });
    }

    // Show Lock button if passcode gate is active.
    try {
      const authResp = await fetch("/api/auth-status", { cache: "no-store" });
      if (authResp.ok) {
        const authData = await authResp.json();
        const logoutForm = document.getElementById("logout-form");
        if (logoutForm && authData.passcode_enabled) {
          logoutForm.hidden = false;
        }
      }
    } catch (_) {}

    // Load synced class manifest.
    try {
      const resp = await fetch("/data/manifest.json", { cache: "no-store" });
      if (resp.status === 401) {
        window.location.href = "/unlock";
        return;
      }
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.manifest = await resp.json();
      hydrateStats(state.manifest);
      renderLessons();
      if (window.location.hash) {
        const targetId = window.location.hash.slice(1);
        const targetEl = document.getElementById(targetId);
        if (targetEl) {
          targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    } catch (err) {
      const listEl = document.getElementById("lessons-list");
      if (listEl) {
        listEl.replaceChildren(
          el("div", "empty-state", "Unable to load class materials. Please refresh the page.")
        );
      }
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
