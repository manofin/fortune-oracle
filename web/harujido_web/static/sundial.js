"use strict";
// Compare one birth on the civil and true solar clocks. The input and result stay
// in this page: never in its address, browser storage, measurements or shared text.
(() => {
  const VIEW = "sundial_v1";
  const TIMEOUT_MS = 8000;
  const HOURS = "자축인묘진사오미신유술해";
  const ANIMALS = ["쥐", "소", "호랑이", "토끼", "용", "뱀", "말", "양", "원숭이", "닭", "개", "돼지"];
  const PILLAR = /^[갑을병정무기경신임계][자축인묘진사오미신유술해]$/;
  const $ = id => document.getElementById(id);
  const form = $("sundial-form"), date = $("sundial-date"), hour = $("sundial-hour"), minute = $("sundial-minute");
  const calendar = $("sundial-calendar"), leap = $("sundial-leap"), city = $("sundial-city"), submit = $("sundial-submit");
  const result = $("sundial-result"), problem = $("sundial-error"), status = $("card-status"), cardUrl = $("card-url");
  const actions = [$("card-share"), $("card-save"), $("card-link")];
  const SHARE = Object.freeze({
    title: "조선의 해시계로 보면, 당신은 몇 시에 태어났을까?",
    text: "시계와 해시계로 본 태어난 시 비교 · 하루지도",
    url: document.querySelector("link[rel=canonical]").href + "?ref=share",
  });

  // Fixed markers only. Remove the query before anything can copy the address.
  const params = new URLSearchParams(location.search);
  const only = key => params.getAll(key).length === 1 ? params.get(key) : null;
  let shared = only("ref") === "share";
  let channel = form.dataset.channels.split(" ").includes(only("c")) ? only("c") : null;
  if (location.search) history.replaceState(history.state, "", location.pathname + location.hash);

  let csrf = "", generation = 0, request = null, card = null;

  async function requestJSON(path, options = {}, signal = null) {
    const timeout = AbortSignal.timeout(TIMEOUT_MS);
    const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
    const send = () => fetch(path, {credentials: "same-origin", cache: "no-store", ...options, signal: combined});
    // A late Set-Cookie must not replace a session that another tab just created or deleted.
    const response = path === "/api/session" && navigator.locks?.request
      ? await navigator.locks.request("harujido-session", {signal: combined}, send) : await send();
    let data = null;
    try { data = await response.json(); } catch (error) { if (combined.aborted) throw error; }
    return {status: response.status, data};
  }
  async function session() {
    if (csrf) return csrf;
    const mine = generation;
    const {status: code, data} = await requestJSON("/api/session", {headers: {"X-Harujido-Session": "metrics"}});
    if (code !== 200 || !/^[a-f0-9]{64}$/.test(data?.csrf)) throw new Error("session");
    if (mine === generation) csrf = data.csrf;
    return data.csrf;
  }
  function post(path, token, body, options = {}, signal = null) {
    return requestJSON(path, {method: "POST", body: JSON.stringify(body), ...options,
      headers: {"Content-Type": "application/json", "X-CSRF-Token": token}}, signal);
  }
  // Measurement never delays or blocks the calculation or a share.
  function measure(event, view = VIEW) {
    void session().then(token => post("/api/events", token, {event, view}, {keepalive: true})).catch(() => {});
  }
  function recordArrival() {
    if (!shared || document.hidden || !navigator.locks?.request) return;
    shared = false;
    measure("shared_link_visit");
  }

  function element(tag, text, className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
  }
  const hourName = branch => `${branch}시`;
  const animal = branch => ANIMALS[HOURS.indexOf(branch)];

  function turnHand(hand, time) {
    hand.toggleAttribute("hidden", !time);
    if (!time) return;
    const [h, m] = time.split(":").map(Number);
    // Noon casts its shadow north (up); the shadow then moves clockwise all day.
    hand.setAttribute("transform", `rotate(${(h * 60 + m) / 4 - 180} 160 160)`);
  }
  function drawDial(clock = null, sundial = null) {
    for (const path of document.querySelectorAll("[data-hour]")) {
      path.classList.toggle("is-clock", path.dataset.hour === clock?.hour);
      path.classList.toggle("is-sun", path.dataset.hour === sundial?.hour);
    }
    for (const label of document.querySelectorAll("[data-label]")) {
      label.classList.toggle("is-sun", label.dataset.label === sundial?.hour);
    }
    turnHand($("dial-clock"), clock?.time);
    turnHand($("dial-sun"), sundial?.time);
    $("dial-caption").textContent = clock
      ? `점선은 시계 ${clock.time} ${hourName(clock.hour)}, 실선은 해시계 ${sundial.time} ${hourName(sundial.hour)}`
      : "해 그림자가 가리키는 열두 시진";
  }

  function reset() {
    request?.abort();
    request = card = null;
    result.hidden = true;
    document.body.classList.remove("has-result");
    cardUrl.hidden = true;
    for (const id of ["result-title", "result-summary", "result-meridian", "card-status", "sundial-error"]) $(id).textContent = "";
    $("result-rows").replaceChildren();
    $("result-offsets").replaceChildren();
    result.querySelector("details").open = false;
    const canvas = $("sundial-card");
    canvas.getContext("2d")?.clearRect(0, 0, canvas.width, canvas.height);
    canvas.setAttribute("aria-label", "해시계 공유 카드");
    for (const input of [hour, minute, city]) input.removeAttribute("aria-invalid");
    if (!date.validity.customError) date.removeAttribute("aria-invalid");
    submit.textContent = "해시계 시각 보기";
    form.setAttribute("aria-busy", "false");
    drawDial();
    render();
  }
  function render() {
    submit.disabled = Boolean(request) || date.validity.customError;
    for (const button of actions.slice(0, 2)) button.disabled = !card;
  }
  function forget(message = "") {
    ++generation;
    csrf = "";
    reset();
    problem.textContent = message;
  }

  const parseDate = value => {
    const match = /^(\d{4})(-?)(\d{2})\2(\d{2})$/.exec(value);
    return match && `${match[1]}-${match[3]}-${match[4]}`;
  };
  const datePreview = HarujidoBirthCalendar.attach({calendar, leap, date, parse: parseDate,
    noteClass: "birth-preview", errorClass: "birth-preview-error", afterDayChange: render});
  const labels = {major: "국내 주요 도시", domestic: "국내 도시 (가나다순)", overseas: "해외 주요 도시"};
  const places = new Map();
  for (const [key, cities] of Object.entries(HarujidoBirthCities)) {
    const group = document.createElement("optgroup");
    group.label = labels[key];
    for (const [name, , longitude, timezone = "Asia/Seoul"] of cities) {
      places.set(name, {timezone, solar_longitude: longitude});
      group.append(new Option(name, name));
    }
    city.append(group);
  }
  function refreshDate() {
    date.placeholder = calendar.value === "lunar" ? "예) 19870823" : "예) 19920308";
    datePreview.refresh();
    reset();
  }
  date.addEventListener("input", reset);
  for (const input of [hour, minute]) input.addEventListener("input", event => {
    reset();
    if (input === hour && !event.isComposing && hour.value.length === 2) minute.focus();
  });
  calendar.addEventListener("change", refreshDate);
  leap.addEventListener("change", refreshDate);
  city.addEventListener("change", reset);

  function invalid(input, message) {
    problem.textContent = message;
    input.setAttribute("aria-invalid", "true");
    input.focus();
    return null;
  }
  function readForm() {
    const birth = parseDate(date.value.trim());
    if (!birth) return invalid(date, "생년월일을 숫자 8자리로 입력해 주세요. 예를 들어 1992년 3월 8일은 19920308이에요.");
    if (datePreview.refresh()?.error) { date.focus(); return null; }
    const h = hour.value.trim(), m = minute.value.trim();
    if (!/^([01]?\d|2[0-3])$/.test(h)) return invalid(hour, "태어난 시를 0~23으로 입력해 주세요. 오후 3시는 15예요.");
    if (!/^[0-5]?\d$/.test(m)) return invalid(minute, "태어난 분을 0~59로 입력해 주세요.");
    const place = places.get(city.value);
    if (!place) return invalid(city, "태어난 도시를 골라 주세요. 해시계 시각은 도시마다 달라요.");
    return {birth_date: birth, birth_time: `${h.padStart(2, "0")}:${m.padStart(2, "0")}`, ...place,
      birth_calendar: calendar.value, birth_leap_month: leap.checked};
  }
  function validResult(data) {
    const face = value => /^\d{2}:\d{2}$/.test(value?.time) && value.hour?.length === 1 && HOURS.includes(value.hour)
      && PILLAR.test(value.day_pillar) && PILLAR.test(value.hour_pillar) && value.hour_pillar[1] === value.hour;
    return data?.ok === true && data.computed === true && face(data.clock) && face(data.sundial)
      && [-1, 0, 1].includes(data.day_shift) && Number.isFinite(data.standard_meridian)
      && ["longitude", "equation", "daylight", "total"].every(key => Number.isFinite(data.offsets?.[key]));
  }

  function showResult(data) {
    const {clock, sundial, offsets} = data;
    const changed = clock.hour !== sundial.hour;
    const shift = {"-1": "전날 ", "0": "", "1": "다음 날 "}[data.day_shift];
    $("result-title").textContent = `해시계로${changed ? "는" : "도"} ${animal(sundial.hour)}의 시간, ${hourName(sundial.hour)}예요`;
    $("result-summary").textContent = changed
      ? `시계로는 ${hourName(clock.hour)}지만 해시계로 보면 시진이 바뀌어요.`
      : "해시계로 봐도 시진은 그대로예요.";
    // The equation of time is an approximation and one point stands for the whole city.
    const [h, m] = sundial.time.split(":").map(Number), past = (h * 60 + m + 60) % 120;
    $("result-edge").hidden = past > 1 && past < 118;
    const rows = [["시각", clock.time, shift + sundial.time], ["시진", hourName(clock.hour), hourName(sundial.hour)],
      ["시주", clock.hour_pillar, sundial.hour_pillar], ["일주", clock.day_pillar, sundial.day_pillar]];
    $("result-rows").replaceChildren(...rows.map(([name, before, after], index) => {
      const row = document.createElement("tr"), head = element("th", name);
      head.scope = "row";
      row.append(head, element("td", before), element("td", after, index && before !== after ? "is-changed" : ""));
      return row;
    }));
    const minutes = value => `${value < 0 ? "−" : value > 0 ? "+" : ""}${Math.abs(value).toFixed(1)}분`;
    $("result-offsets").replaceChildren(...[["태어난 도시의 경도", offsets.longitude],
      ["그날의 균시차", offsets.equation], ...(offsets.daylight ? [["서머타임", offsets.daylight]] : []),
      ["시계 시각과의 차이", offsets.total]].flatMap(([name, value]) => [element("dt", name), element("dd", minutes(value))]));
    // The engine picks the nearest equivalent meridian, which can lie beyond ±180°.
    const meridian = ((data.standard_meridian + 540) % 360) - 180;
    $("result-meridian").textContent = `경도 차이는 당시 표준시의 기준선인 ${meridian < 0 ? "서경" : "동경"} ${Number(Math.abs(meridian).toFixed(1))}°를 기준으로 계산했어요. 균시차는 근사식이라 해시계 시각은 1분쯤 다를 수 있어요. 시주와 일주는 태어난 시와 날의 두 글자예요.`;
    drawDial(clock, sundial);
    result.hidden = false;
    document.body.classList.add("has-result");
    $("result-title").focus();
  }

  // The card receives two hour names only, never the times, date, city or pillars.
  async function drawCard(canvas, clock, sundial) {
    const changed = clock !== sundial;
    const home = SHARE.url.replace(/^https?:\/\//, "").replace(/\?.*$/, "");
    const title = `${animal(sundial)}의 시간에 태어났다.`;
    const facts = changed ? `시계로는 ${hourName(clock)}, 해시계로는 ${hourName(sundial)}`
      : `시계로도 해시계로도 ${hourName(sundial)}`;
    const copy = ["하루지도", "해시계로 본 나의 시", "조선의 해시계로 보면,", "나는 " + title, facts, HOURS,
      "당신은 몇 시에 태어났을까?", home, "오락과 자기성찰을 위한 참고 · 결과 예측 아님"];
    const compass = new Image();
    compass.src = "/assets/icons/compass-full-light.svg";
    await Promise.all([compass.decode(), document.fonts.load("40px Pretendard", copy.join(""))]);
    const scratch = document.createElement("canvas");
    scratch.width = 1080; scratch.height = 1350;
    const ctx = scratch.getContext("2d");
    const colors = {paper: "#f6f2ea", ink: "#192f29", muted: "#53675c", green: "#174d3d", light: "#faf7f1",
      sage: "#a3d5b8", panel: "#17241d", day: "#31493c", night: "#22332a", sun: "#f0c77d", rule: "#ddd5c5"};
    ctx.fillStyle = colors.paper; ctx.fillRect(0, 0, 1080, 1350);
    const text = (value, x, y, size, color = colors.ink, weight = 400, align = "left", limit = 936) => {
      ctx.fillStyle = color; ctx.textAlign = align;
      do {
        ctx.font = `${weight} ${size}px Pretendard, sans-serif`;
        if ("letterSpacing" in ctx) ctx.letterSpacing = `${(-0.03 * size).toFixed(2)}px`;
      } while (ctx.measureText(value).width > limit && --size > 20);
      ctx.fillText(value, x, y);
    };
    ctx.drawImage(compass, 72, 59, 52, 52);
    text(copy[0], 144, 94, 28, colors.ink, 740);
    text(copy[1], 1008, 94, 30, colors.muted, 500, "right");
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 131, 936, 2);
    text(copy[2], 72, 224, 60, colors.ink, 700);
    text(copy[3], 72, 304, 66, colors.green, 740);
    ctx.fillStyle = colors.panel; ctx.beginPath(); ctx.roundRect(64, 356, 952, 720, 20); ctx.fill();
    const x = 540, y = 654, outer = 262, inner = 178, step = Math.PI / 6;
    [...HOURS].forEach((branch, index) => {
      const angle = Math.PI / 2 + index * step, sun = branch === sundial;
      ctx.beginPath();
      ctx.arc(x, y, outer, angle - step / 2 + .012, angle + step / 2 - .012);
      ctx.arc(x, y, inner, angle + step / 2 - .012, angle - step / 2 + .012, true);
      ctx.closePath();
      ctx.fillStyle = sun ? colors.sun : index > 3 && index < 9 ? colors.day : colors.night; ctx.fill();
      if (branch === clock && changed) {
        ctx.strokeStyle = colors.sage; ctx.lineWidth = 5; ctx.setLineDash([14, 10]); ctx.stroke(); ctx.setLineDash([]);
      }
      const middle = (outer + inner) / 2;
      text(branch, x + middle * Math.cos(angle), y + middle * Math.sin(angle) + 13, 38, sun ? colors.panel : colors.light, sun ? 740 : 500, "center");
    });
    // A gnomon's shadow points to the middle of the solar hour, not to the exact time.
    const shadow = Math.PI / 2 + HOURS.indexOf(sundial) * step;
    ctx.strokeStyle = colors.sun; ctx.lineWidth = 12; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 150 * Math.cos(shadow), y + 150 * Math.sin(shadow)); ctx.stroke();
    ctx.fillStyle = colors.light; ctx.beginPath(); ctx.arc(x, y, 13, 0, 2 * Math.PI); ctx.fill();
    text(facts, 540, 1018, 50, colors.light, 700, "center", 860);
    text(copy[6], 72, 1160, 44, colors.ink, 700);
    text(home, 72, 1212, 32, colors.muted, 500);
    ctx.fillStyle = colors.rule; ctx.fillRect(72, 1256, 936, 2);
    text(copy[8], 72, 1308, 36, colors.ink);
    const blob = await new Promise(resolve => scratch.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("card");
    return {blob, paint() {
      canvas.width = 1080; canvas.height = 1350;
      canvas.getContext("2d").drawImage(scratch, 0, 0);
      canvas.setAttribute("aria-label", `해시계 공유 카드. 나는 ${title} ${facts}.`);
    }};
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (request) return;
    reset();
    const payload = readForm();
    if (!payload) return;
    const mine = generation, attempt = new AbortController();
    request = attempt;
    const current = () => request === attempt && mine === generation;
    submit.textContent = "계산 중…";
    form.setAttribute("aria-busy", "true");
    render();
    try {
      const token = await session();
      if (!current()) return;
      const {status: code, data} = await post("/api/sundial", token, payload, {}, attempt.signal);
      if (!current()) return;
      if (code === 401 || code === 403) { forget("연결이 바뀌었어요. 버튼을 다시 눌러 주세요."); return; }
      if (code === 400) {
        invalid(data?.field === "birth_time" ? hour : date, typeof data?.text === "string" ? data.text : "출생정보를 확인해 주세요.");
        return;
      }
      if (code !== 200 || !validResult(data)) throw new Error("unavailable");
      showResult(data);
      if (channel) { measure("channel_visit", channel); channel = null; }
      try {
        const next = await drawCard($("sundial-card"), data.clock.hour, data.sundial.hour);
        if (!current()) return;
        next.paint();
        card = new File([next.blob], "harujido-sundial.png", {type: "image/png"});
        actions[0].hidden = !(typeof navigator.share === "function" && navigator.canShare?.({files: [card]}));
        actions[1].classList.toggle("button-primary", actions[0].hidden);
      } catch (_) {
        if (current()) status.textContent = "카드를 만들지 못했어요. 페이지 링크는 복사할 수 있어요.";
      }
    } catch (_) {
      if (current()) problem.textContent = "해시계 시각을 계산하지 못했어요. 잠시 후 다시 눌러 주세요.";
    } finally {
      if (current()) {
        request = null;
        submit.textContent = "해시계 시각 보기";
        form.setAttribute("aria-busy", "false");
        render();
      }
    }
  });

  actions[0].addEventListener("click", async () => {
    if (!card) return;
    const shown = card;
    measure("share_requested");
    try {
      await navigator.share({files: [card], title: SHARE.title, text: `${SHARE.title} ${SHARE.url}`});
      if (card === shown) status.textContent = "공유 화면에 카드를 전달했어요.";
    } catch (error) {
      if (card === shown) status.textContent = error?.name === "AbortError" ? "공유를 취소했어요."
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
    status.textContent = "이미지 저장을 시작했어요.";
  });
  actions[2].addEventListener("click", async () => {
    measure("share_requested");
    try {
      await navigator.clipboard.writeText(SHARE.url);
      status.textContent = "링크를 복사했어요.";
    } catch (_) {
      status.textContent = "아래 링크를 직접 복사해 주세요.";
      cardUrl.value = SHARE.url;
      cardUrl.hidden = false;
      cardUrl.select();
    }
  });

  try {
    new BroadcastChannel("harujido-browser-state").onmessage = event => {
      if (event.data === "profile-invalidated") forget();
    };
  } catch (_) { /* Restored pages also start clean below. */ }
  addEventListener("pageshow", event => {
    if (!event.persisted) return;
    form.reset();
    refreshDate();
    forget();
  });
  document.addEventListener("visibilitychange", recordArrival);
  refreshDate();
  recordArrival();
})();
