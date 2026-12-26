// Loaded by app.js only when '나의 팔자' is drawn, to keep the first visit small.
// The text is built in the page and goes to the clipboard on a tap. Nothing is sent or stored.
const PILLARS = [["year", "년주"], ["month", "월주"], ["day", "일주"], ["time", "시주"]];
const REQUEST = "위 간지를 다시 계산하지 말고 그대로 써서, 풀이마다 어떤 글자가 근거인지 밝혀 주세요.";

const dots = iso => iso.split("-").map(Number).join(".");

// Pillars and periods only: never a name, birth date, clock time, city or longitude.
export function chartText(chart, precision, glyphs) {
  const name = text => {
    const pair = glyphs(text);
    return pair && `${pair[0].ko}${pair[1].ko}(${pair[0].han}${pair[1].han})`;
  };
  const known = chart?.ok === true && chart.pillars;
  if (!known || !name(known.day)) return "";
  const lines = PILLARS.map(([key, label]) =>
    `${label}: ${name(known[key]) || (key === "time" ? "모름" : "출생시각을 몰라 정하지 못함")}`);

  const cycle = chart.dayun?.status === "ready" && !chart.shichen_boundary_notice && chart.dayun.cycles?.[0];
  const luck = cycle && cycle.is_current && name(cycle.pillar);
  lines.push("", luck ? `현재 대운: ${luck} ${cycle.start_year}~${cycle.end_year}년` : "현재 대운: 계산하지 않음");
  const year = chart.seun?.status === "ready" && chart.seun.seun;
  if (year && name(year.pillar)) {
    lines.push(`올해 세운: ${name(year.pillar)} ${dots(year.start_date)}~${dots(year.end_date)}`);
  }

  const solar = chart.solar_time_correction?.applied === true;
  const clock = !name(known.time) ? "출생시각 모름" : solar ? "일주·시주는 진태양시"
    : precision === "shichen" ? "선택한 시진(진태양시 보정 안 함)" : "시계 시각(진태양시 보정 안 함)";
  lines.push(`계산 기준: ${clock}, 년주는 입춘·월주는 절기·일주는 자정 기준` +
    (solar && luck ? ", 대운은 시계 시각으로 계산" : ""));
  // The pillars above assume the middle of the chosen two hours. Say so when a solar term falls inside.
  if (chart.shichen_boundary_notice) lines.push(`주의: ${chart.shichen_boundary_notice}`);
  return ["[사주 원국]", ...lines, "", REQUEST].join("\n");
}

const make = (tag, className, text = "") => {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
};

// app.js removes the box and returns null from getChart once the reading is cleared, so neither a
// late load nor a slow clipboard prompt can bring back a deleted chart. Each draw gets a new box.
export function mount(page, getChart, precision, glyphs) {
  document.getElementById("chart-copy")?.remove();
  const read = () => chartText(getChart(), precision, glyphs);
  if (!read()) return;

  const box = make("div", ""), button = make("button", "secondary", "AI 질문용 원국 복사");
  const note = make("p", "field-note", "이름과 생년월일은 넣지 않아요. 다만 원국과 대운으로 태어난 때를 알아낼 수도 있어요. 외부 AI에 붙여 넣으면 그 서비스로 내용이 전달돼요.");
  const status = make("p", "status"), fallback = make("textarea", "");
  box.id = "chart-copy";
  note.id = "chart-copy-note";
  button.type = "button";
  button.setAttribute("aria-describedby", note.id);
  status.setAttribute("role", "status");
  fallback.readOnly = fallback.hidden = true;
  fallback.setAttribute("aria-label", "복사할 원국");
  // Set here rather than in style.css, which every first visit downloads.
  box.style.marginTop = "1.5rem";
  Object.assign(fallback.style, {width: "100%", padding: ".75rem", font: "inherit", color: "inherit", background: "transparent"});

  button.addEventListener("click", async () => {
    status.textContent = fallback.value = "";
    fallback.hidden = true;
    const text = read();
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = "복사했어요. 쓰는 AI에 붙여 넣어 보세요.";
    } catch (_) {
      if (read() !== text) return;
      status.textContent = "자동으로 복사하지 못했어요. 아래 글을 직접 복사해 주세요.";
      fallback.value = text;
      fallback.rows = text.split("\n").length + 3;
      fallback.hidden = false;
      fallback.focus();
      fallback.select();
    }
  });
  box.append(button, note, status, fallback);
  page.append(box);
}
