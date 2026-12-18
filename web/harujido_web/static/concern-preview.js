"use strict";

const byId = id => document.getElementById(id);
const form = byId("concern-profile-form");
const fields = form.elements;
const choices = Array.from(document.querySelectorAll("[data-concern]"));
const resultSection = byId("concern-result-section");
const basisList = byId("concern-basis-list");
const interestButton = byId("concern-interest-btn");
const interestStatus = byId("concern-interest-status");
const readingError = byId("concern-error");
const loading = byId("concern-loading");
const status = byId("session-status");
const refresh = byId("concern-refresh");
const profileError = byId("profile-error");
const deleteButton = byId("profile-delete");
const deleteConfirm = byId("profile-delete-confirm");
const cancelDeleteButton = byId("profile-delete-cancel-btn");
const seoulTimeZone = "Asia/Seoul";
const resultTextIds = [
  "concern-meta", "concern-first-line", "concern-basis-summary", "concern-boundary-note",
  "concern-avoid-action", "concern-avoid-reason", "concern-safety-notice", "concern-disclaimer",
];
const interestConfirmed = "관심을 기록했습니다. 구매가 아니며 청구되지 않습니다. (연락처는 받지 않아요.)";
const refreshMessage = "출생정보를 다시 불러와 주세요.";
const interestThemes = new Set();
const pendingThemes = new Set();
let sessionRequest = new AbortController();
let interestRequest = new AbortController();
let interestSync;
let interestDay;
let readingRequest;
let lastReadingDate;
let profile;
let profileTag;
let csrf;
let currentConcern;
let currentResult;
let editing = false;
let saving = false;
let pendingMutation = false;
let reconciliation;
let browserChannel;

function message(element, text) {
  element.textContent = text;
  element.hidden = !text;
}

function hasManagedLocationOrSolar(value) {
  return Boolean(value && (value.use_true_solar_time === true || Number.isFinite(value.solar_longitude)
    || ["birthplace_text", "latitude", "longitude"].some(key => Object.hasOwn(value, key))));
}

function renderProfile() {
  const managedProfile = hasManagedLocationOrSolar(profile);
  form.hidden = !csrf || (Boolean(profile) && !editing);
  byId("profile-ready").hidden = !profile || editing;
  byId("profile-birth-label").textContent = HarujidoBirthCalendar.label(profile);
  byId("profile-cancel").hidden = !profile || !editing;
  byId("profile-save").disabled = saving;
  byId("profile-cancel").disabled = saving;
  deleteButton.disabled = saving;
  byId("profile-edit").disabled = saving;
  byId("profile-edit").hidden = managedProfile;
  byId("profile-managed").hidden = !managedProfile;
  for (const choice of choices) choice.disabled = !profile || editing || saving;
  byId("concern-picker-note").hidden = Boolean(profile) && !editing;
}

function renderInterest() {
  const theme = currentResult?.concern.interest_theme;
  const confirmed = interestThemes.has(theme);
  interestButton.disabled = !theme || confirmed || Boolean(interestSync) || pendingThemes.has(theme);
  interestButton.setAttribute("aria-pressed", String(confirmed));
  message(interestStatus, confirmed ? interestConfirmed : "");
}

function clearReading() {
  readingRequest?.abort();
  readingRequest = undefined;
  currentConcern = undefined;
  currentResult = undefined;
  resultSection.hidden = true;
  loading.hidden = true;
  message(readingError, "");
  for (const id of resultTextIds) byId(id).textContent = "";
  byId("concern-safety-notice").hidden = true;
  basisList.replaceChildren();
  for (const choice of choices) choice.setAttribute("aria-pressed", "false");
  renderInterest();
}

const birthPreview = HarujidoBirthCalendar.attach({
  calendar: fields.birth_calendar, leap: fields.birth_leap_month, date: fields.birth_date,
  anchor: fields.birth_date.closest("label"), noteClass: "note wide", errorClass: "error wide"});
function refreshFields() {
  fields.birth_time.disabled = fields.unknown_time.checked;
  birthPreview.refresh();
  const customZone = fields.timezone.value === "custom";
  byId("custom-zone").hidden = !customZone;
  fields.custom_timezone.disabled = !customZone;
}

function resetForm() {
  form.reset();
  refreshFields();
}

function setDeleteConfirmation(open) {
  deleteConfirm.hidden = !open;
  deleteButton.setAttribute("aria-expanded", String(open));
}

function resetInterest() {
  interestRequest.abort();
  interestRequest = new AbortController();
  interestSync = undefined;
  interestDay = undefined;
  interestThemes.clear();
  pendingThemes.clear();
}

function loadInterest(interest) {
  interestDay = interest?.day;
  interestThemes.clear();
  for (const theme of interest?.premium_interest ?? []) interestThemes.add(theme);
}

function invalidateSession(text = refreshMessage) {
  sessionRequest.abort();
  sessionRequest = new AbortController();
  profile = undefined;
  profileTag = undefined;
  csrf = undefined;
  editing = false;
  saving = false;
  reconciliation = undefined;
  lastReadingDate = undefined;
  resetInterest();
  clearReading();
  setDeleteConfirmation(false);
  resetForm();
  renderProfile();
  message(profileError, "");
  message(status, text);
  refresh.hidden = false;
}

async function api(path, {method = "GET", payload, signal = sessionRequest.signal} = {}) {
  const headers = method === "GET" ? {} : {"X-CSRF-Token": csrf};
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  if (path === "/api/readings/concern") headers["X-Harujido-State"] = profileTag || "";
  const timeout = AbortSignal.timeout(10000);
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const send = () => fetch(path, {method, headers, signal: requestSignal, body: JSON.stringify(payload)});
  // Share the session cookie lock with the home, sample and /2027 tabs.
  const cookieWrite = path === "/api/session" || (path === "/api/profile" && method === "DELETE");
  const response = cookieWrite && navigator.locks?.request
    ? await navigator.locks.request("harujido-session", {signal: requestSignal}, send) : await send();
  if (signal?.aborted) return;
  if (response.status === 401) {
    // Profile writes settle independently of the page lifecycle.
    if (path === "/api/profile") return {response};
    invalidateSession();
    return;
  }
  const data = await response.json();
  if (signal?.aborted) return;
  const tag = response.headers.get("X-Harujido-State");
  if (path !== "/api/profile" && ((response.status === 403 && data.error === "csrf_invalid")
      || (response.status === 409 && ["profile_changed", "profile_required"].includes(data.error)))) {
    invalidateSession();
    return;
  }
  return {response, data, tag};
}

async function loadSession(method) {
  invalidateSession("출생정보를 확인하고 있어요.");
  refresh.hidden = true;
  const {signal} = sessionRequest;
  try {
    const result = await api("/api/session");
    if (!result) return;
    if (!result.response.ok || !result.data?.ok || typeof result.data.csrf !== "string"
        || !(result.data.profile === null || typeof result.data.profile?.birth_date === "string")) throw new Error();
    ({profile, csrf} = result.data);
    profileTag = result.tag;
    loadInterest(result.data.interest);
    renderProfile();
    if (method === "DELETE" && profile) {
      message(status, "출생정보가 아직 남아 있습니다. 삭제를 다시 시도해 주세요.");
    } else if (method === "DELETE") {
      message(status, "출생정보가 삭제된 것을 확인했습니다.");
    } else if (method === "PUT") {
      message(status, profile ? "저장된 출생정보를 다시 불러왔습니다." : "저장된 출생정보가 없습니다. 다시 입력해 주세요.");
    } else {
      message(status, "");
    }
  } catch {
    if (!signal.aborted) {
      invalidateSession("출생정보를 불러오지 못했어요. 다시 시도해 주세요.");
      reconciliation = method;
    }
  }
}

function dateIn(timeZone) {
  try {
    return new Intl.DateTimeFormat("en-CA", {timeZone}).format(new Date());
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    // The server can accept zone aliases absent from the browser's time zone data.
    return undefined;
  }
}

function syncInterest(force = false) {
  if (!csrf) return;
  if (!force && interestSync) return interestSync;
  if (!force && dateIn(seoulTimeZone) === interestDay) return;
  resetInterest();
  const {signal} = interestRequest;
  interestSync = api("/api/session", {signal}).then(result => {
    if (!result?.response.ok || !result.data?.ok) return;
    if (result.data.csrf !== csrf || result.tag !== profileTag) {
      invalidateSession();
      return;
    }
    loadInterest(result.data.interest);
  }).catch(() => {
    // Leave receipts cleared so the next interaction can retry the lookup.
  }).finally(() => {
    if (!signal.aborted) {
      interestSync = undefined;
      renderInterest();
    }
  });
  renderInterest();
  return interestSync;
}

function broadcastProfileChange() {
  browserChannel?.postMessage("profile-invalidated");
}

byId("profile-edit").addEventListener("click", () => {
  if (!profile || saving || hasManagedLocationOrSolar(profile)) return;
  setDeleteConfirmation(false);
  clearReading();
  message(profileError, "");
  resetForm();
  editing = true;
  fields.display_name.value = profile.display_name || "";
  fields.birth_calendar.value = profile.birth_calendar || "solar";
  fields.birth_leap_month.checked = Boolean(profile.birth_leap_month);
  fields.birth_date.value = profile.birth_date_input || profile.birth_date;
  fields.birth_time.value = profile.birth_time || "";
  fields.unknown_time.checked = !profile.birth_time;
  fields.gender.value = profile.gender || "unknown";
  fields.timezone.value = profile.timezone || "Asia/Seoul";
  if (!fields.timezone.value) {
    fields.timezone.value = "custom";
    fields.custom_timezone.value = profile.timezone;
  }
  refreshFields();
  renderProfile();
  fields.display_name.focus();
});

byId("profile-cancel").addEventListener("click", () => {
  editing = false;
  resetForm();
  renderProfile();
  message(profileError, "");
  byId("profile-edit").focus();
});

form.addEventListener("change", refreshFields);
form.addEventListener("submit", event => {
  event.preventDefault();
  if (saving || !csrf || hasManagedLocationOrSolar(profile)) return;
  if (!fields.timezone.value || (fields.timezone.value === "custom" && !fields.custom_timezone.value.trim())) {
    message(profileError, "출생 시간대를 선택하거나 직접 입력해 주세요.");
    (fields.timezone.value ? fields.custom_timezone : fields.timezone).focus();
    return;
  }
  if (birthPreview.refresh()?.error) {
    message(profileError, "");
    fields.birth_date.focus();
    return;
  }
  if (!form.checkValidity()) {
    message(profileError, "생년월일은 YYYY-MM-DD 형식으로 입력하고, 출생시각과 시간대를 확인해 주세요.");
    form.querySelector(":invalid").focus();
    return;
  }
  const payload = {
    display_name: fields.display_name.value,
    birth_calendar: fields.birth_calendar.value,
    birth_leap_month: fields.birth_leap_month.checked,
    birth_date: fields.birth_date.value,
    birth_time: fields.unknown_time.checked ? "" : fields.birth_time.value,
    unknown_time: fields.unknown_time.checked,
    gender: fields.gender.value,
    timezone: fields.timezone.value === "custom" ? fields.custom_timezone.value : fields.timezone.value,
  };
  if (profile?.birth_time_precision === "shichen" && payload.birth_time === profile.birth_time) {
    payload.birth_time_precision = profile.birth_time_precision;
  }
  changeProfile("PUT", payload);
});

deleteButton.addEventListener("click", () => {
  setDeleteConfirmation(true);
  cancelDeleteButton.focus();
});

function cancelDelete() {
  setDeleteConfirmation(false);
  deleteButton.focus();
}

cancelDeleteButton.addEventListener("click", cancelDelete);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !deleteConfirm.hidden) {
    event.preventDefault();
    cancelDelete();
  }
});
byId("profile-delete-confirm-btn").addEventListener("click", () => {
  if (!deleteConfirm.hidden) changeProfile("DELETE");
});

async function changeProfile(method, payload) {
  if (saving || pendingMutation || !csrf) return;
  const {signal} = sessionRequest;
  const originalCsrf = csrf;
  saving = true;
  setDeleteConfirmation(false);
  if (method === "DELETE") clearReading();
  renderProfile();
  message(profileError, "");
  message(status, "");
  let result;
  try {
    pendingMutation = true;
    if (method === "DELETE") broadcastProfileChange();
    result = await api("/api/profile", {method, payload, signal: null});
  } catch {
    // A failed delivery can follow a successful write.
  } finally {
    pendingMutation = false;
  }
  const code = result?.response.status;
  const data = result?.data;
  if (code === 403 && data?.error === "csrf_invalid") {
    if (!signal.aborted) invalidateSession();
    return;
  }
  const rejected = (method === "PUT" && ((code === 400 && data?.error === "invalid_profile")
    || (code === 409 && data?.error === "profile_exists")))
    || (code === 403 && data?.error === "origin_invalid")
    || (code === 429 && ["busy", "rate_limited"].includes(data?.error));
  if (rejected) {
    if (!signal.aborted) {
      saving = false;
      renderProfile();
      message(profileError, data.text);
    }
    return;
  }
  broadcastProfileChange();
  if (signal.aborted && csrf !== originalCsrf) return;
  if (code === 401) {
    invalidateSession();
    return;
  }
  const confirmed = code === 200 && data?.ok === true
    && (method === "PUT" ? typeof data.profile?.birth_date === "string" : typeof data.text === "string");
  if (!confirmed || signal.aborted) {
    await loadSession(method);
    return;
  }
  if (method === "DELETE") {
    invalidateSession(data.text + " 새로 입력하려면 출생정보를 다시 불러와 주세요.");
    refresh.focus();
    return;
  }
  clearReading();
  profile = data.profile;
  profileTag = result.tag;
  editing = false;
  saving = false;
  resetForm();
  renderProfile();
}

function showResult(data) {
  if (lastReadingDate && data.date !== lastReadingDate) syncInterest(true);
  lastReadingDate = data.date;
  currentResult = data;
  byId("concern-meta").textContent = `${data.date} · ${data.concern.label} 고민`;
  byId("concern-first-line").textContent = data.first_line;
  byId("concern-basis-summary").textContent = data.basis.summary;
  for (const item of data.basis.items) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = item.label;
    value.textContent = item.value;
    row.append(term, value);
    basisList.append(row);
  }
  byId("concern-boundary-note").textContent = data.basis.boundary_note;
  byId("concern-avoid-action").textContent = data.avoid.action;
  byId("concern-avoid-reason").textContent = data.avoid.reason;
  byId("concern-disclaimer").textContent = data.disclaimer;
  message(byId("concern-safety-notice"), data.safety_notice);
  renderInterest();
  resultSection.hidden = false;
}

async function readConcern(concern) {
  if (!profile || editing || saving) return;
  clearReading();
  syncInterest();
  currentConcern = concern;
  for (const choice of choices) choice.setAttribute("aria-pressed", String(choice.dataset.concern === concern));
  readingRequest = new AbortController();
  const {signal} = readingRequest;
  loading.hidden = false;
  try {
    const result = await api("/api/readings/concern", {method: "POST", payload: {concern}, signal});
    if (!result) return;
    if (result.response.ok && result.data.ok && result.data.computed && result.data.kind === "concern_preview"
        && result.data.concern?.id === concern) {
      showResult(result.data);
    } else {
      message(readingError, result.data.text || "풀이를 불러오지 못했어요. 같은 고민을 다시 눌러 주세요.");
    }
  } catch {
    if (!signal.aborted) message(readingError, "풀이를 불러오지 못했어요. 같은 고민을 다시 눌러 주세요.");
  } finally {
    if (!signal.aborted) loading.hidden = true;
  }
}

for (const choice of choices) choice.addEventListener("click", () => readConcern(choice.dataset.concern));

function readingDateChanged() {
  if (!currentResult) return false;
  const today = dateIn(profile?.timezone || seoulTimeZone);
  return Boolean(today && today !== currentResult.date);
}

function refreshDates() {
  syncInterest();
  if (readingDateChanged()) readConcern(currentConcern);
}

interestButton.addEventListener("click", async () => {
  const reading = currentResult;
  if (!reading) return;
  if (readingDateChanged()) {
    await readConcern(currentConcern);
    if (!currentResult || currentResult.date !== reading.date || currentResult.concern.id !== reading.concern.id) return;
  }
  const activeReading = currentResult;
  await syncInterest();
  if (currentResult !== activeReading) return;
  const theme = activeReading.concern.interest_theme;
  if (interestThemes.has(theme) || pendingThemes.has(theme)) return;
  const {signal} = interestRequest;
  const startedOn = dateIn(seoulTimeZone);
  let failed = false;
  pendingThemes.add(theme);
  renderInterest();
  try {
    const result = await api("/api/events", {method: "POST", payload: {event: "premium_interest", view: theme}, signal});
    if (!result) return;
    if (dateIn(seoulTimeZone) !== startedOn) {
      syncInterest(true);
      return;
    }
    if (result.response.status === 202 && result.data.ok) interestThemes.add(theme);
    else failed = true;
  } catch {
    failed = true;
  } finally {
    if (!signal.aborted) {
      pendingThemes.delete(theme);
      if (currentResult?.concern.interest_theme === theme) {
        renderInterest();
        if (failed) message(interestStatus, "관심을 기록하지 못했어요. 잠시 후 다시 눌러 주세요.");
      }
    }
  }
});

if (typeof BroadcastChannel === "function") {
  browserChannel = new BroadcastChannel("harujido-browser-state");
  browserChannel.addEventListener("message", event => {
    if (event.data === "profile-invalidated") invalidateSession();
  });
}
refresh.addEventListener("click", () => loadSession(reconciliation));
function broadcastPendingMutation() {
  if (pendingMutation) broadcastProfileChange();
}
window.addEventListener("beforeunload", broadcastPendingMutation);
window.addEventListener("pagehide", () => {
  broadcastPendingMutation();
  pendingMutation = false;
  invalidateSession();
});
window.addEventListener("pageshow", event => {
  if (event.persisted) loadSession();
  else refreshDates();
});
window.addEventListener("focus", refreshDates);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshDates();
});
loadSession();
