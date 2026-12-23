"use strict";
// Client-only inline glossary. Expands definitions in place without network,
// metrics, cookies, or web storage writes.
window.HarujidoGlossary = (() => {
  const DATA = Array.isArray(window.HarujidoGlossaryData) ? window.HarujidoGlossaryData : [];
  const RULES = DATA.filter(entry =>
    entry && typeof entry.term === "string" && entry.term &&
    typeof entry.system === "string" && typeof entry.system_label === "string" &&
    typeof entry.description === "string"
  ).map(entry => ({
    entry,
    excludeBefore: entry.exclude_before ? new RegExp(entry.exclude_before) : null,
    excludeAfter: entry.exclude_after ? new RegExp(entry.exclude_after) : null,
  }));

  const LEFT_BOUNDARY = /[가-힣0-9]/;
  const BLOCK_HOST = "p, li, dd, td, h1, h2, h3, h4, h5, h6, .time-frame-heading, .entry-line";
  const SKIP_SELECTOR = "button, a, summary, input, select, textarea, label, code, pre, script, style, svg, canvas, h1, h2, h3, h4, h5, h6, th, dt, .term-wrap, .term-note, .label-tag, .system-badges, .cross-pole, .reading-glossary, .chapter-why, .pillars, .sr-only, [aria-hidden='true']";
  const closeNotes = new WeakMap();

  function slug(term) {
    return Array.from(term).map(ch => ch.codePointAt(0).toString(16)).join("-");
  }

  function passesBoundary(rule, text, index) {
    if (index > 0 && LEFT_BOUNDARY.test(text[index - 1])) return false;
    if (rule.excludeBefore && rule.excludeBefore.test(text.slice(0, index))) return false;
    if (rule.excludeAfter && rule.excludeAfter.test(text.slice(index + rule.entry.term.length))) return false;
    return true;
  }

  function findFirstMatch(text, startOffset, canUse) {
    let best = null;
    for (const rule of RULES) {
      const term = rule.entry.term;
      if (!canUse(term)) continue;
      let from = startOffset;
      while (from <= text.length - term.length) {
        const index = text.indexOf(term, from);
        if (index < 0) break;
        if (passesBoundary(rule, text, index)) {
          if (best === null || index < best.index ||
              (index === best.index && term.length > best.rule.entry.term.length)) {
            best = {index, rule};
          }
          break;
        }
        from = index + 1;
      }
    }
    return best;
  }

  function splitText(text, canUse, onPick) {
    const source = String(text);
    const parts = [];
    let offset = 0;
    while (offset < source.length) {
      const match = findFirstMatch(source, offset, canUse);
      if (!match) {
        parts.push(source.slice(offset));
        break;
      }
      if (match.index > offset) parts.push(source.slice(offset, match.index));
      const entry = match.rule.entry;
      if (onPick) onPick(entry.term);
      parts.push(entry);
      offset = match.index + entry.term.length;
    }
    return parts;
  }

  function mountNote(button, note) {
    const host = button.closest(BLOCK_HOST) || button.closest("div, section, article") || button.parentElement;
    if (!host) return;
    if (host.matches("li, dd, td") || !host.matches(BLOCK_HOST) || !host.parentNode) {
      host.append(note);
      return;
    }
    let anchor = host;
    while (anchor.nextElementSibling?.classList.contains("term-note")) {
      anchor = anchor.nextElementSibling;
    }
    anchor.after(note);
  }

  function setExpanded(button, note, entry, open) {
    button.setAttribute("aria-expanded", String(open));
    if (open) {
      const sys = document.createElement("span");
      sys.className = "term-system";
      sys.textContent = entry.system_label;
      const body = document.createElement("span");
      body.className = "term-body";
      body.textContent = entry.description;
      note.replaceChildren(sys, body);
      note.hidden = false;
      mountNote(button, note);
      button.setAttribute("aria-controls", note.id);
    } else {
      button.removeAttribute("aria-controls");
      note.hidden = true;
      note.replaceChildren();
      note.remove();
    }
  }

  function createTermNode(entry) {
    const wrap = document.createElement("span");
    wrap.className = "term-wrap";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "term";
    button.dataset.term = entry.term;
    button.setAttribute("aria-expanded", "false");
    const mark = document.createElement("span");
    mark.className = "term-mark";
    mark.setAttribute("aria-hidden", "true");
    button.append(document.createTextNode(entry.term), mark);
    const note = document.createElement("div");
    note.className = "term-note";
    note.id = `term-note-${slug(entry.term)}`;
    note.dataset.termSystem = entry.system;
    note.hidden = true;
    const close = () => setExpanded(button, note, entry, false);
    closeNotes.set(wrap, close);
    button.addEventListener("click", () => {
      const open = button.getAttribute("aria-expanded") !== "true";
      setExpanded(button, note, entry, open);
    });
    button.addEventListener("keydown", event => {
      if (event.key === "Escape" && button.getAttribute("aria-expanded") === "true") {
        close();
        button.focus();
      }
    });
    wrap.append(button);
    return wrap;
  }

  function unwrap(wrap, term) {
    if (!wrap) return;
    closeNotes.get(wrap)?.();
    if (wrap.parentNode) {
      wrap.replaceWith(document.createTextNode(term));
    }
  }

  function createScope() {
    const claimed = new Map();
    const reserved = new Map();

    function canTake(term, priority, allowedTerms) {
      if (allowedTerms && !allowedTerms.has(term)) return false;
      const prev = claimed.get(term);
      if (prev && priority >= prev.priority) return false;
      const res = reserved.get(term);
      if (res !== undefined && priority > res) return false;
      if (res !== undefined && priority === res && !allowedTerms) return false;
      return true;
    }

    function registerClaim(entry, priority, wrap, container) {
      const prev = claimed.get(entry.term);
      if (prev && prev.wrap !== wrap) unwrap(prev.wrap, entry.term);
      claimed.set(entry.term, {wrap, priority, container: container || null});
      reserved.set(entry.term, priority);
    }

    function decorateText(text, priority, options = {}) {
      const {allowedTerms = null, container = null} = options;
      const seenHere = new Set();
      const parts = splitText(
        text,
        term => !seenHere.has(term) && canTake(term, priority, allowedTerms),
        term => seenHere.add(term),
      );
      return parts.map(part => {
        if (typeof part === "string") return document.createTextNode(part);
        const wrap = createTermNode(part);
        registerClaim(part, priority, wrap, container);
        return wrap;
      });
    }

    function reserveTexts(texts, priority) {
      const won = new Set();
      for (const value of texts) {
        if (typeof value !== "string" || !value) continue;
        splitText(
          value,
          term => {
            if (won.has(term)) return false;
            const prev = claimed.get(term);
            if (prev && priority >= prev.priority) return false;
            const res = reserved.get(term);
            if (res !== undefined && priority >= res) return false;
            return true;
          },
          term => {
            won.add(term);
            reserved.set(term, priority);
          },
        );
      }
      return won;
    }

    function decorateElement(root, priority, options = {}) {
      if (!root || !RULES.length) return;
      const owner = options.container || root;
      const nodes = [];
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let current;
      while ((current = walker.nextNode())) {
        if (!current.nodeValue || !current.nodeValue.trim()) continue;
        const parent = current.parentElement;
        if (!parent || parent.closest(SKIP_SELECTOR)) continue;
        nodes.push(current);
      }
      for (const textNode of nodes) {
        if (!textNode.parentNode) continue;
        const text = textNode.nodeValue;
        const seenHere = new Set();
        const parts = splitText(
          text,
          term => {
            if (seenHere.has(term)) return false;
            const prev = claimed.get(term);
            if (prev) {
              if (priority > prev.priority) return false;
              if (priority === prev.priority) {
                if (!prev.wrap.isConnected) return false;
                const pos = textNode.compareDocumentPosition(prev.wrap);
                if (!(pos & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
              }
            }
            const res = reserved.get(term);
            if (res !== undefined && priority > res) return false;
            return true;
          },
          term => seenHere.add(term),
        );
        if (parts.length === 1 && typeof parts[0] === "string") continue;
        const frag = document.createDocumentFragment();
        for (const part of parts) {
          if (typeof part === "string") {
            frag.append(document.createTextNode(part));
          } else {
            const wrap = createTermNode(part);
            registerClaim(part, priority, wrap, owner);
            frag.append(wrap);
          }
        }
        textNode.replaceWith(frag);
      }
    }

    function releaseContainer(container) {
      for (const [term, record] of claimed.entries()) {
        if (record.container === container) {
          closeNotes.get(record.wrap)?.();
          claimed.delete(term);
          if (reserved.get(term) === record.priority) reserved.delete(term);
        }
      }
    }

    return Object.freeze({decorateText, reserveTexts, decorateElement, releaseContainer});
  }

  return Object.freeze({entries: Object.freeze(RULES.map(r => r.entry)), findFirstMatch, splitText, createScope});
})();
