// Loaded by app.js only when '나의 팔자' has backend-computed natal relations.
// Visualizes result.natal_relations directly; never calculates relations, sends requests, or writes storage.
const SVG_NS = "http://www.w3.org/2000/svg";
const POSITIONS = ["year", "month", "day", "time"];
const PILLAR_LABELS = {year: "년주", month: "월주", day: "일주", time: "시주"};
const POS_SHORT = {year: "년", month: "월", day: "일", time: "시"};
const GROUP_ORDER = {harmony: 0, clash: 1, friction: 2};
const GROUP_LABELS = [
  ["harmony", "합"],
  ["clash", "충"],
  ["friction", "형·파·해"],
];
const KINDS = new Set([
  "tiangan_he", "tiangan_chong",
  "liu_he", "san_he", "fang_he", "liu_chong", "xing", "po", "hai",
]);
const IDLE_TEXT = "호선이나 항목을 누르면 연결된 기둥과 설명을 보여 드려요.";

const BASE_ARCH_H = 24;
const TIER_PITCH = 28;
const OUTER_PAD = 16;
const BASELINE_PAD = 4;
const PILL_H = 19;

let activeCleanup = null;
let cssPromise = null;

function isNonEmptyString(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function isStringArray(value) {
  return Array.isArray(value) && value.every(entry => typeof entry === "string" && entry.length > 0);
}

export function validItems(result) {
  if (result?.ok !== true || !result.pillars || typeof result.pillars !== "object") return [];
  const rel = result.natal_relations;
  if (!rel || rel.schema_version !== 1 || rel.rule_version !== "natal-relations-v1" || !Array.isArray(rel.items)) {
    return [];
  }
  const seenIds = new Set();
  const output = [];
  for (const raw of rel.items) {
    if (!raw || typeof raw !== "object") continue;
    const {id, row, group, kind, label, short_label: shortLabel, positions, chars, chars_korean: korean, summary} = raw;
    if (!isNonEmptyString(id) || seenIds.has(id)) continue;
    if (row !== "stem" && row !== "branch") continue;
    if (!Object.hasOwn(GROUP_ORDER, group) || !KINDS.has(kind)) continue;
    if (![label, shortLabel, summary].every(isNonEmptyString)) continue;
    if (!isStringArray(positions) || !isStringArray(chars) || !isStringArray(korean)) continue;
    if ((positions.length !== 2 && positions.length !== 3)
        || chars.length !== positions.length || korean.length !== positions.length) continue;
    if (new Set(positions).size !== positions.length) continue;
    const charIndex = row === "stem" ? 0 : 1;
    let ok = true;
    const tuples = [];
    for (let i = 0; i < positions.length; i++) {
      const pos = positions[i];
      const col = POSITIONS.indexOf(pos);
      if (col < 0) { ok = false; break; }
      const pillar = typeof result.pillars[pos] === "string" ? Array.from(result.pillars[pos]) : null;
      if (!pillar || pillar.length !== 2 || pillar[charIndex] !== chars[i]) { ok = false; break; }
      tuples.push({col, pos, ch: chars[i], ko: korean[i]});
    }
    if (!ok) continue;
    tuples.sort((a, b) => a.col - b.col);
    seenIds.add(id);
    output.push({
      id, row, group, kind, label, short_label: shortLabel, summary,
      positions: tuples.map(t => t.pos),
      chars: tuples.map(t => t.ch),
      chars_korean: tuples.map(t => t.ko),
    });
  }
  return output;
}

export function assignTiers(items) {
  const placed = items.map(item => {
    const cols = item.positions.map(pos => POSITIONS.indexOf(pos)).sort((a, b) => a - b);
    return {
      item,
      cols,
      left: cols[0],
      right: cols[cols.length - 1],
      span: cols[cols.length - 1] - cols[0],
      tier: 0,
      dx: Object.fromEntries(cols.map(col => [col, 0])),
    };
  });
  placed.sort((a, b) =>
    a.span - b.span
    || a.left - b.left
    || a.right - b.right
    || GROUP_ORDER[a.item.group] - GROUP_ORDER[b.item.group]
    || a.item.id.localeCompare(b.item.id));

  const tierRanges = [];
  for (const arc of placed) {
    let tier = 0;
    while (tier < tierRanges.length) {
      const clash = tierRanges[tier].some(([l, r]) => !(arc.right <= l || r <= arc.left));
      if (!clash) break;
      tier++;
    }
    if (tier === tierRanges.length) tierRanges.push([]);
    tierRanges[tier].push([arc.left, arc.right]);
    arc.tier = tier;
  }

  // Order legs anchored at each column left-to-right so nested arcs never cross:
  // incoming arcs from the left (ascending tier), middle trio legs, outgoing arcs to the right (descending tier).
  const byCol = new Map();
  for (const arc of placed) {
    for (const col of arc.cols) {
      const role = col === arc.right ? 0 : col === arc.left ? 2 : 1;
      if (!byCol.has(col)) byCol.set(col, []);
      byCol.get(col).push({arc, role});
    }
  }
  for (const [col, legs] of byCol) {
    legs.sort((a, b) =>
      a.role - b.role
      || (a.role === 0 ? a.arc.tier - b.arc.tier
        : a.role === 2 ? b.arc.tier - a.arc.tier
        : a.arc.tier - b.arc.tier)
      || a.arc.item.id.localeCompare(b.arc.item.id));
    const count = legs.length;
    legs.forEach((leg, idx) => {
      leg.slot = idx;
      leg.count = count;
      leg.arc.dx[col] = idx - (count - 1) / 2;
    });
  }
  return {arcs: placed, tierCount: tierRanges.length};
}

export function bandHeight(tierCount) {
  return tierCount > 0 ? BASELINE_PAD + BASE_ARCH_H + (tierCount - 1) * TIER_PITCH + OUTER_PAD : 0;
}

export function formatDetail(item) {
  const glyphs = item.chars.map((ch, i) => `${item.chars_korean[i]}(${ch})`).join("·");
  const posText = item.positions.map(pos => PILLAR_LABELS[pos]).join("·");
  return {
    label: item.label,
    glyphs: `${glyphs} (${posText})`,
    summary: item.summary,
  };
}

function chipBaseLabel(item) {
  const head = item.row === "stem" ? item.label : item.label.replace(/^지지\s+/, "");
  return `${head} · ${item.chars_korean.join("·")}`;
}

export function chipLabels(items) {
  const counts = new Map();
  for (const item of items) {
    const base = chipBaseLabel(item);
    counts.set(base, (counts.get(base) || 0) + 1);
  }
  return items.map(item => {
    const base = chipBaseLabel(item);
    const posShort = item.positions.map(pos => POS_SHORT[pos]).join("·");
    const posFull = item.positions.map(pos => PILLAR_LABELS[pos]).join("·");
    const duplicated = counts.get(base) > 1;
    return {
      id: item.id,
      text: duplicated ? `${base} (${posShort})` : base,
      ariaLabel: duplicated ? `${base} (${posShort} · ${posFull})` : `${base} (${posFull})`,
    };
  });
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

function htmlEl(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function ensureCss() {
  const existing = document.getElementById("natal-relations-css");
  if (existing?.dataset.loaded === "1") return Promise.resolve(true);
  if (cssPromise) return cssPromise;
  existing?.remove();
  cssPromise = new Promise(resolve => {
    const link = document.createElement("link");
    link.id = "natal-relations-css";
    link.rel = "stylesheet";
    link.href = "/assets/natal-relations.css";
    link.addEventListener("load", () => {
      link.dataset.loaded = "1";
      cssPromise = null;
      resolve(true);
    }, {once: true});
    link.addEventListener("error", () => {
      link.remove();
      cssPromise = null;
      resolve(false);
    }, {once: true});
    document.head.append(link);
  });
  return cssPromise;
}

function buildArcPath(xs, yEdge, yRail, isStem) {
  const dir = isStem ? -1 : 1;
  const xL = xs[0];
  const xR = xs[xs.length - 1];
  const span = Math.abs(xR - xL);
  const archH = Math.abs(yRail - yEdge);
  const r = Math.max(4, Math.min(archH - 4, span / 2, 18));
  let d = `M${xL.toFixed(1)},${yEdge.toFixed(1)} `
    + `L${xL.toFixed(1)},${(yRail - dir * r).toFixed(1)} `
    + `Q${xL.toFixed(1)},${yRail.toFixed(1)} ${(xL + r).toFixed(1)},${yRail.toFixed(1)} `
    + `L${(xR - r).toFixed(1)},${yRail.toFixed(1)} `
    + `Q${xR.toFixed(1)},${yRail.toFixed(1)} ${xR.toFixed(1)},${(yRail - dir * r).toFixed(1)} `
    + `L${xR.toFixed(1)},${yEdge.toFixed(1)}`;
  if (xs.length === 3) {
    const xM = xs[1];
    d += ` M${xM.toFixed(1)},${yEdge.toFixed(1)} L${xM.toFixed(1)},${yRail.toFixed(1)}`;
  }
  return d;
}

function clearPillarMarks(pillarsEl) {
  for (const cell of pillarsEl.querySelectorAll(":scope > .pillar")) {
    cell.classList.remove("is-rel-linked", "is-rel-dimmed");
    delete cell.dataset.relGroup;
    delete cell.dataset.relRow;
  }
}

export function mount(page, pillarsEl, result, getChart) {
  activeCleanup?.();
  if (!page || !pillarsEl) return () => {};
  const items = validItems(result);
  if (!items.length) return () => {};

  let disposed = false;
  let observer = null;
  let stemBand = null;
  let branchBand = null;
  let panel = null;
  let selectedId = null;
  let hoveredId = null;
  let onDocKeydown = null;

  const cleanup = () => {
    if (disposed) return;
    disposed = true;
    if (activeCleanup === cleanup) activeCleanup = null;
    observer?.disconnect();
    observer = null;
    if (onDocKeydown) document.removeEventListener("keydown", onDocKeydown);
    onDocKeydown = null;
    stemBand?.remove();
    branchBand?.remove();
    panel?.remove();
    stemBand = branchBand = panel = null;
    page.classList.remove("has-natal-rel");
    pillarsEl.classList.remove("has-rel-stem", "has-rel-branch");
    pillarsEl.style.removeProperty("--rel-stem-h");
    pillarsEl.style.removeProperty("--rel-branch-h");
    pillarsEl.style.removeProperty("--rel-strong-h");
    clearPillarMarks(pillarsEl);
  };
  activeCleanup = cleanup;

  const stemPlan = assignTiers(items.filter(item => item.row === "stem"));
  const branchPlan = assignTiers(items.filter(item => item.row === "branch"));
  const stemH = bandHeight(stemPlan.tierCount);
  const branchH = bandHeight(branchPlan.tierCount);
  const itemById = new Map(items.map(item => [item.id, item]));

  ensureCss().then(ok => {
    if (!ok) { cleanup(); return; }
    if (disposed || getChart() !== result) return;
    if (!pillarsEl.isConnected || !pillarsEl.querySelector(":scope > .pillar")) return;

    page.classList.add("has-natal-rel");
    if (stemH > 0) {
      pillarsEl.classList.add("has-rel-stem");
      pillarsEl.style.setProperty("--rel-stem-h", `${stemH}px`);
    }
    if (branchH > 0) {
      pillarsEl.classList.add("has-rel-branch");
      pillarsEl.style.setProperty("--rel-branch-h", `${branchH}px`);
    }

    const arcNodes = new Map();
    const chipNodes = new Map();

    panel = htmlEl("section", "natal-rel-panel");
    panel.id = "natal-relations";
    panel.setAttribute("aria-label", "원국 기둥 간 관계");

    const head = htmlEl("div", "natal-rel-head");
    head.append(htmlEl("span", "natal-rel-title", "원국 관계"));
    const presentGroups = new Set(items.map(item => item.group));
    const legend = htmlEl("div", "natal-rel-legend");
    for (const [group, label] of GROUP_LABELS) {
      if (!presentGroups.has(group)) continue;
      const entry = htmlEl("span", "natal-rel-legend-item");
      entry.dataset.relGroup = group;
      const swatch = htmlEl("span", "natal-rel-swatch");
      swatch.setAttribute("aria-hidden", "true");
      entry.append(swatch, label);
      legend.append(entry);
    }
    head.append(legend);

    const chips = htmlEl("div", "natal-rel-chips");
    const detail = htmlEl("div", "natal-rel-detail is-idle");
    detail.setAttribute("aria-live", "polite");
    detail.textContent = IDLE_TEXT;

    const syncActive = () => {
      if (disposed) return;
      const activeId = hoveredId ?? selectedId;
      const activeItem = activeId ? itemById.get(activeId) : null;

      for (const [id, node] of arcNodes) {
        const isActive = activeId === id;
        const isSelected = selectedId === id;
        node.classList.toggle("is-active", isActive);
        node.classList.toggle("is-dimmed", Boolean(activeItem) && !isActive);
        node.setAttribute("aria-pressed", String(isSelected));
      }
      for (const [id, btn] of chipNodes) {
        btn.classList.toggle("is-active", activeId === id);
        btn.setAttribute("aria-pressed", String(selectedId === id));
      }

      clearPillarMarks(pillarsEl);
      if (activeItem) {
        const linked = new Set(activeItem.positions);
        const cells = [...pillarsEl.querySelectorAll(":scope > .pillar")];
        cells.forEach((cell, idx) => {
          const pos = POSITIONS[idx];
          if (linked.has(pos)) {
            cell.classList.add("is-rel-linked");
            cell.dataset.relGroup = activeItem.group;
            cell.dataset.relRow = activeItem.row;
          } else {
            cell.classList.add("is-rel-dimmed");
          }
        });
        const formatted = formatDetail(activeItem);
        detail.classList.remove("is-idle");
        detail.dataset.relGroup = activeItem.group;
        const nameEl = htmlEl("strong", "", formatted.label);
        const glyphEl = htmlEl("span", "natal-rel-detail-chars", formatted.glyphs);
        const summaryEl = htmlEl("span", "natal-rel-detail-summary", formatted.summary);
        detail.replaceChildren(nameEl, " · ", glyphEl, " · ", summaryEl);
      } else {
        detail.classList.add("is-idle");
        delete detail.dataset.relGroup;
        detail.textContent = IDLE_TEXT;
      }
    };

    const toggleSelect = id => {
      hoveredId = null;
      selectedId = selectedId === id ? null : id;
      syncActive();
    };

    const bindInteractive = (el, id) => {
      el.addEventListener("click", () => toggleSelect(id));
      el.addEventListener("pointerenter", event => {
        if (event.pointerType === "mouse") {
          hoveredId = id;
          syncActive();
        }
      });
      el.addEventListener("pointerleave", event => {
        if (event.pointerType === "mouse" && hoveredId === id) {
          hoveredId = null;
          syncActive();
        }
      });
    };

    const labels = new Map(chipLabels(items).map(entry => [entry.id, entry]));
    for (const item of items) {
      const btn = htmlEl("button", "natal-rel-chip");
      btn.type = "button";
      btn.dataset.relId = item.id;
      btn.dataset.relGroup = item.group;
      btn.setAttribute("aria-pressed", "false");
      const meta = labels.get(item.id);
      btn.setAttribute("aria-label", meta.ariaLabel);
      const swatch = htmlEl("span", "natal-rel-swatch");
      swatch.setAttribute("aria-hidden", "true");
      btn.append(swatch, meta.text);
      bindInteractive(btn, item.id);
      chipNodes.set(item.id, btn);
      chips.append(btn);
    }

    panel.append(head, chips, detail);
    pillarsEl.after(panel);

    const makeBand = (id, label) => {
      const band = htmlEl("div", "natal-rel-band");
      band.id = id;
      const svg = svgEl("svg", {
        class: "natal-rel-svg",
        role: "group",
        "aria-label": label,
      });
      band.append(svg);
      return {band, svg};
    };

    let stemSvg = null;
    let branchSvg = null;
    if (stemH > 0) {
      const made = makeBand("natal-rel-stem-band", "천간 관계 호선");
      stemBand = made.band;
      stemSvg = made.svg;
      pillarsEl.before(stemBand);
    }
    if (branchH > 0) {
      const made = makeBand("natal-rel-branch-band", "지지 관계 호선");
      branchBand = made.band;
      branchSvg = made.svg;
      pillarsEl.before(branchBand);
    }

    onDocKeydown = event => {
      if (event.key === "Escape" && (selectedId || hoveredId)) {
        selectedId = null;
        hoveredId = null;
        syncActive();
      }
    };
    document.addEventListener("keydown", onDocKeydown);

    const drawBand = (band, svg, plan, width, height, centers, colWidth, isStem) => {
      const focusedId = svg.contains(document.activeElement)
        ? document.activeElement?.closest?.(".natal-rel-arc")?.dataset?.relId || null
        : null;
      svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
      svg.setAttribute("width", String(width));
      svg.setAttribute("height", String(height));
      // Clear previously mounted nodes for this band before redrawing on resize.
      for (const node of svg.querySelectorAll(".natal-rel-arc")) arcNodes.delete(node.dataset.relId);
      svg.replaceChildren();

      const yEdge = isStem ? height : 0;
      const yDot = isStem ? height - BASELINE_PAD : BASELINE_PAD;
      const dir = isStem ? -1 : 1;
      const step = Math.min(6, colWidth * 0.14);
      const legHitW = Math.max(2, Math.min(4, step - 1.5));
      const dotR = Math.min(2.7, Math.max(2, (step - 0.8) / 2));

      const groupNodes = [];
      for (const arc of plan.arcs) {
        const {item} = arc;
        const formatted = formatDetail(item);
        const g = svgEl("g", {
          class: "natal-rel-arc",
          "data-rel-id": item.id,
          "data-rel-group": item.group,
          role: "button",
          tabindex: "0",
          "aria-pressed": "false",
          "aria-label": `${formatted.label} · ${formatted.glyphs} · ${formatted.summary}`,
        });
        const xs = arc.cols.map(col => centers[col] + arc.dx[col] * step);
        const archH = BASELINE_PAD + BASE_ARCH_H + arc.tier * TIER_PITCH;
        const yRail = yEdge + dir * archH;
        const d = buildArcPath(xs, yEdge, yRail, isStem);
        const xL = xs[0];
        const xR = xs[xs.length - 1];
        const cornerR = Math.max(4, Math.min(archH - 4, Math.abs(xR - xL) / 2, 18));
        const railD = `M${(xL + cornerR).toFixed(1)},${yRail.toFixed(1)} L${(xR - cornerR).toFixed(1)},${yRail.toFixed(1)}`;

        g.append(
          svgEl("path", {class: "natal-rel-hit-rail", d: railD}),
          svgEl("path", {class: "natal-rel-hit-leg", d, "stroke-width": legHitW.toFixed(1)}),
          svgEl("path", {class: "natal-rel-path", d}),
        );
        for (const x of xs) {
          g.append(svgEl("circle", {class: "natal-rel-dot", cx: x.toFixed(1), cy: yDot.toFixed(1), r: dotR.toFixed(1)}));
        }

        const pillW = item.short_label.length * 12 + 14;
        const rawCx = (xs[0] + xs[xs.length - 1]) / 2;
        const pillCx = Math.max(pillW / 2 + 2, Math.min(width - pillW / 2 - 2, rawCx));
        const pill = svgEl("g", {class: "natal-rel-pill"});
        pill.append(
          svgEl("rect", {
            class: "natal-rel-pill-bg",
            x: (pillCx - pillW / 2).toFixed(1),
            y: (yRail - PILL_H / 2).toFixed(1),
            width: String(pillW),
            height: String(PILL_H),
            rx: String(PILL_H / 2),
          }),
          Object.assign(svgEl("text", {
            class: "natal-rel-pill-text",
            x: pillCx.toFixed(1),
            y: yRail.toFixed(1),
            "text-anchor": "middle",
            "dominant-baseline": "central",
          }), {textContent: item.short_label}),
        );
        g.append(pill);

        bindInteractive(g, item.id);
        g.addEventListener("keydown", event => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            toggleSelect(item.id);
          }
        });
        arcNodes.set(item.id, g);
        groupNodes.push({tier: arc.tier, g});
      }
      // Paint outer/higher tiers first so inner pills cleanly mask any higher vertical trio leg behind them.
      groupNodes.sort((a, b) => b.tier - a.tier);
      svg.append(...groupNodes.map(entry => entry.g));
      if (focusedId && arcNodes.has(focusedId)) {
        arcNodes.get(focusedId).focus({preventScroll: true});
      }
    };

    const layout = () => {
      if (disposed) return;
      const cells = [...pillarsEl.querySelectorAll(":scope > .pillar")];
      if (!cells.length) return;
      let pillarsRect = pillarsEl.getBoundingClientRect();
      if (pillarsRect.width <= 0) return;

      const confirmedStrongs = cells
        .filter(cell => cell.querySelector(".ch"))
        .map(cell => cell.querySelector("strong"))
        .filter(Boolean);
      if (confirmedStrongs.length && pillarsEl.classList.contains("has-rel-branch")) {
        const targetH = Math.ceil(Math.max(...confirmedStrongs.map(el => el.getBoundingClientRect().height)));
        const nextVal = `${targetH}px`;
        if (targetH > 0 && pillarsEl.style.getPropertyValue("--rel-strong-h") !== nextVal) {
          pillarsEl.style.setProperty("--rel-strong-h", nextVal);
          pillarsRect = pillarsEl.getBoundingClientRect();
        }
      }

      const originRect = page.getBoundingClientRect();
      const width = Math.max(1, Math.round(pillarsRect.width));
      const colWidth = width / cells.length;
      const centers = cells.map(cell => {
        const rect = cell.getBoundingClientRect();
        return (rect.left + rect.width / 2) - pillarsRect.left;
      });
      const sampleStrong = (confirmedStrongs[0] || cells[0].querySelector("strong"))?.getBoundingClientRect();
      if (!sampleStrong) return;
      const leftPx = `${(pillarsRect.left - originRect.left).toFixed(1)}px`;

      if (stemBand && stemSvg) {
        stemBand.style.left = leftPx;
        stemBand.style.top = `${(sampleStrong.top - originRect.top - stemH).toFixed(1)}px`;
        stemBand.style.width = `${width}px`;
        stemBand.style.height = `${stemH}px`;
        drawBand(stemBand, stemSvg, stemPlan, width, stemH, centers, colWidth, true);
      }
      if (branchBand && branchSvg) {
        branchBand.style.left = leftPx;
        branchBand.style.top = `${(sampleStrong.bottom - originRect.top).toFixed(1)}px`;
        branchBand.style.width = `${width}px`;
        branchBand.style.height = `${branchH}px`;
        drawBand(branchBand, branchSvg, branchPlan, width, branchH, centers, colWidth, false);
      }
      syncActive();
    };

    layout();
    document.fonts?.ready?.then(() => { if (!disposed) layout(); });
    if (typeof ResizeObserver === "function") {
      observer = new ResizeObserver(() => layout());
      observer.observe(pillarsEl);
    }
  });

  return cleanup;
}
