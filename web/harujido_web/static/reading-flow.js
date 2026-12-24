"use strict";
// Issue #12: long-report reading flow. This module only arranges what the server
// already rendered: it never computes a chart, never reads a profile and never
// sends the reading anywhere. Everything it remembers stays in this browser.
window.HarujidoReadingFlow = (() => {
  const POSITION_KEY = "harujido:integrated:read-position";
  const POSITION_TTL_MS = 90 * 24 * 60 * 60 * 1000;   // same 90-day window as the profile
  const STATUS_MS = 10000;                            // how long a bar answer stays on screen
  const $ = id => document.getElementById(id);
  let state = null;            // {result, chapters, elements, groups, current, structure}
  let frame = 0, saveTimer = 0, statusTimer = 0, ro = null;
  let dismissed = false;       // a choice was made for this report: the bar stays away
  let restoring = false;       // no autosave while the saved position is being applied
  // One chapter at a time is the default: a long report reads like turning pages.
  // A reader who prefers one long scroll can switch; the choice lasts for this page
  // only and is never stored, so the saved record keeps its documented shape.
  let paged = true;

  const storage = (() => {
    try {
      const probe = "__harujido_probe__";
      localStorage.setItem(probe, "1"); localStorage.removeItem(probe);
      return localStorage;
    } catch (_) { return null; }   // private mode or blocked storage: flow still works, memory only
  })();

  // A position belongs to one report shape. Another profile (or a changed report
  // structure) never restores a chapter from this one; the key holds no birth data,
  // only the chapter ids that were on screen.
  function readStored(structure) {
    if (!storage) return null;
    try {
      const record = JSON.parse(storage.getItem(POSITION_KEY) || "null");
      if (!record || typeof record !== "object" || typeof record.at !== "number") return null;
      if (Date.now() - record.at > POSITION_TTL_MS || Date.now() < record.at - 86400000) {
        storage.removeItem(POSITION_KEY); return null;
      }
      if (structure && record.structure !== structure) return null;
      return record;
    } catch (_) { return null; }
  }

  function writeStored(record) {
    if (!storage) return;
    try { storage.setItem(POSITION_KEY, JSON.stringify(record)); }
    catch (_) { /* storage full or blocked: restoring is optional */ }
  }

  function forgetPosition() {
    clearTimeout(statusTimer); statusTimer = 0;
    const status = $("read-cta-status");
    if (status) status.textContent = "";
    if (!storage) return;
    try { storage.removeItem(POSITION_KEY); } catch (_) { /* already gone */ }
  }

  // Issue COLOR-02: the server tags every body paragraph with the system that wrote
  // it. This module never guesses a system from the sentence; a missing or
  // mismatched tag simply leaves the paragraph untinted.
  // Badges show a short name; the full name goes to aria-label and title.
  const SYSTEM_LABELS = {
    saju: ["사주", "사주팔자"], ziwei: ["자미", "자미두수"], western: ["점성술", "서양 점성술"],
    vedic: ["베딕", "베딕 점성술"], qimen: ["기문", "기문둔갑"]};
  const SYSTEM_ORDER = ["saju", "ziwei", "western", "vedic", "qimen"];  // badges always read in this order
  const COUNT_WORD = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"};
  const EVIDENCE_HEADINGS = {
    evidence: "계산 근거",
    majority: "큰 줄기에서 본 근거", minority: "다른 시각 · 소수 의견", split: "여러 방향을 짚은 체계 · 집계 제외",
  };
  const SYSTEM_PALETTE = {saju: "bazi", ziwei: "ziwei", western: "western", vedic: "vedic", qimen: "qimen"};  // --sys-<id>-* in style.css

  function validBlock(block, text) {
    if (!block || typeof block !== "object" || block.text !== text || !Array.isArray(block.systems)) return false;
    if (!block.systems.every(id => SYSTEM_ORDER.includes(id)) || new Set(block.systems).size !== block.systems.length) return false;
    return block.system === "cross" || (block.systems.length === 1 && block.systems[0] === block.system);
  }

  function validHighlights(highlights, text, systems) {
    if (!Array.isArray(highlights) || !highlights.length) return false;
    let prevEnd = 0;
    for (const item of highlights) {
      if (!item) return false;
      const {system, start, end} = item;
      if (!SYSTEM_ORDER.includes(system) || !systems.includes(system)) return false;
      if (!Number.isInteger(start) || !Number.isInteger(end) || start < prevEnd || start >= end || end > text.length) return false;
      prevEnd = end;
    }
    return true;
  }

  function paragraphBlocks(chapter) {
    const blocks = chapter.paragraph_blocks;
    return Array.isArray(blocks) && blocks.length === chapter.paragraphs.length
      && blocks.every((block, i) => validBlock(block, chapter.paragraphs[i])) ? blocks : null;
  }

  // Never colour alone (#25): a named badge, a left bar and a light tint together.
  // A sentence that mixes systems stays neutral and only lists their badges; a
  // sentence about the whole report (no system) is left as a plain paragraph.
  function systemBlock(node, block) {
    if (!block || !block.systems.length) return node;
    const wrap = document.createElement("div");
    wrap.className = "system-block";
    wrap.dataset.system = block.system;
    if (block.system !== "cross") wrap.dataset.method = SYSTEM_PALETTE[block.system];
    const badges = document.createElement("ul");
    badges.className = "system-badges";
    badges.setAttribute("aria-label", "이 문단에 쓴 체계");
    SYSTEM_ORDER.filter(id => block.systems.includes(id)).forEach(id => {
      const [short, full] = SYSTEM_LABELS[id];
      const badge = document.createElement("li");
      badge.className = "system-badge";
      badge.dataset.method = SYSTEM_PALETTE[id];
      badge.textContent = short;
      badge.setAttribute("aria-label", full);
      badge.title = full;
      badges.append(badge);
    });
    wrap.append(badges, node);
    return wrap;
  }

  const CLOSING_CHAPTERS = {
    basis: ["체계별 계산 근거를 모았어요.", "계산 근거 보기"],
    limits: ["성향 풀이는 참고로만 봐 주세요.", "풀이의 한계 보기"],
  };
  function chapterMarkup(chapter, glossary, failureNotice, scope) {
    const section = document.createElement("section");
    section.className = "reading-chapter";
    section.id = `chapter-${chapter.id}`;
    section.dataset.chapter = chapter.id;
    section.tabIndex = -1;          // focus target after a bar choice, never a tab stop
    const heading = document.createElement("h3");
    heading.className = "chapter-question";
    heading.id = `chapter-title-${chapter.id}`;
    heading.append(numberBadge(chapter.number), document.createTextNode(chapter.question));
    section.setAttribute("aria-labelledby", heading.id);
    section.append(heading);
    const body = document.createElement("div");
    body.className = "chapter-body";
    const blocks = paragraphBlocks(chapter);
    let evidence = body;
    const core = blocks?.[0];
    const structured = core?.role === "summary" && ["solo", "pair", "tie", "split", "divided"].includes(core.mode)
      && typeof core.basis_line === "string"
      && typeof core.practice === "string" && typeof core.reading === "string"
      && Array.isArray(core.tie_options) && core.tie_options.every(option => option
        && [option.label, option.reading, option.practice].every(value => typeof value === "string"));
    const rest = chapter.paragraphs.slice(1).map((text, i) => ({text, index: i + 1}));
    const primary = rest.filter(row => !blocks?.[row.index].section_title);
    const supporting = rest.filter(row => blocks?.[row.index].section_title);
    function appendParagraph(text, i, terms, allowed) {
      const block = blocks?.[i];
      if (!block?.section_title && Object.hasOwn(EVIDENCE_HEADINGS, block?.role) && block.role !== blocks[i - 1]?.role) {
        const title = document.createElement("h4");
        title.className = `chapter-evidence-heading ${block.role}`;
        title.textContent = EVIDENCE_HEADINGS[block.role];
        evidence.append(title);
      }
      evidence.append(systemBlock(paragraph(text, terms, scope, allowed), block));
    }
    function appendRest(terms, allowed) {
      if (chapter.group === "themes" && failureNotice) {
        const notice = document.createElement("div");
        notice.className = "error";
        notice.textContent = failureNotice;
        evidence.append(notice);
      }
      if (structured) {
        if (typeof core.basis_detail === "string" && core.basis_detail) {
          evidence.append(labeled("상세 근거", core.basis_detail, "chapter-basis-detail", terms, scope, allowed));
        }
        if (core.tie_options.length) {
          const heading = document.createElement("h4");
          heading.className = "chapter-evidence-heading tie-compare";
          heading.textContent = "방향별 비교";
          evidence.append(heading);
          for (const option of core.tie_options) {
            const check = document.createElement("div");
            check.className = "chapter-tie-check";
            check.append(labeled(`‘${option.label}’에 가까울 때`, option.reading, "chapter-reading", terms, scope, allowed),
                         paragraph(option.practice, terms, scope, allowed));
            evidence.append(check);
          }
        }
      }
      primary.forEach(({text, index}) => appendParagraph(text, index, terms, allowed));
      if (chapter.scene) evidence.append(labeled("생활 장면 예시", chapter.scene, "chapter-scene", terms, scope, allowed));
      if (!structured && chapter.practice) evidence.append(labeled("실천 제안", chapter.practice, "chapter-practice", terms, scope, allowed));
      if (chapter.closing) {
        const closing = document.createElement("p");
        closing.className = "chapter-closing";
        closing.append(...decorate(chapter.closing, terms, scope, allowed));
        evidence.append(closing);
      }
      if (supporting.length) {
        const title = document.createElement("h4");
        title.className = "chapter-evidence-heading supporting";
        title.textContent = blocks[supporting[0].index].section_title;
        evidence.append(title);
        supporting.forEach(({text, index}) => appendParagraph(text, index, terms, allowed));
      }
      // The reading comes first; the natal basis is a quiet footnote at the bottom.
      if (chapter.basis) {
        const basis = labeled("원국 근거", chapter.basis, "chapter-basis", terms, scope, allowed);
        const foot = validBlock(chapter.basis_block, chapter.basis) ? systemBlock(basis, chapter.basis_block) : basis;
        foot.classList.add("chapter-basis-foot");
        evidence.append(foot);
      }
    }
    if (structured) {
      const content = document.createDocumentFragment();
      if (typeof core.contrast_note === "string" && core.contrast_note) {
        const contrast = paragraph(core.contrast_note, glossary, scope);
        contrast.className = "chapter-contrast";
        content.append(contrast);
      }
      if (core.reading) {
        const reading = paragraph(core.reading, glossary, scope);
        reading.className = "chapter-reading";
        content.append(reading);
      }
      if (core.basis_line) {
        // Keep each note together when it wraps onto a second line on phones.
        const [count, ...notes] = core.basis_line.split(" · ");
        const line = labeled("근거", count, "chapter-basis-line", glossary, scope);
        for (const note of notes) {
          const span = document.createElement("span");
          span.className = "chapter-basis-note";
          span.append("· ", ...decorate(note, glossary, scope));
          line.append(" ", span);
        }
        content.append(line);
      }
      if (core.practice) content.append(labeled("해 볼 것", core.practice, "chapter-practice", glossary, scope));
      const card = systemBlock(content, core);
      // An untagged block can still use the summary layout.
      const frame = card === content ? document.createElement("div") : card;
      if (frame !== card) frame.append(card);
      frame.classList.add("chapter-summary");
      body.append(frame);

      const count = blocks.filter(b => Object.hasOwn(EVIDENCE_HEADINGS, b.role)).length;
      evidence = document.createElement("details");
      evidence.className = "chapter-evidence-fold";
      const toggle = document.createElement("summary");
      toggle.textContent = count === 1
        ? "이 체계가 본 근거 보기"
        : `${count === 5 ? "다섯" : count + "개"} 체계가 각각 본 근거 보기`;
      evidence.append(toggle);
      body.append(evidence);

      // Reserve first mentions in reading order, even if chapter 05 opens before 02.
      const available = new Set(glossary);
      const tieTexts = core.tie_options.flatMap(option => [option.reading, option.practice]);
      const foldTexts = [core.basis_detail, ...tieTexts, ...primary.map(row => row.text),
                         chapter.scene, chapter.closing, ...supporting.map(row => row.text), chapter.basis];
      const allowed = scope ? scope.reserveTexts(foldTexts, 40) : null;
      if (!scope) {
        for (const text of foldTexts) {
          if (typeof text === "string" && text) splitTerms(text, glossary);
        }
      }
      deferDisclosure(evidence, () => appendRest(available, allowed));
    } else if (!Object.hasOwn(CLOSING_CHAPTERS, chapter.id)) {
      if (chapter.paragraphs.length) appendParagraph(chapter.paragraphs[0], 0, glossary);
      appendRest(glossary);
    }
    const close = Object.hasOwn(CLOSING_CHAPTERS, chapter.id) ? CLOSING_CHAPTERS[chapter.id] : null;
    let content = section;
    if (close) {
      const [text, label] = close;
      const fold = document.createElement("details");
      fold.className = "chapter-close-fold";
      const summary = document.createElement("summary");
      summary.textContent = label;
      fold.append(summary);
      section.append(paragraph(text, glossary, scope), fold);
      const closeTexts = [...chapter.paragraphs, chapter.scene, chapter.practice, chapter.closing, chapter.basis];
      const allowed = scope ? scope.reserveTexts(closeTexts, 40) : null;
      const available = new Set(glossary);
      if (!scope) {
        for (const item of closeTexts) {
          if (typeof item === "string" && item) splitTerms(item, glossary);
        }
      }
      content = document.createDocumentFragment();
      deferDisclosure(fold, () => {
        if (chapter.paragraphs.length) appendParagraph(chapter.paragraphs[0], 0, available, allowed);
        appendRest(available, allowed);
        fold.append(body);
        fold.append(content);
      });
    } else {
      content.append(body);
    }
    // Rule identifiers stay in the audit payload. Only show the human-readable basis.
    if (chapter.why && chapter.why.positions.length) {
      const details = document.createElement("details");
      details.className = "chapter-why";
      const summary = document.createElement("summary");
      summary.textContent = "왜 이렇게 읽었나요?";
      details.append(summary);
      deferDisclosure(details, () => {
        const positions = chapter.why.positions;
        const split = chapter.why_split_count;
        const boundary = Number.isInteger(split) && split > 0 && split <= positions.length
          ? positions.length - split : positions.length;
        function appendPositions(items) {
          const list = document.createElement("ul");
          items.forEach(item => list.append(itemNode(item)));
          details.append(list);
        }
        if (boundary) appendPositions(positions.slice(0, boundary));
        if (boundary < positions.length) {
          const heading = document.createElement("h4");
          heading.className = "chapter-evidence-heading split";
          heading.textContent = EVIDENCE_HEADINGS.split;
          details.append(heading);
          appendPositions(positions.slice(boundary));
        }
        const period = document.createElement("p");
        period.className = "field-note";
        period.textContent = [chapter.why.period, chapter.why.scope].filter(Boolean).join(" ");
        details.append(period);
      });
      content.append(details);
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

  function paragraph(text, glossary, scope, allowed) {
    const node = document.createElement("p");
    node.append(...decorate(text, glossary, scope, allowed));
    return node;
  }

  function labeled(label, text, className, glossary, scope, allowed) {
    const node = document.createElement("p");
    node.className = className;
    const tag = document.createElement("span");
    tag.className = "label-tag";
    tag.textContent = label;
    node.append(tag, " ", ...decorate(text, glossary, scope, allowed));
    return node;
  }

  // First mention of a glossary term becomes a small expanding button. Later
  // mentions stay plain text so the paragraph does not turn into a link farm.
  function decorate(text, glossary, scope, allowed) {
    if (scope) return scope.decorateText(text, 40, allowed ? {allowedTerms: allowed} : {});
    return splitTerms(text, glossary).map(part =>
      typeof part === "string" ? document.createTextNode(part) : termButton(part));
  }

  function splitTerms(text, glossary) {
    const parts = [];
    let rest = String(text);
    while (rest) {
      let match = null;
      for (const entry of glossary) {
        const index = rest.indexOf(entry.term);
        if (index >= 0 && (match === null || index < match.index ||
            (index === match.index && entry.term.length > match.entry.term.length))) {
          match = {index, entry};
        }
      }
      if (!match) { parts.push(rest); break; }
      if (match.index > 0) parts.push(rest.slice(0, match.index));
      parts.push(match.entry);
      glossary.delete(match.entry);
      rest = rest.slice(match.index + match.entry.term.length);
    }
    return parts;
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
                  Object.assign(document.createElement("span"), {className: "term-mark", ariaHidden: "true"}));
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
    const themeChapters = chapters.filter(chapter => chapter.group === "themes");
    const themeCount = themeChapters.length;
    const themeCountLabel = COUNT_WORD[themeCount] ? `${COUNT_WORD[themeCount]} 장` : `${themeCount}장`;
    const groups = [
      {id: "start", label: "들어가며"},
      {id: "themes", label: `성향 ${themeCountLabel}`},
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
                    Object.assign(document.createElement("span"), {className: "toc-title", textContent: chapter.title}));
        link.addEventListener("click", event => {
          event.preventDefault();
          goTo(chapter.id);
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
    // The report is free in full. Keep the paid outline in its own card.
    const note = $("reading-toc-note");
    if (note) {
      const titles = themeChapters.map(chapter => chapter.title).filter(Boolean);
      const countText = COUNT_WORD[titles.length] ? `${COUNT_WORD[titles.length]} 장` : `${titles.length}장`;
      const lead = document.createElement("strong");
      lead.textContent = "지금 리포트 · 전 장 무료";
      const body = titles.length
        ? ` 출생 정보로 풀이한 성향을 ${titles.join(", ")} ${countText}에서 비교해요.`
        : " 출생 정보로 확인된 성향 풀이를 보여 드려요.";
      note.replaceChildren(lead, document.createTextNode(body));
      note.hidden = false;
    }
  }

  function leadMarkup(result, scope) {
    const box = $("reading-lead");
    box.replaceChildren();
    const lead = result.lead;
    const kicker = document.createElement("div");
    kicker.className = "lead-kicker";
    kicker.textContent = lead.kicker || "한 줄 요약";
    const conclusion = document.createElement("p");
    conclusion.className = "lead-conclusion";
    conclusion.append(document.createTextNode(lead.conclusion));
    const analogy = document.createElement("p");
    analogy.className = "lead-analogy";
    analogy.append(document.createTextNode(lead.analogy));
    box.append(kicker, conclusion);
    if (typeof lead.personal_fact === "string" && lead.personal_fact.trim()) {
      const fact = document.createElement("p");
      fact.className = "lead-personal-fact";
      const label = document.createElement("strong");
      label.textContent = "나만의 사실";
      const text = document.createElement("span");
      text.className = "personal-fact-value";
      // Keep the reading and its parenthesized characters on the same line.
      for (const word of lead.personal_fact.split(/(\s+)/)) {
        text.append(word.includes("(")
          ? Object.assign(document.createElement("span"), {className:"personal-fact-pillar", textContent:word})
          : word);
      }
      fact.append(label, text);
      box.append(fact);
    }
    box.append(analogy);
    const boundaries = document.createElement("dl");
    boundaries.className = "lead-boundary";
    lead.boundary.forEach(item => {
      const dt = document.createElement("dt");
      dt.textContent = item.label;
      const dd = document.createElement("dd");
      if (scope) dd.append(...scope.decorateText(item.text, 20));
      else dd.textContent = item.text;
      boundaries.append(dt, dd);
    });
    box.setAttribute("aria-label", "한 줄 요약");
    if (result.cross_summary) {
      const block = result.cross_summary_block;
      const isCrossBlock = validBlock(block, result.cross_summary) && block.system === "cross";
      const supporting = result.supporting_summary_block;
      const hasSupport = typeof supporting?.text === "string" && typeof supporting.section_title === "string"
        && validBlock(supporting, supporting.text) && supporting.system === "cross";
      const systems = [...(isCrossBlock ? block.systems : []), ...(hasSupport ? supporting.systems : [])];
      const singleSystem = systems.length === 1;
      const onlyLabel = singleSystem ? (SYSTEM_LABELS[systems[0]]?.[0] || "한 체계") : "";
      const anchor = crossAnchor(result.cross_summary, isCrossBlock ? block : null,
                                 singleSystem ? `${onlyLabel} 요약` : "교차 요약", "cross-summary", scope);
      const fold = document.createElement("details");
      fold.className = "cross-summary-fold";
      const toggle = document.createElement("summary");
      toggle.textContent = singleSystem
        ? `${onlyLabel} 요약과 제외 사유 보기`
        : (isCrossBlock && COUNT_WORD[systems.length]
          ? `${COUNT_WORD[systems.length]} 체계 교차 요약 보기` : "교차 요약 보기");
      box.setAttribute("aria-label", singleSystem ? `한 줄 요약과 ${onlyLabel} 요약` : "한 줄 요약과 교차 요약");
      fold.append(toggle, anchor, boundaries);
      if (hasSupport) {
        fold.append(crossAnchor(supporting.text, supporting, supporting.section_title, "supporting-summary", scope));
      }
      box.append(fold);
    } else box.append(boundaries);
    box.hidden = false;
  }

  function crossAnchor(value, block, title, className, scope) {
    const summary = document.createElement("p");
    summary.className = className;
    const plain = seg => scope ? scope.decorateText(seg, 20) : [document.createTextNode(seg)];
    // The server counts Unicode code points, including characters outside the BMP.
    const text = Array.from(value);
    if (block && validHighlights(block.highlights, text, block.systems)) {
      let offset = 0;
      for (const {system, start, end} of block.highlights) {
        summary.append(...plain(text.slice(offset, start).join("")));
        const pole = document.createElement("span");
        pole.className = "cross-pole";
        pole.dataset.method = SYSTEM_PALETTE[system];
        pole.textContent = text.slice(start, end).join("");
        summary.append(pole);
        offset = end;
      }
      summary.append(...plain(text.slice(offset).join("")));
    } else if (scope) {
      summary.append(...plain(value));
    } else {
      summary.textContent = value;
    }
    const anchor = block ? systemBlock(summary, block) : summary;
    if (anchor !== summary) {
      const kicker = document.createElement("div");
      kicker.className = "cross-kicker";
      kicker.textContent = title;
      anchor.prepend(kicker);
    }
    anchor.classList.add("cross-anchor");
    return anchor;
  }

  function glossaryMarkup(glossary) {
    const box = $("reading-glossary");
    box.querySelector("summary").textContent = `자주 나오는 말 ${glossary.length}가지`;
    deferDisclosure(box, () => {
      const list = document.createElement("dl");
      list.id = "glossary-list";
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
      box.append(list);
    });
    box.hidden = false;
  }

  function setCurrent(id) {
    const nav = $("reading-toc");
    if (!nav) return;
    nav.querySelectorAll("a[data-chapter]").forEach(link => {
      if (link.dataset.chapter === id) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }

  // Another tab hides #integrated-result without detaching this flow; a hidden
  // element reports every rect as 0, so nothing may be measured or saved then.
  function isHidden() {
    const panel = $("integrated-result");
    return !panel || panel.hidden;
  }

  // Progress runs from the first chapter to the last one, not over the whole
  // document: the form, header and footer are not part of the report.
  function reportRange() {
    const first = state.elements.get(state.chapters[0].id);
    const last = state.elements.get(state.chapters[state.chapters.length - 1].id);
    if (!first || !last) return null;
    return {
      start: first.getBoundingClientRect().top + window.scrollY - 16,
      end: last.getBoundingClientRect().bottom + window.scrollY - window.innerHeight + 16,
    };
  }

  function currentChapterId() {
    if (paged) return state.current;          // the page on screen is the chapter being read
    const top = window.scrollY + 140;
    let current = state.chapters[0].id;
    for (const chapter of state.chapters) {
      const element = state.elements.get(chapter.id);
      if (element && element.getBoundingClientRect().top + window.scrollY <= top) current = chapter.id;
    }
    return current;
  }

  function updateProgress() {
    const bar = $("reading-progress");
    if (!bar || !state || isHidden()) return;
    const range = paged ? null : reportRange();
    let percent = 0;
    if (paged) percent = pagedPercent();
    else if (range) {
      percent = range.end > range.start
        ? Math.round(Math.min(1, Math.max(0, (window.scrollY - range.start) / (range.end - range.start))) * 100)
        : 100;                                  // the whole report fits on one screen
    }
    const fill = $("reading-progress-fill");
    if (fill) fill.style.width = `${percent}%`;
    bar.setAttribute("aria-valuenow", String(percent));
    const current = currentChapterId();
    if (current && current !== state.current) {
      state.current = current;
      setCurrent(current);
      if (!restoring) savePosition(current, true);
    }
    maybeShowBar();
  }

  // Paged progress: finished chapters plus how far down the open one the reader is.
  function pagedPercent() {
    const index = state.chapters.findIndex(chapter => chapter.id === state.current);
    const element = state.elements.get(state.current);
    if (index < 0 || !element) return 0;
    const pager = $("chapter-pager");
    const box = element.getBoundingClientRect();
    const bottom = pager && !pager.hidden ? Math.max(box.bottom, pager.getBoundingClientRect().bottom) : box.bottom;
    const start = box.top + window.scrollY - 16;
    const end = bottom + window.scrollY - window.innerHeight + 16;
    const within = end > start
      ? Math.min(1, Math.max(0, (window.scrollY - start) / (end - start)))
      : (window.scrollY >= end ? 1 : 0);
    return Math.round((index + within) / state.chapters.length * 100);
  }

  function smooth() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  }

  // Paged mode shows only the current chapter; the pager names the next one.
  function applyPage() {
    if (!state) return;
    const index = state.chapters.findIndex(chapter => chapter.id === state.current);
    state.chapters.forEach(chapter => {
      const element = state.elements.get(chapter.id);
      if (element) element.hidden = paged && chapter.id !== state.current;
    });
    $("integrated-chapters")?.classList.toggle("is-paged", paged);
    const pager = $("chapter-pager");
    if (pager) {
      pager.hidden = !paged;
      const prev = state.chapters[index - 1], next = state.chapters[index + 1];
      const prevButton = $("chapter-prev"), nextButton = $("chapter-next");
      prevButton.hidden = !prev;
      prevButton.dataset.chapter = prev ? prev.id : "";
      if (prev) prevButton.setAttribute("aria-label", `이전 장 · ${chapterLabel(prev)}`);
      nextButton.hidden = !next;
      nextButton.dataset.chapter = next ? next.id : "";
      nextButton.textContent = next ? `다음 장 · ${chapterLabel(next)} →` : "";
      $("chapter-count").textContent = `${index + 1} / ${state.chapters.length}`;
    }
    const mode = $("reading-mode");
    if (mode) mode.hidden = false;
    const label = $("reading-mode-label");
    if (label) label.textContent = paged ? "한 장씩 읽는 중" : "전체를 이어서 읽는 중";
    const toggle = $("reading-mode-toggle");
    if (toggle) toggle.textContent = paged ? "전체 한 번에 보기" : "한 장씩 보기";
  }

  function chapterLabel(chapter) {
    return `${String(chapter.number).padStart(2, "0")} ${chapter.title}`;
  }

  // One entry point for the TOC, the pager and the mode switch: show the chapter,
  // bring its top into view, remember it and name it in the address.
  function goTo(id, updateAddress = true) {
    if (!state || !state.elements.has(id)) return;
    const previous = state.current;
    state.current = id;
    applyPage();
    setCurrent(id);
    savePosition(id);
    const hash = "#chapter-" + id;
    if (updateAddress && location.hash !== hash) {
      try {
        // Preserve the actual starting chapter even when the report was opened via its tab.
        if (!location.hash.startsWith("#chapter-")) history.replaceState(history.state, "", "#chapter-" + previous);
        history.pushState(history.state, "", hash);
      } catch (_) { /* History may be unavailable. Keep the reader on the selected chapter. */ }
    }
    const element = state.elements.get(id);
    element.scrollIntoView({block: "start", behavior: updateAddress ? smooth() : "auto"});
    element.focus({preventScroll: true});
    // Paged progress depends on the open chapter; a continuous report follows its scroll events,
    // so measuring here would briefly mark the chapter the reader is leaving.
    if (paged) updateProgress();
  }

  function restoreHash() {
    if (!state || !location.hash.startsWith("#chapter-")) return false;
    const id = location.hash.slice("#chapter-".length);
    if (!state.elements.has(id)) return false;
    goTo(id, false);
    return true;
  }

  function setMode(next) {
    if (!state || paged === next) return;
    paged = next;
    goTo(state.current, false);
  }

  function wirePager() {
    const go = event => { const id = event.currentTarget.dataset.chapter; if (id) goTo(id); };
    const prev = $("chapter-prev"), next = $("chapter-next"), toggle = $("reading-mode-toggle");
    if (prev) prev.onclick = go;
    if (next) next.onclick = go;
    if (toggle) toggle.onclick = () => setMode(!paged);
  }

  function onScroll() {
    if (frame) return;
    frame = requestAnimationFrame(() => { frame = 0; updateProgress(); });
  }

  function savePosition(chapterId, debounce = false) {
    if (!state || restoring) return;
    const save = () => {
      if (!state || restoring) return;
      writeStored({chapter: chapterId || state.current, at: Date.now(), groups: state.groups,
                   structure: state.structure});
    };
    clearTimeout(saveTimer);
    if (debounce) saveTimer = setTimeout(save, 400);
    else save();
  }

  function announce(text) {
    const status = $("read-cta-status");
    if (!status) return;
    status.textContent = text;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(() => { if (status.textContent === text) status.textContent = ""; }, STATUS_MS);
  }

  function focusCurrent() {
    const element = state && state.elements.get(state.current);
    if (!element) return;
    element.setAttribute("tabindex", "-1");
    element.focus({preventScroll: true});
  }

  // The saved chapter is applied before anything is measured or saved, so the
  // first progress pass cannot overwrite it with the top of the page.
  function restorePosition(record) {
    if (!state || !record) return false;
    const chapter = state.chapters.find(item => item.id === record.chapter);
    const element = chapter && state.elements.get(chapter.id);
    if (!element) return false;
    state.current = chapter.id;
    applyPage();                    // a paged report must show the chapter before it is scrolled to
    setCurrent(chapter.id);
    element.scrollIntoView({block: "start", behavior: "auto"});
    return true;
  }

  // The web font can change line heights after first paint; re-anchor the saved
  // chapter only while the reader has not scrolled away from it.
  function settleAfterFonts(anchorY) {
    if (anchorY === null || !document.fonts || typeof document.fonts.ready?.then !== "function") return;
    document.fonts.ready.then(() => {
      if (!state || isHidden() || Math.abs(window.scrollY - anchorY) > 8) return;
      const element = state.elements.get(state.current);
      if (!element) return;
      restoring = true;
      element.scrollIntoView({block: "start", behavior: "auto"});
      updateProgress();
      restoring = false;
    });
  }

  function showBar() {
    const bar = $("read-cta");
    if (!bar || dismissed) return;
    // Every scroll asks again; one shown bar keeps one size observer.
    if (!bar.hidden && ro) return;
    bar.hidden = false;
    document.body.classList.add("has-read-cta");
    syncBarSpace();
    if (window.ResizeObserver) {
      ro = new ResizeObserver(syncBarSpace);
      ro.observe(bar);
    }
  }

  function syncBarSpace() {
    const bar = $("read-cta");
    const height = bar && !bar.hidden && getComputedStyle(bar).position === "fixed"
      ? bar.getBoundingClientRect().height : 0;
    document.documentElement.style.setProperty("--read-cta-space", height ? `${Math.ceil(height + 12)}px` : "0px");
  }

  function hideBar() {
    const bar = $("read-cta");
    if (bar) bar.hidden = true;
    if (ro) { ro.disconnect(); ro = null; }
    document.body.classList.remove("has-read-cta");
    document.documentElement.style.setProperty("--read-cta-space", "0px");
  }

  function maybeShowBar() {
    const bar = $("read-cta");
    if (!bar || !state || dismissed || isHidden()) return;
    const index = state.chapters.findIndex(chapter => chapter.id === state.current);
    const eligible = index >= state.chapters.length - 3;
    if (getComputedStyle(bar).position === "static") {
      // The inline choice follows the content and must stay in the document as it scrolls.
      if (!paged || eligible) showBar();
      else if (!bar.hidden) hideBar();
    } else {
      const last = state.elements.get(paged ? state.current : state.chapters.at(-1).id);
      if (eligible && last.getBoundingClientRect().bottom > 0) showBar();
      else if (!bar.hidden) hideBar();
    }
  }

  function refreshBar() {
    maybeShowBar();
    syncBarSpace();
  }

  function wireBar(options) {
    const primary = $("read-cta-primary");
    const free = $("read-cta-free");
    if (options.primaryLabel) primary.textContent = options.primaryLabel;
    // A button that would silently do nothing is not shown.
    primary.hidden = typeof options.onPrimary !== "function";
    primary.onclick = () => {
      if (typeof options.onPrimary !== "function") return;
      dismissed = true; hideBar();
      options.onPrimary();
    };
    free.onclick = () => {
      dismissed = true; hideBar();
      announce("이 리포트는 마지막 장까지 무료로 볼 수 있습니다. 읽던 자리는 이 브라우저에 기억해 둡니다.");
      savePosition(state?.current);
      focusCurrent();
    };
  }

  function attach(result, options = {}) {
    detach();
    if (!result || !Array.isArray(result.chapters) || !result.chapters.length) return false;
    const glossary = Array.isArray(result.glossary) ? result.glossary.filter(item =>
      item && typeof item.term === "string" && typeof item.one_line === "string" && typeof item.detail === "string") : [];
    const structure = result.chapters.map(chapter => chapter.id).join(",");
    state = {result, chapters: result.chapters, elements: new Map(),
             groups: {}, current: result.chapters[0].id, structure};
    dismissed = false;
    const stored = readStored(structure);
    if (stored && stored.groups) state.groups = Object.assign({}, stored.groups);
    const scope = options.glossaryScope || null;
    leadMarkup(result, scope);
    options.afterLead?.();
    const host = $("integrated-chapters");
    host.replaceChildren();
    const remainingTerms = new Set(glossary);
    result.chapters.forEach(chapter => {
      const section = chapterMarkup(chapter, remainingTerms, options.failureNotice, scope);
      host.append(section);
      state.elements.set(chapter.id, section);
    });
    host.hidden = false;
    $("integrated-summary-section")?.setAttribute("hidden", "");
    $("integrated-themes").hidden = true;
    tocMarkup(result.chapters);
    glossaryMarkup(glossary);
    // The report must be laid out before any position is measured or restored.
    const panel = $("integrated-result");
    if (panel) panel.hidden = false;
    $("reading-progress").hidden = false;
    wireBar(options);
    wirePager();
    applyPage();
    window.addEventListener("scroll", onScroll, {passive: true});
    window.addEventListener("resize", onScroll, {passive: true});
    const restored = restoreHash() || restorePosition(stored);
    const anchorY = restored ? window.scrollY : null;
    restoring = true;
    updateProgress();
    setCurrent(state.current);      // the first chapter is marked even before any scroll
    restoring = false;
    maybeShowBar();
    settleAfterFonts(anchorY);
    return true;
  }

  function detach() {
    window.removeEventListener("scroll", onScroll);
    window.removeEventListener("resize", onScroll);
    clearTimeout(saveTimer);
    clearTimeout(statusTimer); statusTimer = 0;
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    hideBar();
    const status = $("read-cta-status");
    if (status) status.textContent = "";
    ["reading-lead", "reading-toc", "reading-toc-note", "reading-mode", "chapter-pager", "integrated-chapters", "reading-glossary", "reading-progress"].forEach(id => {
      const node = $(id);
      if (node) node.hidden = true;
    });
    resetDisclosure($("reading-glossary"));
    ["reading-lead", "reading-toc", "integrated-chapters"].forEach(id => $(id)?.replaceChildren());
    $("integrated-chapters")?.classList.remove("is-paged");
    const count = $("chapter-count");
    if (count) count.textContent = "";
    const summary = $("integrated-summary-section");
    if (summary) summary.removeAttribute("hidden");
    $("integrated-themes")?.removeAttribute("hidden");
    dismissed = false;
    restoring = false;
    state = null;
  }

  return Object.freeze({attach, detach, restoreHash, refreshBar, forget: forgetPosition});
})();
