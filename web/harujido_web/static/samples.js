"use strict";
(() => {
  const YEAR_REPORT = "new_year_2027_v1";
  // Never construct a shared link or message from the page URL or personal results.
  const YEAR_SHARE = Object.freeze({
    title: "2027년, 무엇에 집중하면 좋을까?",
    text: "2027년 내 흐름을 미리 보는 하루지도",
    url: "https://harujido.kr/2027?ref=share"
  });
  const PRODUCTS = ["precise_topic_v1", "single_question_v1", YEAR_REPORT];
  const TIMEOUT_MS = 8000;
  const dayKey = () => new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit"
  }).format(new Date());

  function init() {
    const form = document.getElementById("feedback-form");
    const feedback = form && {
      form, limit: Number(form.dataset.limit),
      toggle: document.querySelector("[data-feedback-toggle]"),
      input: document.getElementById("feedback-text"),
      count: document.getElementById("feedback-count"),
      error: document.getElementById("feedback-error"),
      submit: form.querySelector("button")
    };
    const products = PRODUCTS.map(id => ({
      id,
      open: document.querySelector(`[data-sample-open="${id}"]`),
      interest: document.querySelector(`[data-sample-interest="${id}"]`),
      adult: document.querySelector(`[data-sample-adult="${id}"]`),
      status: document.querySelector(`[data-sample-status="${id}"]`),
      report: document.getElementById(`sp-report-${id}`),
      close: document.querySelector(`[data-sample-close="${id}"]`),
      title: document.getElementById(`sp-title-${id}`)?.textContent || "리포트",
      feedback: id === YEAR_REPORT ? feedback : null,
      viewed: false, choice: null, request: null, retry: false, nativeToggle: false
    })).filter(p => p.open && p.interest && p.adult && p.status && p.report);
    const keywordForm = document.getElementById("keyword-form");
    let resetKeyword, keywordRequest;
    const shareButton = document.getElementById("year-share");
    const shareStatus = document.getElementById("year-share-status");
    const shareLink = document.getElementById("year-share-link");
    const params = new URLSearchParams(location.search);
    const refs = params.getAll("ref");
    let shareEntry = shareButton && refs.length === 1 && refs[0] === "share";
    let shareAttempt = null;
    const markers = params.getAll("c");
    let channel = markers.length === 1 && keywordForm?.dataset.channels.split(" ").includes(markers[0])
      ? markers[0] : null;
    if (keywordForm && location.search) history.replaceState(history.state, "", location.pathname + location.hash);
    const deleteButton = document.getElementById("sp-delete-button");
    const dialog = document.getElementById("sp-delete-dialog");
    const confirm = document.getElementById("sp-delete-confirm");
    const cancel = document.getElementById("sp-delete-cancel");
    const deleteStatus = document.getElementById("sp-delete-status");
    let csrf = "", generation = 0, day = dayKey(), deleting = false, deletionComplete = false;
    // A session GET may set a cookie. Always drain it before replacing a session
    // or deleting one; merely ignoring its JSON would not prevent a cookie race.
    let sessionFlight = null, browserStateChannel = null;
    // Today's receipts from the latest session response. Memory only.
    let interest = null, submitted = null;

    function connectBrowserState() {
      if (browserStateChannel || !window.BroadcastChannel) return;
      try {
        browserStateChannel = new BroadcastChannel("harujido-browser-state");
        browserStateChannel.onmessage = event => {
          if (event.data === "profile-invalidated") {
            invalidate("다른 탭에서 정보가 바뀌었어요. 샘플 다시 읽기로 이용 기록을 확인해 주세요.");
          } else if (event.data === "year-choice-changed") {
            const p = products.find(item => item.feedback);
            if (!p || p.choice || deleting || refreshDay()) return;
            if (p.request) p.request.choiceChanged = true;
            else if (p.viewed) requireChoiceRefresh(p);
          }
        };
      } catch (_) { /* Restored pages also invalidate below when channels are blocked. */ }
    }
    function notifyBrowserState(signal = "profile-invalidated") {
      // A fixed, transient signal carries no identity, personal data or URL.
      try { browserStateChannel?.postMessage(signal); } catch (_) { /* optional coordination */ }
    }
    function requireChoiceRefresh(p) {
      // The signal carries neither the choice nor any draft. Confirm via the
      // normal explicit preview flow without creating a session in the background.
      p.viewed = false;
      p.retry = true;
      p.adult.checked = p.feedback.toggle.checked = false;
      message(p, "다른 탭에서 오늘의 선택을 마쳤어요. 샘플 다시 읽기로 확인해 주세요.");
      render();
    }

    const isOpen = p => p.report.tagName === "DETAILS" ? p.report.open : !p.report.hidden;
    function setOpen(p, value) {
      if (p.report.tagName === "DETAILS") p.report.open = value;
      else p.report.hidden = !value;
      p.open.setAttribute("aria-expanded", String(value));
    }
    function message(p, text) { p.status.textContent = text; }
    function clearFeedback(p) {
      if (!p.feedback) return;
      const f = p.feedback;
      f.toggle.checked = p.choice === "feedback";
      f.input.value = "";
      f.input.removeAttribute("aria-invalid");
      f.error.textContent = "";
    }
    function updateFeedback(p) {
      const f = p.feedback;
      // HTML maxlength counts UTF-16 units. Match Python's code point count instead.
      const length = Array.from(f.input.value).length;
      const over = length > f.limit;
      f.count.textContent = `${length} / ${f.limit}자`;
      f.count.dataset.over = String(over);
      // Match feedback.parse: marks may accompany text, but fillers alone are empty.
      const visible = /[\p{L}\p{N}\p{P}\p{S}]/u.test(f.input.value.replace(/[\u115f\u1160\u3164\uffa0\u2800]/gu, ""));
      f.submit.disabled = f.form.hidden || f.input.disabled || over || !visible;
      return over;
    }
    function render() {
      products.forEach(p => {
        const busy = Boolean(p.request);
        p.open.disabled = deleting || busy;
        p.open.setAttribute("aria-controls", p.report.id);
        p.open.setAttribute("aria-expanded", String(isOpen(p)));
        p.open.setAttribute("aria-busy", String(busy && p.request.kind === "view"));
        const action = p.open.querySelector("[data-open-label]") || p.open;
        const label = p.id === YEAR_REPORT ? "실제 PDF 3쪽 미리보기" : "샘플 읽기";
        action.textContent = busy && p.request.kind === "view" ? "샘플 확인 중…"
          : p.retry ? "샘플 다시 읽기" : isOpen(p) && p.viewed ? "샘플 닫기" : label;
        p.open.setAttribute("aria-label", `${p.title} · ${action.textContent}`);
        // A failed session refresh must hide the draft without losing the acknowledged view.
        const viewReady = p.viewed && !p.retry && p.request?.kind !== "view";
        const locked = deleting || busy || !isOpen(p) || !viewReady || Boolean(p.choice);
        const editing = p.feedback?.toggle.checked;
        p.adult.disabled = deleting || busy || editing;
        p.interest.disabled = locked || !p.adult.checked || editing;
        p.interest.setAttribute("aria-busy", String(busy && p.request.kind === "interest"));
        p.interest.dataset.confirmed = String(p.choice === "interest");
        p.interest.textContent = busy && p.request.kind === "interest" ? "관심 기록 중…"
          : p.choice === "interest" ? "관심을 기록했어요" : p.id === YEAR_REPORT ? "이 가격이면 관심 있어요" : "이런 풀이에 관심 있어요";
        p.interest.setAttribute("aria-label", `${p.title} · ${p.interest.textContent}`);
        if (p.feedback) {
          const f = p.feedback;
          f.toggle.disabled = locked;
          f.form.hidden = !editing || !viewReady || Boolean(p.choice) || !isOpen(p);
          f.input.disabled = locked;
          f.submit.setAttribute("aria-busy", String(p.request?.kind === "feedback"));
          f.submit.textContent = p.request?.kind === "feedback" ? "보내는 중…" : "보내기";
          updateFeedback(p);
        }
      });
      if (keywordForm) {
        document.getElementById("keyword-submit").disabled = deleting || Boolean(keywordRequest)
          || document.getElementById("keyword-date").validity.customError;
      }
      if (shareButton) {
        const sharing = Boolean(shareAttempt);
        shareButton.disabled = deleting || sharing;
        shareButton.setAttribute("aria-busy", String(sharing));
      }
      if (deleteButton) deleteButton.disabled = deleting;
      if (confirm) { confirm.disabled = deleting || deletionComplete; confirm.textContent = deleting ? "삭제 확인 중…" : "삭제하기"; }
      if (cancel) cancel.disabled = deleting;
      if (dialog) dialog.setAttribute("aria-busy", String(deleting));
    }
    function invalidate(text, {forgetSession = true, keepShare = false} = {}) {
      ++generation;
      interest = submitted = null;
      if (shareButton && !keepShare) {
        shareAttempt = null;
        shareStatus.textContent = "";
        shareLink.hidden = true;
      }
      if (forgetSession) {
        csrf = "";
        shareEntry = false;
        resetKeyword?.(true);
      } else if (keywordRequest) {
        // A day change invalidates the request too. Allow retry with the same input.
        resetKeyword(false);
      }
      products.forEach(p => {
        p.request?.controller.abort();
        p.request = null;
        p.nativeToggle = false;
        p.viewed = false; p.choice = null; p.adult.checked = false;
        clearFeedback(p);
        p.retry = isOpen(p);
        message(p, text);
      });
      render();
    }
    function refreshDay() {
      const next = dayKey();
      if (next === day) return false;
      day = next;
      invalidate("한국 날짜가 바뀌었어요. 샘플을 다시 읽고 관심을 표시해 주세요.", {forgetSession: false});
      return true;
    }

    // The deadline covers headers AND JSON consumption. No server text, profile,
    // identifiers, or arbitrary response fields are rendered or persisted.
    async function requestJSON(path, options = {}, parentSignal = null) {
      const controller = new AbortController();
      let timer;
      let onAbort;
      const cancelled = new Promise((_, reject) => {
        onAbort = () => { controller.abort(); reject(new Error("cancelled")); };
        if (parentSignal?.aborted) onAbort();
        else parentSignal?.addEventListener("abort", onAbort, {once: true});
        timer = setTimeout(() => { controller.abort(); reject(new Error("timeout")); }, TIMEOUT_MS);
      });
      const operation = (async () => {
        // A delayed Set-Cookie must not replace another tab's session or undo deletion.
        // Keep the timeout active while waiting, and skip requests invalidated in line.
        const mine = generation;
        const send = () => {
          if (mine !== generation) throw new Error("stale");
          return fetch(path, {credentials: "same-origin", cache: "no-store",
            ...options, signal: controller.signal});
        };
        const cookieWrite = path === "/api/session" || (path === "/api/profile" && options.method === "DELETE");
        const response = cookieWrite && navigator.locks?.request
          ? await navigator.locks.request("harujido-session", {signal: controller.signal}, send) : await send();
        // Revocation must invalidate the UI even if the error body is malformed.
        if (response.status === 401 || response.status === 403) return {status: response.status, data: null};
        let data = null;
        try { data = await response.json(); } catch (_) { /* unconfirmed acknowledgement */ }
        return {status: response.status, data};
      })();
      try { return await Promise.race([operation, cancelled]); }
      finally {
        clearTimeout(timer);
        parentSignal?.removeEventListener("abort", onAbort);
      }
    }
    function startSession(metricsOnly = false) {
      const flight = {generation, metricsOnly, promise: null};
      flight.promise = (async () => {
        const {status, data} = await requestJSON("/api/session", metricsOnly
          ? {headers: {"X-Harujido-Session": "metrics"}} : {});
        if (status !== 200 || data?.ok !== true || typeof data.csrf !== "string" || !/^[a-f0-9]{64}$/.test(data.csrf)) {
          throw new Error("session_unconfirmed");
        }
        if (!metricsOnly && generation === flight.generation) {
          interest = data.interest;
          submitted = data.feedback;
        }
        return data.csrf;
      })();
      sessionFlight = flight;
      // Attach both handlers so failed, abandoned flights cannot reject unhandled.
      flight.promise.then(() => { if (sessionFlight === flight) sessionFlight = null; },
        () => { if (sessionFlight === flight) sessionFlight = null; });
      return flight;
    }
    function sessionChanged() {
      // The fixed public link and its copy fallback are independent of the old profile.
      invalidate("세션이 바뀌었어요. 샘플 다시 읽기로 확인해 주세요.", {keepShare: true});
    }
    function sendMetric(token, event, view) {
      const mine = generation;
      void requestJSON("/api/events", {
        method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": token},
        body: JSON.stringify({event, view}), keepalive: true
      }).then(({status}) => {
        if ((status === 401 || status === 403) && mine === generation && csrf === token) sessionChanged();
      }).catch(() => {});
    }
    async function ensureSession(mine, refreshChoices = false) {
      if (csrf && !refreshChoices) return csrf;
      let flight = sessionFlight || startSession();
      // Drain a cookie-setting GET first. Its failure must not block an explicit action.
      if (flight.generation !== mine || flight.metricsOnly) {
        try { await flight.promise; } catch (_) { /* Retry with the normal bootstrap. */ }
        if (mine !== generation || deleting) throw new Error("stale");
        flight = sessionFlight || startSession();
      }
      const token = await flight.promise;
      if (mine !== generation || deleting) throw new Error("stale");
      // Without BroadcastChannel, reopening the sample may be the first sign of deletion.
      if (csrf && token !== csrf) {
        sessionChanged();
        throw new Error("stale");
      }
      csrf = token;
      recordShareEntry();
      if (channel) {
        sendMetric(token, "channel_visit", channel);
        channel = null;
      }
      return token;
    }
    async function measureShare(event) {
      const mine = generation;
      try {
        const token = csrf || await (sessionFlight || startSession(true)).promise;
        if (mine === generation && !deleting) sendMetric(token, event, YEAR_REPORT);
      } catch (_) { /* Sharing works even when session bootstrap fails. */ }
    }
    function recordShareEntry() {
      if (!shareEntry || document.hidden || deleting) return;
      // Without cross-tab coordination, wait for a deliberate session bootstrap.
      if (!csrf && !navigator.locks?.request) return;
      shareEntry = false;
      void measureShare("shared_link_visit");
    }
    if (shareButton) {
      shareButton.hidden = false;
      shareLink.value = YEAR_SHARE.url;
      shareLink.addEventListener("focus", () => shareLink.select());
      shareButton.addEventListener("click", async () => {
        if (deleting || shareAttempt) return;
        const attempt = {};
        shareAttempt = attempt;
        shareLink.hidden = true;
        shareStatus.textContent = "";
        render();
        // Keep the user gesture for the native API. Never await analytics first.
        void measureShare("share_requested");
        try {
          try {
            if (typeof navigator.share === "function" &&
                (typeof navigator.canShare !== "function" || navigator.canShare(YEAR_SHARE))) {
              await navigator.share(YEAR_SHARE);
              if (shareAttempt === attempt) shareStatus.textContent = "공유 화면에 링크를 전달했어요.";
              return;
            }
          } catch (error) {
            if (shareAttempt !== attempt) return;
            if (error?.name === "AbortError") {
              shareStatus.textContent = "공유를 취소했어요.";
              return;
            }
            if (error?.name !== "NotSupportedError") throw error;
          }
          await navigator.clipboard.writeText(YEAR_SHARE.url);
          if (shareAttempt === attempt) shareStatus.textContent = "링크를 복사했어요";
        } catch (_) {
          if (shareAttempt !== attempt) return;
          shareStatus.textContent = "아래 링크를 직접 복사해 주세요.";
          shareLink.hidden = false;
          shareLink.focus();
        } finally {
          if (shareAttempt === attempt) {
            shareAttempt = null;
            render();
          }
        }
      });
    }
    if (keywordForm) {
      // The form shares the sample controller's CSRF bootstrap and deletion barrier.
      // No saved profile is required, read into the form, or changed.
      const input = document.getElementById("keyword-date");
      const result = document.getElementById("keyword-result");
      const keywordValue = document.getElementById("keyword-value");
      const error = document.getElementById("keyword-error");
      const submit = document.getElementById("keyword-submit");
      const calendar = document.getElementById("keyword-calendar");
      const leap = document.getElementById("keyword-leap");
      function renderKeyword(text) {
        keywordValue.textContent = "";
        const match = /^([\u3400-\u9FFF\uF900-\uFAFF])\s+(.+)$/.exec(text.trim());
        if (!match) {
          keywordValue.textContent = text;
          return;
        }
        const [, hanja, meaning] = match;
        const label = document.createElement("span");
        label.className = "keyword-meaning";
        label.textContent = meaning;
        const open = document.createElement("span");
        open.className = "sr-only";
        open.textContent = "(";
        const glyph = document.createElement("span");
        glyph.className = "keyword-hanja";
        glyph.lang = "ko";
        glyph.textContent = hanja;
        const close = document.createElement("span");
        close.className = "sr-only";
        close.textContent = ")";
        keywordValue.append(label, open, glyph, close);
      }
      const parseDate = value => {
        const match = /^(\d{4})(-?)(\d{2})\2(\d{2})$/.exec(value);
        return match && `${match[1]}-${match[3]}-${match[4]}`;
      };
      const keywordPreview = HarujidoBirthCalendar.attach({
        calendar, leap, date: input, anchor: keywordForm.querySelector(".date-controls"), parse: parseDate,
        noteClass: "birth-preview", errorClass: "birth-preview-error", afterDayChange: render});
      const yearGlossary = window.HarujidoGlossary?.createScope() || null;
      const previewRoot = document.getElementById("sp-report-new_year_2027_v1");
      function decorateYearPreview() {
        if (!yearGlossary || !previewRoot) return;
        for (const sheet of previewRoot.querySelectorAll(".sheet")) yearGlossary.decorateElement(sheet, 40);
      }
      resetKeyword = clearInput => {
        keywordRequest?.abort();
        keywordRequest = null;
        yearGlossary?.releaseContainer(result);
        if (clearInput) {
          input.value = "";
          calendar.value = "solar";
          syncCalendar();
        }
        if (!input.validity.customError) input.removeAttribute("aria-invalid");
        error.textContent = "";
        result.hidden = true;
        document.getElementById("keyword-birth").textContent = "";
        keywordValue.textContent = "";
        document.getElementById("keyword-question").textContent = "";
        document.getElementById("keyword-basis").textContent = "";
        result.querySelector("details").open = false;
        submit.textContent = "무료 키워드 보기";
        keywordForm.setAttribute("aria-busy", "false");
        decorateYearPreview();
      };
      function syncCalendar() {
        const lunar = calendar.value === "lunar";
        input.placeholder = lunar ? "예) 19870823" : "예) 19920308";
        keywordPreview.refresh();
      }
      input.addEventListener("input", () => { resetKeyword(false); render(); });
      for (const control of [calendar, leap]) {
        control.addEventListener("change", () => { if (control === calendar) syncCalendar(); resetKeyword(false); render(); });
      }
      syncCalendar();
      decorateYearPreview();
      keywordForm.addEventListener("submit", async event => {
        event.preventDefault();
        if (deleting || keywordRequest) return;
        resetKeyword(false);
        const date = parseDate(input.value.trim());
        const lunar = calendar.value === "lunar";
        const invalid = reason => {
          error.textContent = reason || (lunar
            ? "음력 생년월일을 확인해 주세요. 예를 들어 음력 1987년 8월 23일은 19870823으로 입력해요."
            : "양력 생년월일을 확인해 주세요. 예를 들어 1992년 3월 8일은 19920308로 입력해요.");
          input.setAttribute("aria-invalid", "true");
          input.focus();
        };
        if (!date) { invalid(); return; }
        const preview = keywordPreview.refresh();
        if (preview?.error) { input.focus(); render(); return; }
        const payload = lunar ? {birth_date: date, birth_calendar: "lunar", birth_leap_month: leap.checked}
          : {birth_date: date};
        const birthLabel = HarujidoBirthCalendar.label(payload);
        const mine = generation, attempt = new AbortController();
        keywordRequest = attempt;
        const current = () => keywordRequest === attempt && generation === mine && !deleting;
        submit.textContent = "계산 중…";
        keywordForm.setAttribute("aria-busy", "true");
        render();
        try {
          const token = await ensureSession(mine);
          if (!current()) return;
          const {status, data} = await requestJSON("/api/2027/keyword", {
            method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": token},
            body: JSON.stringify(payload)
          }, attempt.signal);
          if (!current()) return;
          if (status === 400) { invalid(lunar && typeof data?.text === "string" ? data.text : ""); return; }
          if (status === 401 || status === 403) {
            sessionChanged();
            error.textContent = "세션이 바뀌었어요. 생년월일을 다시 입력해 주세요.";
            return;
          }
          if (status !== 200 || data?.ok !== true || data.computed !== true ||
              ![data.keyword, data.question, data.basis].every(item => typeof item === "string" && item.trim())) {
            throw new Error("unavailable");
          }
          document.getElementById("keyword-birth").textContent = `${birthLabel} 기준`;
          renderKeyword(data.keyword);
          document.getElementById("keyword-question").textContent = data.question;
          document.getElementById("keyword-basis").textContent = data.basis;
          yearGlossary?.decorateElement(result, 10);
          result.hidden = false;
          result.focus();
        } catch (_) {
          if (current()) error.textContent = "키워드를 계산하지 못했어요. 잠시 후 다시 눌러 주세요.";
        } finally {
          if (current()) {
            keywordRequest = null;
            submit.textContent = "무료 키워드 보기";
            keywordForm.setAttribute("aria-busy", "false");
            render();
          }
        }
      });
    }

    function confirmView(p, requestDay) {
      p.viewed = true;
      if (interest?.day === requestDay && Array.isArray(interest.product_sample_interest)
          && interest.product_sample_interest.includes(p.id)) {
        p.choice = "interest";
        message(p, "오늘 이미 관심을 남겼어요. 결제나 알림 신청은 진행되지 않아요.");
      } else if (p.feedback && submitted?.day === requestDay && Array.isArray(submitted.campaigns)
                 && submitted.campaigns.includes(p.id)) {
        p.choice = "feedback";
        message(p, "의견 고마워요");
      } else {
        message(p, p.feedback ? "샘플 조회를 기록했어요. 의견은 성인 확인 없이 보낼 수 있어요."
          : "샘플 조회를 기록했어요. 성인 확인 후 관심을 표시할 수 있어요.");
      }
      if (p.choice) clearFeedback(p);
    }

    async function record(p, kind) {
      if (deleting || p.request) return;
      refreshDay();
      if (kind !== "view" && (!p.viewed || p.retry || !isOpen(p) || p.choice)) return;
      if (kind === "interest" && (!p.adult.checked || p.feedback?.toggle.checked)) return;
      const reopening = kind === "view" && p.viewed;
      if (reopening && p.id !== YEAR_REPORT) { render(); return; }
      const sending = kind === "feedback";
      if (sending) {
        if (!p.feedback?.toggle.checked) return;
        updateFeedback(p);
        if (p.feedback.submit.disabled) return;
        p.feedback.error.textContent = "";
        p.feedback.input.removeAttribute("aria-invalid");
      }
      const mine = generation, requestDay = day;
      const request = {kind, controller: new AbortController()};
      p.request = request;
      p.retry = false;
      message(p, kind === "view" ? "샘플을 열었어요. 조회 기록을 확인하고 있어요…"
        : sending ? "의견을 보내고 있어요…" : "관심을 기록하고 있어요…");
      render();
      const current = () => generation === mine && !deleting && p.request === request;
      try {
        // A sibling tab can submit after the shared landing or keyword calculation.
        const token = await ensureSession(mine, kind === "view" && p.id === YEAR_REPORT);
        if (!current()) return;
        if (reopening) {
          // The view was already acknowledged. Refresh choices without a second event.
          if (requestDay !== dayKey()) refreshDay();
          else confirmView(p, requestDay);
          return;
        }
        const payload = sending ? {campaign: p.id, text: p.feedback.input.value}
          : {event: kind === "view" ? "product_sample_viewed" : "product_sample_interest", view: p.id};
        const {status, data} = await requestJSON(sending ? "/api/feedback" : "/api/events", {
          method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": token},
          body: JSON.stringify(payload)
        }, request.controller.signal);
        if (!current()) return;
        if (status === 401 || status === 403) {
          invalidate("이용 세션을 다시 확인해야 해요. 샘플 다시 읽기를 눌러 주세요.");
          return;
        }
        if (requestDay !== dayKey()) { refreshDay(); return; }
        if (status === 409 && data?.error === "sample_not_viewed") {
          p.viewed = false; p.choice = null; p.retry = true;
          message(p, "조회 기록을 다시 확인해야 해요. 샘플 다시 읽기를 눌러 주세요.");
          return;
        }
        // Another tab or a lost acknowledgement may have settled today's choice.
        if (status === 409 && p.feedback && data?.error === "feedback_already_submitted") {
          p.choice = "feedback";
          message(p, "오늘 이미 의견을 보냈어요.");
        } else if (sending && status === 409 && data?.error === "interest_already_recorded") {
          p.choice = "interest";
          message(p, "오늘 이미 이 가격에 관심을 표시해서 의견을 보낼 수 없어요.");
        } else if (sending && (status === 400 || status === 429)) {
          message(p, "");
          p.feedback.error.textContent = status === 429
            ? "요청이 많아요. 잠시 후 다시 보내 주세요."
            : data?.error === "contact_in_feedback"
              ? "이메일이나 전화번호가 있으면 보낼 수 없어요. 지우고 다시 보내 주세요." : "입력한 내용을 확인해 주세요.";
          if (status === 400) p.feedback.input.setAttribute("aria-invalid", "true");
        } else if (status !== (sending ? 201 : 202) || data?.ok !== true) {
          throw new Error("unconfirmed");
        } else if (kind === "view") {
          confirmView(p, requestDay);
          return;
        } else {
          p.choice = kind;
          message(p, sending ? "의견 고마워요" : "관심을 기록했어요. 결제나 알림 신청은 진행되지 않아요.");
          if (p.feedback) notifyBrowserState("year-choice-changed");
        }
        if (p.choice) clearFeedback(p);
      } catch (_) {
        if (!current()) return;
        if (kind === "view") {
          p.retry = true;
          message(p, "조회 기록을 확인하지 못했어요. 본문은 읽을 수 있어요. 샘플 다시 읽기로 재시도해 주세요.");
        } else if (sending) {
          message(p, "");
          p.feedback.error.textContent = "의견이 전달됐는지 확인하지 못했어요. 잠시 후 다시 보내 주세요.";
        } else {
          message(p, "관심이 기록됐는지 확인하지 못했어요. 잠시 후 다시 눌러 주세요.");
        }
      } finally {
        if (p.request === request) {
          p.request = null;
          if (request.choiceChanged && p.viewed && !p.choice) requireChoiceRefresh(p);
          else render();
          if (sending && isOpen(p)) {
            if (p.choice) p.status.focus();
            else if (p.feedback.input.hasAttribute("aria-invalid")) p.feedback.input.focus();
          }
        }
      }
    }

    products.forEach(p => {
      p.open.hidden = false;
      if (p.id === YEAR_REPORT) document.body.classList.add("reader-ready");
      p.status.setAttribute("role", "status");
      p.status.setAttribute("aria-live", "polite");
      p.open.addEventListener("click", () => {
        if (deleting || p.request) return;
        refreshDay();
        if (isOpen(p) && p.viewed && !p.retry) { setOpen(p, false); render(); return; }
        setOpen(p, true);
        // Expanding a desktop card can move the whole report below the fold.
        // Move focus before the opener becomes disabled during acknowledgement.
        const summary = p.report.querySelector("summary");
        if (summary) {
          summary.focus({preventScroll: true});
          summary.scrollIntoView({block: "start", behavior: "auto"});
        }
        void record(p, "view");
      });
      if (p.close) {
        p.close.hidden = false;
        p.close.addEventListener("click", () => {
          setOpen(p, false);
          render();
          // An acknowledgement may still be pending; the native summary remains
          // usable in that case and avoids focusing a disabled opener.
          const target = p.open.disabled ? p.report.querySelector("summary") : p.open;
          target?.focus({preventScroll: true});
          target?.scrollIntoView({block: "nearest", behavior: "auto"});
        });
      }
      p.interest.addEventListener("click", () => { void record(p, "interest"); });
      p.adult.addEventListener("change", () => { refreshDay(); render(); });
      if (p.feedback) {
        const f = p.feedback;
        f.toggle.addEventListener("change", () => { refreshDay(); render(); });
        f.input.addEventListener("input", () => {
          const over = updateFeedback(p);
          f.error.textContent = over ? `의견은 ${f.limit}자 이내로 입력해 주세요.` : "";
          if (over) f.input.setAttribute("aria-invalid", "true");
          else f.input.removeAttribute("aria-invalid");
        });
        f.form.addEventListener("submit", event => {
          event.preventDefault();
          void record(p, "feedback");
        });
      }
      // Native summary keyboard/click activation also counts as an explicit open.
      // Gate on the activation, since initial markup and bfcache can dispatch
      // toggle events too, and neither should silently bootstrap a session.
      p.report.addEventListener("click", event => {
        const summary = event.target.closest?.("summary");
        if (!summary || summary.parentElement !== p.report) return;
        if (deleting) { event.preventDefault(); return; }
        p.nativeToggle = true;
      });
      p.report.addEventListener("toggle", () => {
        const activated = p.nativeToggle;
        p.nativeToggle = false;
        if (activated && isOpen(p)) void record(p, "view");
        render();
        if (activated && !isOpen(p) && p.id === YEAR_REPORT && !p.open.disabled) {
          // The collapsed reader hides its native summary. Return keyboard focus.
          p.open.focus();
        }
      });
    });

    if (deleteButton && dialog && confirm && cancel && deleteStatus) {
      deleteStatus.setAttribute("role", "status");
      deleteStatus.setAttribute("aria-live", "polite");
      deleteButton.addEventListener("click", () => {
        if (deleting) return;
        deletionComplete = false;
        deleteStatus.textContent = "이 브라우저의 출생정보와 이용 기록을 삭제합니다.";
        render();
        if (!dialog.open) dialog.showModal();
      });
      cancel.addEventListener("click", event => {
        event.preventDefault();
        if (!deleting) dialog.close();
      });
      dialog.addEventListener("cancel", event => { if (deleting) event.preventDefault(); });
      confirm.addEventListener("click", async event => {
        event.preventDefault();
        if (deleting || deletionComplete) return;
        const knownToken = csrf, existingFlight = sessionFlight;
        deleting = true;
        notifyBrowserState();
        invalidate("삭제를 확인하고 있어요…");
        const mine = generation;
        deleteStatus.textContent = "삭제를 확인하고 있어요. 완료될 때까지 기다려 주세요.";
        render();
        try {
          let token = knownToken;
          if (existingFlight) {
            // Do not abort a GET then race it with DELETE: its Set-Cookie could
            // arrive after deletion. Drain it and use its token for this DELETE.
            try { token = await existingFlight.promise; } catch (_) { token = ""; }
          }
          if (mine !== generation) throw new Error("stale");
          if (!token) token = await (sessionFlight || startSession()).promise;
          if (mine !== generation) throw new Error("stale");
          const {status, data} = await requestJSON("/api/profile", {
            method: "DELETE", headers: {"X-CSRF-Token": token}
          });
          notifyBrowserState(); notifyBrowserState("profile-deleted");
          if (mine !== generation) throw new Error("stale");
          if (status !== 401 && (status !== 200 || data?.ok !== true)) throw new Error("delete_unconfirmed");
          invalidate("이 브라우저의 정보를 삭제했어요. 샘플은 계속 읽을 수 있어요.");
          deletionComplete = true;
          deleteStatus.textContent = "이 브라우저의 출생정보와 이용 기록을 삭제했어요.";
        } catch (_) {
          notifyBrowserState(); notifyBrowserState("profile-deleted");
          invalidate("삭제 완료를 확인하지 못했어요. 삭제 창에서 다시 시도해 주세요.");
          deleteStatus.textContent = "삭제 완료를 확인하지 못했어요. 연결을 확인하고 삭제하기를 다시 눌러 주세요.";
        } finally {
          deleting = false;
          render();
        }
      });
    }
    window.addEventListener("pagehide", () => {
      invalidate("화면을 나갔어요. 돌아온 뒤 샘플 다시 읽기를 눌러 주세요.");
      browserStateChannel?.close(); browserStateChannel = null;
    });
    window.addEventListener("pageshow", event => {
      connectBrowserState();
      if (event.persisted) {
        day = dayKey();
        invalidate("화면으로 돌아왔어요. 샘플 다시 읽기를 눌러 이용 기록을 다시 확인해 주세요.");
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) {
        refreshDay();
        recordShareEntry();
      }
    });
    window.addEventListener("focus", refreshDay);
    // Only a visible, explicitly marked /2027 landing starts a session on load.
    connectBrowserState();
    render();
    recordShareEntry();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once: true});
  else init();
})();
