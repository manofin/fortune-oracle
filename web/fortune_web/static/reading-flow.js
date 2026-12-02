"use strict";
// Issue #12: long-report reading flow. This module only arranges what the server
// already rendered: it never computes a chart, never reads a profile and never
// sends the reading anywhere. Everything it remembers stays in this browser.
window.FortuneReadingFlow = (() => {
  const POSITION_KEY = "fortune:integrated:read-position";
  const POSITION_TTL_MS = 90 * 24 * 60 * 60 * 1000;   // same 90-day window as the profile
  const $ = id => document.getElementById(id);
  let state = null;            // {result, chapters, elements, usedTerms, groups}
  let frame = 0, saveTimer = 0, ro = null, dismissed = false;

  const storage = (() => {
    try {
      const probe = "__fortune_probe__";
      localStorage.setItem(probe, "1"); localStorage.removeItem(probe);
      return localStorage;
    } catch (_) { return null; }   // private mode or blocked storage: flow still works, memory only
  })();

  function readStored() {
    if (!storage) return null;
    try {
      const record = JSON.parse(storage.getItem(POSITION_KEY) || "null");
      if (!record || typeof record !== "object" || typeof record.at !== "number") return null;
      if (Date.now() - record.at > POSITION_TTL_MS || Date.now() < record.at - 86400000) {
        storage.removeItem(POSITION_KEY); return null;
      }
      return record;
    } catch (_) { return null; }
  }

  function writeStored(record) {
    if (!storage) return;
    try { storage.setItem(POSITION_KEY, JSON.stringify(record)); }
    catch (_) { /* storage full or blocked: restoring is optional */ }
  }

  function forgetPosition() {
    if (!storage) return;
    try { storage.removeItem(POSITION_KEY); } catch (_) { /* already gone */ }
  }

  function chapterMarkup(chapter, glossary) {
    const section = document.createElement("section");
    section.className = "reading-chapter";
    section.id = `chapter-${chapter.id}`;
    section.dataset.chapter = chapter.id;
    const heading = document.createElement("h3");
    heading.className = "chapter-question";
    heading.id = `chapter-title-${chapter.id}`;
    heading.append(numberBadge(chapter.number), document.createTextNode(chapter.question));
    section.setAttribute("aria-labelledby", heading.id);
    section.append(heading);
    const body = document.createElement("div");
    body.className = "chapter-body";
    if (chapter.basis) body.append(labeled("원국 근거", chapter.basis, "chapter-basis", glossary));
    chapter.paragraphs.forEach(text => body.append(paragraph(text, glossary)));
    if (chapter.scene) body.append(labeled("생활 장면 예시", chapter.scene, "chapter-scene", glossary));
    if (chapter.practice) body.append(labeled("해볼 일", chapter.practice, "chapter-practice", glossary));
    if (chapter.closing) {
      const closing = document.createElement("p");
      closing.className = "chapter-closing";
      closing.append(...decorate(chapter.closing, glossary));
      body.append(closing);
    }
    section.append(body);
    // Only a chapter with real positions or rules gets the folded evidence block.
    if (chapter.why && (chapter.why.positions.length || chapter.why.rules.length)) {
      const details = document.createElement("details");
      details.className = "chapter-why";
      const summary = document.createElement("summary");
      summary.textContent = "왜 이렇게 읽었나요?";
      details.append(summary);
      if (chapter.why.positions.length) {
        const list = document.createElement("ul");
        chapter.why.positions.forEach(item => list.append(itemNode(item)));
        details.append(list);
      }
      if (chapter.why.rules.length) {
        const list = document.createElement("ul");
        list.className = "chapter-rules";
        chapter.why.rules.forEach(item => list.append(itemNode(`적용 규칙 ${item}`)));
        details.append(list);
      }
      const period = document.createElement("p");
      period.className = "field-note";
      period.textContent = [chapter.why.period, chapter.why.scope].filter(Boolean).join(" ");
      details.append(period);
      section.append(details);
    }
    return section;
  }

  function numberBadge(number) {
    const badge = document.createElement("span");
    badge.className = "chapter-number";
    badge.setAttribute("aria-hidden", "true");
    badge.textContent = String(number).padStart(2, "0");
    return badge;
  }

  function itemNode(text) {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }

  function paragraph(text, glossary) {
    const node = document.createElement("p");
    node.append(...decorate(text, glossary));
    return node;
  }

  function labeled(label, text, className, glossary) {
    const node = document.createElement("p");
    node.className = className;
    const tag = document.createElement("span");
    tag.className = "label-tag";
    tag.textContent = label;
    node.append(tag, ...decorate(text, glossary));
    return node;
  }

  // First mention of a glossary term becomes a small expanding button. Later
  // mentions stay plain text so the paragraph does not turn into a link farm.
  function decorate(text, glossary) {
    const nodes = [];
    let rest = String(text);
    while (rest) {
      let match = null;
      for (const entry of glossary) {
        if (state.usedTerms.has(entry.term)) continue;
        const index = rest.indexOf(entry.term);
        if (index >= 0 && (match === null || index < match.index ||
            (index === match.index && entry.term.length > match.entry.term.length))) {
          match = {index, entry};
        }
      }
      if (!match) { nodes.push(document.createTextNode(rest)); break; }
      if (match.index > 0) nodes.push(document.createTextNode(rest.slice(0, match.index)));
      nodes.push(termButton(match.entry));
      state.usedTerms.add(match.entry.term);
      rest = rest.slice(match.index + match.entry.term.length);
    }
    return nodes;
  }

  function termButton(entry) {
    const wrap = document.createElement("span");
    wrap.className = "term-wrap";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "term";
    button.dataset.term = entry.term;
    button.setAttribute("aria-expanded", "false");
    button.append(document.createTextNode(entry.term),
                  Object.assign(document.createElement("span"), {className: "term-mark", ariaHidden: "true", textContent: "?"}));
    const note = document.createElement("span");
    note.className = "term-note";
    note.id = `term-note-${slug(entry.term)}`;
    note.hidden = true;
    note.textContent = entry.one_line;
    button.setAttribute("aria-controls", note.id);
    button.addEventListener("click", () => {
      const open = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!open));
      note.hidden = open;
    });
    wrap.append(button, note);
    return wrap;
  }

  function slug(term) {
    return Array.from(term).map(char => char.codePointAt(0).toString(16)).join("-");
  }

  function tocMarkup(chapters) {
    const groups = [
      {id: "start", label: "들어가며"},
      {id: "themes", label: "성향 네 장"},
      {id: "close", label: "근거와 범위"},
    ];
    const nav = $("reading-toc");
    nav.replaceChildren();
    groups.forEach(group => {
      const items = chapters.filter(chapter => chapter.group === group.id);
      if (!items.length) return;
      const box = document.createElement("div");
      box.className = "toc-group";
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "toc-toggle";
      toggle.setAttribute("aria-expanded", "true");
      const list = document.createElement("ol");
      list.id = `toc-list-${group.id}`;
      list.className = "toc-list";
      toggle.setAttribute("aria-controls", list.id);
      toggle.append(document.createTextNode(group.label),
                    Object.assign(document.createElement("span"), {className: "toc-count", textContent: String(items.length)}));
      items.forEach(chapter => {
        const item = document.createElement("li");
        const link = document.createElement("a");
        link.href = `#chapter-${chapter.id}`;
        link.dataset.chapter = chapter.id;
        link.append(Object.assign(document.createElement("span"), {className: "toc-num", textContent: String(chapter.number).padStart(2, "0")}),
                    document.createTextNode(chapter.title));
        link.addEventListener("click", () => {
          state.current = chapter.id;
          setCurrent(chapter.id, false);
          savePosition(chapter.id);
        });
        item.append(link);
        list.append(item);
      });
      toggle.addEventListener("click", () => {
        const open = toggle.getAttribute("aria-expanded") === "true";
        toggle.setAttribute("aria-expanded", String(!open));
        list.hidden = open;
        if (state) { state.groups[group.id] = !open; savePosition(state.current); }
      });
      box.append(toggle, list);
      nav.append(box);
      if (state && state.groups[group.id] === false) {
        toggle.setAttribute("aria-expanded", "false"); list.hidden = true;
      }
    });
    nav.hidden = false;
  }

  function leadMarkup(result) {
    const box = $("reading-lead");
    box.replaceChildren();
    const lead = result.lead;
    const conclusion = document.createElement("p");
    conclusion.className = "lead-conclusion";
    conclusion.append(document.createTextNode(lead.conclusion));
    const analogy = document.createElement("p");
    analogy.className = "lead-analogy";
    analogy.append(document.createTextNode(lead.analogy));
    box.append(conclusion, analogy);
    const boundaries = document.createElement("dl");
    boundaries.className = "lead-boundary";
    lead.boundary.forEach(item => {
      const dt = document.createElement("dt");
      dt.textContent = item.label;
      const dd = document.createElement("dd");
      dd.textContent = item.text;
      boundaries.append(dt, dd);
    });
    box.append(boundaries);
    box.hidden = false;
  }

  function glossaryMarkup(glossary) {
    const box = $("reading-glossary");
    const list = $("glossary-list");
    list.replaceChildren();
    glossary.forEach(entry => {
      const dt = document.createElement("dt");
      dt.textContent = entry.term;
      const dd = document.createElement("dd");
      const one = document.createElement("span");
      one.className = "glossary-one-line";
      one.textContent = entry.one_line;
      const detail = document.createElement("span");
      detail.className = "glossary-detail";
      detail.textContent = entry.detail;
      dd.append(one, detail);
      list.append(dt, dd);
    });
    box.hidden = false;
  }

  function setCurrent(id, scroll) {
    const nav = $("reading-toc");
    nav.querySelectorAll("a[data-chapter]").forEach(link => {
      if (link.dataset.chapter === id) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }

  function updateProgress() {
    const bar = $("reading-progress");
    if (!bar || !state) return;
    const scrollable = document.documentElement.scrollHeight - window.innerHeight;
    const ratio = scrollable > 0 ? Math.min(1, Math.max(0, window.scrollY / scrollable)) : 1;
    const percent = Math.round(ratio * 100);
    $("reading-progress-fill").style.width = `${percent}%`;
    bar.setAttribute("aria-valuenow", String(percent));
    const top = window.scrollY + 140;
    let current = state.chapters[0]?.id || "";
    for (const chapter of state.chapters) {
      const element = state.elements.get(chapter.id);
      if (element && element.getBoundingClientRect().top + window.scrollY <= top) current = chapter.id;
    }
    if (current && current !== state.current) {
      state.current = current;
      setCurrent(current, false);
      savePosition(current, true);
    }
  }

  function onScroll() {
    if (frame) return;
    frame = requestAnimationFrame(() => { frame = 0; updateProgress(); });
  }

  function savePosition(chapterId, debounce = false) {
    if (!state) return;
    const save = () => {
      if (!state) return;
      writeStored({chapter: chapterId || state.current, at: Date.now(), groups: state.groups});
    };
    clearTimeout(saveTimer);
    if (debounce) saveTimer = setTimeout(save, 400);
    else save();
  }

  function restorePosition() {
    const record = readStored();
    if (!record || !state) return;
    state.groups = Object.assign(state.groups, record.groups || {});
    const chapter = state.chapters.find(item => item.id === record.chapter);
    const element = chapter && state.elements.get(chapter.id);
    if (!element) return;
    state.current = chapter.id;
    setCurrent(chapter.id, false);
    // The bar and web font settle after first paint; scroll once they have.
    requestAnimationFrame(() => element.scrollIntoView({block: "start", behavior: "auto"}));
  }

  function showBar() {
    const bar = $("read-cta");
    if (!bar || dismissed) return;
    bar.hidden = false;
    document.body.classList.add("has-read-cta");
    const apply = () => {
      const height = bar.getBoundingClientRect().height;
      document.documentElement.style.setProperty("--read-cta-space", `${Math.ceil(height + 12)}px`);
    };
    apply();
    if (window.ResizeObserver) {
      ro = new ResizeObserver(apply);
      ro.observe(bar);
    }
  }

  function hideBar() {
    const bar = $("read-cta");
    if (bar) bar.hidden = true;
    document.body.classList.remove("has-read-cta");
    document.documentElement.style.setProperty("--read-cta-space", "0px");
    if (ro) { ro.disconnect(); ro = null; }
  }

  function wireBar(onPrimary) {
    const primary = $("read-cta-primary");
    const free = $("read-cta-free");
    primary.onclick = () => {
      dismissed = true; hideBar();
      if (typeof onPrimary === "function") onPrimary();
    };
    free.onclick = () => {
      dismissed = true; hideBar();
      $("read-cta-status").textContent = "남은 부분은 그대로 무료로 읽을 수 있습니다.";
      savePosition(state?.current);
    };
  }

  function attach(result, options = {}) {
    detach();
    if (!result || !Array.isArray(result.chapters) || !result.chapters.length) return false;
    const glossary = Array.isArray(result.glossary) ? result.glossary.filter(item =>
      item && typeof item.term === "string" && typeof item.one_line === "string" && typeof item.detail === "string") : [];
    state = {result, chapters: result.chapters, elements: new Map(), usedTerms: new Set(),
             groups: {}, current: result.chapters[0].id};
    const stored = readStored();
    if (stored && stored.groups) state.groups = Object.assign({}, stored.groups);
    leadMarkup(result);
    const host = $("integrated-chapters");
    host.replaceChildren();
    result.chapters.forEach(chapter => {
      const section = chapterMarkup(chapter, glossary);
      host.append(section);
      state.elements.set(chapter.id, section);
    });
    host.hidden = false;
    $("integrated-summary-section")?.setAttribute("hidden", "");
    $("integrated-themes").hidden = true;
    tocMarkup(result.chapters);
    glossaryMarkup(glossary);
    $("reading-progress").hidden = false;
    wireBar(options.onPrimary);
    if (!dismissed) showBar();
    window.addEventListener("scroll", onScroll, {passive: true});
    window.addEventListener("resize", onScroll, {passive: true});
    updateProgress();
    restorePosition();
    return true;
  }

  function detach() {
    window.removeEventListener("scroll", onScroll);
    window.removeEventListener("resize", onScroll);
    clearTimeout(saveTimer);
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    hideBar();
    ["reading-lead", "reading-toc", "integrated-chapters", "reading-glossary", "reading-progress"].forEach(id => {
      const node = $(id);
      if (node) node.hidden = true;
    });
    ["reading-lead", "reading-toc", "integrated-chapters", "glossary-list"].forEach(id => $(id)?.replaceChildren());
    const summary = $("integrated-summary-section");
    if (summary) summary.removeAttribute("hidden");
    $("integrated-themes")?.removeAttribute("hidden");
    state = null;
  }

  return Object.freeze({attach, detach, forget: forgetPosition,
    _debug: () => state && {current: state.current, chapters: state.chapters.map(c => c.id)}});
})();
