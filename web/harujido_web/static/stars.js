"use strict";
// Find a birth mansion from a birthday. The date and result stay in this page:
// never in a request, its address, browser storage, measurements or shared text.

// Read the public month table of birth-calendar.js backwards: solar date to Korean lunar date.
function lunarDate(iso, {first, years}) {
  const [year, month, day] = iso.split("-").map(Number), firstYear = Number(first.slice(0, 4));
  const dayOfYear = (y, m, d) => (Date.UTC(y, m - 1, d) - Date.UTC(y, 0, 0)) / 86400000;
  let lunarYear = year, count = dayOfYear(year, month, day);
  if (count < years[year - firstYear]?.[1][0]) count += dayOfYear(--lunarYear, 12, 31);
  const row = years[lunarYear - firstYear];
  if (!row) return null;
  const [leapMonth, starts] = row;
  const index = starts.filter(start => start <= count).length - 1;
  const later = leapMonth > 0 && index >= leapMonth;
  return {year: lunarYear, month: index + 1 - Number(later), day: count - starts[index] + 1,
    leap: later && index === leapMonth};
}
// The sutra fixes the mansion of each month's full moon and moves one mansion a day.
function birthMansion(month, day, order, fullMoons) {
  return order[(order.indexOf(fullMoons[month - 1]) + day - 15 + order.length) % order.length];
}

(() => {
  const VIEW = "stars_v1";
  const TIMEOUT_MS = 8000;
  const FONT = '"Harujido Stars", Pretendard, sans-serif';
  const $ = id => document.getElementById(id);
  const form = $("star-form"), date = $("star-date"), leap = $("star-leap"), submit = $("star-submit");
  const result = $("star-result"), problem = $("star-error"), lunarNote = $("star-lunar");
  const cardStatus = $("card-status"), cardUrl = $("card-url");
  const actions = [$("card-share"), $("card-save"), $("card-link")];
  const months = JSON.parse(document.querySelector("script[data-months]").dataset.months);
  const entries = new Map([...document.querySelectorAll("[data-star]")].map(entry => [entry.dataset.star, entry]));
  const ringTitle = document.querySelector(".ring-title"), ringNote = document.querySelector(".ring-note");
  const ringDefault = [ringTitle.textContent, ringNote.textContent];
  const order = [...entries.keys()], fullMoons = form.dataset.fullMoons;
  const calendar = {get value() { return form.elements.calendar.value; }};
  const SHARE = Object.freeze({
    title: "옛 별자리 스물일곱, 당신은 어느 별에 태어났을까?",
    text: "생일로 찾는 숙요경의 별자리 · 하루지도",
    url: document.querySelector("link[rel=canonical]").href + "?ref=share",
  });

  // Fixed markers only. Remove the query before anything can copy the address.
  const params = new URLSearchParams(location.search);
  const only = key => params.getAll(key).length === 1 ? params.get(key) : null;
  let shared = only("ref") === "share";
  let channel = form.dataset.channels.split(" ").includes(only("c")) ? only("c") : null;
  if (location.search) history.replaceState(history.state, "", location.pathname + location.hash);

  let shows = 0, card = null, csrf = "", generation = 0;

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
    const mine = generation;
    const {status: code, data} = await requestJSON("/api/session", {headers: {"X-Harujido-Session": "metrics"}});
    if (code !== 200 || !/^[a-f0-9]{64}$/.test(data?.csrf)) throw new Error("session");
    // Another tab may have deleted this session while the reply was on its way.
    if (mine === generation) csrf = data.csrf;
    return data.csrf;
  }
  // Fixed labels only. Measurement never delays or blocks a result or a share.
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

  const nameOf = star => `${entries.get(star).dataset.name}(${star})`;
  const koreanDay = ({month, day, leap: leapMonth}) => `${leapMonth ? "윤" : ""}${month}월 ${day}일`;
  const parseDate = value => {
    const match = /^(\d{4})(-?)(\d{2})\2(\d{2})$/.exec(value);
    return match && `${match[1]}-${match[3]}-${match[4]}`;
  };

  function reset() {
    shows += 1;
    card = null;
    result.hidden = true;
    document.body.classList.remove("has-result");
    document.querySelector(".is-mine")?.classList.remove("is-mine");
    [ringTitle.textContent, ringNote.textContent] = ringDefault;
    for (const id of ["result-date", "result-name", "result-keyword", "result-shape", "result-leap", "result-source",
      "result-softened", "result-method", "star-error", "card-status"]) $(id).textContent = "";
    $("result-sky").replaceChildren();
    $("result-reading").replaceChildren();
    for (const details of result.querySelectorAll("details")) details.open = false;
    const canvas = $("star-card");
    canvas.getContext("2d")?.clearRect(0, 0, canvas.width, canvas.height);
    canvas.setAttribute("aria-label", "별자리 공유 카드");
    cardUrl.hidden = true;
    actions[0].hidden = true;
    actions[1].disabled = true;
  }

  const datePreview = HarujidoBirthCalendar.attach({calendar, leap, date, parse: parseDate,
    noteClass: "birth-preview", errorClass: "birth-preview-error", afterDayChange: describe});
  // Both calendars end in one lunar date, or a reason why there is none.
  function readDate() {
    const iso = parseDate(date.value.trim());
    if (!iso || date.validity.customError) return null;
    if (calendar.value === "solar") return lunarDate(iso, months);
    const [year, month, day] = iso.split("-").map(Number);
    return {year, month, day, leap: leap.checked};
  }
  // A new day can make a date valid. It must not clear a result that is still right.
  function describe() {
    date.placeholder = calendar.value === "lunar" ? "예) 19870823" : "예) 19920308";
    const lunar = calendar.value === "solar" && readDate();
    lunarNote.textContent = lunar ? `음력 ${lunar.year}년 ${koreanDay(lunar)}로 찾아요` : "";
    lunarNote.hidden = !lunar;
    submit.disabled = date.validity.customError;
  }
  function refresh() {
    datePreview.refresh();
    describe();
    reset();
  }

  async function showStar(lunar) {
    const star = birthMansion(lunar.month, lunar.day, order, fullMoons), entry = entries.get(star);
    const {keyword} = entry.dataset, sky = entry.querySelector("svg");
    const full = fullMoons[lunar.month - 1], steps = lunar.day - 15;
    $("result-date").textContent = `음력 ${koreanDay(lunar)}에 태어난 사람의 별자리`;
    $("result-name").textContent = `${nameOf(star)} 별자리`;
    $("result-keyword").textContent = keyword;
    $("result-sky").replaceChildren(sky.cloneNode(true));
    $("result-shape").textContent = entry.querySelector("[data-shape]").textContent;
    $("result-reading").replaceChildren(...[...entry.querySelector("[data-reading]").children].map(node => node.cloneNode(true)));
    $("result-leap").textContent = lunar.leap ? `윤${lunar.month}월에 태어났다면 ${lunar.month}월과 같은 규칙으로 찾아요. 숙요경에는 윤달을 따로 세는 법이 나오지 않아 하루지도가 정한 기준이에요.` : "";
    $("result-leap").hidden = !lunar.leap;
    $("result-source").textContent = entry.querySelector("[data-source]").textContent;
    $("result-softened").textContent = ("softened" in entry.dataset
      ? "성격을 나쁘게 단정하거나 건강·가족을 점치는 말은 풀이에 옮기지 않았어요. 하루지도 풀이는 남은 내용을 오늘의 생활에 맞춰 새로 썼어요."
      : "하루지도 풀이는 이 내용을 오늘의 생활에 맞춰 새로 썼어요.");
    $("result-method").textContent = `숙요경은 음력 ${lunar.month}월 보름의 별자리를 ${nameOf(full)}로 정했어요. `
      + (steps ? `거기서 ${Math.abs(steps)}일을 ${steps > 0 ? "앞으로" : "거꾸로"} 세면 ${nameOf(star)}예요.` : "보름에 태어나 그 별자리 그대로예요.")
      + " 날짜는 자정에 바뀌는 것으로 봤어요.";
    document.querySelector(`[data-cell="${star}"]`).classList.add("is-mine");
    ringTitle.textContent = nameOf(star);
    ringNote.textContent = keyword;
    result.hidden = false;
    document.body.classList.add("has-result");
    $("result-title").focus();
    if (channel) { measure("channel_visit", channel); channel = null; }
    const mine = shows;
    try {
      const next = await drawCard(nameOf(star), keyword, sky);
      if (mine !== shows) return;
      next.paint($("star-card"));
      card = new File([next.blob], "harujido-stars.png", {type: "image/png"});
      actions[0].hidden = !(typeof navigator.share === "function" && navigator.canShare?.({files: [card]}));
      actions[1].disabled = false;
      actions[1].classList.toggle("button-primary", actions[0].hidden);
    } catch (_) {
      if (mine === shows) cardStatus.textContent = "카드를 만들지 못했어요. 페이지 링크는 복사할 수 있어요.";
    }
  }

  // The card receives a mansion only, never the birthday.
  async function drawCard(name, keyword, sky) {
    const home = SHARE.url.replace(/^https?:\/\//, "").replace(/\?.*$/, "");
    const copy = ["하루지도", "숙요경으로 찾은 내 별자리", "옛 별자리 스물일곱 가운데", `나는 ${name} 별자리에 태어났다.`,
      keyword, "당신은 어느 별에 태어났을까?", home, "오락과 자기성찰을 위한 참고 · 결과 예측 아님"];
    const compass = new Image();
    compass.src = "/assets/icons/compass-full-light.svg";
    // Loading both families with the full copy would also fetch every Pretendard chunk it touches.
    await Promise.all([compass.decode(), document.fonts.load("40px Pretendard", "하루"),
      document.fonts.load('40px "Harujido Stars"', copy.join(""))]);
    const canvas = document.createElement("canvas");
    canvas.width = 1080; canvas.height = 1350;
    const ctx = canvas.getContext("2d");
    const colors = {paper: "#f6f2ea", ink: "#192f29", muted: "#53675c", green: "#174d3d", panel: "#17241d",
      ring: "#2b4136", light: "#faf7f1", line: "#7f9c8b", star: "#f0c77d", rule: "#ddd5c5"};
    const text = (value, x, y, size, color = colors.ink, weight = 400, align = "left") => {
      ctx.fillStyle = color; ctx.textAlign = align;
      do {
        ctx.font = `${weight} ${size}px ${FONT}`;
        if ("letterSpacing" in ctx) ctx.letterSpacing = `${(-0.03 * size).toFixed(2)}px`;
      } while (ctx.measureText(value).width > 936 && --size > 20);
      ctx.fillText(value, x, y);
    };
    ctx.fillStyle = colors.paper; ctx.fillRect(0, 0, 1080, 1350);
    ctx.drawImage(compass, 72, 59, 52, 52);
    text(copy[0], 144, 94, 28, colors.ink, 740);
    text(copy[1], 1008, 94, 30, colors.muted, 500, "right");
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 131, 936, 2);
    text(copy[2], 72, 224, 50, colors.ink, 700);
    text(copy[3], 72, 304, 66, colors.green, 740);
    ctx.fillStyle = colors.panel; ctx.beginPath(); ctx.roundRect(64, 356, 952, 720, 20); ctx.fill();
    ctx.strokeStyle = colors.ring; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(540, 648, 232, 0, 2 * Math.PI); ctx.stroke();
    ctx.fillStyle = colors.ring; ctx.fillRect(112, 944, 856, 2);
    const dots = [...sky.querySelectorAll("circle")].map(dot => ({
      x: Number(dot.getAttribute("cx")), y: Number(dot.getAttribute("cy")), r: Number(dot.getAttribute("r")),
    }));
    const xs = dots.map(dot => dot.x), ys = dots.map(dot => dot.y);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    const spanX = maxX - minX, spanY = maxY - minY;
    const midX = (minX + maxX) / 2, midY = (minY + maxY) / 2;
    const narrow = (spanX / Math.max(spanY, 1)) < 0.35;
    const targetW = 640, targetH = narrow ? 340 : 388;
    const scale = Math.min(targetW / Math.max(spanX, 1), targetH / Math.max(spanY, 1), 3.1);
    const px = x => 540 + (x - midX) * scale;
    const py = y => 648 + (y - midY) * scale;
    const radiusScale = Math.min(scale, 2.75) * (narrow ? 1.25 : 1);
    ctx.strokeStyle = colors.line; ctx.lineWidth = narrow ? 4.5 : 4; ctx.lineCap = "round";
    for (const line of sky.querySelectorAll("line")) {
      ctx.beginPath(); ctx.moveTo(px(Number(line.getAttribute("x1"))), py(Number(line.getAttribute("y1"))));
      ctx.lineTo(px(Number(line.getAttribute("x2"))), py(Number(line.getAttribute("y2")))); ctx.stroke();
    }
    ctx.fillStyle = colors.star;
    for (const dot of dots) {
      ctx.beginPath(); ctx.arc(px(dot.x), py(dot.y), Math.max(narrow ? 6.5 : 5.5, dot.r * radiusScale), 0, 2 * Math.PI); ctx.fill();
    }
    text(copy[4], 540, 1028, 54, colors.light, 700, "center");
    text(copy[5], 72, 1160, 44, colors.ink, 700);
    text(copy[6], 72, 1212, 32, colors.muted, 500);
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 1256, 936, 2);
    text(copy[7], 72, 1308, 36, colors.ink);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("card");
    return {blob, paint(target) {
      target.width = 1080; target.height = 1350;
      target.getContext("2d").drawImage(canvas, 0, 0);
      target.setAttribute("aria-label", `별자리 공유 카드. ${copy[3]} ${keyword}`);
    }};
  }

  date.addEventListener("input", refresh);
  leap.addEventListener("change", refresh);
  for (const choice of form.elements.calendar) choice.addEventListener("change", refresh);
  form.addEventListener("submit", event => {
    event.preventDefault();
    refresh();
    const lunar = readDate();
    if (lunar) return void showStar(lunar);
    if (!date.validity.customError) {
      problem.textContent = parseDate(date.value.trim())
        ? "양력은 1900년 1월 31일부터 찾을 수 있어요."
        : "생년월일을 숫자 8자리로 입력해 주세요. 예를 들어 1992년 3월 8일은 19920308이에요.";
      date.setAttribute("aria-invalid", "true");
    }
    date.focus();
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
    const mine = shows;
    measure("share_requested");
    try {
      await navigator.clipboard.writeText(SHARE.url);
      if (mine === shows) cardStatus.textContent = "링크를 복사했어요.";
    } catch (_) {
      if (mine !== shows) return;
      cardStatus.textContent = "아래 링크를 직접 복사해 주세요.";
      cardUrl.value = SHARE.url;
      cardUrl.hidden = false;
      cardUrl.select();
    }
  });

  // Deleting information in another tab also clears the birthday typed here.
  function forget() {
    generation += 1;
    csrf = "";
    form.reset();
    refresh();
  }
  try {
    new BroadcastChannel("harujido-browser-state").onmessage = event => {
      if (event.data === "profile-invalidated") forget();
    };
  } catch (_) { /* Restored pages also start clean below. */ }
  addEventListener("pageshow", event => { if (event.persisted) forget(); });
  document.addEventListener("visibilitychange", recordArrival);
  refresh();
  recordArrival();
})();
