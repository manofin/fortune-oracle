"use strict";
const $ = id => document.getElementById(id);
const form = $("invite-form"), statusLine = $("invite-status"), result = $("invite-result");
const invalidMessage = "만료되었거나 취소된 초대 링크예요.";
const handoffKey = "harujido.invite_handoff.v1";
let request = null;
let recipientBirth = null;

function clearHandoff() {
  try { sessionStorage.removeItem(handoffKey); } catch (_) { /* storage can be disabled */ }
}
clearHandoff();

const calendarPreview = HarujidoBirthCalendar.attach({
  calendar: $("invite-calendar"), leap: $("invite-leap"), date: $("invite-date")});
function syncCalendar() {
  const lunar = $("invite-calendar").value === "lunar", date = $("invite-date");
  // A Korean lunar month can include February 30, which a Gregorian date input rejects.
  date.type = lunar ? "text" : "date";
  date.pattern = "[0-9]{4}-[0-9]{2}-[0-9]{2}";
  date.placeholder = "YYYY-MM-DD";
  date.maxLength = 10;
  calendarPreview.refresh();
}
function syncTime() {
  $("invite-time").disabled = $("invite-unknown-time").checked;
  if ($("invite-time").disabled) $("invite-time").value = "";
}
function resetForm() {
  form.reset(); syncCalendar(); syncTime();
}
function clearPage() {
  request?.abort(); request = null;
  recipientBirth = null;
  $("invite-handoff").hidden = true;
  resetForm();
  form.hidden = result.hidden = $("invite-intro").hidden = true;
  $("invite-start").hidden = $("invite-retry").hidden = true;
  $("invite-title").textContent = "두 사람의 궁합";
  $("invite-birth-label").textContent = $("invite-text").textContent = statusLine.textContent = "";
}
function invalidInvite() {
  clearPage(); statusLine.textContent = invalidMessage;
  $("invite-start").hidden = false;
}
async function checkInvite(partner = null) {
  const token = location.hash.slice(1);
  if (!/^[A-Za-z0-9_-]{32}$/.test(token)) { invalidInvite(); return; }
  request?.abort();
  const controller = new AbortController();
  request = controller;
  const timer = setTimeout(() => controller.abort(), 15000);
  statusLine.textContent = partner ? "궁합을 계산하고 있어요…" : "초대 링크를 확인하고 있어요…";
  $("invite-fields").disabled = true;
  $("invite-retry").hidden = true;
  try {
    const response = await fetch(partner ? "/api/compat/invite/read" : "/api/compat/invite/preview", {
      method:"POST", credentials:"omit", cache:"no-store", redirect:"error", signal:controller.signal,
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(partner ? {token, partner} : {token}),
    });
    if (request !== controller) return;
    if ([404, 410].includes(response.status)) { invalidInvite(); return; }
    const data = await response.json();
    if (request !== controller) return;
    if (!response.ok || !data.ok || (partner && !data.computed)) {
      statusLine.textContent = data.text || "요청을 처리하지 못했어요. 다시 시도해 주세요.";
      $("invite-retry").hidden = !!partner;
      return;
    }
    statusLine.textContent = "";
    if (partner) {
      resetForm(); form.hidden = $("invite-intro").hidden = true;
      $("invite-birth-label").textContent = HarujidoBirthCalendar.label(partner);
      $("invite-text").textContent = data.text;
      recipientBirth = {...partner, birth_time:partner.birth_time || null};
      result.hidden = $("invite-handoff").hidden = $("invite-start").hidden = false;
      $("invite-result-title").focus();
    } else {
      const label = data.label === "초대한 분" ? data.label : data.label + "님";
      $("invite-title").textContent = label + "과의 궁합 보기";
      form.hidden = $("invite-intro").hidden = !result.hidden;
    }
  } catch (_) {
    if (request !== controller) return;
    statusLine.textContent = "서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.";
    $("invite-retry").hidden = !!partner;
  } finally {
    clearTimeout(timer);
    if (request === controller) { request = null; $("invite-fields").disabled = false; }
  }
}
form.addEventListener("submit", event => {
  event.preventDefault();
  if (request || form.hidden) return;
  checkInvite({
    birth_date:$("invite-date").value, birth_time:$("invite-time").value, timezone:$("invite-zone").value,
    birth_calendar:$("invite-calendar").value, birth_leap_month:$("invite-leap").checked,
  });
});
$("invite-calendar").addEventListener("change", syncCalendar);
$("invite-unknown-time").addEventListener("change", syncTime);
$("invite-retry").addEventListener("click", () => checkInvite());
$("invite-convert").addEventListener("click", event => {
  if (!recipientBirth || result.hidden || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  try {
    sessionStorage.setItem(handoffKey, JSON.stringify({
      v:1, source:"invite_recipient", created:Date.now(), birth:recipientBirth,
    }));
  } catch (_) {
    return; // The link still opens the regular entry form.
  }
  event.preventDefault();
  location.assign("/");
});
addEventListener("hashchange", () => { clearPage(); checkInvite(); });
addEventListener("pagehide", clearPage);
addEventListener("pageshow", event => {
  if (event.persisted) { clearHandoff(); clearPage(); checkInvite(); }
  else if (performance.getEntriesByType("navigation")[0]?.type === "back_forward") resetForm();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !request && (!form.hidden || !result.hidden)) checkInvite();
});
clearPage();
checkInvite();
