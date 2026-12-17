"use strict";
// The server supplies the same public month boundaries to every visitor.
// Previewing a birthday never makes a request or writes to browser storage.
(() => {
  const {first, last, years} = JSON.parse(document.currentScript.dataset.months);
  const firstYear = Number(first.slice(0, 4));
  const isoDate = /^\d{4}-\d{2}-\d{2}$/;

  const koreanDay = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit"
  });
  function today() {
    const parts = Object.fromEntries(koreanDay.formatToParts(new Date()).map(p => [p.type, p.value]));
    return `${parts.year}-${parts.month}-${parts.day}`;
  }

  // A future date can become valid while the form is open. A suspended tab
  // may also miss the timer, so recheck when the reader comes back.
  const dayListeners = new Set();
  function onDayChange(listener) {
    dayListeners.add(listener);
    if (dayListeners.size > 1) return;
    let current = today(), timer;
    function checkDay() {
      const day = today();
      clearTimeout(timer);
      const nextMidnight = Date.parse(`${day}T00:00:00+09:00`) + 86400000;
      timer = setTimeout(checkDay, Math.max(1000, nextMidnight - Date.now()));
      if (day === current) return;
      current = day;
      for (const update of dayListeners) update();
    }
    window.addEventListener("focus", checkDay);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) checkDay(); });
    checkDay();
  }

  function korean(iso, leap = false) {
    const [year, month, day] = iso.split("-").map(Number);
    return `${year}년 ${leap ? "윤" : ""}${month}월 ${day}일`;
  }

  function label(profile) {
    if (!isoDate.test(profile?.birth_date)) return "";
    if (profile.birth_calendar !== "lunar") return `양력 ${korean(profile.birth_date)}`;
    // Saved profiles contain both dates. A one-time invite only has the entered date.
    const entered = profile.birth_date_input || profile.birth_date;
    const solar = profile.birth_date_input ? profile.birth_date : preview(entered, profile.birth_leap_month)?.solar;
    if (!isoDate.test(entered) || !solar) return "";
    return `음력 ${korean(entered, profile.birth_leap_month)}(양력 ${korean(solar)})`;
  }

  function preview(iso, leap, latest = today()) {
    if (!isoDate.test(iso)) return null;
    const [year, month, day] = iso.split("-").map(Number);
    if (iso < first || iso > last) {
      return {error: `한국 음력은 ${korean(first)}부터 ${korean(last)}까지 입력할 수 있어요.`};
    }
    if (month < 1 || month > 12 || day < 1 || day > 30) {
      return {error: "음력은 1~12월, 1~30일 사이로 입력해 주세요."};
    }
    const [leapMonth, starts] = years[year - firstYear];
    if (leap && leapMonth !== month) {
      return {error: `음력 ${year}년 ${month}월에는 윤달이 없어요. 윤달 선택을 해제해 주세요.`};
    }
    const index = month - 1 + Number(leap || (leapMonth > 0 && month > leapMonth));
    const lastDay = starts[index + 1] - starts[index];
    if (day > lastDay) {
      return {error: `음력 ${year}년 ${leap ? "윤" : ""}${month}월은 ${lastDay}일까지 있어요.`};
    }
    // UTC calendar arithmetic avoids changing the day in the browser's time zone.
    const solar = new Date(Date.UTC(year, 0, starts[index] + day - 1)).toISOString().slice(0, 10);
    if (solar > latest) {
      return {error: "양력으로 바꾸면 미래 날짜예요. 생년월일을 확인해 주세요."};
    }
    return {solar, note: `양력 ${korean(solar)}로 계산해요`};
  }

  function solarError(iso) {
    if (!isoDate.test(iso)) return "";
    if (iso < "1900-01-01" || iso > "2100-12-31") return "양력은 1900년부터 2100년까지 입력할 수 있어요.";
    const [year, month, day] = iso.split("-").map(Number);
    if (new Date(Date.UTC(year, month - 1, day)).toISOString().slice(0, 10) !== iso) {
      return "양력 달력에 있는 날짜인지 확인해 주세요.";
    }
    return iso > today() ? "미래 날짜는 입력할 수 없어요." : "";
  }

  function attach({calendar, leap, date, anchor = date, parse = value => value,
                   noteClass = "field-note", errorClass = "error", afterDayChange}) {
    const note = document.createElement("p");
    note.id = `${date.id || "birth-date"}-preview`;
    note.setAttribute("role", "status");
    note.hidden = true;
    anchor.insertAdjacentElement("afterend", note);
    date.setAttribute("aria-describedby", [date.getAttribute("aria-describedby"), note.id].filter(Boolean).join(" "));

    function refresh() {
      const lunar = calendar.value === "lunar";
      leap.closest("label").hidden = leap.disabled = !lunar;
      if (!lunar) leap.checked = false;
      if (date.type === "date") date.max = today();
      const iso = parse(date.value.trim());
      const result = lunar ? preview(iso, leap.checked) : {error: solarError(iso)};
      note.className = result?.error ? errorClass : noteClass;
      note.textContent = result?.error || result?.note || "";
      note.hidden = !note.textContent;
      date.setCustomValidity(result?.error || "");
      if (result?.error) date.setAttribute("aria-invalid", "true");
      else date.removeAttribute("aria-invalid");
      return result;
    }
    date.addEventListener("input", refresh);
    leap.addEventListener("change", refresh);
    onDayChange(() => { refresh(); afterDayChange?.(); });
    return {refresh};
  }

  window.HarujidoBirthCalendar = Object.freeze({attach, preview, label, solarError, onDayChange});
})();
