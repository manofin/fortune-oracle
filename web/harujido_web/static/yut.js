"use strict";
// Draw one of the 64 lots with three throws. The draw happens in this page only:
// never in its address, browser storage, measurements or shared text.
(() => {
  const VIEW = "yut_v1";
  const TIMEOUT_MS = 8000;
  // Gyeongdo japji counts the sticks that land flat side up: 도 1, 개 2, 걸 3, 윷 4, 모 0.
  // It gives 윷 the same lot as 모.
  const NAMES = ["모", "도", "개", "걸", "윷"];
  const ORDER = ["첫 번째", "두 번째", "세 번째"];
  const FONT = '"Harujido Yut", Pretendard, sans-serif';
  const $ = id => document.getElementById(id);
  const board = $("yut-board"), button = $("yut-throw"), status = $("yut-status"), result = $("yut-result");
  const sticks = [...board.querySelectorAll(".stick")], slots = [...board.querySelectorAll("[data-throw]")];
  const cardStatus = $("card-status"), cardUrl = $("card-url");
  const actions = [$("card-share"), $("card-save"), $("card-link")];
  const SHARE = Object.freeze({
    title: "윷을 세 번 던져, 새해 점사를 받아 보세요",
    text: "조선 사람들이 정초에 보던 윷점 · 하루지도",
    url: document.querySelector("link[rel=canonical]").href + "?ref=share",
  });

  // Fixed markers only. Remove the query before anything can copy the address.
  const params = new URLSearchParams(location.search);
  const only = key => params.getAll(key).length === 1 ? params.get(key) : null;
  let shared = only("ref") === "share";
  let channel = board.dataset.channels.split(" ").includes(only("c")) ? only("c") : null;
  if (location.search) history.replaceState(history.state, "", location.pathname + location.hash);

  let throws = [], draw = 0, card = null, csrf = "";

  async function requestJSON(path, options = {}) {
    const signal = AbortSignal.timeout(TIMEOUT_MS);
    const send = () => fetch(path, {credentials: "same-origin", cache: "no-store", ...options, signal});
    // A late Set-Cookie must not replace a session that another tab just created or deleted.
    const response = path === "/api/session" && navigator.locks?.request
      ? await navigator.locks.request("harujido-session", {signal}, send) : await send();
    return {status: response.status, data: await response.json().catch(() => null)};
  }
  async function session() {
    if (csrf) return csrf;
    const {status: code, data} = await requestJSON("/api/session", {headers: {"X-Harujido-Session": "metrics"}});
    if (code !== 200 || !/^[a-f0-9]{64}$/.test(data?.csrf)) throw new Error("session");
    return csrf = data.csrf;
  }
  // Fixed labels only. Measurement never delays or blocks a throw or a share.
  function measure(event, view = VIEW) {
    void session().then(token => requestJSON("/api/events", {method: "POST", keepalive: true,
      body: JSON.stringify({event, view}),
      headers: {"Content-Type": "application/json", "X-CSRF-Token": token}})).catch(() => {});
  }
  function recordArrival() {
    if (!shared || document.hidden || !navigator.locks?.request) return;
    shared = false;
    measure("shared_link_visit");
  }

  function reset() {
    throws = [];
    draw += 1;
    card = null;
    result.hidden = true;
    document.body.classList.remove("has-result");
    document.querySelector(".is-drawn")?.classList.remove("is-drawn");
    for (const slot of slots) slot.textContent = "–";
    cardStatus.textContent = "";
    cardUrl.hidden = true;
    actions[0].hidden = true;
    actions[1].disabled = true;
    button.textContent = "첫 번째 윷 던지기";
  }

  function throwSticks() {
    const faces = [...crypto.getRandomValues(new Uint8Array(sticks.length))].map(value => value & 1);
    board.classList.remove("is-thrown");
    void board.offsetWidth;
    sticks.forEach((stick, index) => {
      stick.classList.toggle("is-flat", Boolean(faces[index]));
      stick.classList.toggle("is-round", !faces[index]);
    });
    board.classList.add("is-thrown");
    return faces.reduce((sum, face) => sum + face, 0);
  }

  function readLot(names) {
    const row = document.querySelector(`[data-lot="${names.map(name => NAMES.indexOf(name) || 4).join("")}"]`);
    const [text, reading] = row.cells[1].children;
    return {row, text: text.textContent, reading: reading.textContent, translation: row.cells[2].textContent,
      suggestion: row.dataset.suggestion, variant: row.dataset.variant || ""};
  }

  async function showLot() {
    const mine = draw, names = [...throws], lot = readLot(names);
    $("lot-throws").textContent = names.join(" · ");
    $("lot-title").textContent = lot.translation;
    $("lot-text").textContent = lot.text;
    $("lot-reading").textContent = lot.reading;
    $("lot-suggestion").textContent = lot.suggestion;
    $("lot-other").textContent = lot.variant;
    $("lot-variant").hidden = !lot.variant;
    lot.row.classList.add("is-drawn");
    result.hidden = false;
    document.body.classList.add("has-result");
    button.textContent = "처음부터 다시 던지기";
    $("lot-title").focus();
    if (channel) { measure("channel_visit", channel); channel = null; }
    try {
      const next = await drawCard(names, lot);
      if (mine !== draw) return;
      next.paint($("yut-card"));
      card = new File([next.blob], "harujido-yut.png", {type: "image/png"});
      actions[0].hidden = !(typeof navigator.share === "function" && navigator.canShare?.({files: [card]}));
      actions[1].disabled = false;
      actions[1].classList.toggle("button-primary", actions[0].hidden);
    } catch (_) {
      if (mine === draw) cardStatus.textContent = "카드를 만들지 못했어요. 페이지 링크는 복사할 수 있어요.";
    }
  }

  async function drawCard(names, lot) {
    const home = SHARE.url.replace(/^https?:\/\//, "").replace(/\?.*$/, "");
    const copy = ["하루지도", "조선의 새해 윷점", names.join(" · "), lot.text, lot.reading, lot.translation,
      "하루지도가 덧붙인 말", lot.suggestion, "당신의 새해 점사는 무엇일까요?", home, "오락과 자기성찰을 위한 참고 · 결과 예측 아님"];
    const compass = new Image();
    compass.src = "/assets/icons/compass-full-light.svg";
    // Loading both families with the full copy would also fetch every Pretendard chunk it touches.
    await Promise.all([compass.decode(), document.fonts.load("40px Pretendard", "하루"),
      document.fonts.load('40px "Harujido Yut"', copy.join(""))]);
    const canvas = document.createElement("canvas");
    canvas.width = 1080; canvas.height = 1350;
    const ctx = canvas.getContext("2d");
    const colors = {paper: "#f6f2ea", ink: "#192f29", muted: "#53675c", panel: "#17241d", light: "#faf7f1",
      sage: "#a3d5b8", sun: "#f0c77d", rule: "#ddd5c5"};
    const text = (value, x, y, size, color = colors.ink, weight = 400, align = "left", limit = 936) => {
      ctx.fillStyle = color; ctx.textAlign = align;
      do {
        ctx.font = `${weight} ${size}px ${FONT}`;
        if ("letterSpacing" in ctx) ctx.letterSpacing = `${(-0.03 * size).toFixed(2)}px`;
      } while (ctx.measureText(value).width > limit && --size > 20);
      ctx.fillText(value, x, y);
    };
    ctx.fillStyle = colors.paper; ctx.fillRect(0, 0, 1080, 1350);
    ctx.drawImage(compass, 72, 59, 52, 52);
    text(copy[0], 144, 94, 28, colors.ink, 740);
    text(copy[1], 1008, 94, 30, colors.muted, 500, "right");
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 131, 936, 2);
    ctx.fillStyle = colors.panel; ctx.beginPath(); ctx.roundRect(64, 176, 952, 700, 20); ctx.fill();
    text(copy[2], 540, 274, 44, colors.sun, 650, "center");
    [...lot.text].forEach((glyph, index) => text(glyph, 540 + (index - 1.5) * 190, 510, 164, colors.light, 400, "center"));
    text(copy[4], 540, 608, 38, colors.sage, 500, "center");
    text(copy[5], 540, 762, 58, colors.light, 720, "center", 840);
    text(copy[6], 72, 956, 32, colors.muted, 600);
    text(copy[7], 72, 1016, 42, colors.ink, 620);
    text(copy[8], 72, 1150, 44, colors.ink, 700);
    text(copy[9], 72, 1204, 32, colors.muted, 500);
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 1256, 936, 2);
    text(copy[10], 72, 1308, 36, colors.ink);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("card");
    return {blob, paint(target) {
      target.width = 1080; target.height = 1350;
      target.getContext("2d").drawImage(canvas, 0, 0);
      target.setAttribute("aria-label", `윷점 공유 카드. ${names.join(", ")}. ${lot.translation} ${lot.suggestion}`);
    }};
  }

  button.addEventListener("click", () => {
    if (throws.length === 3) reset();
    const name = NAMES[throwSticks()], order = ORDER[throws.length];
    slots[throws.length].textContent = name;
    throws.push(name);
    status.textContent = `${order} 던진 윷은 ${name}${name === "걸" || name === "윷" ? "이에요" : "예요"}.`;
    if (throws.length === 3) void showLot();
    else button.textContent = `${ORDER[throws.length]} 윷 던지기`;
  });

  actions[0].addEventListener("click", async () => {
    if (!card) return;
    const shown = card;
    measure("share_requested");
    try {
      await navigator.share({files: [card], title: SHARE.title, text: `${SHARE.text} ${SHARE.url}`});
      if (card === shown) cardStatus.textContent = "공유 화면에 카드를 전달했어요.";
    } catch (error) {
      if (card === shown) cardStatus.textContent = error?.name === "AbortError" ? "공유를 취소했어요."
        : "공유하지 못했어요. 이미지를 저장해서 보내 주세요.";
    }
  });
  actions[1].addEventListener("click", () => {
    if (!card) return;
    measure("share_requested");
    const url = URL.createObjectURL(card), link = document.createElement("a");
    link.href = url; link.download = card.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    cardStatus.textContent = "이미지 저장을 시작했어요.";
  });
  actions[2].addEventListener("click", async () => {
    measure("share_requested");
    try {
      await navigator.clipboard.writeText(SHARE.url);
      cardStatus.textContent = "링크를 복사했어요.";
    } catch (_) {
      cardStatus.textContent = "아래 링크를 직접 복사해 주세요.";
      cardUrl.value = SHARE.url;
      cardUrl.hidden = false;
      cardUrl.select();
    }
  });

  // A session deleted in another tab must not be reused for a later count.
  try {
    new BroadcastChannel("harujido-browser-state").onmessage = event => {
      if (event.data === "profile-invalidated") csrf = "";
    };
  } catch (_) { /* The next count simply fails without affecting the page. */ }
  document.addEventListener("visibilitychange", recordArrival);
  reset();
  button.disabled = false;
  recordArrival();
})();
