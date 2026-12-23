"use strict";
const $ = id => document.getElementById(id);
const integratedEnabled = document.body.dataset.integratedEnabled === "true";
const birthLocationEnabled = document.body.dataset.birthLocationEnabled === "true";
// Representative city centers, rounded to 0.01°. Preserve legacy coordinates for saved profiles.
// Sources and licenses are listed in THIRD_PARTY_NOTICES.md.
const CITY_PRESETS = {
  "major": [
    ["서울", 37.57, 126.98], ["부산", 35.18, 129.08], ["대구", 35.87, 128.6],
    ["인천", 37.46, 126.71], ["광주", 35.16, 126.85], ["대전", 36.35, 127.38],
    ["울산", 35.54, 129.31], ["세종", 36.48, 127.29], ["수원", 37.26, 127.03],
    ["창원", 35.23, 128.68], ["청주", 36.64, 127.49], ["제주", 33.5, 126.53]
  ],
  "domestic": [
    ["강릉", 37.75, 128.88], ["거제", 34.88, 128.62], ["경산", 35.82, 128.74],
    ["경주", 35.85, 129.23], ["고양", 37.66, 126.83], ["공주", 36.44, 127.12],
    ["과천", 37.43, 126.99], ["광명", 37.48, 126.87], ["광양", 34.94, 127.7],
    ["구리", 37.59, 127.13], ["구미", 36.12, 128.35], ["군산", 35.96, 126.74],
    ["군포", 37.36, 126.94], ["김제", 35.8, 126.88], ["김천", 36.14, 128.12],
    ["김포", 37.61, 126.72], ["김해", 35.23, 128.89], ["나주", 35.01, 126.71],
    ["남양주", 37.63, 127.22], ["남원", 35.41, 127.39], ["논산", 36.18, 127.1],
    ["당진", 36.89, 126.63], ["동두천", 37.9, 127.06], ["동해", 37.52, 129.12],
    ["목포", 34.81, 126.39], ["문경", 36.58, 128.19], ["밀양", 35.5, 128.75],
    ["보령", 36.33, 126.61], ["부천", 37.5, 126.78], ["사천", 35.0, 128.07],
    ["삼척", 37.45, 129.17], ["상주", 36.41, 128.16], ["서귀포", 33.25, 126.56],
    ["서산", 36.78, 126.45], ["성남", 37.44, 127.14], ["속초", 38.2, 128.59],
    ["순천", 34.95, 127.49], ["시흥", 37.38, 126.81], ["아산", 36.79, 127.0],
    ["안동", 36.57, 128.73], ["안산", 37.32, 126.82], ["안성", 37.01, 127.28],
    ["안양", 37.39, 126.93], ["양산", 35.33, 129.04], ["양주", 37.78, 127.05],
    ["여수", 34.76, 127.66], ["영주", 36.8, 128.63], ["영천", 35.97, 128.94],
    ["오산", 37.15, 127.08], ["용인", 37.24, 127.2], ["원주", 37.34, 127.92],
    ["의왕", 37.34, 126.97], ["의정부", 37.74, 127.04], ["이천", 37.28, 127.44],
    ["익산", 35.95, 126.96], ["전주", 35.82, 127.15], ["정읍", 35.57, 126.86],
    ["제천", 37.13, 128.19], ["진주", 35.18, 128.11], ["천안", 36.81, 127.15],
    ["춘천", 37.88, 127.73], ["충주", 36.99, 127.93], ["통영", 34.85, 128.44],
    ["파주", 37.76, 126.78], ["평택", 36.99, 127.11], ["포천", 37.89, 127.2],
    ["포항", 36.03, 129.37], ["하남", 37.54, 127.22], ["화성", 37.2, 126.83]
  ],
  "overseas": [
    ["뉴욕", 40.71, -74.01, "America/New_York"], ["도쿄", 35.69, 139.69, "Asia/Tokyo"],
    ["런던", 51.51, -0.13, "Europe/London"], ["로스앤젤레스", 34.05, -118.24, "America/Los_Angeles"],
    ["베이징", 39.9, 116.41, "Asia/Shanghai"], ["상하이", 31.23, 121.47, "Asia/Shanghai"],
    ["시드니", -33.87, 151.21, "Australia/Sydney"], ["타이베이", 25.03, 121.57, "Asia/Taipei"]
  ]
};
// Read only an allowlisted marker. Never send/store the full URL or referrer.
const entryMarkers = new URLSearchParams(location.search).getAll("from");
const sharedEntry = entryMarkers.length === 1 && entryMarkers[0] === "card";
// Mirror metrics.ENTRY_CHANNELS; ambiguous or unknown markers are ignored.
const channelMarkers = new URLSearchParams(location.search).getAll("c");
const channelEntry = channelMarkers.length === 1 && ["naver", "kakao", "insta", "friend", "x", "threads"].includes(channelMarkers[0]) ? channelMarkers[0] : null;
let entryMeasured = false, channelMeasured = false;
if (location.search) history.replaceState(history.state, "", location.pathname + location.hash);
let csrf = "", profile = null, generation = 0, pending = new AbortController(), deleting = false;
let recoveredProfile = null, entryStarted = false;
// An edit whose outcome is still unknown.
let unconfirmedEdit = null, readingNeedsReload = false;
let sessionReady = false, sessionInitialization = null, saving = false, busyState = false;
let sessionController = null, sessionGeneration = 0, saveOperation = null, browserStateChannel = null;
let browserStateTag = "", sessionExpiresAtMs = 0, serverReadingDay = "";
const responseState = new WeakMap();
const viewCache = new Map(), measuredViews = new Map();
let cachedChart = null, cachedChartDay = "", chartFlight = null;
const chartControllers = new Set();
let inviteRequest = null, inviteRequestMethod = null, inviteRequestGeneration = 0, cachedRender = null;
let sessionVerifyRequest = null, sessionVerifyTimer = 0, pendingDdayRestore = false;
let refreshIntegratedChart = null, resumeIntegratedChart = null;
let preservedIntegratedEdit = null;
let todayLayout = null;
let inviteReadingBirth = null;
let shareSource = null, shareFile = null, shareVersion = 0, dateAvailable = false, formStartedDay = "";
let birthTimePrecision = "exact";
const cityPreset = $("city-preset");
// With location storage off, keep the last submitted preset only in this page.
let savedCityChoice = "";
const birthLongitude = $(birthLocationEnabled ? "birth-longitude" : "solar-longitude");
// Older profiles could save a different longitude (or none) for solar correction.
let savedSolarLongitude;
let pendingDatedGeneration = null;
const downloadUrls = new Set();
let integratedReport = null, integratedPages = [], integratedPage = 0, integratedShareVersion = 0;
let glossaryPromise = null, readingGlossaryScope = null;
function loadGlossary() {
  if (window.HarujidoGlossary) return Promise.resolve(window.HarujidoGlossary);
  return glossaryPromise ||= new Promise((res, rej) => {
    const a = document.createElement("script");
    a.src = "/assets/glossary-data.js";
    a.onload = () => {
      const b = document.createElement("script");
      b.src = "/assets/glossary.js";
      b.onload = () => res(window.HarujidoGlossary);
      b.onerror = rej;
      document.head.append(b);
    };
    a.onerror = rej;
    document.head.append(a);
  }).catch(() => (glossaryPromise = null));
}
function resetGlossaryScope() {
  readingGlossaryScope = window.HarujidoGlossary?.createScope() || null;
}
function gloss(ids, priority) {
  if (!readingGlossaryScope) return;
  for (const id of ids) readingGlossaryScope.decorateElement($(id), priority);
}
function clearTerms(el) {
  el?.querySelectorAll(".term-note").forEach(n => n.remove());
  el?.querySelectorAll(".term-wrap").forEach(w => w.replaceWith(w.querySelector(".term")?.dataset.term || ""));
}
const integratedUrls = new Set();
const API_REQUEST_TIMEOUT_MS = 15000, EVENT_REQUEST_TIMEOUT_MS = 8000;
function premiumDayKey() {
  return new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Seoul", year:"numeric", month:"2-digit", day:"2-digit"}).format(new Date());
}
function recordReadingView(view) {
  const day = premiumDayKey();
  if (measuredViews.get(view) === day) return;
  measuredViews.set(view, day);
  measure("reading_viewed", view);
}
async function withRequestTimeout(operation, signal = null, timeoutMs = API_REQUEST_TIMEOUT_MS) {
  const controller = new AbortController();
  let timedOut = false;
  const cancel = () => controller.abort();
  if (signal?.aborted) controller.abort();
  else signal?.addEventListener("abort", cancel, {once:true});
  const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs);
  try { return await operation(controller.signal); }
  catch (err) {
    if (!timedOut || err.name !== "AbortError") throw err;
    const timeout = new Error("응답이 지연되고 있습니다. 잠시 후 다시 시도해 주세요.");
    timeout.name = "TimeoutError"; throw timeout;
  } finally {
    clearTimeout(timer); signal?.removeEventListener("abort", cancel);
  }
}
function hidePremiumInterest() {
  $("premium-interest").hidden = true;
}
function showPremiumInterest() {
  if (!profile || deleting) return;
  $("premium-interest").hidden = false;
}
// Keep the native summary and its keyboard focus. Reusing a panel discards
// both the last report's nodes and its pending renderer, even before first open.
function resetDisclosure(details) {
  details.ontoggle = null;
  details.open = false;
  delete details.dataset.hydrated;
  details.replaceChildren(details.querySelector("summary"));
}
function deferDisclosure(details, render) {
  details.ontoggle = () => {
    if (!details.isConnected || !details.open || details.dataset.hydrated) return;
    render();
    details.dataset.hydrated = "1";
    details.ontoggle = null;
  };
}

function validPremiumIntro(intro) {
  const supported = intro?.schema_version === 1 && intro.rule_version === "premium-intro-v2" && intro.basis === "";
  if (!supported || !Array.isArray(intro.paragraphs)) return false;
  const {paragraphs, status, reason} = intro;
  if (status === "unavailable") return paragraphs.length === 0 && typeof reason === "string" && !!reason.trim();
  return status === "ready" && paragraphs.length === 1 && typeof paragraphs[0] === "string" &&
    !!paragraphs[0].trim() && !/[\r\n\u2028\u2029]/.test(paragraphs[0]);
}
function clearIntegrated(resetReport = true) {
  ++integratedShareVersion; integratedPages = []; integratedPage = 0;
  $("integrated-share-dialog").close(); $("integrated-share-canvas").width = 0;
  $("integrated-share-canvas").hidden = true; $("integrated-share-placeholder").hidden = false;
  $("integrated-share-canvas").setAttribute("aria-label", "통합 성향 리포트 이미지");
  ["download-integrated-share", "integrated-page-prev", "integrated-page-next"].forEach(id => $(id).disabled = true);
  $("integrated-page-number").textContent = ""; $("integrated-share-status").textContent = "";
  integratedUrls.forEach(url => URL.revokeObjectURL(url)); integratedUrls.clear();
  if (resetReport) {
    refreshIntegratedChart = null; resumeIntegratedChart = null; preservedIntegratedEdit = null;
    profileFormOrigin = null;
    $("time-frame").hidden = true;
    clearTerms($("time-frame"));
    $("time-frame-body").replaceChildren();
    if ($("integrated-result").contains($("invite-controls"))) {
      document.querySelector(".special-readings").before($("invite-controls"));
    }
    integratedReport = null; $("integrated-result").hidden = true;
    window.HarujidoReadingFlow?.detach();
    ["integrated-methods-section", "integrated-facts", "integrated-original"].forEach(id => resetDisclosure($(id)));
    ["integrated-summary", "integrated-themes", "integrated-limitations"].forEach(id => $(id).replaceChildren());
    $("integrated-title").textContent = "여러 관점으로 읽는 나";
    showError("integrated-failures", "");
    $("open-integrated-share").disabled = true;
  }
}
function clearShare() {
  ++shareVersion; shareSource = null; shareFile = null;
  $("share-dialog").close(); $("share-canvas").width = 0; $("share-canvas").hidden = true;
  $("share-canvas").setAttribute("aria-label", "날짜, 세 키워드와 해석 지수를 담은 공유 카드");
  $("share-placeholder").hidden = false; $("share-dialog").dataset.nativeShare = "false";
  $("download-share").disabled = true; $("native-share").hidden = true;
  downloadUrls.forEach(url => URL.revokeObjectURL(url)); downloadUrls.clear();
}
function cancelPending() {
  pending.abort(); pending = new AbortController(); pendingDatedGeneration = null;
  cancelSessionVerification(); pendingDdayRestore = false;
  refreshIntegratedChart = null; preservedIntegratedEdit = null;
  hidePremiumInterest(); return ++generation;
}
function invalidateBrowserState(message = "", sibling = false) {
  // Any sibling change may be a deletion, so only never-saved input survives it.
  const draft = sibling && !profile && entryStarted;
  const writing = draft && saveOperation?.writing;
  cancelPending(); ++sessionGeneration; sessionController?.abort(); sessionController = null;
  sessionInitialization = null; sessionReady = false; csrf = ""; profile = null; formStartedDay = "";
  if (saveOperation?.choiceActive) {
    saveOperation.choiceActive = false;
    if (!sibling) addEventListener("popstate", forgetView, {once:true});
    history.back();
  }
  if (!writing) { saveOperation = null; saving = false; }
  if (!draft) unconfirmedEdit = null;
  if (draft) {
    recoveredProfile = null;
    $("profile-choice").close("cancel");
    busy(false);
    return;
  }
  empty(); $("birth-form").reset(); $("birth-time").disabled = true;
  $("delete-dialog").close(); showError("form-error", ""); busy(false); $("status").textContent = message;
}
const STATE_CHANGED_MESSAGE = "다른 탭에서 출생정보나 세션이 바뀌었어요. 새로고침해 현재 정보를 확인해 주세요.";
function checkLocalSessionExpiry() {
  if (!(sessionExpiresAtMs > 0) || Date.now() < sessionExpiresAtMs) return false;
  forgetView();
  invalidateBrowserState("이용 세션이 만료됐습니다. 화면을 새로고침해 주세요.");
  return true;
}
const defaultView = integratedEnabled ? "integrated" : "today";
if (!integratedEnabled) $("daily-result").after($("gender-help"));
const readingViews = ["today", "tomorrow", "month", "dday", "compat", "integrated", "chart"];
function viewFromAddress() {
  // The integrated table of contents uses native chapter anchors.
  if (location.hash.startsWith("#chapter-")) return "integrated";
  return readingViews.find(view => location.hash === "#view-" + view || location.hash === "#" + view);
}
function rememberView(view, push = false) {
  const hash = "#view-" + view;
  if (!readingViews.includes(view) || location.hash === hash) return;
  if (push) history.pushState(history.state, "", hash);
  else history.replaceState(history.state, "", hash);
}
function forgetView() {
  if (viewFromAddress() || location.hash === "#form-card") history.replaceState(history.state, "", location.pathname);
}
function connectBrowserState() {
  if (browserStateChannel || !window.BroadcastChannel) return;
  try {
    browserStateChannel = new BroadcastChannel("harujido-browser-state");
    browserStateChannel.onmessage = event => {
      if (event.data === "profile-invalidated") {
        if (profile || !entryStarted) forgetView();
        invalidateBrowserState("다른 탭에서 출생정보가 바뀌었어요. 새로고침해 현재 정보를 확인해 주세요.", true);
      } else if (event.data === "profile-deleted") {
        // Deletion also clears input this tab has not saved yet.
        forgetView();
        invalidateBrowserState("다른 탭에서 출생정보가 바뀌었어요. 새로고침해 현재 정보를 확인해 주세요.");
      } else if (event.data === "compat-invite-changed") {
        resetInviteControls();
        updateInvite("GET");
      }
    };
  } catch (_) { /* Browsers that block channels still revalidate restored pages. */ }
}
function notifyBrowserState(signal = "profile-invalidated") {
  // Transient same-origin signal only: no identity, profile, URL or storage.
  try { browserStateChannel?.postMessage(signal); } catch (_) { /* optional coordination */ }
}
function measure(event, view) {
  if (!csrf) return;
  // Independent of reading cancellation; a revoked session rejects late events server-side.
  api("/api/events", {method:"POST", body:JSON.stringify({event, view}),
    signal:null, timeoutMs:EVENT_REQUEST_TIMEOUT_MS}).catch(() => {});
}
function showError(id, message) {
  if (id === "form-error" && message && $("profile-card").hidden) $("status").textContent = message;
  $(id).textContent = message; $(id).hidden = !message;
}
// Display only: colour each stem/branch by its 오행. The server computes the pillars; this never changes them.
const ELEMENT_CLASS = {목:"wood", 화:"fire", 토:"earth", 금:"metal", 수:"water"};
const STEMS = [["甲","갑","목"],["乙","을","목"],["丙","병","화"],["丁","정","화"],["戊","무","토"],["己","기","토"],["庚","경","금"],["辛","신","금"],["壬","임","수"],["癸","계","수"]];
const BRANCHES = [["子","자","수"],["丑","축","토"],["寅","인","목"],["卯","묘","목"],["辰","진","토"],["巳","사","화"],["午","오","화"],["未","미","토"],["申","신","금"],["酉","유","금"],["戌","술","토"],["亥","해","수"]];
const TZ_LABEL = {"Asia/Seoul":"한국 시간", "Asia/Tokyo":"일본 시간", "America/New_York":"미국 동부 시간", "America/Los_Angeles":"미국 서부 시간", "Europe/London":"영국 시간"};
function glyph(char, table) {
  const row = table.find(r => r[0] === char || r[1] === char);
  return row && {han:row[0], ko:row[1], element:row[2]};
}
function pillarGlyphs(text) {
  // Accepts 庚午 or 병자. Anything else (미산출, partial values) is shown as plain text.
  const chars = Array.from(text || "");
  if (chars.length !== 2) return null;
  const stem = glyph(chars[0], STEMS), branch = glyph(chars[1], BRANCHES);
  return stem && branch ? [stem, branch] : null;
}
function tile(g) {
  // Inline-level tiles keep the pillar's innerText contiguous (e.g. "丁卯"); the reading lives in a pseudo-element.
  const span = document.createElement("span");
  span.className = `ch ${ELEMENT_CLASS[g.element]}`; span.dataset.read = `${g.ko} · ${g.element}`; span.textContent = g.han;
  return span;
}
function koreanDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${m}월 ${d}일 (${"일월화수목금토"[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]})`;
}
function syncSaveButton() {
  // Freeze the submitted draft through session recovery and the write.
  $("entry-wizard").inert = $("birth-form").inert = saving && !!(sessionInitialization || saveOperation?.writing || saveOperation?.checking);
  $("cancel-profile").disabled = saving || deleting;
  $("wizard-submit").disabled = busyState || saving || deleting || (!sessionReady && !!sessionInitialization);
  if (saving) $("wizard-submit").textContent = "저장하고 있어요…";
  else syncEntryLabels();
  $("save-button").disabled = busyState || saving || deleting || (!sessionReady && !!sessionInitialization);
}
function busy(value) {
  busyState = value;
  $("loading").hidden = !value;
  ["open-share", "date-submit", "compat-submit"].forEach(id => $(id).disabled = value);
  $("date-submit").disabled = value || !dateAvailable;
  $("open-integrated-share").disabled = value || !integratedReport;
  document.querySelectorAll('[data-view], [data-goto-view], [data-dest]:not([data-dest="more"], [data-dest="edit-profile"], [data-dest="delete-profile"])').forEach(b => b.disabled = value);
  syncSaveButton();
}
async function api(path, options = {}) {
  const {signal = pending.signal, timeoutMs, expectedStatus, acceptStateTag, requireStateTag = false,
    inspectSession = false, ...requestOptions} = options;
  const epoch = sessionGeneration, requestCsrf = csrf, requestTag = browserStateTag;
  const bootstrapRequest = path === "/api/session";
  return withRequestTimeout(async requestSignal => {
    let response;
    try {
      const send = () => fetch(path, {credentials:"same-origin", ...requestOptions, signal:requestSignal,
        headers:{"Content-Type":"application/json", "X-CSRF-Token":requestCsrf, ...(requestOptions.headers || {})}});
      // Serialize Set-Cookie responses with other tabs, including /2027 link arrivals.
      const cookieWrite = bootstrapRequest || (path === "/api/profile" && requestOptions.method === "DELETE");
      response = cookieWrite && navigator.locks?.request
        ? await navigator.locks.request("harujido-session", {signal:requestSignal}, send) : await send();
    } catch (err) {
      if (err.name === "AbortError") throw err;
      const network = new Error("서버와 연결이 잠시 끊겼어요. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.");
      network.name = "NetworkError";
      throw network;
    }
    const responseTag = response.headers.get("X-Harujido-State") || "";
    const serverDay = response.headers.get("X-Harujido-Reading-Day") || "";
    const isCurrent = () => epoch === sessionGeneration && requestCsrf === csrf && requestTag === browserStateTag
      && !requestSignal.aborted;
    const missingTag = response.ok && requireStateTag && !responseTag;
    const changedTag = responseTag && responseTag !== browserStateTag;
    if ((missingTag || changedTag) && profile !== null && browserStateTag
        && !bootstrapRequest && !acceptStateTag && isCurrent()) {
      const message = missingTag
        ? "세션 상태를 확인하지 못했어요. 새로고침해 현재 정보를 확인해 주세요." : STATE_CHANGED_MESSAGE;
      forgetView();
      invalidateBrowserState(message);
      throw new Error(message);
    }
    let data;
    try { data = await response.json(); }
    catch (err) {
      if (err.name === "AbortError") throw err;
      throw new Error("응답을 읽지 못했습니다. 잠시 후 다시 시도해 주세요.");
    }
    if (!response.ok || (expectedStatus !== undefined && response.status !== expectedStatus)) {
      const sessionLost = response.status === 401 && ["session_required", "session_expired"].includes(data.error);
      const csrfInvalid = response.status === 403 && data.error === "csrf_invalid";
      const profileChanged = response.status === 409 && ["profile_changed", "profile_required"].includes(data.error);
      const error = new Error(data.text || (sessionLost ? "이용 세션이 만료됐습니다. 화면을 새로고침해 주세요."
        : "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."));
      error.field = data.field; error.status = response.status; error.code = data.error;
      // Only the current session's response can clear a saved profile. An unsaved
      // invite recipient handles its own session refresh and retry.
      if (!inspectSession && (sessionLost || csrfInvalid || profileChanged) && profile !== null && isCurrent()) {
        forgetView();
        invalidateBrowserState(data.error === "profile_changed" ? STATE_CHANGED_MESSAGE : error.message, profileChanged && acceptStateTag);
      }
      throw error;
    }
    if (isObject(data)) responseState.set(data, {
      tag:responseTag, day:serverDay,
      expiresAtMs:(Number(response.headers.get("X-Harujido-Session-Expires")) || 0) * 1000,
    });
    if (isCurrent() && !inspectSession) {
      if (bootstrapRequest) applySessionHeaders(data);
      else if (!acceptStateTag) observeReadingDay(serverDay);
    }
    return data;
  }, signal, timeoutMs);
}
function applySessionHeaders(data) {
  const state = responseState.get(data);
  browserStateTag = state?.tag || "";
  sessionExpiresAtMs = state?.expiresAtMs || 0;
  observeReadingDay(state?.day || "", {newProfile:true});
}
function applySavedProfileHeaders(data) {
  const state = responseState.get(data);
  if (state?.tag) browserStateTag = state.tag;
  observeReadingDay(state?.day || "", {newProfile:true});
}
function readingDayKey() {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone:profile?.timezone || "Asia/Seoul", year:"numeric", month:"2-digit", day:"2-digit"
    }).format(new Date());
  } catch (_) { return ""; }
}
function currentReadingDay(day) {
  return !!day && day === readingDayKey() && (!serverReadingDay || day === serverReadingDay);
}
function responseDay(result, fallback) {
  return responseState.get(result)?.day || fallback;
}
function advanceDateWindow(day) {
  const date = $("target-date");
  if (!day || !dateAvailable || date.min >= day) return;
  const end = new Date(day + "T00:00:00Z");
  end.setUTCDate(end.getUTCDate() + 365);
  date.min = day; date.max = end.toISOString().slice(0, 10);
  if (date.value < day) date.value = day;
}
function observeReadingDay(day, {newProfile = false} = {}) {
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(day);
  if (newProfile) {
    serverReadingDay = valid ? day : "";
    return;
  }
  // A request started before midnight can finish after a newer day's response.
  if (!valid || day <= serverReadingDay) return;
  const previous = serverReadingDay;
  serverReadingDay = day;
  if (previous) {
    for (const view of ["today", "tomorrow", "month"]) viewCache.delete(view);
    cachedChart = null; cachedChartDay = "";
  }
  const dated = routePositions.get("dday");
  if (dated?.result && dated.date < day) {
    delete dated.result;
    if (document.body.dataset.route === "dday") clearResults();
  }
  advanceDateWindow(day);
  refreshIntegratedChart?.();
}
function abortChartRequests() {
  chartControllers.forEach(controller => controller.abort());
  chartControllers.clear();
  chartFlight = null;
}
function clearReadingCache() {
  viewCache.clear();
  cachedChart = null; cachedChartDay = "";
  cachedRender = null;
  pendingDdayRestore = false;
  abortChartRequests();
}
function clearSavedReadings() {
  clearReadingCache();
  routePositions.forEach(position => { delete position.result; });
}
function getCachedChart() {
  if (!browserStateTag) return null;
  return currentReadingDay(cachedChartDay) ? cachedChart : null;
}
function isObject(value) {
  return !!value && typeof value === "object" && !Array.isArray(value);
}
function isCacheableChart(chart) {
  return isObject(chart) && chart.ok === true && chart.computed === true
    && isObject(chart.pillars) && Object.keys(chart.pillars).length > 0 && isObject(chart.elements)
    && validPremiumIntro(chart.premium_intro) && validAnnualTiming(chart.time_frame?.annual)
    && Array.isArray(chart.warnings) && ["dayun", "seun", "ziwei"].every(key => chart[key]?.status !== "unavailable");
}
function isCacheableMonth(result) {
  return result?.ok === true && result.computed !== false && typeof result.text === "string"
    && Array.isArray(result.candles) && result.candles.length > 0 && result.candles.every(candle =>
      typeof candle?.date === "string" && ["open", "close", "high", "low"].every(key => Number.isFinite(candle[key])));
}
function isCacheableDaily(result) {
  return result?.ok === true && result.computed === true && typeof result.date === "string" && !!result.date.trim()
    && typeof result.text === "string" && !!result.text.trim() && isObject(result.reading)
    && Array.isArray(result.reading.keywords) && result.reading.keywords.length > 0
    && typeof result.reading.score === "number" && Number.isFinite(result.reading.score);
}
function setCachedChart(chart, day) {
  if (!browserStateTag || responseStateTag(chart) !== browserStateTag) return;
  if (currentReadingDay(day) && isCacheableChart(chart)) {
    cachedChart = chart; cachedChartDay = day;
  }
}
function renderChart(chart, day, options) {
  try {
    if (drawChart(chart, options) === true) setCachedChart(chart, responseDay(chart, day));
    else if (cachedChart === chart) { cachedChart = null; cachedChartDay = ""; }
  } catch (err) {
    cachedChart = null; cachedChartDay = "";
    $("chart-section").hidden = true;
    throw err;
  }
}
function setCachedView(view, result, day) {
  if (!browserStateTag || responseStateTag(result) !== browserStateTag) return;
  if (view === "integrated" ? isCacheableIntegrated(result)
    : currentReadingDay(day) && (view === "month" ? isCacheableMonth(result) : isCacheableDaily(result))) {
    viewCache.set(view, {day, result});
  }
}
function getCachedView(view) {
  if (!browserStateTag) return null;
  const entry = viewCache.get(view);
  return entry && (view === "integrated" || currentReadingDay(entry.day)) ? entry.result : null;
}
function responseStateTag(result) {
  return responseState.get(result)?.tag || "";
}
function verifyReadingPair(result, chart) {
  const resultTag = responseStateTag(result), chartTag = responseStateTag(chart);
  if (resultTag && chartTag && resultTag === chartTag) return true;
  forgetView();
  invalidateBrowserState(STATE_CHANGED_MESSAGE);
  return false;
}
const INTEGRATED_FAILURE = "이 체계는 지금 계산하지 못했어요.";
function isCacheableIntegrated(result) {
  return result.computed === true && result.ok !== false && !result.methods.some(method =>
    method && typeof method === "object" && !method.used_in_reading
    && String(method.reason ?? "").startsWith(INTEGRATED_FAILURE));
}
async function fetchChart(signal = null, requireStateTag = false) {
  if (signal?.aborted) throw signal.reason;
  if (!browserStateTag) return api("/api/chart", {signal});
  const cached = getCachedChart();
  if (cached) return cached;
  const day = readingDayKey(), epoch = sessionGeneration;
  if (!chartFlight || chartFlight.epoch !== epoch || chartFlight.day !== day
      || (requireStateTag && !chartFlight.requireStateTag)) {
    const controller = new AbortController();
    const flight = {controller, day, epoch, requireStateTag, promise:null};
    chartControllers.add(controller);
    chartFlight = flight;
    flight.promise = api("/api/chart", {signal:controller.signal, requireStateTag}).finally(() => {
      chartControllers.delete(controller);
      if (chartFlight === flight) chartFlight = null;
    });
  }
  const {promise} = chartFlight;
  if (!signal) return promise;
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, {once:true});
    promise.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  });
}
function empty() {
  resetGlossaryScope();
  browserStateTag = ""; sessionExpiresAtMs = 0; serverReadingDay = "";
  resetRouteState();
  $("extra-menu").close();
  clearInviteReading();
  showError("invite-profile-notice", "");
  savedCityChoice = "";
  $("profile-choice").close("cancel");
  resetInviteControls();
  $("profile-card").hidden = true;
  resetWizard();
  monthResizeObserver?.disconnect(); monthResizeObserver = null;
  clearShare(); clearIntegrated(); hidePremiumInterest();
  clearDailySections();
  clearDailyMetadata();
  clearClockLead();
  drawSolarBasis(null);
  showBirthLabel(null);
  clearNatalMarkers(); clearDayun(); clearSeun(); clearZiwei();
  $("reading-panel").hidden = true; $("empty-state").hidden = false; document.body.dataset.state = "empty";
  syncEntryLabels();
  $("reading-title").textContent = "나의 하루";
  ["month-text", "month-days", "month-day", "pillars", "natal-summary", "element-bars", "chart-warning", "kline-chart", "compat-text", "partner-calendar-basis", "status"].forEach(id => $(id).replaceChildren());
  ["daily-result", "month-result", "chart-section", "compat-result"].forEach(id => $(id).hidden = true);
  resetChartDeck(); hideViewPager();
  showError("reading-error", "");
  showError("reading-notice", "");
}
function setBirthZone(value) {
  const label = TZ_LABEL[value] || value || "한국 시간";
  $("birth-zone").value = [...$("birth-zone").options].some(option => option.value === label) ? label : "custom";
  $("birth-zone-custom").value = $("birth-zone").value === "custom" ? value : "";
  syncBirthZone();
}
function syncBirthZone() {
  const custom = $("birth-zone").value === "custom";
  $("birth-zone-custom").hidden = !custom;
  $("birth-zone-custom-label").hidden = !custom;
  $("birth-zone-custom").disabled = !custom;
  $("birth-zone-custom").required = custom;
}
function syncSolarFields(event) {
  const toggle = $("use-solar-time"), preset = cityPreset;
  const time = $("birth-time").value;
  const hasTime = !$("unknown-time").checked && Boolean(time);
  const isShichen = hasTime && birthTimePrecision === "shichen";
  const wasChecked = toggle.checked;
  toggle.disabled = !hasTime || isShichen;
  // Restoring an inactive preference is different from choosing to clear the time.
  if (event?.target === $("unknown-time") && event.target.checked) toggle.checked = false;
  if (!toggle.checked) {
    savedSolarLongitude = undefined;
    if ((wasChecked || event?.target === toggle) && birthLocationEnabled && !$("birth-latitude").value) {
      birthLongitude.value = "";
    }
  }
  const note = $("solar-time-note");
  if (isShichen) {
    note.textContent = `지금은 시진 대표 시각(${time})이에요. ` + (toggle.checked
      ? "저장한 진태양시 보정은 정확한 출생시각을 입력하면 적용해요."
      : "정확한 출생시각을 직접 입력하면 진태양시를 켤 수 있어요.");
  } else {
    note.textContent = !hasTime && toggle.checked
      ? "저장한 진태양시 보정은 정확한 출생시각을 입력하면 적용해요."
      : hasTime
      ? "기본은 현지 시계 시각이에요. 진태양시는 태어난 곳의 해를 기준으로 경도와 균시차를 반영한 시각이에요."
      : "정확한 출생시각을 입력하면 보정할 수 있어요.";
  }
  preset.disabled = !birthLocationEnabled && !toggle.checked;
  $("solar-fields").hidden = preset.disabled;
  if (preset.disabled && preset.value === "custom") {
    preset.value = "";
    birthLongitude.value = "";
  }
  const citySelected = !preset.disabled && Boolean(preset.selectedOptions[0].dataset.zone);
  $("birth-zone").disabled = citySelected;
  $("birth-zone-note").textContent = citySelected
    ? "도시의 시간대를 사용합니다. 시간대를 바꾸려면 출생 도시에서 ‘직접 입력’을 선택하세요."
    : "다른 지역은 기타를 선택해 IANA 시간대를 입력하세요.";
  const custom = !preset.disabled && preset.value === "custom";
  $("solar-custom").hidden = !custom;
  birthLongitude.disabled = !custom;
  if (birthLocationEnabled) {
    $("birthplace-text").disabled = $("birth-latitude").disabled = !custom;
    const note = $("saved-solar-note");
    note.hidden = !custom || savedSolarLongitude === undefined;
    note.textContent = note.hidden ? "" : (savedSolarLongitude === null
      ? "기존 진태양시 보정에는 경도가 없습니다."
      : `기존 진태양시 보정에는 ${savedSolarLongitude}°를 사용합니다.`) + " 경도를 바꾸면 두 계산에 함께 적용됩니다.";
  }
}
function setLocationFields(place, latitude, longitude) {
  birthLongitude.value = longitude ?? "";
  if (birthLocationEnabled) {
    $("birthplace-text").value = place ?? "";
    $("birth-latitude").value = latitude ?? "";
  }
}
function restoreSolarFields(value) {
  const preset = cityPreset;
  $("use-solar-time").checked = value.use_true_solar_time === true;
  const solar = value.solar_longitude;
  const longitude = birthLocationEnabled ? value.longitude ?? solar : solar;
  const place = birthLocationEnabled ? value.birthplace_text : "";
  savedSolarLongitude = birthLocationEnabled && value.use_true_solar_time && value.longitude != null && value.longitude !== solar
    ? solar ?? null : undefined;
  const matches = [...preset.options].filter(({value: city, dataset}) => {
    if (dataset.zone !== value.timezone) return false;
    if (longitude == null) return !birthLocationEnabled && city === savedCityChoice;
    return Number(dataset.lon) === longitude && (!birthLocationEnabled ||
      (city === place && Number(dataset.lat) === value.latitude && savedSolarLongitude === undefined));
  });
  // A longitude alone can match multiple cities in the same time zone.
  const match = matches.length === 1 ? matches[0] : matches.find(option => option.value === savedCityChoice);
  preset.value = match?.value ?? (longitude != null || place ? "custom" : "");
  setLocationFields(place, value.latitude, longitude ?? match?.dataset.lon);
  syncSolarFields();
}
function addBirthLocation(data) {
  const preset = cityPreset;
  const solar = $("use-solar-time").checked;
  if (solar) data.use_true_solar_time = true;
  if (preset.disabled || !preset.value) return;
  const zone = preset.selectedOptions[0].dataset.zone;
  if (zone) data.timezone = zone;
  const longitude = birthLongitude.value;
  if (solar) {
    const correction = savedSolarLongitude !== undefined ? savedSolarLongitude : longitude;
    if (correction !== null && correction !== "") data.solar_longitude = Number(correction);
  }
  if (birthLocationEnabled) {
    const place = $("birthplace-text").value.trim(), latitude = $("birth-latitude").value;
    if ((latitude && !longitude) || (longitude && !latitude && !solar)) {
      throw new Error("위도와 경도를 함께 입력하거나 두 항목을 모두 비워 주세요.");
    }
    if (place) data.birthplace_text = place;
    if (latitude && longitude) {
      data.latitude = Number(latitude);
      data.longitude = Number(longitude);
    }
  }
}
function showProfileError(error) {
  if (saveOperation) saveOperation.writing = false;
  syncSaveButton();
  if (!profile && saveOperation?.quick && $("profile-card").hidden) {
    showError("entry-error", error.message);
    $("entry-error").focus();
    return;
  }
  $("profile-card").hidden = false;
  const id = {birth_date:"birth-date", birth_time:"birth-time", timezone:"birth-zone"}[error.field];
  if (!id) { showError("form-error", error.message); $("form-error").focus(); return; }
  const control = id === "birth-zone" && $("birth-zone").value === "custom" ? "birth-zone-custom" : id;
  showError(id + "-error", error.message);
  $(control).setAttribute("aria-invalid", "true");
  $(control).focus();
}
function updateNameLimit() {
  const input = $("display-name");
  $("name-limit").textContent = `최대 30자 · ${Math.max(0, input.maxLength - input.value.length)}자 남음`;
}
function fillForm(value) {
  birthTimePrecision = value.birth_time_precision || "exact";
  $("display-name").value = value.display_name || "";
  updateNameLimit();
  $("birth-calendar").value = value.birth_calendar || "solar";
  syncBirthCalendar("birth");
  $("birth-leap-month").checked = value.birth_leap_month === true;
  $("birth-date").value = value.birth_date_input || value.birth_date;
  birthPreviews.birth.refresh();
  $("birth-time").value = value.birth_time || ""; $("unknown-time").checked = !value.birth_time;
  $("birth-time").disabled = !value.birth_time; setBirthZone(value.timezone);
  restoreSolarFields(value);
  $("gender").value = value.gender;
}
function takeInviteHandoff() {
  const key = "harujido.invite_handoff.v1";
  try {
    const raw = sessionStorage.getItem(key);
    if (raw === null) return null;
    sessionStorage.removeItem(key);
    const {v, source, created, birth, ...extra} = JSON.parse(raw);
    const age = Date.now() - created;
    if (v !== 1 || source !== "invite_recipient" || Object.keys(extra).length ||
        !Number.isSafeInteger(created) || age < 0 || age >= 10 * 60 * 1000 ||
        !birth || Object.keys(birth).length !== 5) return null;
    const {birth_date, birth_time, timezone, birth_calendar, birth_leap_month} = birth;
    if (typeof birth_date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(birth_date) ||
        (birth_time !== null && (typeof birth_time !== "string" || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(birth_time))) ||
        typeof timezone !== "string" || timezone.length > 64 ||
        !["solar", "lunar"].includes(birth_calendar) || typeof birth_leap_month !== "boolean" ||
        (birth_calendar === "solar" && birth_leap_month)) return null;
    return birth;
  } catch (_) {
    return null;
  }
}
function clearInviteReading() {
  inviteReadingBirth = null;
  $("invite-reading").hidden = true;
  $("invite-reading-birth").textContent = $("invite-reading-text").textContent = "";
  $("invite-save-guidance").hidden = true;
  $("invite-save-profile").disabled = false;
  showError("invite-save-error", "");
}
function prefillInviteForm(birth, error) {
  fillForm({...birth, gender:"unknown"});
  showProfileError(error);
  $("profile-card").scrollIntoView({block:"start"});
}
function showInviteReading(birth, reading) {
  resetGlossaryScope();
  inviteReadingBirth = birth;
  $("profile-card").hidden = $("empty-state").hidden = true;
  document.body.dataset.state = "invite-reading";
  $("invite-reading-title").textContent = reading.kind === "integrated" ? "여러 관점으로 읽는 나" : "오늘의 풀이";
  $("invite-reading-birth").textContent = HarujidoBirthCalendar.label(birth);
  $("invite-reading-text").textContent = reading.text;
  gloss(["invite-reading-text"], 20);
  $("invite-reading").hidden = false;
  $("invite-reading-title").focus();
  measure("invite_reading_viewed", "invite");
}
$("invite-more-readings").addEventListener("click", () => {
  $("invite-save-guidance").hidden = false;
  $("invite-save-profile").focus();
});
$("invite-save-profile").addEventListener("click", async event => {
  const birth = inviteReadingBirth, button = event.currentTarget;
  if (!birth || profile || button.disabled) return;
  button.disabled = true;
  showError("invite-save-error", "");
  const save = () => api("/api/profile", {
    method:"PUT", body:JSON.stringify(birth), signal:null,
    acceptStateTag:true,
    headers:{"X-Harujido-Profile-Source":"invite_recipient"},
  });
  let refreshed = null, saved = null, recovering = false, existing = false;
  try {
    try {
      saved = await save();
    } catch (err) {
      if (inviteReadingBirth !== birth) return;
      if (err.status !== 401 && !(err.status === 403 && err.code === "csrf_invalid")) throw err;
      recovering = true;
      refreshed = await api("/api/session");
      if (inviteReadingBirth !== birth) return;
      csrf = refreshed.csrf;
      existing = !!refreshed.profile;
      if (!existing) saved = await save();
    }
  } catch (err) {
    if (inviteReadingBirth !== birth) return;
    if (err.status === 409 && err.code === "profile_exists") {
      existing = true;
      refreshed = null; // Resolve the profile that won the race.
    } else if (recovering) {
      clearInviteReading();
      $("empty-state").hidden = false;
      document.body.dataset.state = "empty";
      csrf = ""; sessionReady = false;
      prefillInviteForm(birth, err);
      return;
    } else {
      showError("invite-save-error", err.message);
      button.disabled = false;
      return;
    }
  }
  if (saved) notifyBrowserState();
  if (inviteReadingBirth !== birth) return;
  if (saved) {
    applySavedProfileHeaders(saved);
    resetRouteState();
    window.HarujidoReadingFlow?.forget();
    forgetView();
  }
  clearInviteReading();
  $("empty-state").hidden = false;
  document.body.dataset.state = "empty";
  const data = refreshed && {...refreshed, ...saved};
  await bootstrap({data, existingInviteProfile:existing}).catch(err => prefillInviteForm(birth, err));
  if (profile) $("reading-title").focus();
});
async function bootstrap({handoff = null, data = null, existingInviteProfile = false} = {}) {
  if (sessionInitialization) return sessionInitialization;
  sessionReady = false;
  const controller = new AbortController(), epoch = sessionGeneration;
  sessionController = controller;
  const initialization = (async () => {
    data ??= await api("/api/session", {signal:controller.signal});
    if (epoch !== sessionGeneration || controller.signal.aborted) return;
    csrf = data.csrf;
    if (handoff && !data.profile) {
      const birth = {...handoff, birth_time:handoff.birth_time || ""};
      try {
        const reading = await api("/api/readings/invite", {
          method:"POST", body:JSON.stringify(birth), signal:controller.signal,
        });
        if (epoch !== sessionGeneration || controller.signal.aborted) return;
        if (!reading.computed || typeof reading.text !== "string" || !reading.text.trim()) {
          throw new Error("풀이를 표시하지 못했어요. 출생정보를 다시 입력해 주세요.");
        }
        sessionReady = true;
        await loadGlossary();
        if (epoch !== sessionGeneration || controller.signal.aborted) return;
        showInviteReading(birth, reading);
        return;
      } catch (err) {
        if (epoch !== sessionGeneration || controller.signal.aborted) return;
        if (err.status === 409 && err.code === "profile_exists") {
          data = await api("/api/session", {signal:controller.signal});
          if (epoch !== sessionGeneration || controller.signal.aborted) return;
          csrf = data.csrf;
        }
        if (!data.profile) prefillInviteForm(birth, err);
      }
    }
    // Keep late session data separate from the draft and the active reading.
    recoveredProfile = !profile && !handoff && !existingInviteProfile && (entryStarted || saveOperation)
      ? data.profile : null;
    profile = recoveredProfile ? null : data.profile;
    if (profile) resetWizard();
    sessionReady = true;
    const startReading = location.hash === "#start-reading" || location.hash === "#birth-form";
    if (startReading) history.replaceState(history.state, "", location.pathname);
    if (sharedEntry && !entryMeasured) { entryMeasured = true; measure("shared_link_visit", "card"); }
    if (channelEntry && !channelMeasured) { channelMeasured = true; measure("channel_visit", channelEntry); }
    setReadingWindow(data.reading_window);
    if (profile) {
      fillForm(profile);
      if (!integratedEnabled && viewFromAddress() === "integrated") forgetView();
      if (handoff || existingInviteProfile) {
        showError("invite-profile-notice", "이 브라우저에 이미 저장된 출생정보로 풀이를 보여 드려요.");
      }
      await loadView(viewFromAddress() || defaultView);
    } else {
      if (recoveredProfile && !saveOperation) {
        showError($("profile-card").hidden ? "entry-error" : "form-error",
          "저장된 출생정보가 있어요. 풀이를 보기 전에 어느 정보로 볼지 고를 수 있어요.");
      }
      if (location.hash !== "#form-card" && (!viewFromAddress() || !integratedEnabled)) forgetView();
      document.body.dataset.state = "empty";
      syncEntryLabels();
      if (startReading && $("profile-card").hidden) $("wizard-year").focus();
    }
  })();
  sessionInitialization = initialization;
  syncSaveButton();
  try { await initialization; }
  catch (err) {
    if (epoch !== sessionGeneration || controller.signal.aborted) return;
    if (!sessionReady) csrf = ""; throw err;
  }
  finally {
    if (sessionInitialization === initialization) sessionInitialization = null;
    if (sessionController === controller) sessionController = null;
    syncSaveButton();
  }
}
function setReadingWindow(window) {
  // An older API can still serve daily readings; do not guess its date capabilities.
  dateAvailable = !!(window && /^\d{4}-\d{2}-\d{2}$/.test(window.min) && /^\d{4}-\d{2}-\d{2}$/.test(window.max));
  $("target-date").disabled = !dateAvailable; $("date-submit").disabled = !dateAvailable;
  if (!dateAvailable) { $("date-zone").textContent = "날짜 선택 기능을 확인하지 못했습니다. 오늘·내일 풀이는 계속 볼 수 있습니다."; return; }
  $("target-date").min = window.min; $("target-date").max = window.max;
  if (!$("target-date").value || $("target-date").value < window.min || $("target-date").value > window.max) $("target-date").value = window.min;
  $("date-zone").textContent = `${TZ_LABEL[window.timezone] || window.timezone} 기준 오늘부터 365일 이내를 볼 수 있습니다.`;
}
function drawDaily(result, view, {recordView = true} = {}) {
  const reading = result.reading;
  // Some engine results have five keywords. Keep the full set in the detailed reading.
  const keywords = reading.keywords.slice(0, 3);
  $("keyword-title").textContent = view === "tomorrow" ? "내일을 바라보는 키워드" : view === "dday" ? "그날을 준비하는 키워드" : "오늘을 바라보는 키워드";
  $("reading-date").textContent = result.date; $("reading-date").dateTime = result.date;
  $("reading-date-label").textContent = `${result.date.slice(0, 4)}년 ${koreanDate(result.date)}`;
  $("reading-timezone").textContent = typeof result.reading_timezone === "string" ? result.reading_timezone : "";
  // Chips keep the " · " separators as text so the summary still reads "회복 · 유연 · 시작".
  $("keywords").replaceChildren(...keywords.flatMap((word, i) => {
    const chip = document.createElement("span"); chip.className = "kw"; chip.textContent = word;
    if (!i) return [chip];
    const sep = document.createElement("span"); sep.className = "kw-sep"; sep.textContent = " · ";
    return [sep, chip];
  }));
  const dayGlyphs = pillarGlyphs(reading.day_pillar);
  if (dayGlyphs) {
    const label = document.createElement("span"); label.className = "day-pillar-label";
    label.textContent = `${{tomorrow:"내일의 일진", dday:"그날의 일진"}[view] || "오늘의 일진"} · ${dayGlyphs[0].ko}${dayGlyphs[1].ko}일`;
    $("day-pillar").replaceChildren(...dayGlyphs.map(tile), label);
  } else $("day-pillar").replaceChildren();
  drawDailySections(result);
  $("score").textContent = String(Math.round(reading.score));
  $("low-score-guidance").hidden = reading.score >= 46;
  gloss(["daily-guidance", "daily-evidence", "full-text"], 20);
  $("daily-result").hidden = false;
  shareSource = {date:result.date, keywords, score:reading.score, view, home:publicHomeAddress()};
  if (recordView) recordReadingView(view);
  showPremiumInterest();
}
function validDailySections(sections) {
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const text = value => typeof value === "string" && value.trim().length > 0;
  const guidance = value => object(value) && text(value.title) && text(value.text) && typeof value.qualifier === "string";
  if (!object(sections) || sections.schema_version !== 1
      || ![sections.theme, sections.action, sections.caution].every(guidance)
      || !Array.isArray(sections.evidence) || sections.evidence.length < 4 || sections.evidence.length > 5) return false;
  const allowed = new Set(["relation", "score", "cycle", "time", "limitations"]);
  const ids = new Set();
  for (const section of sections.evidence) {
    if (!object(section) || !allowed.has(section.id) || ids.has(section.id) || !text(section.title)
        || !Array.isArray(section.paragraphs) || !section.paragraphs.length || !section.paragraphs.every(text)) return false;
    ids.add(section.id);
  }
  return ["relation", "score", "cycle", "limitations"].every(id => ids.has(id));
}
function clearDailySections() {
  todayLayout = null;
  ["daily-theme-title", "day-relation", "daily-theme-qualifier", "daily-action-title", "daily-action",
   "daily-caution-title", "daily-caution", "daily-practice-qualifiers", "daily-evidence", "full-text"].forEach(id => $(id).replaceChildren());
  ["daily-guidance", "daily-theme-qualifier", "daily-practice-qualifiers", "daily-evidence"].forEach(id => $(id).hidden = true);
  $("full-text").hidden = false;
  $("daily-details").open = false;
  $("daily-details-summary").textContent = "계산 근거와 전체 풀이 읽기";
  delete $("daily-result").dataset.structured;
}
function clearDailyMetadata() {
  $("reading-date").removeAttribute("datetime");
  ["reading-date", "reading-date-label", "reading-timezone", "keywords", "score", "day-pillar"].forEach(id => $(id).replaceChildren());
}
function drawDailySections(result) {
  clearDailySections();
  const sections = result.sections;
  if (!validDailySections(sections)) {
    $("full-text").textContent = typeof result.text === "string" ? result.text : "";
    return;
  }
  $("daily-theme-title").textContent = sections.theme.title;
  $("day-relation").textContent = sections.theme.text;
  $("daily-theme-qualifier").textContent = sections.theme.qualifier;
  $("daily-theme-qualifier").hidden = !sections.theme.qualifier;
  for (const name of ["action", "caution"]) {
    $("daily-" + name + "-title").textContent = sections[name].title;
    $("daily-" + name).textContent = sections[name].text;
  }
  // A shared qualifier plus a longer version with the same prefix needs only the longer original caption.
  const qualifiers = [...new Set([sections.action.qualifier, sections.caution.qualifier].filter(Boolean))];
  const captions = qualifiers.filter(value => !qualifiers.some(other => other !== value && other.startsWith(value + " · ")));
  $("daily-practice-qualifiers").replaceChildren(...captions.map(value => reportElement("p", "daily-qualifier", value)));
  $("daily-practice-qualifiers").hidden = !captions.length;
  // Keep separators in the copied text, including when mobile paragraphs run inline.
  $("daily-evidence").replaceChildren(...sections.evidence.flatMap((section, index) => {
    const block = reportElement("section", "daily-evidence-section");
    const heading = reportElement("h4", "", section.title);
    heading.id = `daily-evidence-title-${index}`;
    block.setAttribute("aria-labelledby", heading.id);
    block.dataset.evidence = section.id;
    block.append(heading);
    for (const value of section.paragraphs) block.append(" ", reportElement("p", "", value));
    return index ? [" ", block] : [block];
  }));
  $("daily-guidance").hidden = false;
  $("daily-evidence").hidden = false;
  $("full-text").hidden = true;
  $("daily-details-summary").textContent = "해석 근거와 한계 읽기";
  $("daily-result").dataset.structured = "true";
}
let monthResizeObserver = null;
function showBirthLabel(saved) {
  const label = HarujidoBirthCalendar.label(saved);
  $("birth-input-label").textContent = label ? `내 생일 · ${label}` : "";
  $("birth-input-label").hidden = !label;
}
function clearResults() {
  resetGlossaryScope();
  showError("reading-notice", "");
  clearShare(); clearIntegrated(); hidePremiumInterest();
  clearDailySections();
  clearDailyMetadata();
  clearClockLead();
  drawSolarBasis(null);
  showBirthLabel(null);
  clearNatalMarkers(); clearDayun(); clearSeun(); clearZiwei();
  monthResizeObserver?.disconnect(); monthResizeObserver = null;
  ["daily-result", "month-result", "chart-section", "compat-result"].forEach(id => $(id).hidden = true);
  ["pillars", "natal-summary", "element-bars", "chart-warning", "compat-text", "partner-calendar-basis", "month-text", "month-days", "month-day", "kline-chart"].forEach(id => $(id).replaceChildren());
  resetChartDeck(); hideViewPager();
}
// Page-by-page reading. '나의 팔자' is a small card deck (one focused page at a
// time, with title pills on top and a pager below), and every main view ends with
// a button naming the next view. Display only: nothing here is stored or sent.
const CHART_PAGES = [
  {id:"origin", title:"원국 · 십성"}, {id:"markers", title:"신살 · 귀인"}, {id:"flow", title:"대운 · 세운 · 명궁"}];
let chartPage = "origin", chartDeckAll = false;
function smoothScroll() {
  return matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}
function chartPageReady(id) {
  // A page is offered only when something on it was drawn for this chart.
  return [...$("chart-page-" + id).children].some(node =>
    !node.hidden && (node.tagName === "DETAILS" || node.childNodes.length > 0));
}
function syncChartDeck() {
  const ready = CHART_PAGES.filter(page => chartPageReady(page.id));
  if (!ready.some(page => page.id === chartPage)) chartPage = ready[0]?.id || "origin";
  const deck = ready.length > 1, paged = deck && !chartDeckAll;
  $("chart-section").classList.toggle("is-paged", paged);
  $("chart-deck-head").hidden = !deck;
  CHART_PAGES.forEach(page => {
    $("chart-page-" + page.id).hidden = paged && page.id !== chartPage;
    const pill = document.querySelector(`[data-chart-page="${page.id}"]`);
    const number = ready.indexOf(page);
    pill.hidden = number < 0;
    pill.querySelector(".chart-tab-num").textContent = number < 0 ? "" : `${number + 1}/${ready.length}`;
    pill.setAttribute("aria-pressed", String(paged && page.id === chartPage));
  });
  $("chart-deck-mode").textContent = chartDeckAll ? "한 장씩 보기" : "전체 보기";
  const index = ready.findIndex(page => page.id === chartPage);
  const prev = ready[index - 1], next = ready[index + 1];
  $("chart-pager").hidden = !paged;
  $("chart-prev").hidden = !prev; $("chart-prev").dataset.chartGo = prev ? prev.id : "";
  $("chart-prev").textContent = prev ? `← 이전 · ${prev.title}` : "";
  $("chart-next").hidden = !next; $("chart-next").dataset.chartGo = next ? next.id : "";
  $("chart-next").textContent = next ? `다음: ${next.title} →` : "";
  $("chart-count").textContent = paged ? `${index + 1} / ${ready.length}` : "";
}
function showChartPage(id, turn = false) {
  if (!CHART_PAGES.some(page => page.id === id)) return;
  chartPage = id; chartDeckAll = false; syncChartDeck();
  if (!turn) return;
  // Turning from the bottom pager starts the new page at its top, like a book.
  $("chart-section").scrollIntoView({block:"start", behavior:smoothScroll()});
  $("chart-page-" + id).focus({preventScroll:true});
}
function resetChartDeck() { chartPage = "origin"; chartDeckAll = false; syncChartDeck(); }
const VIEW_PAGES = ["integrated", "today", "tomorrow", "month"];
const VIEW_TITLES = {today:"오늘", tomorrow:"내일", month:"이번 달 흐름", integrated:"통합 성향"};
const VIEW_NEXT_LABELS = {today:"오늘 보기", tomorrow:"내일 보기", month:"이번 달 흐름", integrated:"통합 성향"};
function hideViewPager() {
  $("view-pager").hidden = true; $("view-count").textContent = "";
  ["view-next", "view-prev"].forEach(id => { $(id).dataset.gotoView = ""; $(id).textContent = ""; });
}
function roParticle(word) {
  const final = (word.charCodeAt(word.length - 1) - 0xAC00) % 28;
  return final === 0 || final === 8 ? "로" : "으로"; // no 받침 or ㄹ
}
function drawViewPager(view) {
  const views = VIEW_PAGES.filter(name => name !== "integrated" || integratedEnabled);
  const index = views.indexOf(view);
  if (index < 0) { hideViewPager(); return; }
  const next = views[index + 1], prev = views[index - 1];
  // The last view sends the reader back to the start instead of to a dead end.
  const first = VIEW_TITLES[views[0]];
  $("view-next").dataset.gotoView = next || views[0];
  $("view-next").textContent = next ? `다음 · ${VIEW_NEXT_LABELS[next]} →` : `← ${first}${roParticle(first)} 돌아가기`;
  $("view-prev").hidden = !prev || !next;
  $("view-prev").dataset.gotoView = prev && next ? prev : "";
  $("view-prev").textContent = prev && next ? `← 이전 · ${VIEW_TITLES[prev]}` : "";
  $("view-count").textContent = `${index + 1} / ${views.length}`;
  $("view-pager").hidden = false;
}
function reportElement(tag, className, text) {
  const node = document.createElement(tag); if (className) node.className = className;
  if (text !== undefined) node.textContent = text; return node;
}
function publicHomeAddress() {
  // The template's PUBLIC_ORIGIN, not the address this browser happens to use:
  // a tunnel, preview host or 127.0.0.1 must never be printed into a shared card.
  const configured = document.body.dataset.publicOrigin;
  if (typeof configured === "string" && /^https?:\/\//.test(configured)) return configured.replace(/\/$/, "") + "/";
  return location.origin + "/";
}
// Natal systems and their colour families in style.css (--sys-<id>-*).
const PERSPECTIVE_IDS = new Set(["bazi", "ziwei", "western", "vedic", "qimen"]);
function perspective(node, method) {
  if (PERSPECTIVE_IDS.has(method)) node.dataset.method = method;
  return node;
}
// Different rule IDs can refer to the same displayed calculation. Preserve the
// links during validation, then group equal fact sets within a single theme.
function distinctFacts(facts) {
  return new Map(facts.map(fact => [JSON.stringify([fact.method, fact.label, fact.value]), fact]));
}
function claimRows(claims, evidence) {
  const rows = new Map();
  for (const claim of claims) {
    const facts = distinctFacts(claim.evidence_ids.map(id => evidence.get(id)));
    const key = JSON.stringify([...facts.keys()].sort());
    if (!rows.has(key)) rows.set(key, {method: claim.method, facts, readings: new Set()});
    rows.get(key).readings.add(claim.text);
  }
  return [...rows.values()];
}
function claimFacts(facts) {
  const list = reportElement("ul", "claim-facts");
  facts.forEach(fact => list.append(reportElement("li", "", `${fact.label}: ${fact.value}`)));
  return list;
}
function integratedMethodCard(method, themes, evidence) {
  // These are views of the report's existing claims and facts. Opening a card
  // does not calculate, fetch or remember another reading.
  const used = method.used_in_reading && method.status !== "unavailable";
  const box = reportElement(used ? "details" : "article", "integrated-method");
  box.dataset.state = method.status; box.dataset.method = method.method;
  const header = reportElement(used ? "summary" : "div", "method-heading");
  const state = used ? (method.status === "ready" ? "풀이에 사용" : "일부 사용") : "풀이에서 제외";
  header.append(reportElement("span", "method-label", method.label), reportElement("span", "method-state", state));
  if (used && method.takeaway?.trim()) header.append(reportElement("span", "method-takeaway", method.takeaway));
  if (!used || method.status === "partial" || (method.reason && method.reason !== "계산된 출생 자료를 해석에 사용했어요.")) {
    header.append(reportElement("span", "method-reason", method.reason || (used ? "계산한 범위의 근거만 사용합니다." : "풀이에 쓸 계산 근거가 없어요.")));
  }
  if (used) {
    box.setAttribute("name", "integrated-method");
    // One compact row per system (`사주 · 풀이에 사용 +`): the full reading waits behind it.
    const mark = reportElement("span", "method-toggle-mark"); mark.setAttribute("aria-hidden", "true");
    header.insertBefore(mark, header.children[2] || null);
    box.append(header);
    deferDisclosure(box, () => {
      const body = reportElement("div", "method-reading");
      themes.forEach(theme => {
        const claims = theme.claims.filter(claim => claim.method === method.method);
        if (!claims.length) return;
        const section = reportElement("section", "method-theme");
        section.append(reportElement("h5", "", theme.title));
        claimRows(claims, evidence).forEach(({facts, readings}) => {
          const pair = reportElement("dl", "method-claim");
          const values = reportElement("dd"); values.append(claimFacts(facts));
          pair.append(reportElement("dt", "", "계산값"), values,
            reportElement("dt", "", "해석"), reportElement("dd", "method-interpretation", [...readings].join(" ")));
          section.append(pair);
        });
        body.append(section);
      });
      if (!body.childElementCount) body.append(reportElement("p", "field-note", "이번에 계산한 범위에서는 이 체계로 연결한 성향 해석이 없습니다."));
      box.append(body);
    });
    // The name attribute groups native details in current browsers; the toggle
    // handler also keeps one card open where that grouping is not supported.
    box.addEventListener("toggle", () => {
      if (!box.open || !box.isConnected) return;
      $("integrated-methods").querySelectorAll("details[open]").forEach(other => {
        if (other !== box) other.open = false;
      });
    });
  } else box.append(header);
  return box;
}
function drawIntegrated(result, showTiming, {recordView = true} = {}) {
  const methods = PERSPECTIVE_IDS;
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const strings = value => Array.isArray(value) && value.every(item => typeof item === "string");
  const valid = object(result) && result.schema_version === 1 && result.scope === "natal" && result.kind === "integrated"
    && typeof result.text === "string" && !!result.text.trim() && result.text.length <= 100000 && typeof result.title === "string"
    && (result.cross_summary === undefined || typeof result.cross_summary === "string")
    && strings(result.summary) && strings(result.limitations)
    && Array.isArray(result.methods) && result.methods.length === methods.size
    && result.methods.every(x => object(x) && methods.has(x.method) && typeof x.label === "string" && typeof x.reason === "string"
      && (x.takeaway === undefined || typeof x.takeaway === "string")
      && typeof x.used_in_reading === "boolean" && ["ready", "partial", "unavailable"].includes(x.status))
    && new Set(result.methods.map(x => x.method)).size === methods.size
    && Array.isArray(result.evidence) && result.evidence.every(x => object(x) && typeof x.id === "string"
      && methods.has(x.method) && typeof x.label === "string" && typeof x.value === "string")
    && new Set(result.evidence.map(x => x.id)).size === result.evidence.length
    && Array.isArray(result.themes) && result.themes.every(theme => object(theme)
      && typeof theme.id === "string" && typeof theme.title === "string" && typeof theme.summary === "string"
      && Array.isArray(theme.claims) && theme.claims.every(claim => object(claim)
        && typeof claim.id === "string" && typeof claim.text === "string" && methods.has(claim.method)
        && typeof claim.rule_id === "string" && claim.time_scope === "natal" && strings(claim.evidence_ids))
      && ["agreements", "differences"].every(key => Array.isArray(theme[key]) && theme[key].every(item => object(item)
        && typeof item.text === "string" && strings(item.claim_ids) && strings(item.methods)
        && item.methods.every(method => methods.has(method)))));
  const evidence = new Map(valid ? result.evidence.map(fact => [fact.id, fact]) : []);
  const linked = valid && result.themes.every(theme => {
    const claimIds = new Set(theme.claims.map(x => x.id));
    return claimIds.size === theme.claims.length
      && theme.claims.every(claim => claim.evidence_ids.length
        && claim.evidence_ids.every(id => evidence.get(id)?.method === claim.method))
      && [...theme.agreements, ...theme.differences].every(item => item.claim_ids.every(id => claimIds.has(id)));
  });
  if (!linked) {
    throw new Error("통합 리포트 형식을 확인하지 못했습니다. 오늘의 풀이는 다른 탭에서 볼 수 있습니다.");
  }
  $("integrated-title").textContent = result.title;
  // "unavailable" also covers omitted input. Only calculation failures carry this reason.
  const failureNotice = result.methods
    .filter(method => !method.used_in_reading && method.reason.startsWith(INTEGRATED_FAILURE))
    .map(method => `[${method.label}] ${INTEGRATED_FAILURE}`).join("\n");
  showError("integrated-failures", failureNotice);
  const methodLabels = new Map(result.methods.map(method => [method.method, method.label]));
  const methodsSection = $("integrated-methods-section");
  deferDisclosure(methodsSection, () => {
    methodsSection.append($("integrated-methods-section-template").content.cloneNode(true));
    $("integrated-methods").append(...result.methods.map(method => integratedMethodCard(method, result.themes, evidence)));
    gloss(["integrated-methods"], 50);
  });
  $("integrated-summary").replaceChildren(...result.summary.map(text => reportElement("li", "", text)));
  $("integrated-themes").replaceChildren(...result.themes.map(theme => {
    const section = reportElement("section", "integrated-theme");
    section.append(reportElement("h4", "", theme.title));
    if (![...theme.agreements, ...theme.differences].some(item => item.text === theme.summary)) section.append(reportElement("p", "theme-summary", theme.summary));
    [["agreements", "함께 나타난 관점"], ["differences", "서로 다른 관점"]].forEach(([key, title]) => {
      const items = theme[key] || [];
      if (!items.length) return;
      const group = reportElement("div", `theme-${key}`); group.append(reportElement("h5", "", title));
      const list = reportElement("ul");
      items.forEach(item => list.append(reportElement("li", "", item.text)));
      group.append(list); section.append(group);
    });
    const details = reportElement("details", "theme-evidence"); details.append(reportElement("summary", "", "체계별 해석과 근거 보기"));
    deferDisclosure(details, () => {
      if (failureNotice) details.append(reportElement("div", "error", failureNotice));
      const list = reportElement("ul", "theme-claims");
      claimRows(theme.claims, evidence).forEach(({method, facts, readings}) => {
        const item = perspective(reportElement("li"), method);
        item.append(perspective(reportElement("span", "claim-method", methodLabels.get(method) || method), method),
          reportElement("p", "", [...readings].join(" ")), claimFacts(facts));
        list.append(item);
      });
      details.append(list);
    });
    section.append(details); return section;
  }));
  const facts = $("integrated-facts");
  deferDisclosure(facts, () => {
    const list = reportElement("dl");
    list.id = "integrated-evidence";
    list.append(...[...distinctFacts(result.evidence).values()].flatMap(fact => [
      perspective(reportElement("dt", "", `${methodLabels.get(fact.method) || fact.method} · ${fact.label}`), fact.method),
      perspective(reportElement("dd", "", fact.value), fact.method),
    ]));
    facts.append(list);
    gloss(["integrated-evidence"], 60);
  });
  integratedReport = result.text;
  const original = $("integrated-original");
  deferDisclosure(original, () => {
    const text = reportElement("p", "preserve-lines", result.text);
    text.id = "integrated-text";
    original.append(text);
  });
  const story = validStory(result);
  let attached = false;
  // Show the report before the reading flow measures it: a hidden element reports
  // every position as 0, which would restore to the wrong chapter.
  $("integrated-result").hidden = false;
  showPremiumInterest();
  // Reserve the clock and timing rows before restoring a saved chapter.
  showTiming();
  if (story && window.HarujidoReadingFlow) {
    attached = window.HarujidoReadingFlow.attach(result, {
      failureNotice,
      glossaryScope: readingGlossaryScope,
      afterLead: () => placeReadingInvite("integrated"),
      primaryLabel: "2027 신년 리포트 보기",
      onPrimary: () => { location.assign("/2027"); }});
    if (!attached) window.HarujidoReadingFlow.detach();
  } else {
    window.HarujidoReadingFlow?.detach();
    if (result.cross_summary) {
      $("reading-lead").replaceChildren(reportElement("p", "cross-summary", result.cross_summary));
      $("reading-lead").hidden = false;
    }
  }
  if (!attached) {
    const supporting = result.supporting_summary_block;
    if (typeof supporting?.text === "string" && typeof supporting.section_title === "string") {
      $("integrated-themes").append(reportElement("h4", "", supporting.section_title),
                                    reportElement("p", "", supporting.text));
    }
    gloss(["reading-lead", "integrated-summary", "integrated-themes", "integrated-limitations"], 40);
    placeReadingInvite("integrated");
  }
  // Keep every disclosure in the list layout and only missing ones in the chapter layout.
  const shown = attached ? result.chapters.find(chapter => chapter.id === "limits")?.paragraphs : [];
  const remaining = result.limitations.filter(text => !shown?.includes(text));
  $("integrated-limitations").replaceChildren(...remaining.map(text => reportElement("li", "", text)));
  $("integrated-limits-section").hidden = !remaining.length;
  if (recordView) recordReadingView("integrated");
}
function validStory(result) {
  // The reading flow receives already validated report fields; chapters are optional
  // so an older server can still render the previous list layout.
  const strings = value => Array.isArray(value) && value.every(item => typeof item === "string");
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  if (!object(result.lead) || typeof result.lead.conclusion !== "string" || typeof result.lead.analogy !== "string"
      || !Array.isArray(result.lead.boundary) || result.lead.boundary.length !== 3
      || !result.lead.boundary.every(item => object(item) && typeof item.label === "string" && typeof item.text === "string")) return false;
  if (!Array.isArray(result.chapters) || result.chapters.length < 3 || result.chapters.length > 8) return false;
  const ids = new Set();
  const groups = new Set(["start", "themes", "close"]);
  let expected = 1;
  for (const chapter of result.chapters) {
    // The table of contents is built from group and the heading from number, so a
    // value the renderer cannot place must send the page to the list layout.
    if (!object(chapter) || typeof chapter.id !== "string" || !chapter.id.trim() || ids.has(chapter.id)
        || chapter.number !== expected || !groups.has(chapter.group)
        || typeof chapter.title !== "string" || !chapter.title.trim()
        || typeof chapter.question !== "string" || !chapter.question.trim()
        || typeof chapter.basis !== "string"
        || !strings(chapter.paragraphs) || typeof chapter.scene !== "string"
        || typeof chapter.practice !== "string" || typeof chapter.closing !== "string"
        || !strings(chapter.claim_ids)
        || !object(chapter.why) || !strings(chapter.why.positions) || !strings(chapter.why.rules)
        || typeof chapter.why.period !== "string" || typeof chapter.why.scope !== "string") return false;
    ids.add(chapter.id);
    expected += 1;
  }
  if (!Array.isArray(result.glossary) || !result.glossary.length) return false;
  const terms = new Set();
  for (const entry of result.glossary) {
    // An empty or repeated term would decorate the text with a blank or duplicate button.
    if (!object(entry) || typeof entry.term !== "string" || !entry.term.trim() || terms.has(entry.term)
        || typeof entry.one_line !== "string" || !entry.one_line.trim()
        || typeof entry.detail !== "string" || !entry.detail.trim()) return false;
    terms.add(entry.term);
  }
  return true;
}
const PILLAR_LABELS = {year:"년주", month:"월주", day:"일주", time:"시주"};
const PLACEMENT_LABELS = {
  noble_cheoneul:"천을귀인", noble_taegeuk:"태극귀인", noble_mungok:"문곡귀인",
  noble_cheonju:"천주귀인", noble_jeongrok:"정록(건록)",
  noble_munchang:"문창귀인", noble_hakdang:"학당귀인", noble_amrok:"암록", noble_geumyeo:"금여",
  noble_woldeok:"월덕귀인", noble_cheondeok:"천덕귀인", noble_samgi:"삼기귀인",
  special_hyeonchim:"현침살", special_goegang:"괴강살", special_baekho:"백호대살",
  special_yangin:"양인살", special_hongyeom:"홍염살", special_gwimun:"귀문관살",
};
const MARKER_LABELS = {
  ...PLACEMENT_LABELS,
  wonjin_all_pairs:"두 기둥의 지지 조합",
  dohwa_year_triad:"년지 기준",
  dohwa_day_triad:"일지 기준",
  dohwa_broad_branches:"간이 기준 · 자·오·묘·유",
  spirit_geopsal:"겁살",
  spirit_jaesal:"재살",
  spirit_cheonsal:"천살",
  spirit_jisal:"지살",
  spirit_yeonsal:"연살(도화)",
  spirit_wolsal:"월살",
  spirit_mangsinsal:"망신살",
  spirit_jangseong:"장성살",
  spirit_banan:"반안살",
  spirit_yeokma:"역마살",
  spirit_yukhae:"육해살",
  spirit_hwagae:"화개살",
};
const MARKER_STATUS = {
  detected:"조건에 맞음", not_detected:"조건에 맞는 자리 없음",
  insufficient_input:"입력 부족", unsupported:"미지원",
};
const DAY_PILLAR_MARKERS = new Map([
  ["special_goegang", "정통 4일주(庚辰·庚戌·壬辰·戊戌) 적용, 확장표(戊辰·壬戌) 제외"],
  ["special_baekho", "표준 7일주(甲辰·乙未·丙戌·丁丑·戊辰·壬戌·癸丑) 적용"],
]);
function clearNatalMarkers() {
  $("natal-markers").open = false;
  $("natal-markers").hidden = true;
  $("natal-marker-results").replaceChildren();
  $("natal-coverage").textContent = "";
  $("natal-hits").replaceChildren();
}
function markerGlyph(character, kind) {
  const value = glyph(character, kind === "stem" ? STEMS : BRANCHES);
  return value ? `${value.ko}(${value.han})` : "";
}
function validMarkerRule(rule) {
  if (!rule || !Object.hasOwn(MARKER_LABELS, rule.id) ||
      !Object.hasOwn(MARKER_STATUS, rule.status) || !Array.isArray(rule.evidence) ||
      (rule.status === "detected") !== (rule.evidence.length > 0)) return false;
  const validPosition = position => Object.hasOwn(PILLAR_LABELS, position);
  const validPlace = (position, branch) => validPosition(position) && !!glyph(branch, BRANCHES);
  if (rule.id === "wonjin_all_pairs" || rule.id === "special_gwimun") {
    return rule.evidence.every(match => Array.isArray(match?.positions) && match.positions.length === 2 &&
      Array.isArray(match.branches) && match.branches.length === 2 &&
      match.positions.every((position, i) => validPlace(position, match.branches[i])) &&
      (rule.id !== "special_gwimun" || typeof match.adjacent === "boolean"));
  }
  if (rule.id === "noble_samgi") {
    return rule.evidence.every(match => ["천상삼기", "지하삼기", "인중삼기"].includes(match?.kind) &&
      Array.isArray(match.positions) && match.positions.length === 3 && match.positions.every(validPosition) &&
      Array.isArray(match.stems) && match.stems.length === 3 && match.stems.every(stem => glyph(stem, STEMS)));
  }
  if (DAY_PILLAR_MARKERS.has(rule.id)) {
    return rule.target_kind === "pillar" && rule.evidence.every(match => match?.position === "day" && typeof match.pillar === "string" &&
      pillarGlyphs(match.pillar));
  }
  if (rule.id === "special_hyeonchim") {
    return rule.evidence.every(match => match && validPosition(match.position) &&
      match.reference_position === match.position && (glyph(match.stem, STEMS) || glyph(match.branch, BRANCHES)));
  }
  if (rule.reference_position === "month") {
    const kind = rule.target_kind;
    return rule.evidence.every(match => match && validPosition(match.position) && ["stem", "branch"].includes(kind) &&
      markerGlyph(match[kind], kind) && match[kind] === rule[`target_${kind}`]);
  }
  if (rule.target_kind === "branch" && rule.reference_position === "day") {
    return rule.evidence.every(match => match && validPlace(match.position, match.branch) &&
      glyph(rule.reference_stem, STEMS) && match.branch === rule.target_branch);
  }
  if (Object.hasOwn(PLACEMENT_LABELS, rule.id)) {
    return rule.evidence.every(match => match && validPlace(match.position, match.branch) &&
      ["year", "day"].includes(match.reference_position) && glyph(match.reference_stem, STEMS));
  }
  return rule.evidence.every(match => match && validPlace(match.position, match.branch));
}
function markerBasis(rule) {
  const place = (position, character, kind) => `${PILLAR_LABELS[position]} ${markerGlyph(character, kind)}`;
  const matches = rule.evidence.map(match => {
    if (rule.id === "wonjin_all_pairs" || rule.id === "special_gwimun") {
      const pair = match.positions.map((position, i) => place(position, match.branches[i])).join(" ↔ ");
      return match.adjacent ? `${pair} (인접)` : pair;
    }
    if (rule.id === "noble_samgi") {
      return `${match.kind} · ${match.positions.map((position, i) =>
        PILLAR_LABELS[position][0] + "간 " + match.stems[i]).join(" → ")}`;
    }
    if (DAY_PILLAR_MARKERS.has(rule.id)) {
      return `일주 ${pillarGlyphs(match.pillar).map(part => part.ko).join("")}(${match.pillar})`;
    }
    if (match.reference_stem) {
      const basis = match.reference_position === "day" ? "일간" : "년간";
      return `${basis} ${match.reference_stem} → ${place(match.position, match.branch)}`;
    }
    if (match.stem) return place(match.position, match.stem, "stem");
    return place(match.position, match.branch);
  });
  let criterion = "";
  if (DAY_PILLAR_MARKERS.has(rule.id)) {
    criterion = rule.reference_pillar
      ? `일주 ${rule.reference_pillar} 기준 · ${DAY_PILLAR_MARKERS.get(rule.id)}`
      : "일주가 정해져야 확인할 수 있습니다.";
  } else if (rule.target_kind === "stem_sequence") {
    if (!matches.length) criterion = "년·월·일 또는 월·일·시의 연속된 천간 기준";
  } else if (rule.target_kind === "branch_pair") {
    if (!matches.length) criterion = "두 기둥의 지지 조합 기준";
  } else if (rule.reference_position === "month") {
    const kind = rule.target_kind;
    criterion = rule.reference_branch
      ? `월지 ${rule.reference_branch} → ${kind === "stem" ? "천간" : "지지"} ${markerGlyph(rule[`target_${kind}`], kind)}`
      : "월지가 정해져야 기준 글자를 고를 수 있습니다.";
  } else if (rule.reference_position === "day" && rule.target_kind === "branch") {
    if (rule.target_branch) criterion = `일간 ${rule.reference_stem} → 지지 ${markerGlyph(rule.target_branch, "branch")}`;
    else if (rule.reference_stem) criterion = `일간 ${rule.reference_stem} · 양간에만 적용`;
    else criterion = "일간이 정해져야 기준 글자를 고를 수 있습니다.";
  } else if (rule.reference_position) {
    criterion = rule.target_branch
      ? `${place(rule.reference_position, rule.reference_branch)} 기준으로 ${markerGlyph(rule.target_branch, "branch")} 자리를 찾습니다.`
      : `${PILLAR_LABELS[rule.reference_position]}가 정해져야 기준 글자를 고를 수 있습니다.`;
  }
  return {matches:matches.join(" / "), criterion};
}
function drawNatalMarkers(data, reading) {
  clearNatalMarkers();
  if (data == null) return reading == null;
  if (data?.schema_version !== 1 || data.rule_version !== "natal-markers-v4" ||
      !Array.isArray(data.coverage?.available_positions) || !Array.isArray(data.rules) ||
      !data.rules.every(validMarkerRule)) return false;
  const rules = new Map(data.rules.map(rule => [rule.id, rule]));
  if (rules.size !== data.rules.length || !Object.keys(MARKER_LABELS).every(id => rules.has(id))) return false;

  const sections = [
    {title:"원진", ids:["wonjin_all_pairs"],
      description:"네 기둥에서 두 지지를 짝지어 자·미, 축·오, 인·유, 묘·신, 진·해, 사·술 중 하나인지 봅니다."},
    {title:"도화", ids:["dohwa_year_triad", "dohwa_day_triad", "dohwa_broad_branches"],
      description:"년지와 일지를 출발점으로 삼는 기준을 각각 살펴봅니다. 자·오·묘·유가 한 자리라도 있는지 보는 간이 기준도 따로 표시합니다."},
    {title:"십이신살", ids:["spirit_geopsal", "spirit_jaesal", "spirit_cheonsal", "spirit_jisal",
      "spirit_yeonsal", "spirit_wolsal", "spirit_mangsinsal", "spirit_jangseong",
      "spirit_banan", "spirit_yeokma", "spirit_yukhae", "spirit_hwagae"],
      description:"년지(띠)가 속한 삼합을 기준으로 나머지 지지에 열두 이름을 붙입니다. 같은 글자도 일지 기준으로 보면 이름이 달라지므로, 이 화면은 년지 기준만 표시합니다."},
    {title:"귀인·특수 신살", ids:Object.keys(PLACEMENT_LABELS),
      description:"천을·태극·문곡·천주는 일간과 년간을 각각 기준으로 보며, 정록은 일간을 봅니다. 현침살은 원국에 있는 甲·辛·卯·午·申의 자리입니다."},
  ];
  const nodes = sections.map(section => {
    const box = reportElement("section", "natal-marker");
    const list = reportElement("dl");
    box.append(reportElement("h4", "", section.title), reportElement("p", "", section.description), list);
    for (const id of section.ids) {
      const rule = rules.get(id);
      const {matches, criterion} = markerBasis(rule);
      const value = reportElement("dd");
      value.append(reportElement("span", rule.status === "detected" ? "marker-hit" : "", MARKER_STATUS[rule.status]));
      if (matches) value.append(" · ", matches);
      if (criterion) value.append(reportElement("small", "marker-criterion", criterion));
      list.append(reportElement("dt", "", MARKER_LABELS[id]), value);
    }
    return box;
  });
  const available = data.coverage.available_positions.map(key => PILLAR_LABELS[key]).join("·");
  $("natal-coverage").textContent = `판정 규칙 v4 · 확인한 자리 ${available || "없음"}. ` +
    (data.coverage.complete ? "" : "빠진 자리를 알게 되면 추가로 맞는 조합이 생길 수 있습니다.");
  const validReading = reading?.schema_version === 1 && reading.rule_version === "natal-marker-reading-v1"
    && typeof reading.summary?.headline === "string" && typeof reading.summary?.text === "string"
    && Array.isArray(reading.groups) && reading.groups.every(group =>
      typeof group?.title === "string" && Array.isArray(group.items) && group.items.every(item =>
        (item?.title === undefined || typeof item.title === "string")
        && typeof item?.label === "string" && typeof item.pillar_label === "string" && typeof item.reading === "string"));
  if (validReading) {
    const lead = reportElement("section", "marker-lead");
    lead.append(reportElement("h4", "", reading.summary.headline), reportElement("p", "", reading.summary.text));
    const hits = $("natal-hits");
    hits.append(lead);
    for (const group of reading.groups) {
      const section = reportElement("section", "marker-group");
      section.append(reportElement("h4", "", group.title));
      for (const item of group.items) {
        const card = reportElement("article", "marker-card");
        const heading = item.title || item.label;
        const subtitle = item.title ? `전통 용어: ${item.label} · ${item.pillar_label}` : item.pillar_label;
        card.append(reportElement("h5", "", heading), reportElement("small", "", subtitle),
          reportElement("p", "", item.reading));
        section.append(card);
      }
      hits.append(section);
    }
  }
  $("natal-marker-results").replaceChildren(...nodes);
  $("natal-markers").hidden = false;
  return reading == null || validReading;
}
const CHART_REPORT_STATUS = new Set(["ready", "insufficient_input", "unavailable"]);
const CHART_SECTIONS = {
  dayun: {body:"current", summary:"계산값 · 절기 기반", rule:"dayun-display-v1", failure:"대운을 표시하지 못했습니다."},
  seun: {body:"current", summary:"계산값 · 절기 기반", rule:"seun-display-v1", failure:"세운·월운을 표시하지 못했습니다."},
  ziwei: {body:"overview", summary:"계산값 · 명궁 배치", rule:"ziwei-display-v1", failure:"자미두수 명궁을 표시하지 못했습니다."},
};
const DAYUN_PILLAR = /^[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$/;
function validChartPillar(value) {
  return typeof value === "string" && value.length === 2 && DAYUN_PILLAR.test(value);
}
function clearChartSection(kind) {
  const section = CHART_SECTIONS[kind], details = $(`${kind}-details`), body = $(`${kind}-${section.body}`);
  details.open = false; details.hidden = true;
  $(`${kind}-summary-label`).textContent = section.summary;
  body.replaceChildren(); body.hidden = true;
  ["lede", "limits", ...(kind === "seun" ? ["guide"] : [])].forEach(part => { $(`${kind}-${part}`).textContent = ""; });
}
function clearDayun() { clearChartSection("dayun"); }
function clearSeun() { clearChartSection("seun"); }
function clearZiwei() { clearChartSection("ziwei"); }
function chartSectionStatus(kind, data) {
  if (data == null) return null;
  if (data.schema_version !== 1 || data.rule_version !== CHART_SECTIONS[kind].rule ||
      !CHART_REPORT_STATUS.has(data.status)) return "invalid";
  if (data.status === "ready") return "ready";
  $(`${kind}-details`).hidden = false;
  $(`${kind}-summary-label`).textContent = "계산 보류";
  $(`${kind}-lede`).textContent = typeof data.reason === "string" && data.reason ? data.reason : CHART_SECTIONS[kind].failure;
  return data.status;
}
function chartSectionHeading(prefix, label, title, titleClass = "pillar") {
  const top = reportElement("div", `${prefix}-top`);
  top.append(reportElement("span", `${prefix}-label`, label), reportElement("strong", `${prefix}-${titleClass}`, title));
  return top;
}
function validDayunCycle(cycle, index) {
  return cycle && cycle.index === index && validChartPillar(cycle.pillar) &&
    Number.isInteger(cycle.start_year) && Number.isInteger(cycle.end_year) &&
    cycle.end_year >= cycle.start_year && Number.isInteger(cycle.age_from) &&
    Number.isInteger(cycle.age_to) && typeof cycle.pillar_korean === "string" &&
    typeof cycle.stem_element === "string" && typeof cycle.branch_element === "string" &&
    typeof cycle.ten_god === "string" && typeof cycle.is_current === "boolean";
}
function validAnnualTiming(annual) {
  const validMonths = months => Array.isArray(months) && months.every(month =>
    Number.isInteger(month) && month >= 1 && month <= 12);
  return annual?.year === 2027 && validChartPillar(annual.pillar) && typeof annual.pillar_korean === "string" &&
    ((annual.clash_months === null && annual.harmony_months === null) ||
     (validMonths(annual.clash_months) && validMonths(annual.harmony_months)));
}
function drawTimeFrame(chart, failed = false) {
  const card = $("time-frame"), body = $("time-frame-body");
  const rows = [];
  const add = (id, fact, note = "") => {
    const row = reportElement("div", "time-frame-row");
    row.id = "time-frame-" + id;
    row.append(reportElement("p", "time-frame-fact", fact));
    if (note) row.append(reportElement("p", "field-note", note));
    rows.push(row);
  };
  const addRetry = () => {
    const retry = reportElement("button", "text-button", "시간 계산값 다시 불러오기");
    retry.type = "button";
    retry.addEventListener("click", () => {
      if (checkLocalSessionExpiry()) return;
      const heading = $("time-frame-title");
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
      refreshIntegratedChart?.(true);
    });
    rows.push(retry);
  };
  if (failed || (chart && !chart.ok)) {
    add("status", "시간 계산값을 불러오지 못했어요.");
    addRetry();
  } else if (!chart) {
    add("status", "시간 계산값을 불러오고 있어요.");
  } else {
    const {dayun, time_frame: timing} = chart;
    const current = dayun?.cycles?.[0];
    if (typeof chart.shichen_boundary_notice === "string" && chart.shichen_boundary_notice.trim()) {
      add("dayun-reason", "절입이 걸린 시진이라 대운은 보류했어요.");
    } else if (dayun?.status === "ready" && validDayunCycle(current, dayun.current_index) && current.is_current
        && current.start_year <= dayun.current_year && dayun.current_year <= current.end_year) {
      add("current", `현재 대운 ${current.pillar_korean}(${current.pillar}) · ${current.start_year}~${current.end_year}년`);
      if (Number.isInteger(timing?.next_change_year) && timing.next_change_year > current.end_year) {
        add("next", `다음 대운 시작 · ${timing.next_change_year}년`);
      }
    } else if (dayun?.status === "insufficient_input") {
      add("dayun-reason", chart.pillars?.time ? "성별이 없어 대운 방향을 계산하지 않았어요."
        : "출생시각을 몰라 대운은 계산하지 않았어요.");
    } else {
      const reason = typeof dayun?.reason === "string" && dayun.reason.trim() ? dayun.reason
        : dayun?.status === "ready" ? "기준 연도에 해당하는 대운 구간이 없어요." : "현재 대운을 계산하지 못했어요.";
      add("dayun-reason", reason);
    }
    const annual = timing?.annual;
    if (validAnnualTiming(annual)) {
      add("annual", `2027년 세운 · ${annual.pillar_korean}(${annual.pillar})`, "입춘부터 다음 입춘 전날까지예요.");
      const monthLabels = months => months.map(month => month === 1 ? `${annual.year + 1}년 1월` : `${month}월`).join(", ") || "해당 없음";
      if (annual.clash_months !== null) {
        add("clash", `충이 되는 달 · ${monthLabels(annual.clash_months)}`, "태어난 날과 그달의 둘째 글자가 마주 봐요.");
        add("harmony", `육합이 되는 달 · ${monthLabels(annual.harmony_months)}`, "태어난 날과 그달의 둘째 글자가 짝이에요.");
      } else {
        add("month-reason", "충과 육합에 해당하는 달을 확인하지 못했어요.");
      }
    } else {
      add("annual-reason", "2027년 세운을 표시할 수 없어요.");
      addRetry();
    }
  }
  // Keep the next section in place when the chart arrives above the viewport.
  // Measuring after layout also accounts for native browser scroll anchoring.
  const before = card.hidden ? null : card.getBoundingClientRect().bottom;
  readingGlossaryScope?.releaseContainer(card);
  clearTerms(card);
  body.replaceChildren(...rows);
  gloss(["time-frame"], 30);
  card.hidden = false;
  if (before !== null && before <= 0) {
    const delta = card.getBoundingClientRect().bottom - before;
    if (Math.abs(delta) >= 1) scrollBy({top: delta, behavior: "instant"});
  }
}
function drawDayun(data) {
  clearDayun();
  const status = chartSectionStatus("dayun", data);
  if (status !== "ready") return status === null || status === "insufficient_input";
  if (!Array.isArray(data.cycles) || data.cycles.length > 1 ||
      !Number.isInteger(data.current_year) ||
      !Array.isArray(data.summary) || !data.summary.every(text => typeof text === "string")) return false;
  const [current] = data.cycles;
  if (data.current_index === null) {
    if (data.cycles.length !== 0) return false;
  } else if (!Number.isInteger(data.current_index) || !validDayunCycle(current, data.current_index) ||
      !current.is_current || !(current.start_year <= data.current_year && data.current_year <= current.end_year)) {
    return false;
  }
  $("dayun-details").hidden = false;
  $("dayun-summary-label").textContent = current
    ? `지금 ${current.pillar} ${current.pillar_korean} · ${current.start_year}~${current.end_year}년`
    : "표시 구간 밖";
  $("dayun-lede").textContent = data.summary.join(" ");
  if (current) {
    const box = $("dayun-current");
    box.append(chartSectionHeading("dayun-current", "지금 지나가는 대운", `${current.pillar} ${current.pillar_korean}`),
      reportElement("p", "dayun-current-period", `${current.start_year}~${current.end_year}년 · 연 나이 ${current.age_from}~${current.age_to}세`),
      reportElement("p", "dayun-current-god", `${current.ten_god} · 천간 ${current.stem_element} · 지지 ${current.branch_element}`));
    box.hidden = false;
  }
  $("dayun-limits").textContent = Array.isArray(data.limits) ? data.limits.join(" ") : "";
  return true;
}
const SEUN_DATE = /^\d{4}-\d{2}-\d{2}$/;
function seunShortDate(value) {
  return `${Number(value.slice(5, 7))}.${Number(value.slice(8, 10))}`;
}
function validSeunMonth(month, index) {
  return month && month.index === index && month.order === index + 1 &&
    typeof month.label === "string" && !!month.label.trim() &&
    validChartPillar(month.pillar) && typeof month.pillar_korean === "string" &&
    typeof month.ten_god === "string" && typeof month.stem_element === "string" &&
    typeof month.branch_element === "string" && validChartDate(month.start_date) &&
    validChartDate(month.end_date) && month.start_date <= month.end_date &&
    typeof month.is_current === "boolean";
}
function drawSeun(data) {
  clearSeun();
  const status = chartSectionStatus("seun", data);
  if (status !== "ready") return status === null || status === "insufficient_input";
  const seun = data.seun;
  if (!seun || !Number.isInteger(seun.year) || !validChartPillar(seun.pillar) ||
      typeof seun.pillar_korean !== "string" || typeof seun.ten_god !== "string" ||
      typeof seun.stem_element !== "string" || typeof seun.branch_element !== "string" ||
      !validChartDate(seun.start_date) || !validChartDate(seun.end_date) ||
      seun.start_date > seun.end_date) return false;
  const index = data.current_month_index;
  if (!Number.isInteger(index) || index < 0 || index > 11 ||
      !Array.isArray(data.months) || data.months.length !== 1 ||
      !Array.isArray(data.summary) || !data.summary.every(text => typeof text === "string")) return false;
  const [current] = data.months;
  if (!validSeunMonth(current, index) || !current.is_current || !validChartDate(data.as_of) ||
      !(seun.start_date <= current.start_date && current.start_date <= data.as_of &&
        data.as_of <= current.end_date && current.end_date <= seun.end_date)) return false;

  $("seun-details").hidden = false;
  $("seun-summary-label").textContent = `올해 ${seun.pillar} ${seun.pillar_korean} · 지금 ${current.label}`;
  $("seun-lede").textContent = data.summary[0] || "";
  const box = $("seun-current");
  box.append(chartSectionHeading("seun-current", "올해 세운", `${seun.pillar} ${seun.pillar_korean}`),
    reportElement("p", "seun-current-period", `${seun.year}년 · ${seun.start_date.replaceAll("-", ".")}~${seun.end_date.replaceAll("-", ".")} · ${seun.ten_god} · 천간 ${seun.stem_element} · 지지 ${seun.branch_element}`));
  box.hidden = false;
  const monthLine = `이번 달은 ${current.label}(${seunShortDate(current.start_date)}~${seunShortDate(current.end_date)}) ${current.pillar} ${current.pillar_korean} · ${current.ten_god} · 천간 ${current.stem_element} · 지지 ${current.branch_element}입니다.`;
  $("seun-guide").textContent = monthLine;
  $("seun-limits").textContent = Array.isArray(data.limits) ? data.limits.join(" ") : "";
  return true;
}
function validZiweiStar(star) {
  return star && typeof star.hanja === "string" && !!star.hanja.trim() &&
    typeof star.korean === "string" && !!star.korean.trim() &&
    typeof star.brightness === "string" && typeof star.brightness_label === "string" &&
    typeof star.sihua === "string";
}
function validZiweiPalace(palace) {
  return palace && palace.order === 1 && palace.id === "ming" &&
    typeof palace.name === "string" && !!palace.name.trim() &&
    typeof palace.hanja === "string" && typeof palace.domain === "string" &&
    Number.isInteger(palace.branch_index) && palace.branch_index >= 0 && palace.branch_index <= 11 &&
    typeof palace.branch === "string" && typeof palace.branch_korean === "string" &&
    validChartPillar(palace.ganzhi) && typeof palace.ganzhi_korean === "string" &&
    typeof palace.is_body_palace === "boolean" &&
    Array.isArray(palace.main_stars) && palace.main_stars.every(validZiweiStar) &&
    typeof palace.is_empty === "boolean" && palace.is_empty === (palace.main_stars.length === 0) &&
    Number.isInteger(palace.daxian_age_from) && Number.isInteger(palace.daxian_age_to) &&
    palace.daxian_age_to >= palace.daxian_age_from &&
    validChartPillar(palace.daxian_ganzhi) && typeof palace.daxian_ganzhi_korean === "string" &&
    typeof palace.is_current_daxian === "boolean" &&
    typeof palace.reading === "string";
}
function formatZiweiStar(star) {
  const details = [star.hanja];
  if (star.brightness_label) details.push(star.brightness_label);
  if (star.sihua) details.push(star.sihua);
  return `${star.korean}(${details.join("·")})`;
}
function validChartDate(value) {
  if (typeof value !== "string" || !SEUN_DATE.test(value) || value.startsWith("0000-")) return false;
  const date = new Date(value + "T00:00:00Z");
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}
function drawZiwei(data) {
  clearZiwei();
  const status = chartSectionStatus("ziwei", data);
  if (status !== "ready") return status === null || status === "insufficient_input";
  if (!Array.isArray(data.palaces) || data.palaces.length !== 1) return false;
  const [ming] = data.palaces;
  if (!validZiweiPalace(ming)) return false;
  const missingReference = data.reference_date === "" && data.nominal_age === null;
  if (!missingReference && (!validChartDate(data.reference_date) ||
      !Number.isInteger(data.nominal_age) || data.nominal_age < 1)) return false;
  if (ming.is_current_daxian && (missingReference || data.nominal_age < ming.daxian_age_from ||
      data.nominal_age > ming.daxian_age_to)) return false;
  const mingStarsLabel = ming.main_stars.length
    ? ming.main_stars.map(s => s.korean).join("·")
    : "공궁";
  $("ziwei-details").hidden = false;
  $("ziwei-summary-label").textContent = `명궁 ${ming.branch}(${ming.branch_korean}) ${mingStarsLabel}`;
  $("ziwei-lede").textContent = [data.wuxing_ju, data.wuxing_ju_korean].filter(Boolean).join(" · ");

  const box = $("ziwei-overview");
  box.append(chartSectionHeading("ziwei-overview", "명궁 · 기본 기질", `${ming.name} (${ming.domain})`, "title"));
  const meta = `궁 간지 ${ming.ganzhi}(${ming.ganzhi_korean}) · 대한 ${ming.daxian_ganzhi}(${ming.daxian_ganzhi_korean}) 허세 ${ming.daxian_age_from}~${ming.daxian_age_to}세`;
  box.append(reportElement("p", "ziwei-overview-meta", meta));
  const starLine = ming.main_stars.length
    ? `주성: ${ming.main_stars.map(formatZiweiStar).join(", ")}`
    : "공궁 (주성 없음)";
  box.append(reportElement("p", "ziwei-overview-stars", starLine));
  if (ming.reading) box.append(reportElement("p", "ziwei-overview-reading", ming.reading));
  box.hidden = false;
  $("ziwei-limits").textContent = Array.isArray(data.limits) ? data.limits.join(" ") : "";
  return true;
}
function drawSolarClock(basis, formatMinutes) {
  const clock = $("solar-clock");
  clock.hidden = true;
  clock.textContent = "";
  if (!basis?.applied || !basis.civil_time || !basis.total_offset_minutes) return;
  // Both clocks are local to the birthplace. Keep the server's seconds at hour boundaries.
  const [civilDay, civilTime] = basis.civil_time.split("T");
  const [solarDay, solarTime] = basis.true_solar_time.split("T");
  const day = solarDay < civilDay ? "전날 " : solarDay > civilDay ? "다음 날 " : "";
  const offset = Math.abs(basis.total_offset_minutes) * 60 < 1
    ? "1초 미만" : formatMinutes(basis.total_offset_minutes).replace(".00분", "분");
  clock.append(`입력 ${civilTime.slice(0, 5)} → `, reportElement("span", "clock-purpose", "시주에 쓴 "),
    `진태양시 ${day}${solarTime.slice(0, 5)}`, reportElement("span", "clock-seconds", solarTime.slice(5)), `(${offset})`);
  clock.hidden = false;
}
function validatedPillarChanges(basis, pillars) {
  const changes = basis?.pillar_changes;
  if (basis?.applied !== true || !pillars || !changes || typeof changes !== "object" || Array.isArray(changes)) return null;
  const keys = Object.keys(changes);
  if (basis.pillars_changed !== (keys.length > 0)) return null;
  for (const key of keys) {
    if (key !== "day" && key !== "hour") return null;
    const change = changes[key];
    if (typeof change?.before !== "string" || !pillarGlyphs(change.before) ||
        typeof change.after !== "string" || !pillarGlyphs(change.after) ||
        change.before === change.after || change.after !== pillars[key === "hour" ? "time" : "day"]) return null;
  }
  // A single remaining change can still satisfy the flag when the other one was lost.
  const civil = basis.civil_time, solar = basis.true_solar_time;
  const matchesClock = (clock, pillar) => {
    if (typeof clock !== "string" || !validChartDate(clock.slice(0, 10)) ||
        !/^T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d$/.test(clock.slice(10))) return false;
    const branch = Math.floor((Number(clock.slice(11, 13)) + 1) / 2) % 12;
    return pillarGlyphs(pillar)?.[1].han === BRANCHES[branch][0];
  };
  if (!matchesClock(civil, changes.hour?.before ?? pillars?.time) || !matchesClock(solar, pillars?.time) ||
      Boolean(changes.day) !== (civil.slice(0, 10) !== solar.slice(0, 10))) return null;
  return changes;
}
function drawSolarComparison(basis, pillars, changes, table = $("solar-compare")) {
  const body = table.tBodies[0];
  table.hidden = true;
  body.replaceChildren();
  table.caption.textContent = "";

  if (!changes || !Number.isFinite(basis.longitude)) return;

  // The server reports only changed pillars. Unchanged values are shared by both clocks.
  const {hour, day} = changes;
  const civil = pillarGlyphs(hour?.before ?? pillars.time), solar = pillarGlyphs(pillars.time);
  if (!civil || !solar) return;
  const reading = pair => pair.map(part => part.ko).join("");
  function row(label, before, after) {
    const tr = body.insertRow();
    const heading = reportElement("th", "", label);
    heading.scope = "row";
    tr.append(heading);
    tr.insertCell().textContent = before;
    tr.insertCell().textContent = after;
  }
  const sameBranch = civil[1].ko === solar[1].ko;
  row("시진", civil[1].ko + "시", solar[1].ko + "시");
  row("시주", reading(civil), reading(solar));
  if (day) {
    const before = pillarGlyphs(day.before), after = pillarGlyphs(day.after);
    if (!before || !after) return;
    row("일주", reading(before), reading(after));
  }
  const summary = !hour ? "시진과 시주가 같아요." : sameBranch
    ? "시진은 같고 시주는 달라요." : "시진과 시주가 달라요.";
  table.caption.textContent = day && !hour ? "시진과 시주는 같고 일주만 달라요."
    : summary + (day ? " 날짜가 바뀌어 일주도 달라요." : "");
  table.hidden = false;
}
let clockRequest = 0;
function clearClockLead() {
  ++clockRequest;
  $("gender-help").hidden = true;
  $("clock-lead").hidden = true;
  $("clock-result").replaceChildren();
  $("clock-result").removeAttribute("aria-busy");
  $("clock-label").textContent = "";
}
function comparisonLongitude() {
  if (!profile.birth_time || profile.birth_time_precision === "shichen") return null;
  if (profile.use_true_solar_time) return profile.solar_longitude;
  // With location storage off the selected city exists only for this page.
  if (birthLocationEnabled) {
    const preset = [...cityPreset.options].find(option => option.value === profile.birthplace_text &&
      option.dataset.zone === profile.timezone && Number(option.dataset.lat) === profile.latitude &&
      Number(option.dataset.lon) === profile.longitude);
    return preset ? profile.longitude : null;
  }
  const city = [...cityPreset.options].find(option => option.value === savedCityChoice && option.dataset.zone === profile.timezone);
  return city ? Number(city.dataset.lon) : null;
}
function readingClock(chart) {
  const correction = chart?.solar_time_correction;
  if (chart?.ok !== true || chart.computed !== true || !correction) return null;
  const solar = profile.use_true_solar_time && Number.isFinite(profile.solar_longitude);
  if (solar) return correction.applied === true && correction.longitude === profile.solar_longitude ? "solar" : null;
  if (correction.applied === false && ["disabled", "missing_longitude"].includes(correction.reason)) return "civil";
  return null;
}
async function drawClockLead(chart, loading = false) {
  const request = ++clockRequest, signal = pending.signal;
  const lead = $("clock-lead"), target = $("clock-result");
  const stale = () => request !== clockRequest || signal.aborted || lead.hidden || checkLocalSessionExpiry();
  lead.hidden = !profile.birth_time;
  $("gender-help").hidden = !profile.birth_time || profile.gender !== "unknown";
  if (!profile.birth_time) return;
  const longitude = comparisonLongitude(), clock = readingClock(chart), solar = clock === "solar";
  readingGlossaryScope?.releaseContainer($("clock-label"));
  $("clock-label").textContent = profile.birth_time_precision === "shichen" ? "선택한 시진 기준"
    : loading ? "풀이 기준을 확인하고 있어요…" : !clock ? "풀이 기준을 확인하지 못했어요."
    : solar ? "진태양시 기준 풀이" : "시계 시각 기준 풀이";
  gloss(["clock-label"], 10);
  if (!Number.isFinite(longitude)) return;
  target.setAttribute("aria-busy", "true");
  target.textContent = "두 시각을 비교하고 있어요…";
  if (loading) return;
  try {
    if (clock) {
      // Never replace the reading chart, cache or saved preference with the alternate result.
      const result = solar ? chart : await api("/api/chart", {
        method:"POST", body:JSON.stringify({solar_longitude:longitude}), signal, requireStateTag:true,
        headers:{"X-Harujido-State":browserStateTag}
      });
      if (stale()) return;
      const basis = result.solar_time_correction, pillars = result.pillars;
      const changes = validatedPillarChanges(basis, pillars);
      if (result.ok === true && changes && basis.longitude === longitude && basis.civil_time.slice(0,16) === profile.birth_date + "T" + profile.birth_time
          && (solar || ((changes.hour?.before ?? pillars.time) === chart.pillars.time &&
            (changes.day?.before ?? pillars.day) === chart.pillars.day))) {
        const table = $("solar-compare").cloneNode(true);
        table.id = "clock-comparison";
        drawSolarComparison(basis, pillars, changes, table);
        if (!table.hidden) {
          const headers = table.tHead.rows[0].cells;
          const day = basis.true_solar_time.slice(0,10);
          const offset = day === profile.birth_date ? "" : day < profile.birth_date ? "전날 " : "다음 날 ";
          headers[1].append(reportElement("span", "", profile.birth_time));
          headers[2].textContent = "해시계(진태양시)";
          headers[2].append(reportElement("span", "", offset + basis.true_solar_time.slice(11,19)));
          target.replaceChildren(table);
          target.removeAttribute("aria-busy");
          return;
        }
      }
    }
  } catch (_) { /* The reading remains usable without a comparison. */ }
  if (stale()) return;
  target.removeAttribute("aria-busy");
  const retry = reportElement("button", "text-button", "다시 비교하기");
  retry.type = "button";
  retry.id = "clock-retry";
  retry.addEventListener("click", () => {
    // The button belongs to the mounted comparison, not the aborted fetch.
    if (request !== clockRequest || lead.hidden || saving || deleting || checkLocalSessionExpiry()) return;
    if (clock === "civil") drawClockLead(chart);
    else {
      // Missing or invalid primary evidence needs a fresh GET, not an alternate chart.
      cachedChart = null; cachedChartDay = "";
      loadView(defaultView);
    }
  });
  target.replaceChildren("두 시각을 비교하지 못했어요. ", retry);
}
function drawSolarBasis(basis, pillars) {
  const changes = validatedPillarChanges(basis, pillars);
  $("solar-guide").hidden = basis?.reason !== "disabled" && basis?.reason !== "missing_longitude";
  drawSolarComparison(basis, pillars, changes);
  const details = $("solar-basis"), body = $("solar-basis-body");
  const minutes = value => `${value > 0 ? "+" : ""}${value.toFixed(2)}분`;
  drawSolarClock(basis, minutes);
  details.hidden = !basis;
  details.open = false;
  body.replaceChildren();
  const label = $("solar-basis-label");
  label.textContent = "";
  if (!basis) return;
  label.textContent = basis.applied ? "· 진태양시" : basis.reason === "unknown_time" ? "· 시각 모름" : "· 현지 시각";
  const reasons = {
    disabled:"현지 시각을 그대로 사용했습니다. 진태양시 보정은 꺼져 있습니다.",
    unknown_time:"출생시각을 몰라 진태양시를 구하지 않았습니다.",
    approximate_time:"선택한 시진의 대표 시각을 사용했습니다. 진태양시 보정에는 정확한 출생시각이 필요합니다.",
    missing_longitude:"경도가 없어 진태양시 보정을 적용하지 않았습니다."
  };
  if (!basis.applied) body.append(reportElement("p", "field-note", reasons[basis.reason] || "진태양시 보정을 적용하지 않았습니다."));
  const rows = [];
  if (basis.civil_time) rows.push(["현지 시계 시각", basis.civil_time.replace("T", " ")]);
  if (basis.applied) {
    rows.push(
      ["보정한 진태양시", basis.true_solar_time.replace("T", " ")],
      ["출생지 경도 / 표준 자오선", `${basis.longitude}° / ${basis.standard_meridian}°`],
      ["경도차 보정 (1°당 4분)", minutes(basis.longitude_offset_minutes)],
      ["균시차 (날짜·시각 기준)", minutes(basis.equation_of_time_minutes)]
    );
    if (basis.daylight_saving_minutes) rows.push(["서머타임 제거", minutes(-basis.daylight_saving_minutes)]);
    rows.push(["총 보정", minutes(basis.total_offset_minutes)]);
    for (const [key, title] of [["day", "일주"], ["hour", "시주"]]) {
      const change = changes?.[key];
      if (change) rows.push([title + " 변경", `${change.before} → ${change.after}`]);
    }
    if (changes && !basis.pillars_changed) rows.push(["일주·시주", "보정 전과 같음"]);
  }
  if (rows.length) {
    const list = reportElement("dl", "solar-values");
    for (const [term, value] of rows) list.append(reportElement("dt", "", term), reportElement("dd", "", value));
    body.append(list);
  }
}
function drawChart(result, {visible = true} = {}) {
  $("pillars").replaceChildren(); $("natal-summary").replaceChildren(); $("element-bars").replaceChildren();
  drawSolarBasis(result.ok ? result.solar_time_correction : null, result.pillars);
  if (!result.ok) { clearNatalMarkers(); clearDayun(); clearSeun(); clearZiwei(); $("chart-section").hidden = true; return false; }
  const counts = {목:0, 화:0, 토:0, 금:0, 수:0};
  Object.entries(PILLAR_LABELS).forEach(([key, label]) => {
    const cell = document.createElement("div"); cell.className = "pillar";
    const title = document.createElement("span"); title.textContent = label;
    const value = document.createElement("strong");
    const glyphs = pillarGlyphs(result.pillars[key]);
    if (glyphs) { value.append(...glyphs.map(tile)); glyphs.forEach(g => counts[g.element]++); }
    else { value.className = "missing"; value.textContent = result.pillars[key] || "미산출"; }
    cell.append(title, value);
    const facts = result.natal_profile?.pillars?.[key];
    if (facts) {
      cell.append(reportElement("small", "pillar-fact", `천간 ${facts.stem_ten_god}`),
        reportElement("small", "pillar-fact", `본기 ${facts.branch_ten_god}`),
        reportElement("small", "pillar-fact", `12운성 ${facts.stage.name}(${facts.stage.hanja})`));
    }
    $("pillars").append(cell);
  });
  if (result.natal_summary) {
    const {headline, lines, disclaimer} = result.natal_summary;
    const card = reportElement("section", "natal-reading");
    card.append(reportElement("h4", "", headline));
    const evidence = reportElement("details");
    evidence.append(reportElement("summary", "", "세 줄의 계산 근거"));
    for (const line of lines) {
      const row = reportElement("div", "natal-reading-line");
      row.append(reportElement("h5", "", line.label), reportElement("p", "", line.text));
      if (typeof line.detail === "string" && line.detail.trim()) {
        const detail = reportElement("details", "natal-reading-detail");
        detail.append(reportElement("summary", "", "왜 이 오행을 골랐나요?"), reportElement("p", "", line.detail));
        row.append(detail);
      }
      card.append(row);
      evidence.append(reportElement("p", "", line.label + " · " + line.basis));
    }
    card.append(evidence, reportElement("p", "field-note", disclaimer));
    $("natal-summary").append(card);
  }
  if (result.natal_profile) {
    const {day_master: master, day_pillar_nayin: nayin, group_counts: groups} = result.natal_profile;
    const distribution = ["비겁", "식상", "재성", "관성", "인성"].map(group => `${group} ${groups[group]}`);
    $("natal-summary").append(
      reportElement("p", "", `일간 물상 · ${master.name}(${master.stem}) · ${master.image}`),
      reportElement("p", "", `일주 납음 · ${nayin.name}(${nayin.hanja}) · ${nayin.image}`),
      reportElement("p", "", `십성 분포(일간 제외) · ${distribution.join(" · ")}`));
  }
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (total) {
    $("element-bars").replaceChildren(...Object.entries(counts).map(([element, n]) => {
      const row = document.createElement("div"); row.className = "bar";
      const name = document.createElement("span"); name.textContent = element;
      const track = document.createElement("span"); track.className = "track";
      const fill = document.createElement("span"); fill.className = `fill ${ELEMENT_CLASS[element]}`; fill.style.width = `${n / total * 100}%`;
      track.append(fill);
      const num = document.createElement("span"); num.className = "num"; num.textContent = String(n);
      row.append(name, track, num); return row;
    }));
  }
  const warning = $("chart-warning");
  warning.textContent = result.warnings.join(" ");
  if (result.shichen_boundary_notice && result.warnings.includes(result.shichen_boundary_notice)) {
    const edit = reportElement("button", "text-button", "정확한 시각 직접 입력하기");
    edit.type = "button";
    edit.addEventListener("click", () => {
      $("profile-card").hidden = false;
      const input = $("birth-time");
      $("unknown-time").checked = false;
      input.disabled = false;
      if (birthTimePrecision === "shichen") input.value = "";
      birthTimePrecision = "exact";
      syncSolarFields();
      input.scrollIntoView({block:"center"});
      input.focus({preventScroll:true});
    });
    warning.append(" ", edit);
  }
  $("chart-section").hidden = !visible;
  const renderedSections = [
    drawNatalMarkers(result.natal_markers, result.natal_marker_reading),
    drawDayun(result.dayun), drawSeun(result.seun), drawZiwei(result.ziwei),
  ];
  if (visible) gloss(["solar-clock", "solar-basis-body", "natal-summary", "natal-hits", "natal-markers", "dayun-details", "seun-details", "ziwei-details"], 40);
  syncChartDeck();
  return renderedSections.every(Boolean);
}
function drawMonth(data) {
  monthResizeObserver?.disconnect();
  const container = $("kline-chart");
  $("month-text").textContent = data.text; gloss(["month-text"], 20); $("month-result").hidden = false;
  const directions = data.candles.map(c => {
    if (c.close > c.open + 0.5) return {label:"▲ 상승", color:"var(--accent)"};
    if (c.close < c.open - 0.5) return {label:"▼ 하락", color:"var(--chart-down)"};
    return {label:"● 보합", color:"var(--muted)"};
  });
  const dayLabels = data.candles.map((c, i) => `${c.date} · 일간 지수 ${Math.round(c.close)}점 · ${directions[i].label}`);
  $("month-days").replaceChildren(...dayLabels.map(label => reportElement("li", "", label)));
  $("month-day").textContent = "막대를 누르면 해당 날짜의 지수를 볼 수 있습니다.";
  let previousWidth = 0;
  function render() {
    // Match SVG units to CSS pixels: shrinking the viewport must not shrink text.
    const chartWidth = Math.floor(container.getBoundingClientRect().width);
    if (chartWidth <= 48 || chartWidth === previousWidth) return;
    previousWidth = chartWidth;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${chartWidth} 270`); svg.setAttribute("role", "img");
    const title = document.createElementNS(ns, "title"); title.textContent = "이번 달 일별 해석 지수. 예측 확률이 아닙니다."; svg.append(title);
    const add = (tag, attributes, text) => { const el = document.createElementNS(ns, tag); Object.entries(attributes).forEach(([k,v]) => el.setAttribute(k, String(v))); if (text !== undefined) el.textContent = text; svg.append(el); return el; };
    const left = 36, right = chartWidth - 8, plotWidth = right - left;
    const y = value => 235 - value * 2;
    [0,25,50,75,100].forEach(value => { add("line", {x1:left,y1:y(value),x2:right,y2:y(value),stroke:"var(--line)"}); add("text", {x:3,y:y(value)+4,fill:"#6c6f7d","font-size":12},value); });
    const width = plotWidth / data.candles.length;
    const tickCount = Math.min(data.candles.length, Math.max(2, Math.floor(plotWidth / 60) + 1));
    const ticks = new Set(Array.from({length:tickCount}, (_, i) => Math.round(i * (data.candles.length - 1) / (tickCount - 1))));
    data.candles.forEach((c, i) => {
      const x = left + (i + .5) * width, color = directions[i].color;
      add("line", {x1:x,y1:y(c.high),x2:x,y2:y(c.low),stroke:color});
      add("rect", {x:x-width*.28,y:y(Math.max(c.open,c.close)),width:width*.56,height:Math.max(2,Math.abs(c.close-c.open)*2),fill:color,rx:1});
      add("text", {x, y:y(c.high)-5, "text-anchor":"middle", "font-size":12}, directions[i].label[0]);
      const hit = add("rect", {x:x-width/2, y:0, width, height:240, fill:"transparent", cursor:"pointer"});
      hit.addEventListener("click", () => { $("month-day").textContent = dayLabels[i]; });
      if (ticks.has(i)) add("text", {x,y:257,"text-anchor":i === 0 ? "start" : i === data.candles.length-1 ? "end" : "middle",fill:"#69766d","font-size":12},c.date.slice(5));
    });
    container.replaceChildren(svg);
  }
  render();
  // Changing the SVG can resize its container. Write in the next frame rather
  // than during ResizeObserver delivery, which causes loop errors in WebKit.
  let resizeFrame = 0;
  const observer = new ResizeObserver(() => {
    if (resizeFrame) return;
    resizeFrame = requestAnimationFrame(() => {
      resizeFrame = 0;
      if (monthResizeObserver === observer) render();
    });
  });
  monthResizeObserver = observer;
  monthResizeObserver.observe(container);
}

const narrowReading = window.matchMedia("(max-width: 24rem)");
function placeReadingInvite(view) {
  const controls = $("invite-controls"), focused = document.activeElement;
  if (view === "integrated") {
    ($("reading-lead").hidden ? document.querySelector(".integrated-intro") : $("reading-lead")).after(controls);
  } else $("view-pager").after(controls);
  if (controls.contains(focused)) focused.focus({preventScroll:true});
  if (view === "today" && !$("daily-guidance").hidden) measureTodayLayout();
}
function measureTodayLayout() {
  todayLayout = narrowReading.matches ? "narrow_evidence_first" : "wide_evidence_first";
  measure("today_layout_viewed", todayLayout);
}
$("daily-details").addEventListener("toggle", event => {
  if (event.currentTarget.open && todayLayout && !$("daily-evidence").hidden) {
    measure("today_evidence_opened", todayLayout);
  }
});
narrowReading.addEventListener("change", () => {
  if (todayLayout) measureTodayLayout();
});

// The natal report survives a date change. Only the time frame and its
// preview depend on the current day in the profile's reading timezone.
async function loadIntegratedView(mine, signal, day, cachedReport, cachedTiming) {
  let chart = cachedTiming, checkedDay = day, pendingChart = null, report = null;
  const expired = () => checkedDay !== readingDayKey() ||
    (chart && responseDay(chart, checkedDay) < serverReadingDay);
  const showTiming = () => {
    drawClockLead(chart, !!pendingChart);
    if (pendingChart) {
      drawTimeFrame(null);
    } else if (!chart?.ok) {
      drawTimeFrame(null, true);
    } else {
      drawTimeFrame(chart);
      if (chart !== cachedTiming) {
        try { renderChart(chart, checkedDay, {visible:false}); }
        catch (_) {}
      }
    }
  };
  const requestChart = async requestSignal => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const startedDay = readingDayKey();
      const result = await fetchChart(requestSignal, !!cachedReport);
      if (requestSignal.aborted || mine !== generation || checkLocalSessionExpiry()) return null;
      checkedDay = readingDayKey();
      const resultDay = responseDay(result, startedDay);
      // Discard a late pre-midnight response. A fresh request can establish
      // that the server is still on the earlier day if the device runs ahead.
      if (resultDay < serverReadingDay || (startedDay !== checkedDay && resultDay < checkedDay)) continue;
      return result;
    }
    return null;
  };
  const loadChart = () => {
    chart = null;
    checkedDay = readingDayKey();
    const requestSignal = signal;
    pendingChart = requestChart(requestSignal).catch(() => null).then(result => {
      if (requestSignal.aborted || mine !== generation || checkLocalSessionExpiry()) return;
      pendingChart = null;
      chart = result;
      if (report && (!chart || verifyReadingPair(report, chart))) {
        if (chart?.ok) showError("reading-notice", "");
        showTiming();
      }
    });
    if (report) showTiming();
  };

  if (!chart) loadChart();
  const result = cachedReport || await api("/api/readings/integrated", {requireStateTag:!!cachedTiming});
  if (mine !== generation) return false;
  if (!isObject(result)) throw new Error("통합 리포트 형식을 확인하지 못했습니다. 오늘의 풀이는 다른 탭에서 볼 수 있습니다.");
  if (result.ok !== true || result.computed !== true) {
    showError("reading-error", typeof result.text === "string" ? result.text : "통합 풀이에 사용할 계산 근거가 없습니다.");
    return false;
  }
  if (chart && expired()) loadChart();
  // A report verified against bootstrap can render while its optional chart loads.
  if (pendingChart && (!browserStateTag || responseStateTag(result) !== browserStateTag)) await pendingChart;
  if (mine !== generation || (chart && !verifyReadingPair(result, chart))) return false;
  drawIntegrated(result, showTiming);
  report = result;
  const refreshTiming = (retry = false) => {
    if (mine !== generation || checkLocalSessionExpiry()) return false;
    if (pendingChart) return true;
    const retryNeeded = retry && !isCacheableChart(chart);
    if (!expired() && !retryNeeded) return false;
    loadChart();
    return true;
  };
  refreshIntegratedChart = refreshTiming;
  resumeIntegratedChart = () => {
    // Keep the mounted report and its chapter state. Requests from before
    // the write retain their aborted signal even after this handoff.
    mine = generation;
    signal = pending.signal;
    pendingChart = null;
    cachedRender = {generation:mine};
    refreshIntegratedChart = refreshTiming;
    showPremiumInterest();
    if (!refreshTiming(true) && $("clock-result").hasAttribute("aria-busy")) drawClockLead(chart);
  };
  if (cachedReport || cachedTiming) cachedRender = {generation:mine};
  if (!cachedReport) setCachedView("integrated", result, responseDay(result, day));
  return true;
}

function hasMountedIntegratedReading() {
  return document.body.dataset.route === "integrated" && !!resumeIntegratedChart &&
    !$("reading-panel").hidden && !$("integrated-result").hidden;
}

function recheckIntegratedTiming(retry = false, {fromVisibility = false} = {}) {
  if (saveOperation?.writing && hasMountedIntegratedReading()) {
    saveOperation.recheckReading = true;
    return true;
  }
  if (restorePreservedIntegratedReading()) return true;
  if (!refreshIntegratedChart || !profile || deleting || saveOperation?.writing) return false;
  // A fresh chart also checks the server date. Use the session check when
  // the current chart can stay in place.
  if (refreshIntegratedChart(retry)) {
    clearTimeout(sessionVerifyTimer); sessionVerifyTimer = 0;
  } else if (fromVisibility) {
    if (sessionVerifyRequest || (inviteRequestMethod === "GET" && inviteRequestGeneration === generation)) return true;
    clearTimeout(sessionVerifyTimer);
    const mine = generation;
    sessionVerifyTimer = setTimeout(() => {
      sessionVerifyTimer = 0;
      if (mine === generation && !document.hidden) verifyCachedReading({keepRendered:true, retryNetwork:true});
    }, 300);
  } else {
    verifyCachedReading({keepRendered:true});
  }
  return true;
}

async function loadView(view) {
  if (checkLocalSessionExpiry() || !profile || !sessionReady || deleting || (view === "integrated" && !integratedEnabled)) return;
  if (readingNeedsReload && $("profile-card").hidden) {
    const mine = cancelPending();
    try {
      const synced = await api("/api/session", {inspectSession:true});
      if (mine !== generation || !$("profile-card").hidden) return;
      if (synced.csrf !== csrf || !synced.profile) return invalidateChangedEdit();
      profile = synced.profile;
      applySessionHeaders(synced);
      resetRouteState();
      setReadingWindow(synced.reading_window);
      fillForm(profile);
      readingNeedsReload = false;
    } catch (err) {
      return hideUnverifiedReading(err, mine);
    }
  }
  saveRoutePosition(view);
  const previous = document.body.dataset.route;
  const day = readingDayKey(), cachedView = getCachedView(view), chartResult = getCachedChart();
  const cacheHit = view === "chart" ? !!chartResult : !!cachedView && (view === "integrated" || !!chartResult);
  const mine = cancelPending(), signal = pending.signal;
  const gReady = loadGlossary();
  if (!cacheHit) busy(true);
  showError("reading-error", "");
  $("empty-state").hidden = true; $("reading-panel").hidden = false; document.body.dataset.state = "reading";
  setReadingRoute(view);
  clearResults();
  showBirthLabel(profile);
  if (mobileReading.matches && previous && previous !== view) scrollTo({top:0});
  try {
    await gReady;
    if (mine !== generation) return;
    resetGlossaryScope();
    if (view === "dday" || view === "compat") {
      document.querySelector(".special-readings").before($("invite-controls"));
      const details = $(view + "-details");
      const saved = routePositions.get(view);
      if (view === "dday") {
        const date = serverReadingDay || day;
        advanceDateWindow(date);
        if (saved?.result && saved.date < date) delete saved.result;
        pendingDdayRestore = !!(browserStateTag && saved?.result && day > date && saved.date < day);
      }
      const fromCache = !!(browserStateTag && saved?.result);
      details.open = saved?.disclosureOpen ?? (view === "dday" || !mobileReading.matches);
      if (fromCache) {
        cachedRender = {generation:mine};
        if (view === "dday") {
          if (!pendingDdayRestore) restoreDday(saved);
        } else drawCompatibility(saved.result, saved.partnerCalendar);
      }
      if (view === "compat" || fromCache || (day && day !== serverReadingDay)) {
        updateInvite("GET", {fromCache});
      }
      if (!mobileReading.matches && !routePositions.has(view)) details.scrollIntoView({block:"start"});
      return;
    }
    if (view === "chart") {
      const chart = chartResult || await fetchChart(signal);
      if (mine !== generation) return;
      if (chartResult) cachedRender = {generation:mine, day};
      renderChart(chart, day);
    } else if (view === "integrated") {
      if (!await loadIntegratedView(mine, signal, day, cachedView, chartResult) || mine !== generation) return;
    } else {
      const path = view === "month" ? "/api/kline" : `/api/readings/${view}`;
      let [result, chart] = cacheHit ? [cachedView, chartResult] : await Promise.all([
        cachedView || api(path, {requireStateTag:!!chartResult}),
        chartResult || fetchChart(signal, !!cachedView)
      ]);
      if (mine !== generation) return;
      if (cachedView && day !== responseDay(chart, day)) {
        result = await api(path, {requireStateTag:true});
      } else if (chartResult && day !== responseDay(result, day)) {
        chart = await fetchChart(signal, true);
      }
      if (mine !== generation) return;
      if (!verifyReadingPair(result, chart)) return;
      const resultDay = responseDay(result, day);
      if (resultDay !== responseDay(chart, day)) {
        throw new Error("풀이 기준일이 바뀌었어요. 다시 열어 주세요.");
      }
      if (cachedView || chartResult) cachedRender = {generation:mine, day:resultDay};
      renderChart(chart, day);
      if (view === defaultView) drawClockLead(chart);
      if (result.ok !== true || (view !== "month" && result.computed !== true)) { showError("reading-error", result.text); return; }
      const month = view === "month";
      if (month) {
        drawMonth(result);
        recordReadingView(view);
        showPremiumInterest();
      } else drawDaily(result, view);
      if (result !== cachedView) setCachedView(view, result, resultDay);
    }
    drawViewPager(view);
    if (view !== "integrated") placeReadingInvite(view);
    updateInvite("GET", {fromCache:cachedRender?.generation === mine});
  } catch (err) { if (err.name !== "AbortError" && mine === generation) showError("reading-error", err.message); }
  finally {
    if (mine === generation) {
      restoreRoutePosition(view, mine);
      busy(false);
    }
  }
}
let viewBeforeForm, profileFormOrigin;
document.querySelectorAll('a[href="#form-card"]').forEach(link => link.addEventListener("click", event => {
  if (!openProfileForm()) event.preventDefault();
}));
function openProfileForm() {
  if (!profile && $("profile-card").hidden && (saving || !copyEntry())) return false;
  if (location.hash !== "#form-card" || !profileFormOrigin) {
    const view = document.body.dataset.route;
    viewBeforeForm = view || viewFromAddress();
    profileFormOrigin = {view, hash:location.hash === "#form-card" ? "" : location.hash, scroll:scrollY};
  }
  $("profile-card").hidden = false;
  if (typeof syncEntryLabels === "function") syncEntryLabels();
  // Keep native hash navigation and history, including repeated anchor clicks.
  // Focus the one required field; the nickname is optional (#19 folds optional fields).
  requestAnimationFrame(() => $("birth-date").focus({preventScroll:true}));
  return true;
}
function clearBirthTimeError() {
  showError("birth-time-error", "");
  $("birth-time").removeAttribute("aria-invalid");
}
$("birth-form").addEventListener("reset", () => {
  birthTimePrecision = "exact"; savedSolarLongitude = undefined; queueMicrotask(syncSolarFields);
});
for (const event of ["input", "change"]) {
  $("birth-time").addEventListener(event, () => {
    birthTimePrecision = "exact";
    clearBirthTimeError();
    syncSolarFields();
  });
}
$("unknown-time").addEventListener("change", event => {
  birthTimePrecision = "exact";
  clearBirthTimeError();
  $("birth-time").disabled = $("unknown-time").checked;
  if ($("unknown-time").checked) $("birth-time").value = "";
  syncSolarFields(event);
});
$("use-solar-time").addEventListener("change", syncSolarFields);
birthLongitude.addEventListener("input", () => { savedSolarLongitude = undefined; syncSolarFields(); });
function applyCityPreset() {
  const option = cityPreset.selectedOptions[0];
  savedSolarLongitude = undefined;
  if (option.value !== "custom") setLocationFields(option.value, option.dataset.lat, option.dataset.lon);
  if (option.dataset.zone) setBirthZone(option.dataset.zone);
  syncSolarFields();
}
cityPreset.addEventListener("change", applyCityPreset);
$("display-name").addEventListener("input", updateNameLimit);
$("birth-form").addEventListener("reset", () => queueMicrotask(updateNameLimit));
function measureFormStart() {
  if (!profile) entryStarted = true;
  const day = new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Seoul", year:"numeric", month:"2-digit", day:"2-digit"}).format(new Date());
  if (csrf && formStartedDay !== day) { formStartedDay = day; measure("form_started", "entry"); }
}
$("birth-form").addEventListener("input", measureFormStart);
$("entry-wizard").addEventListener("input", measureFormStart);
function submittedProfileMatches(submitted, saved) {
  if (!isObject(saved)) return false;
  const text = (value, fallback = "") => (typeof value === "string" && value.trim()) || fallback;
  const zone = value => Object.keys(TZ_LABEL).find(id => TZ_LABEL[id] === text(value)) || text(value, "Asia/Seoul");
  const calendar = text(submitted.birth_calendar, "solar");
  const savedDate = calendar === "lunar" ? saved.birth_date_input : saved.birth_date;
  const clock = submitted.unknown_time === true ? "" : text(submitted.birth_time);
  const precision = clock ? text(submitted.birth_time_precision, "exact") : "exact";
  return calendar === text(saved.birth_calendar, "solar") && text(submitted.birth_date) === savedDate
    && (submitted.birth_leap_month === true) === (saved.birth_leap_month === true)
    && clock === text(saved.birth_time) && precision === text(saved.birth_time_precision, "exact")
    && zone(submitted.timezone) === zone(saved.timezone)
    && text(submitted.gender, "unknown") === text(saved.gender, "unknown")
    && text(submitted.display_name) === text(saved.display_name)
    && (submitted.use_true_solar_time === true) === (saved.use_true_solar_time === true)
    && text(submitted.birthplace_text) === text(saved.birthplace_text)
    && ["latitude", "longitude", "solar_longitude"].every(key => (submitted[key] ?? null) === (saved[key] ?? null));
}
function keepPreviousReadingAfterSave(error, operation) {
  operation.writing = false;
  if (hasMountedIntegratedReading() && operation.resume === resumeIntegratedChart) {
    preservedIntegratedEdit = {mine:generation, resume:operation.resume, tag:browserStateTag};
    if (operation.leftForm && $("profile-card").hidden) return;
  } else if (!integratedEnabled && $("clock-result").hasAttribute("aria-busy")) {
    drawClockLead(getCachedChart());
  }
  showProfileError(error);
}
async function showProfileReading(operation, message) {
  const {view, entryView, cityChoice} = operation;
  operation.writing = false;
  resetInviteControls();
  savedCityChoice = birthLocationEnabled ? "" : cityChoice;
  resetWizard();
  fillForm(profile);
  $("profile-card").hidden = true;
  showError("form-error", "");
  window.HarujidoReadingFlow?.forget();
  $("status").textContent = message;
  forgetView();
  if (entryView) rememberView(view);
  await loadView(view);
  if (saveOperation !== operation || !profile || !$("profile-card").hidden) return;
  $("reading-title").focus({preventScroll:true});
  if (operation.quick || mobileReading.matches) scrollTo({top:0, behavior:"instant"});
  else if (window.matchMedia("(max-width: 60rem)").matches) $("reading-panel").scrollIntoView({block:"start"});
}
function invalidateChangedEdit() {
  forgetView();
  invalidateBrowserState(STATE_CHANGED_MESSAGE);
  showError("entry-error", STATE_CHANGED_MESSAGE);
  $("entry-error").focus();
}
async function reconcileProfileSave(isCurrent, originalError, operation) {
  const {requestCsrf, submittedProfile} = operation;
  clearSavedReadings();
  let synced;
  try {
    synced = await api("/api/session", {inspectSession:true});
  } catch (_) { /* The original save error remains actionable while offline. */ }
  if (!isCurrent()) return;
  const tag = responseState.get(synced)?.tag;
  const changed = tag && browserStateTag ? tag !== browserStateTag
    : JSON.stringify(synced?.profile) !== JSON.stringify(profile);
  if (!isObject(synced) || synced.ok !== true || typeof synced.csrf !== "string"
      || (synced.csrf === requestCsrf && browserStateTag && !tag && !changed)) {
    clearResults();
    $("reading-title").textContent = "나의 하루";
    if (operation.edit) {
      readingNeedsReload = true;
      if (operation.leftForm) {
        operation.writing = false;
        syncSaveButton();
        showError("reading-error", originalError.message || "세션 상태를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.");
        return;
      }
      unconfirmedEdit = submittedProfile;
    }
    showProfileError(originalError);
    return;
  }
  const sameSession = synced.csrf === requestCsrf;
  if (sameSession && synced.profile && !changed && !submittedProfileMatches(submittedProfile, synced.profile)) {
    applySessionHeaders(synced);
    keepPreviousReadingAfterSave(originalError, operation);
    return;
  }

  clearResults();
  profile = synced.profile;
  csrf = synced.csrf;
  applySessionHeaders(synced);
  resetRouteState();
  setReadingWindow(synced.reading_window);
  if (!sameSession || !submittedProfileMatches(submittedProfile, profile)) {
    if (operation.edit) return invalidateChangedEdit();
    resetInviteControls();
    hidePremiumInterest();
    forgetView();
    window.HarujidoReadingFlow?.forget();
    $("reading-panel").hidden = true; $("empty-state").hidden = false;
    document.body.dataset.state = "empty";
    $("reading-title").textContent = "나의 하루";
    const conflict = new Error("다른 탭이나 세션에서 출생정보가 바뀌었어요. 입력 내용을 확인한 뒤 다시 저장해 주세요.");
    recoveredProfile = profile;
    profile = null;
    showProfileError(!sameSession || recoveredProfile ? conflict : originalError);
    return;
  }
  await showProfileReading(operation, "출생정보가 저장된 것을 확인했어요.");
}
async function chooseProfile(operation) {
  const dialog = $("profile-choice");
  // A same-URL entry lets Back dismiss the modal without consuming the form.
  history.pushState(null, "");
  operation.choiceActive = true;
  dialog.returnValue = "cancel";
  const action = await new Promise(resolve => {
    const leave = () => {
      if (saveOperation !== operation) return resolve("cancel");
      operation.choiceActive = false;
      history.back();
    };
    dialog.addEventListener("close", leave, {once:true});
    addEventListener("popstate", () => {
      operation.choiceActive = false;
      dialog.removeEventListener("close", leave);
      if (dialog.open) dialog.close("cancel");
      resolve(dialog.returnValue);
    }, {once:true, signal:pending.signal});
    dialog.showModal();
  });
  if (saveOperation !== operation || !recoveredProfile || checkLocalSessionExpiry()) return false;
  if (action === "replace") return true;
  if (action === "keep") {
    profile = recoveredProfile;
    operation.cityChoice = "";
    await showProfileReading(operation, "");
  }
  return false;
}
$("birth-form").addEventListener("submit", async event => {
  event.preventDefault(); if (deleting || saving) return;
  if (!$("unknown-time").checked && !$("birth-time").value) {
    showError("birth-time-error", "출생시각을 입력하거나 ‘시각을 몰라요’를 선택해 주세요.");
    $("birth-time").setAttribute("aria-invalid", "true");
    $("birth-time").focus();
    return;
  }
  clearBirthTimeError();
  const submitted = new FormData(event.currentTarget);
  const data = Object.fromEntries(submitted);
  const zone = $("birth-zone").value;
  data.timezone = zone === "custom" ? $("birth-zone-custom").value : Object.keys(TZ_LABEL).find(id => TZ_LABEL[id] === zone) || zone;
  const cityChoice = cityPreset.selectedOptions[0].dataset.zone ? cityPreset.value : "";
  data.birth_leap_month = $("birth-calendar").value === "lunar" && $("birth-leap-month").checked;
  data.birth_time = $("unknown-time").checked ? "" : $("birth-time").value;
  if (data.birth_time && birthTimePrecision === "shichen") data.birth_time_precision = "shichen";
  const entryView = requestedEntryView();
  const view = plannedSubmitView();
  const resume = hasMountedIntegratedReading() ? resumeIntegratedChart : null;
  const operation = {writing:false, resume, cityChoice, view, entryView, quick:!profile && $("profile-card").hidden}; saveOperation = operation;
  saving = true; syncSaveButton(); showError("form-error", ""); showError("entry-error", "");
  let mine = null;
  try {
    addBirthLocation(data);
    if (!sessionReady) {
      try { await bootstrap(); }
      catch (_) {
        if (saveOperation === operation) showProfileError(new Error("서비스에 연결하지 못했습니다. 잠시 후 저장을 다시 눌러 주세요."));
        return;
      }
    }
    if (saveOperation !== operation || deleting || !sessionReady) return;
    if (unconfirmedEdit && profile) {
      // The previous write may have committed. Adopt it so this edit does not conflict with itself.
      operation.checking = true; syncSaveButton();
      let synced;
      try { synced = await api("/api/session", {inspectSession:true}); }
      catch (_) {
        operation.checking = false;
        if (saveOperation === operation) showProfileError(new Error("서비스에 연결하지 못했습니다. 잠시 후 저장을 다시 눌러 주세요."));
        return;
      }
      if (saveOperation !== operation || deleting) return;
      if (synced.csrf !== csrf || !synced.profile) return invalidateChangedEdit();
      if (submittedProfileMatches(unconfirmedEdit, synced.profile)) {
        profile = synced.profile;
        applySessionHeaders(synced);
      } else if (responseStateTag(synced) !== browserStateTag || JSON.stringify(synced.profile) !== JSON.stringify(profile)) {
        return invalidateChangedEdit();
      }
      unconfirmedEdit = null; operation.checking = false;
    }
    const source = recoveredProfile ? "replace" : profile ? "edit" : "create";
    if (source === "replace" && !await chooseProfile(operation)) return;
    operation.edit = source === "edit";
    operation.requestCsrf = csrf;
    operation.submittedProfile = {...data};
    if (!birthLocationEnabled && profile) {
      for (const key of ["birthplace_text", "latitude", "longitude"]) operation.submittedProfile[key] = profile[key];
    }
    mine = cancelPending(); operation.writing = true; busy(true);
    // A GET from the previous view can observe the new profile before this PUT
    // receives its acknowledgement. Keep the rendered result until the PUT settles.
    abortChartRequests();
    if (inviteRequestMethod === "GET") cancelInviteRequest();
    // Drain submitted mutations independently of reading/UI invalidation: the
    // server may commit even after a sibling replaces this document's state.
    const result = await api("/api/profile", {
      method:"PUT", body:JSON.stringify(data), signal:null,
      headers:{"X-Harujido-Profile-Source":source, "X-Harujido-State":browserStateTag},
      acceptStateTag:true,
    });
    operation.writing = false;
    notifyBrowserState();
    if (mine !== generation || saveOperation !== operation) return;
    profile = result.profile;
    applySavedProfileHeaders(result);
    resetRouteState();
    setReadingWindow(result.reading_window);
    await showProfileReading(operation, "출생정보를 저장했습니다.");
  } catch (err) {
    const uncertain = operation.writing && (!Number.isInteger(err.status) || err.status >= 500);
    const isCurrent = () => saveOperation === operation && mine === generation;
    if (uncertain) {
      notifyBrowserState();
      if (isCurrent()) {
        await reconcileProfileSave(isCurrent, err, operation);
        return;
      }
    }
    // A conflicting edit may hold details deleted elsewhere, so it is not handed back.
    if (operation.edit && err.status === 409 && !profile && !entryStarted && $("profile-card").hidden) {
      showError("entry-error", STATE_CHANGED_MESSAGE);
      $("entry-error").focus();
      return;
    }
    // A sibling may have saved while this first save was still in flight.
    if (saveOperation === operation && err.status === 409 && !isCurrent()) {
      showProfileError(new Error("다른 탭에서 출생정보가 바뀌었어요. 입력 내용을 확인한 뒤 다시 저장해 주세요."));
      return;
    }
    if (isCurrent() && err.status === 409 && !profile) {
      recoveredProfile = null;
      sessionReady = false;
    }
    const rejectedBeforeWrite = (err.status === 400 && err.code === "invalid_profile") || err.status === 429;
    if (operation.writing && isCurrent() && rejectedBeforeWrite) {
      keepPreviousReadingAfterSave(err, operation);
      return;
    }
    if (saveOperation === operation && err.name !== "AbortError" && (mine === null || mine === generation)) showProfileError(err);
  }
  finally {
    if (saveOperation === operation) {
      if (mine === null || mine === generation) busy(false);
      saveOperation = null; saving = false; syncSaveButton();
      if (operation.leftForm && !readingNeedsReload && $("profile-card").hidden) {
        const destination = viewFromAddress();
        if (destination && destination !== document.body.dataset.route && (destination !== "integrated" || integratedEnabled)) {
          loadView(destination);
        } else finishProfileEditReturn();
      } else if (operation.recheckReading) restorePreservedIntegratedReading();
    }
  }
});
document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", () => {
  if (button.dataset.view === "integrated" && document.body.dataset.route === "integrated") {
    navigateFromMenu("integrated");
    return;
  }
  rememberView(button.dataset.view, true);
  loadView(button.dataset.view);
}));
document.querySelectorAll("[data-goto-view]").forEach(button => button.addEventListener("click", () => {
  const view = button.dataset.gotoView;
  if (!VIEW_PAGES.includes(view) || busyState || deleting || !profile) return;
  rememberView(view, true);
  loadView(view);
  if (!mobileReading.matches && !routePositions.has(view)) $("reading-panel").scrollIntoView({block:"start", behavior:smoothScroll()});
  $("reading-title").focus({preventScroll:true});
}));
document.querySelectorAll("[data-chart-page]").forEach(button => button.addEventListener("click", () => showChartPage(button.dataset.chartPage)));
["chart-prev", "chart-next"].forEach(id => $(id).addEventListener("click", event => showChartPage(event.currentTarget.dataset.chartGo, true)));
$("chart-deck-mode").addEventListener("click", () => { chartDeckAll = !chartDeckAll; syncChartDeck(); });
addEventListener("pagehide", () => {
  // A cached document must not retain a private form, result or export after
  // another tab deletes the shared cookie while this document is suspended.
  invalidateBrowserState(); browserStateChannel?.close(); browserStateChannel = null;
});
addEventListener("pageshow", event => {
  connectBrowserState();
  if (event.persisted) {
    invalidateBrowserState();
    bootstrap().catch(() => showError("form-error", "현재 정보를 확인하지 못했습니다. 새로고침해 주세요."));
  } else if (performance.getEntriesByType("navigation")[0]?.type === "back_forward") {
    // WebKit can restore native date fields into a newly loaded history entry
    // after the previous document's pagehide scrub. Do this once at pageshow;
    // a pending bootstrap must preserve input the user types afterwards.
    resetWizard();
    $("birth-form").reset(); $("birth-time").disabled = true;
    $("compat-form").reset(); $("partner-time").disabled = true;
    $("date-form").reset();
    if (dateAvailable) $("target-date").value = $("target-date").min;
    if (sessionReady && profile) fillForm(profile);
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { clearTimeout(sessionVerifyTimer); sessionVerifyTimer = 0; return; }
  if (checkLocalSessionExpiry()) return;
  recheckIntegratedTiming(false, {fromVisibility:true});
});
$("delete-button").addEventListener("click", () => $("delete-dialog").showModal());
$("cancel-delete").addEventListener("click", () => $("delete-dialog").close());
$("delete-dialog").addEventListener("cancel", event => { if (deleting) event.preventDefault(); });
$("confirm-delete").addEventListener("click", async () => {
  if (deleting) return;
  forgetView();
  deleting = true; const mine = cancelPending(); notifyBrowserState(); busy(true); $("confirm-delete").disabled = true;
  $("cancel-delete").disabled = true; $("delete-button").disabled = true;
  try {
    await api("/api/profile", {method:"DELETE", signal:null});
    notifyBrowserState(); notifyBrowserState("profile-deleted");
    if (mine !== generation) return;
    profile = null; formStartedDay = ""; empty(); window.HarujidoReadingFlow?.forget();
    $("birth-form").reset(); $("birth-time").disabled = true;
    $("delete-dialog").close(); await bootstrap(); $("status").textContent = "출생정보를 삭제했습니다.";
    if (!profile) {
      scrollTo({top:0});
      $("wizard-year").focus({preventScroll:true});
    }
  } catch (err) {
    notifyBrowserState(); notifyBrowserState("profile-deleted");
    if (mine !== generation) return;
    // The server may have committed deletion before delivery failed: hide stale data and resync.
    empty(); profile = null; formStartedDay = ""; $("birth-form").reset(); $("birth-time").disabled = true; $("delete-dialog").close();
    try {
      deleting = false; await bootstrap();
      if (profile) showError("form-error", "출생정보가 아직 남아 있습니다. 삭제를 다시 시도해 주세요.");
      else $("status").textContent = "출생정보가 삭제된 것을 확인했습니다.";
    } catch (_) { showError("form-error", "삭제 완료 여부를 확인하지 못했습니다. 새로고침 후 확인해 주세요."); }
  } finally { deleting = false; $("confirm-delete").disabled = false; $("cancel-delete").disabled = false; $("delete-button").disabled = false; busy(false); }
});
$("open-share").addEventListener("click", async () => {
  if (!shareSource || deleting) return;
  const source = shareSource, version = ++shareVersion;
  shareFile = null; $("share-canvas").hidden = true; $("download-share").disabled = true; $("native-share").hidden = true;
  $("share-placeholder").hidden = false; $("share-dialog").dataset.nativeShare = "false";
  $("share-status").textContent = "카드를 만들고 있습니다…";
  $("share-dialog").showModal(); measure("share_card_opened", source.view);
  try {
    const canvas = document.createElement("canvas");
    const blob = await HarujidoShareCard.render(canvas, source);
    if (version !== shareVersion || !$("share-dialog").open) return;
    const file = new File([blob], `harujido-${source.date}.png`, {type:"image/png"});
    $("share-canvas").width = canvas.width; $("share-canvas").height = canvas.height;
    $("share-canvas").getContext("2d").drawImage(canvas, 0, 0);
    $("share-canvas").setAttribute("aria-label", `${source.date}. ${source.keywords.join(", ")}. 경험적 해석 지수 ${Math.round(source.score)}점. 예측 확률이 아닙니다.`);
    // Publish the file only once the preview drew, so a failed preview never leaves a downloadable PNG.
    shareFile = file;
    $("share-canvas").hidden = false; $("share-placeholder").hidden = true; $("download-share").disabled = false;
    let nativeShareAvailable = false;
    // A throwing capability probe only hides native sharing; the ready PNG download stays usable.
    try { nativeShareAvailable = !!(navigator.share && navigator.canShare && navigator.canShare({files:[file]})); } catch (_) {}
    $("native-share").hidden = !nativeShareAvailable;
    $("share-dialog").dataset.nativeShare = String(nativeShareAvailable);
    $("share-status").textContent = "미리보기를 확인한 뒤 나눠 보세요.";
  } catch (err) {
    // close() queues its event; a failure settling before it must not rewrite a closed dialog.
    if (version === shareVersion && $("share-dialog").open) $("share-status").textContent = err.message;
  }
});
$("close-share").addEventListener("click", () => $("share-dialog").close());
$("share-dialog").addEventListener("close", event => {
  // The browser may deliver the previous close event after the next preview opens.
  if (event.currentTarget.open) return;
  ++shareVersion;
  shareFile = null;
  $("share-canvas").width = 0;
});
$("download-share").addEventListener("click", () => {
  if (!shareFile || !shareSource) return;
  const url = URL.createObjectURL(shareFile), link = document.createElement("a");
  downloadUrls.add(url); link.href = url; link.download = shareFile.name; link.click();
  measure("share_download_requested", shareSource.view);
  $("share-status").textContent = "다운로드를 요청했습니다. 파일이 저장됐는지 확인해 주세요.";
  setTimeout(() => { URL.revokeObjectURL(url); downloadUrls.delete(url); }, 10000);
});
$("native-share").addEventListener("click", async () => {
  if (!shareFile || !shareSource) return;
  const version = shareVersion, view = shareSource.view;
  $("native-share").disabled = true; measure("share_requested", view);
  try {
    await navigator.share({files:[shareFile], title:"나의 하루를 읽는 세 단어"});
    if (version !== shareVersion) return;
    measure("share_handoff", view); $("share-status").textContent = "공유 화면에 전달했습니다. 실제 게시 여부는 선택한 앱에서 확인해 주세요.";
  } catch (err) {
    if (version !== shareVersion) return;
    measure(err.name === "AbortError" ? "share_cancelled" : "share_failed", view);
    $("share-status").textContent = err.name === "AbortError" ? "공유를 취소했습니다." : "이미지 공유를 열지 못했습니다. PNG를 다운로드해 주세요.";
  } finally { $("native-share").disabled = false; }
});
$("copy-share-link").addEventListener("click", async () => {
  const version = shareVersion, view = shareSource?.view;
  if (!view) return;
  const shareUrl = new URL("/", location.origin);
  shareUrl.searchParams.set("from", "card");
  const home = shareUrl.href;
  try {
    await navigator.clipboard.writeText(home);
    if (version !== shareVersion) return;
    measure("share_link_copied", view); $("share-status").textContent = "내 결과가 없는 홈 링크를 복사했습니다.";
  } catch (_) { if (version === shareVersion) $("share-status").textContent = `복사하지 못했습니다. 홈 주소: ${home}`; }
});
async function showIntegratedPage(version) {
  const selected = integratedPage, page = integratedPages[selected];
  if (!page) return;
  ["download-integrated-share", "integrated-page-prev", "integrated-page-next"].forEach(id => $(id).disabled = true);
  const bitmap = await createImageBitmap(page.blob);
  if (version !== integratedShareVersion || selected !== integratedPage || !$("integrated-share-dialog").open) { bitmap.close(); return; }
  const canvas = $("integrated-share-canvas"); canvas.width = 1080; canvas.height = 1350;
  canvas.getContext("2d").drawImage(bitmap, 0, 0); bitmap.close();
  canvas.hidden = false; canvas.setAttribute("aria-label", `통합 성향 리포트 ${selected + 1}/${integratedPages.length} 페이지. ${page.text}`);
  $("integrated-share-placeholder").hidden = true;
  $("integrated-page-number").textContent = `${selected + 1} / ${integratedPages.length}`;
  $("integrated-share-status").textContent = `원문을 그대로 ${integratedPages.length}장에 나눴습니다.`;
  $("download-integrated-share").disabled = false;
  $("integrated-page-prev").disabled = selected === 0;
  $("integrated-page-next").disabled = selected + 1 === integratedPages.length;
}
function integratedImageError(error, version) {
  if (error.name === "AbortError" || version !== integratedShareVersion) return;
  integratedPages = [];
  $("integrated-share-canvas").width = 0; $("integrated-share-canvas").hidden = true;
  $("integrated-share-placeholder").hidden = true;
  ["download-integrated-share", "integrated-page-prev", "integrated-page-next"].forEach(id => $(id).disabled = true);
  $("integrated-page-number").textContent = "";
  $("integrated-share-status").textContent = "이미지를 만들지 못했습니다. 닫은 뒤 다시 시도해 주세요. 결과 원문은 화면에서 계속 읽을 수 있습니다.";
}
$("open-integrated-share").addEventListener("click", async () => {
  if (!integratedEnabled || !integratedReport || deleting) return;
  clearIntegrated(false);
  const version = integratedShareVersion, text = integratedReport;
  $("integrated-share-status").textContent = "결과 원문을 이미지로 만들고 있습니다…";
  $("integrated-share-dialog").showModal();
  try {
    const pages = await HarujidoIntegratedCard.render(text,
      () => version === integratedShareVersion && $("integrated-share-dialog").open,
      publicHomeAddress());
    if (version !== integratedShareVersion || !$("integrated-share-dialog").open) return;
    integratedPages = pages; await showIntegratedPage(version);
  } catch (error) { integratedImageError(error, version); }
});
$("close-integrated-share").addEventListener("click", () => clearIntegrated(false));
$("integrated-share-dialog").addEventListener("cancel", event => { event.preventDefault(); clearIntegrated(false); });
[["integrated-page-prev", -1], ["integrated-page-next", 1]].forEach(([id, direction]) => $(id).addEventListener("click", () => {
  const target = integratedPage + direction;
  if (target < 0 || target >= integratedPages.length) return;
  integratedPage = target; const version = integratedShareVersion;
  showIntegratedPage(version).catch(error => integratedImageError(error, version));
}));
$("download-integrated-share").addEventListener("click", () => {
  const page = integratedPages[integratedPage];
  if (!page || deleting || !$("integrated-share-dialog").open) return;
  const url = URL.createObjectURL(page.blob); integratedUrls.add(url);
  const link = document.createElement("a"); link.href = url; link.download = `harujido-portrait-${String(integratedPage + 1).padStart(2, "0")}.png`;
  link.click();
  setTimeout(() => { URL.revokeObjectURL(url); integratedUrls.delete(url); }, 60000);
});
function drawCompatibility(text, partnerCalendar) {
  $("partner-calendar-basis").textContent = `상대 생일 · ${partnerCalendar}`;
  $("compat-text").textContent = text;
  gloss(["compat-text"], 20);
  $("compat-result").hidden = false;
  showPremiumInterest();
}
function restoreDday(saved) {
  $("target-date").value = saved.date;
  $("scenario").value = saved.scenario;
  drawDaily(saved.result, "dday", {recordView:false});
  $("daily-details").open = !!saved.evidenceOpen;
}
async function loadSpecial(view, payload) {
  if (deleting || !profile) return;
  saveRoutePosition(view);
  const mine = cancelPending(); busy(true); clearResults(); showError("reading-error", "");
  const gReady = loadGlossary();
  rememberView(view, true);
  setReadingRoute(view);
  const saved = routePositions.get(view) ?? {};
  delete saved.result;
  if (view === "dday") pendingDatedGeneration = mine;
  try {
    const [result] = await Promise.all([api(view === "dday" ? "/api/readings/date" : "/api/compat", {
      method:"POST", body:JSON.stringify(payload), headers:{"X-Harujido-State":browserStateTag}
    }), gReady]);
    if (mine !== generation) return;
    resetGlossaryScope();
    if (!result.ok || !result.computed) { showError("reading-error", result.text); return; }
    showBirthLabel(profile);
    if (view === "dday") {
      drawDaily(result, view); $("daily-result").scrollIntoView({block:"start", behavior:"auto"});
      if (browserStateTag && isCacheableDaily(result)) {
        routePositions.set(view, {...saved, result, date:payload.date, scenario:payload.scenario});
      }
    } else {
      // Keep only the calendar type with the result. Never retain the partner's dates.
      const partnerCalendar = payload.partner.birth_calendar === "lunar"
        ? (payload.partner.birth_leap_month ? "음력 윤달" : "음력") : "양력";
      routePositions.set(view, {...saved, result:browserStateTag ? result.text : null, partnerCalendar});
      drawCompatibility(result.text, partnerCalendar);
      $("compat-title").focus({preventScroll:true}); $("compat-result").scrollIntoView({block:"start", behavior:"auto"});
      measure("reading_viewed", "compat");
    }
  } catch (err) {
    if (err.name !== "AbortError" && mine === generation) { showError("reading-error", err.message); $("reading-error").scrollIntoView({block:"center"}); }
  } finally { if (mine === generation) { pendingDatedGeneration = null; busy(false); } }
}
function cancelDdayOnEdit() {
  if (deleting || (!pendingDdayRestore && pendingDatedGeneration !== generation && shareSource?.view !== "dday")) return;
  // A changed date or situation invalidates only its dated result, including a late reply.
  pendingDdayRestore = false;
  const saved = routePositions.get("dday");
  if (saved) delete saved.result;
  cancelPending(); busy(false); clearResults(); showError("reading-error", "");
}
$("date-form").addEventListener("input", cancelDdayOnEdit);
$("date-form").addEventListener("change", cancelDdayOnEdit);
$("date-form").addEventListener("submit", event => {
  event.preventDefault(); loadSpecial("dday", Object.fromEntries(new FormData(event.currentTarget)));
});
$("partner-unknown-time").addEventListener("change", () => {
  $("partner-time").disabled = $("partner-unknown-time").checked;
  if ($("partner-unknown-time").checked) $("partner-time").value = "";
});
function displayInvite(active, url = "") {
  $("invite-url").value = url;
  $("invite-link").hidden = $("invite-copy").hidden = !url;
  $("invite-revoke").hidden = $("invite-replace-note").hidden = !active;
  $("invite-create").textContent = active ? "초대 링크 새로 만들기" : "친구와 여행 궁합 보기";
}
function cancelSessionVerification() {
  clearTimeout(sessionVerifyTimer); sessionVerifyTimer = 0;
  const controller = sessionVerifyRequest;
  sessionVerifyRequest = null;
  controller?.abort();
}
function verifiedCachedReading(data, mine) {
  if (mine !== generation) return;
  showError("reading-notice", "");
  const view = document.body.dataset.route;
  if (pendingDdayRestore && view === "dday" && responseState.get(data)?.day === serverReadingDay && serverReadingDay) {
    pendingDdayRestore = false;
    const saved = routePositions.get(view);
    if (browserStateTag && saved?.result && saved.date >= serverReadingDay) restoreDday(saved);
  }
  if (cachedRender?.generation === mine && cachedRender.day && serverReadingDay > cachedRender.day) loadView(view);
}
function hasRenderedReading() {
  const route = document.body.dataset.route;
  const id = route === "dday" ? "daily-result" : route === "compat" ? "compat-result" : viewContent[route];
  return !!(id && !$("reading-panel").hidden && !$(id).hidden && !readingNeedsReload && !preservedIntegratedEdit);
}
function hideUnverifiedReading(err, mine, keepRendered = false) {
  if (mine !== generation) return;
  if (keepRendered && (err.name === "NetworkError" || err.name === "TimeoutError") && hasRenderedReading()) {
    showError("reading-notice", "연결이 잠시 끊겼어요. 화면은 그대로 두었어요");
    return;
  }
  showError("reading-notice", "");
  clearResults();
  clearSavedReadings();
  showError("reading-error", err.message || "세션 상태를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.");
}
async function verifyCachedReading({keepRendered = false, retryNetwork = false} = {}) {
  if (!profile || deleting || saveOperation?.writing || sessionVerifyRequest ||
      (inviteRequestMethod === "GET" && inviteRequestGeneration === generation)) return;
  clearTimeout(sessionVerifyTimer); sessionVerifyTimer = 0;
  const controller = new AbortController(), mine = generation;
  sessionVerifyRequest = controller;
  let retry = false;
  try {
    const data = await api("/api/compat/invite", {signal:controller.signal, requireStateTag:true});
    if (sessionVerifyRequest === controller) verifiedCachedReading(data, mine);
  } catch (err) {
    if (err.name === "AbortError" || sessionVerifyRequest !== controller) return;
    if (retryNetwork && err.name === "NetworkError") retry = true;
    else hideUnverifiedReading(err, mine, keepRendered);
  } finally {
    if (sessionVerifyRequest === controller) sessionVerifyRequest = null;
  }
  if (retry && mine === generation && !document.hidden && profile && !deleting && !saveOperation?.writing) {
    sessionVerifyTimer = setTimeout(() => {
      sessionVerifyTimer = 0;
      if (mine === generation && !document.hidden) verifyCachedReading({keepRendered, retryNetwork:false});
    }, 1000);
  }
}
function cancelInviteRequest() {
  const controller = inviteRequest;
  inviteRequest = null; inviteRequestMethod = null;
  controller?.abort();
  $("invite-controls").disabled = false;
}
function resetInviteControls() {
  cancelInviteRequest();
  displayInvite(false);
  $("invite-owner-status").textContent = "";
}
async function updateInvite(method, {fromCache = cachedRender?.generation === generation} = {}) {
  if (!profile || deleting || (method === "GET" && saveOperation?.writing)) return;
  if (inviteRequest) {
    if (method !== "GET") return;
    if (inviteRequestMethod !== "GET") {
      if (fromCache) await verifyCachedReading();
      return;
    }
    cancelInviteRequest();
  }
  const controller = new AbortController();
  const mine = generation;
  inviteRequest = controller; inviteRequestMethod = method; inviteRequestGeneration = mine;
  const controls = $("invite-controls"), status = $("invite-owner-status");
  controls.disabled = true;
  status.textContent = "";
  try {
    const headers = method === "POST" && todayLayout ? {"X-Harujido-Today-Layout":todayLayout} : {};
    const data = await api("/api/compat/invite", {
      method, headers, signal:controller.signal, requireStateTag:method === "GET"
    });
    if (controller !== inviteRequest) return;
    if (method === "GET") {
      displayInvite(data.active, data.active ? $("invite-url").value : "");
      verifiedCachedReading(data, mine);
    } else {
      const created = method === "POST";
      displayInvite(created, created ? new URL(data.url, location.origin).href : "");
      status.textContent = created ? "링크를 복사해 상대에게 보내세요." : "초대 링크를 취소했어요.";
      try { browserStateChannel?.postMessage("compat-invite-changed"); } catch (_) { /* optional coordination */ }
      controls.disabled = false;
      $(created ? "invite-copy" : "invite-create").focus();
    }
  } catch (err) {
    if (err.name === "AbortError" || controller !== inviteRequest) return;
    if (method === "GET" && fromCache) hideUnverifiedReading(err, mine);
    // A lost mutation response can follow a committed write. Keep revoke available.
    if (method !== "GET") displayInvite(![401, 404, 409].includes(err.status));
    status.textContent = err.status ? err.message : "초대 링크 상태를 확인하지 못했어요. 다시 시도해 주세요.";
  } finally {
    if (controller === inviteRequest) {
      inviteRequest = null; inviteRequestMethod = null; controls.disabled = false;
    }
  }
}
$("invite-create").addEventListener("click", () => updateInvite("POST"));
$("invite-revoke").addEventListener("click", () => updateInvite("DELETE"));
$("invite-copy").addEventListener("click", async () => {
  const input = $("invite-url"), url = input.value;
  if (!url || deleting) return;
  try {
    await navigator.clipboard.writeText(url);
    if (url === input.value) $("invite-owner-status").textContent = "초대 링크를 복사했어요.";
  } catch (_) {
    if (url !== input.value) return;
    input.focus(); input.select();
    $("invite-owner-status").textContent = "선택된 주소를 복사해 주세요.";
  }
});
$("compat-form").addEventListener("submit", event => {
  event.preventDefault(); if (deleting) return;
  const partner = Object.fromEntries(new FormData(event.currentTarget));
  partner.birth_leap_month = $("partner-calendar").value === "lunar" && $("partner-leap-month").checked;
  partner.birth_time = $("partner-unknown-time").checked ? "" : $("partner-time").value;
  loadSpecial("compat", {partner});
  event.currentTarget.reset(); $("partner-time").disabled = true;
});
const birthPreviews = {};
function syncBirthCalendar(prefix) {
  const lunar = $(prefix + "-calendar").value === "lunar", input = $(prefix + "-date");
  // Gregorian date controls reject valid lunar dates such as February 30.
  const entered = input.value;
  input.type = lunar ? "text" : "date";
  input.value = entered;
  if (lunar) {
    input.removeAttribute("min"); input.removeAttribute("max");
    input.pattern = "[0-9]{4}-[0-9]{2}-[0-9]{2}"; input.maxLength = 10;
    input.placeholder = "YYYY-MM-DD";
  } else {
    input.removeAttribute("pattern"); input.removeAttribute("maxlength");
    input.min = "1900-01-01";
  }
  $(prefix + "-calendar-note").hidden = !lunar;
  birthPreviews[prefix].refresh();
}
for (const [prefix, form] of [["birth", "birth-form"], ["partner", "compat-form"]]) {
  birthPreviews[prefix] = HarujidoBirthCalendar.attach({
    calendar: $(prefix + "-calendar"), leap: $(prefix + "-leap-month"), date: $(prefix + "-date")});
  $(prefix + "-calendar").addEventListener("change", () => syncBirthCalendar(prefix));
  // reset fires before the browser restores default values.
  $(form).addEventListener("reset", () => queueMicrotask(() => syncBirthCalendar(prefix)));
  syncBirthCalendar(prefix);
}
// Clock-hour 시진 ranges used by the chart engine; each choice sends a time inside
// its range. 자시 spans midnight, so it asks which side to keep the day pillar right.
const WIZARD_HOURS = [["자시","23~1시",null],["축시","1~3시","02:00"],["인시","3~5시","04:00"],["묘시","5~7시","06:00"],
  ["진시","7~9시","08:00"],["사시","9~11시","10:00"],["오시","11~13시","12:00"],["미시","13~15시","14:00"],
  ["신시","15~17시","16:00"],["유시","17~19시","18:00"],["술시","19~21시","20:00"],["해시","21~23시","22:00"]];

const entry = $("entry-wizard"), citySelect = $("wizard-city-select");
let calendar = "solar", selectedHour = "";
function resetWizard() {
  recoveredProfile = null; entryStarted = false; unconfirmedEdit = null;
  readingNeedsReload = false;
  entry.reset();
  setHourMode(false);
  wizardCalendar("solar");
  syncEntryCity();
  showError("entry-error", "");
}
function wizardCalendar(value) {
  calendar = value;
  entry.querySelectorAll("[data-calendar]").forEach(button =>
    button.setAttribute("aria-pressed", String(button.dataset.calendar === value)));
  $("wizard-leap-label").hidden = $("wizard-leap").disabled = value !== "lunar";
  if (value !== "lunar") $("wizard-leap").checked = false;
  refreshWizardDate();
}
function wizardDateInput() {
  const y = $("wizard-year").value.trim(), m = $("wizard-month").value.trim(), d = $("wizard-day").value.trim();
  if (!/^\d{4}$/.test(y) || !/^\d{1,2}$/.test(m) || !/^\d{1,2}$/.test(d)) return "";
  return `${y}-${m.padStart(2, "0")}-${d.padStart(2, "0")}`;
}
function refreshWizardDate() {
  const iso = wizardDateInput(), lunar = calendar === "lunar";
  const preview = lunar ? HarujidoBirthCalendar.preview(iso, $("wizard-leap").checked)
    : {error:HarujidoBirthCalendar.solarError(iso)};
  const note = $("wizard-date-preview");
  note.textContent = preview?.note || "";
  note.hidden = !note.textContent;
  showError("wizard-date-error", preview?.error || "");
  return preview;
}

function setHourMode(shichen) {
  $("hour-picker").hidden = !shichen;
  $("exact-time").hidden = shichen;
  $("choose-hours").setAttribute("aria-expanded", String(shichen));
  $("choose-hours").textContent = shichen ? "시각 직접 입력" : "시진만 알아요";
  $("entry-hour").value = $("entry-minute").value = "";
  chooseHour("");
}
function chooseHour(time) {
  selectedHour = time;
  $("wizard-zi").hidden = time !== "zi" && time !== "23:30" && time !== "00:30";
  for (const b of entry.querySelectorAll("[data-time]")) {
    b.setAttribute("aria-pressed", String(b.dataset.time === time || (b.dataset.time === "zi" && !$("wizard-zi").hidden)));
  }
  $("time-help").textContent = $("hour-picker").hidden ? "24시간 기준이에요. 모르면 비워 두세요."
    : time === "zi" ? "자정 전과 후를 골라 주세요." : time ? "대표 시각 " + time + "으로 계산해요." : "태어난 시진을 골라 주세요.";
  showError("entry-time-error", "");
}
for (const [name, range, time] of WIZARD_HOURS) {
  const b = reportElement("button", "wizard-hour", name);
  b.type = "button";
  b.dataset.time = time || "zi";
  b.append(reportElement("span", "", range));
  $("wizard-hours").append(b);
}
function syncEntryCity() {
  $("entry-location-note").hidden = !citySelect.value;
  for (const b of $("wizard-cities").children) b.setAttribute("aria-pressed", String(b.dataset.city === citySelect.value));
}
function populateCityPickers() {
  const labels = {major:"국내 주요 도시", domestic:"국내 도시 (가나다순)", overseas:"해외 주요 도시"};
  const select = $("wizard-city-select");
  for (const [key, cities] of Object.entries(CITY_PRESETS)) {
    const group = document.createElement("optgroup");
    group.label = labels[key];
    for (const [name, lat, lon, zone = "Asia/Seoul"] of cities) {
      const option = new Option(name, name);
      Object.assign(option.dataset, {lat, lon, zone});
      group.append(option);
      if (key === "major" && group.children.length <= 4) {
        const button = document.createElement("button");
        button.type = "button"; button.className = "wizard-hour"; button.dataset.city = name;
        button.append(reportElement("strong", "", name));
        $("wizard-cities").append(button);
      }
    }
    cityPreset.insertBefore(group, cityPreset.lastElementChild);
    select.append(group.cloneNode(true));
  }
  if (birthLocationEnabled) select.add(new Option("직접 좌표 입력 (상세 입력으로 이동)", "custom"));
}
populateCityPickers();

entry.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  const {city, time, calendar} = button.dataset;
  if (city || time || calendar || button.id === "choose-hours") entryStarted = true;
  if (calendar) wizardCalendar(calendar);
  if (city) {
    citySelect.value = citySelect.value === city ? "" : city;
    syncEntryCity();
  }
  if (button.id === "choose-hours") setHourMode($("hour-picker").hidden);
  if (time) {
    chooseHour(time);
    if (time === "zi") $("wizard-zi").querySelector("button").focus();
  }
});
citySelect.addEventListener("change", () => {
  if (citySelect.value === "custom") {
    $("wizard-full-form").click();
    citySelect.value = "";
    if (!$("profile-card").hidden) requestAnimationFrame(() => $("birthplace-text").focus());
  }
  syncEntryCity();
});
HarujidoBirthCalendar.onDayChange(refreshWizardDate);
for (const id of ["wizard-year", "wizard-month", "wizard-day", "wizard-leap"]) {
  $(id).addEventListener("input", refreshWizardDate);
}
for (const [id, next] of [["wizard-year","wizard-month"], ["wizard-month","wizard-day"], ["entry-hour","entry-minute"]]) {
  $(id).addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    $(next).focus();
  });
  $(id).addEventListener("input", event => {
    if (!event.isComposing && $(id).value.length === $(id).maxLength) $(next).focus();
  });
}
function entryTime() {
  if (!$("hour-picker").hidden) return selectedHour && selectedHour !== "zi" ? selectedHour : null;
  const h = $("entry-hour").value, m = $("entry-minute").value;
  if (!h && !m) return "";
  if (!/^([01]?[0-9]|2[0-3])$/.test(h) || !/^[0-5]?[0-9]$/.test(m)) return null;
  return h.padStart(2, "0") + ":" + m.padStart(2, "0");
}
// Both entry paths use the full form's validation, session checks and write reconciliation.
function copyEntry() {
  const time = entryTime();
  if (time === null) {
    const exact = $("hour-picker").hidden;
    showError("entry-time-error", exact ? "시(0~23)와 분(0~59)을 확인해 주세요." : "시진을 골라 주세요.");
    (exact ? $("entry-hour") : $("hour-picker").querySelector("button")).focus();
    return false;
  }
  showError("entry-time-error", "");
  $("birth-form").reset();
  birthTimePrecision = time && !$("hour-picker").hidden ? "shichen" : "exact";
  $("birth-calendar").value = calendar;
  syncBirthCalendar("birth");
  $("birth-leap-month").checked = $("wizard-leap").checked;
  $("birth-date").value = wizardDateInput();
  birthPreviews.birth.refresh();
  $("unknown-time").checked = $("birth-time").disabled = !time;
  $("birth-time").value = time;
  setBirthZone("Asia/Seoul");
  cityPreset.value = citySelect.value;
  applyCityPreset();
  return true;
}
for (const form of [entry, $("birth-form")]) {
  form.addEventListener("keydown", event => {
    if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault();
  });
}
entry.addEventListener("submit", event => {
  event.preventDefault();
  if (profile || saving || deleting || !$("profile-card").hidden || $("wizard-submit").disabled) return;
  const problem = !wizardDateInput() ? "연·월·일을 숫자로 입력해 주세요." : refreshWizardDate()?.error;
  showError("wizard-date-error", problem || "");
  if (problem) { $("wizard-year").focus(); return; }
  if (!copyEntry()) return;
  showError("entry-error", "");
  if (!$("birth-form").checkValidity()) $("profile-card").hidden = false;
  $("birth-form").requestSubmit();
});
resetWizard();
entry.hidden = false;

function restorePreservedIntegratedReading() {
  const edit = preservedIntegratedEdit, destination = viewFromAddress();
  if (!edit || !hasMountedIntegratedReading() || (destination && destination !== "integrated")) return false;
  const {mine, resume, tag} = edit;
  if (mine !== generation || resume !== resumeIntegratedChart || !profile || deleting) return false;
  if (edit.checking || checkLocalSessionExpiry()) return true;
  edit.checking = true;
  const formOpen = !$("profile-card").hidden, returnVersion = edit.returnVersion;
  const returned = () => edit.returnVersion !== returnVersion;
  // A check made while editing can resume the mounted report. Returning
  // from the form still checks the session again before using that report.
  api("/api/compat/invite", {requireStateTag:true}).then(data => {
    if (preservedIntegratedEdit !== edit || checkLocalSessionExpiry() || returned()) return;
    if (data?.ok !== true) throw new Error("세션 상태를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.");
    if (!tag || responseStateTag(data) !== tag) {
      loadView("integrated");
      return;
    }
    const position = edit.returnPosition;
    const restoreScroll = position && scrollY === position.waiting;
    if (edit.resumed) refreshIntegratedChart?.();
    else {
      edit.resumed = true;
      resume();
    }
    if (restoreScroll) scrollTo({top:position.top, behavior:"instant"});
  }).catch(err => {
    if (preservedIntegratedEdit === edit && !returned() && err.name !== "AbortError") hideUnverifiedReading(err, mine);
  }).finally(() => {
    if (preservedIntegratedEdit !== edit) return;
    edit.checking = false;
    if (returned()) restorePreservedIntegratedReading();
    else if (!formOpen) preservedIntegratedEdit = null;
  });
  return true;
}

function finishProfileEditReturn() {
  const destination = viewFromAddress(), route = document.body.dataset.route;
  if (profile && readingNeedsReload) {
    loadView(destination || route || defaultView);
    return true;
  }
  if (destination && destination !== route) return false;
  const origin = profileFormOrigin;
  const restoreScroll = hasMountedIntegratedReading() && origin?.view === route && origin.hash === location.hash;
  if (restoreScroll) scrollTo({top:origin.scroll, behavior:"instant"});
  const edit = preservedIntegratedEdit;
  if (edit) {
    edit.returnVersion = (edit.returnVersion || 0) + 1;
    edit.returnPosition = restoreScroll ? {top:origin.scroll, waiting:scrollY} : null;
  }
  if (hasMountedIntegratedReading()) {
    // A read started in the form may carry the old ownership snapshot even
    // if it hasn't returned yet. Keep invite writes running independently.
    cancelSessionVerification();
    if (inviteRequestMethod === "GET") cancelInviteRequest();
    if (!restorePreservedIntegratedReading()) updateInvite("GET", {fromCache:true});
  }
  return restoreScroll;
}

function discardProfileEdit() {
  // The form now shows the older profile; it must not adopt the newer state tag.
  unconfirmedEdit = null;
  if (saveOperation?.checking) { saveOperation = null; saving = false; syncSaveButton(); }
  if (profile) fillForm(profile);
  else {
    $("birth-form").reset(); $("birth-time").disabled = true; syncBirthZone();
  }
  for (const id of ["birth-date", "birth-time", "birth-zone", "birth-zone-custom"]) {
    $(id).removeAttribute("aria-invalid");
  }
  for (const id of ["form-error", "birth-date-error", "birth-time-error", "birth-zone-error"]) showError(id, "");
  $("profile-card").hidden = true;
}
addEventListener("hashchange", event => {
  const fromForm = new URL(event.oldURL).hash === "#form-card";
  if (location.hash === "#form-card" && $("profile-card").hidden && !deleting && !saving) {
    if (!openProfileForm()) forgetView();
    else $("form-card").scrollIntoView({block:"start"});
    return;
  }
  if (fromForm && location.hash !== "#form-card" && !$("profile-card").hidden) {
    if (saveOperation?.writing) saveOperation.leftForm = true;
    discardProfileEdit();
    (profile ? $("reading-title") : $("wizard-year")).focus({preventScroll:true});
  }
  syncEntryLabels();
  if (!profile || deleting || saving || location.hash === "#form-card") return;
  if (fromForm && finishProfileEditReturn()) return;
  let view = viewFromAddress();
  if (!view && location.hash) return;
  if (view === "integrated" && !integratedEnabled) { forgetView(); view = "today"; }
  view ||= defaultView;
  // A traversal between different fragments fires hashchange as well as popstate.
  if (view === "integrated" && window.HarujidoReadingFlow?.restoreHash()) return;
  if (fromForm && !viewFromAddress() && document.body.dataset.route) return;
  if (document.body.dataset.route !== view) loadView(view);
});
$("cancel-profile").addEventListener("click", () => {
  discardProfileEdit();
  if (location.hash === "#form-card") {
    const origin = profileFormOrigin, route = document.body.dataset.route;
    if (profile && origin?.view === route) {
      history.replaceState(history.state, "", location.pathname + origin.hash);
    } else if (profile && route) rememberView(route);
    else forgetView();
  }
  syncEntryLabels();
  finishProfileEditReturn();
  (profile ? (mobileReading.matches ? moreButton : document.querySelector(".profile-actions a")) : $("wizard-year")).focus();
});
const ENTRY_LABELS = {
  integrated: {save: "저장하고 내 성향 보기", wizard: "내 성향 보기"},
  today: {save: "저장하고 오늘의 풀이 보기", wizard: "내 풀이 보기"},
  tomorrow: {save: "저장하고 내일의 풀이 보기", wizard: "내일 풀이 보기"},
  month: {save: "저장하고 이번 달 흐름 보기", wizard: "이번 달 흐름 보기"},
  dday: {save: "저장하고 중요한 날 보기", wizard: "중요한 날 보기"},
  compat: {save: "저장하고 궁합 보기", wizard: "궁합 보기"},
  chart: {save: "저장하고 나의 팔자 보기", wizard: "나의 팔자 보기"},
};
function requestedEntryView() {
  return viewFromAddress() || (!profile && location.hash === "#form-card" && viewBeforeForm);
}
function plannedSubmitView() {
  const entryView = requestedEntryView();
  return entryView && (entryView !== "integrated" || integratedEnabled) ? entryView : defaultView;
}
function setArrowLabel(node, text, arrow) {
  if (!node) return;
  const icon = document.createElement("span");
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = arrow;
  node.replaceChildren(document.createTextNode(text + " "), icon);
}
const EMPTY_STATE_GUIDES = {
  get default() {
    return integratedEnabled
      ? "생년월일을 입력하면 내 성향과 오늘·내일·이번 달 풀이를 무료로 바로 볼 수 있어요."
      : "생년월일을 입력하면 오늘·내일·이번 달 풀이를 무료로 바로 볼 수 있어요.";
  },
  today: "생년월일을 입력하면 오늘의 키워드와 해석 지수를 바로 볼 수 있어요.",
  tomorrow: "생년월일을 입력하면 내일의 키워드와 해석 지수를 바로 볼 수 있어요.",
  month: "생년월일을 입력하면 이번 달 날짜별 흐름 차트를 바로 볼 수 있어요.",
};
function syncEntryLabels() {
  const labels = ENTRY_LABELS[plannedSubmitView()] || ENTRY_LABELS[defaultView];
  setArrowLabel($("save-button"), labels.save, "↗");
  setArrowLabel($("wizard-submit"), labels.wizard, "→");
  const guide = $("empty-state-guide");
  if (guide) {
    const requested = requestedEntryView();
    guide.textContent = (requested && Object.hasOwn(EMPTY_STATE_GUIDES, requested))
      ? EMPTY_STATE_GUIDES[requested] : EMPTY_STATE_GUIDES.default;
  }
}
syncEntryLabels();

const mobileReading = window.matchMedia("(max-width: 45rem)");
const bottomMenu = $("bottom-menu"), extraMenu = $("extra-menu");
const navIcons = {
  today:'<circle cx="12" cy="12" r="4.5"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.45 1.45m11.3 11.3 1.45 1.45m0-14.2-1.45 1.45m-11.3 11.3L4.9 19.1"/>',
  integrated:'<path d="M10.2 3c.9 5.6 2.8 8 8.5 8.9-5.7.9-7.6 3.1-8.5 8.9-.9-5.8-3-8-8.4-8.9C7.2 11 9.3 8.6 10.2 3Z"/><path d="M19 2v5m-2.5-2.5h5M19.5 16.7v4.5m-2.25-2.25h4.5"/>',
  compat:'<circle cx="8.4" cy="11.9" r="6.65"/><circle cx="15.6" cy="11.9" r="6.65"/>',
  more:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  month:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M7 14h2m3 0h1m3 0h1M7 17h2m3 0h1"/>',
  tomorrow:'<path d="M2 17h20M5 21h14M6.5 14a5.5 5.5 0 0 1 11 0M12 2v2M4 6l1.5 1.5M20 6l-1.5 1.5M2 13h1m18 0h1"/>',
  dday:'<path d="M5 21V4q3-2.3 7 0t7 0v10q-3.1 2-7 0t-7 0"/>',
  chart:'<rect x="3.5" y="3.5" width="17" height="17" rx="2.5"/><path d="M9 4v16m6-16v16M4 12h16"/>',
  edit:'<circle cx="12" cy="8" r="4"/><path d="M4.2 20c.7-3.3 3-5 7.8-5s7.1 1.7 7.8 5"/>',
  close:'<path d="m5.4 5.4 13.2 13.2m0-13.2L5.4 18.6"/>',
  next:'<path d="m9 6 6 6-6 6"/>',
  delete: '<path d="M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7"/>',
};
function navIcon(key) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${navIcons[key]}</svg>`;
}
const dockItems = [["today", "오늘"], ["integrated", "내 성향"], ["compat", "궁합"], ["more", "더보기"]];
const moreItems = [
  ["tomorrow", "내일 풀이"], ["month", "이번 달 흐름"], ["dday", "중요한 날", "D-day"],
  ["chart", "나의 팔자"], ["edit-profile", "출생정보 수정"], ["delete-profile", "내 정보 삭제"],
];
bottomMenu.innerHTML = dockItems.filter(([route]) => route !== "integrated" || integratedEnabled).map(([route, title]) =>
  `<button type="button" data-dest="${route}"${route === "more" ? ' aria-haspopup="dialog" aria-controls="extra-menu" aria-expanded="false"' : ""}><span class="picture">${navIcon(route)}</span>${title}</button>`
).join("");
const moreButton = bottomMenu.querySelector('[data-dest="more"]');
$("sheet-close").innerHTML = navIcon("close");
$("more-rows").innerHTML = moreItems.map(([route, title, caption]) => {
  const icon = route === "edit-profile" ? "edit" : route === "delete-profile" ? "delete" : route;
  return `<button type="button" class="choice" data-dest="${route}"><span class="picture">${navIcon(icon)}</span>${title}${caption ? `<small>${caption}</small>` : ""}<span class="current-mark" hidden>보는 중</span>${navIcon("next")}</button>`;
}).join("");

const routePositions = new Map();
function resetRouteState() {
  cancelSessionVerification();
  clearReadingCache();
  measuredViews.clear();
  routePositions.clear();
  $("compat-form").reset(); $("partner-time").disabled = true; $("date-form").reset();
  $("compat-details").open = false; $("dday-details").open = false;
  setReadingRoute(null);
}
function saveRoutePosition(next) {
  const route = document.body.dataset.route;
  if (!route || route === next || busyState) return;
  const saved = {...routePositions.get(route), scroll:window.scrollY};
  if (["today", "tomorrow", "dday"].includes(route)) saved.evidenceOpen = $("daily-details").open;
  if (route === "dday" || route === "compat") saved.disclosureOpen = $(route + "-details").open;
  routePositions.set(route, saved);
}
function restoreRoutePosition(view, epoch) {
  const saved = routePositions.get(view);
  if (saved?.scroll === undefined || location.hash.startsWith("#chapter-")) return;
  if (saved.evidenceOpen !== undefined) $("daily-details").open = saved.evidenceOpen && !$("daily-result").hidden;
  document.fonts.ready.then(() => requestAnimationFrame(() => {
    if (epoch === generation && document.body.dataset.route === view && $("profile-card").hidden && !extraMenu.open) {
      scrollTo({top:saved.scroll});
    }
  }));
}
function syncRouteTitle(view) {
  if (!profile || !view) return;
  const title = {integrated:"여러 관점으로 읽는 나", compat:"궁합", dday:"중요한 날", chart:"나의 팔자",
    ...(mobileReading.matches ? {tomorrow:"내일 풀이", month:"이번 달 흐름"} : {})}[view];
  $("reading-title").textContent = title || (profile.display_name ? `${profile.display_name}님의 하루` : "나의 하루");
}
function setReadingRoute(view) {
  if (view) document.body.dataset.route = view;
  else delete document.body.dataset.route;
  syncRouteTitle(view);
  document.querySelectorAll("[data-view]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.view === view)));
  const moreRoute = moreItems.some(([route]) => route === view);
  bottomMenu.querySelectorAll("[data-dest]").forEach(button => {
    if (button.dataset.dest === (moreRoute ? "more" : view)) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  extraMenu.querySelectorAll(".choice").forEach(button => {
    button.querySelector(".current-mark").hidden = button.dataset.dest !== view;
  });
  moreButton.setAttribute("aria-expanded", String(extraMenu.open));
}
const viewContent = {today:"daily-result", tomorrow:"daily-result", month:"month-result", integrated:"integrated-result",
  chart:"chart-section", dday:"dday-details", compat:"compat-details"};
function navigateFromMenu(view) {
  if (checkLocalSessionExpiry()) return;
  const active = view === document.body.dataset.route;
  if (active && view === "integrated" && recheckIntegratedTiming(true)) return;
  const localDay = readingDayKey();
  const dayChanged = view === "dday" ? !!localDay && localDay !== serverReadingDay
      || (routePositions.get("dday")?.date || $("target-date").min) < (serverReadingDay || localDay)
    : view === "chart" ? !currentReadingDay(cachedChartDay)
    : ["today", "tomorrow", "month"].includes(view) && !currentReadingDay(viewCache.get(view)?.day);
  if (active && !dayChanged && $("reading-error").hidden && !$(viewContent[view]).hidden) {
    if (view === "dday") updateInvite("GET");
    if (view === "chart") $("chart-section").scrollIntoView({block:"start", behavior:smoothScroll()});
    else scrollTo({top:0, behavior:smoothScroll()});
    return;
  }
  rememberView(view, true);
  loadView(view);
  $("reading-title").focus({preventScroll:true});
}
bottomMenu.addEventListener("click", event => {
  const route = event.target.closest("[data-dest]")?.dataset.dest;
  if (!route || !profile || deleting) return;
  if (route === "more") {
    extraMenu.returnValue = "";
    extraMenu.showModal();
    moreButton.setAttribute("aria-expanded", "true");
  } else navigateFromMenu(route);
});
$("sheet-close").addEventListener("click", () => extraMenu.close());
extraMenu.addEventListener("close", () => {
  moreButton.setAttribute("aria-expanded", String(extraMenu.open));
  if (!extraMenu.open && !extraMenu.returnValue && mobileReading.matches) moreButton.focus({preventScroll:true});
});
let deleteFromMenu = false;
$("delete-dialog").addEventListener("close", () => {
  if (deleteFromMenu && profile && mobileReading.matches) moreButton.focus({preventScroll:true});
  deleteFromMenu = false;
});
$("more-rows").addEventListener("click", event => {
  const route = event.target.closest("[data-dest]")?.dataset.dest;
  if (!route || !profile || deleting) return;
  extraMenu.close("selected");
  moreButton.setAttribute("aria-expanded", "false");
  if (route === "edit-profile") document.querySelector('.profile-actions a[href="#form-card"]').click();
  else if (route === "delete-profile") {
    deleteFromMenu = true;
    $("delete-button").click();
  } else {
    navigateFromMenu(route);
    $("reading-title").focus({preventScroll:true});
  }
});
function syncMobileReading() {
  const bar = $("read-cta");
  if (mobileReading.matches) $("chapter-pager").after(bar);
  else {
    $("read-cta-status").before(bar);
    if (extraMenu.open) extraMenu.close();
  }
  syncRouteTitle(document.body.dataset.route);
  window.HarujidoReadingFlow?.refreshBar();
}
mobileReading.addEventListener("change", syncMobileReading);
syncMobileReading();

let restingHeight = window.innerHeight, viewportWidth = window.innerWidth;
function syncReadingKeyboard() {
  const viewport = window.visualViewport;
  const focused = document.activeElement?.matches("input, select, textarea");
  if (!focused || viewportWidth !== window.innerWidth) {
    viewportWidth = window.innerWidth;
    restingHeight = window.innerHeight;
  }
  if (viewport?.scale === 1 && viewport.height < Math.max(restingHeight, window.innerHeight) - 100) {
    document.body.dataset.keyboard = "open";
    const field = document.activeElement;
    if (field?.closest("#entry-wizard, #birth-form")) {
      const rect = field.getBoundingClientRect();
      const bottom = field.id === "display-name" ? $("name-limit").getBoundingClientRect().bottom : rect.bottom;
      const top = viewport.offsetTop;
      if (rect.top < top + 8 || bottom > top + viewport.height - 8) {
        scrollBy({top:rect.top - top - Math.min(60, viewport.height / 4), behavior:"instant"});
      }
    }
  } else delete document.body.dataset.keyboard;
}
document.addEventListener("focusin", () => requestAnimationFrame(syncReadingKeyboard));
document.addEventListener("focusout", () => requestAnimationFrame(syncReadingKeyboard));
window.visualViewport?.addEventListener("resize", syncReadingKeyboard);
window.visualViewport?.addEventListener("scroll", syncReadingKeyboard);

connectBrowserState();
bootstrap({handoff:takeInviteHandoff()}).catch(err => {
  const id = $("profile-card").hidden && !profile ? "entry-error" : "form-error";
  showError(id, err.name === "TimeoutError" ? err.message : "서비스에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.");
});

$("birth-zone").addEventListener("change", () => {
  // Timezone is editable while the flag-off city picker is hidden.
  if (cityPreset.disabled) {
    cityPreset.value = "";
    setLocationFields("", "", "");
  }
  syncBirthZone();
});
for (const id of ["birth-date", "birth-zone", "birth-zone-custom"]) {
  $(id).addEventListener("input", () => {
    const field = id.startsWith("birth-zone") ? "birth-zone" : id;
    showError(field + "-error", "");
    if (!$(field).validity.customError) $(field).removeAttribute("aria-invalid");
    if (field === "birth-zone") $("birth-zone-custom").removeAttribute("aria-invalid");
  });
}
