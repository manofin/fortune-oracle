/**
 * life_kline_bazi_bridge.mjs — Bazi/八字 계산 Node CLI sandbox bridge
 *
 * 입력: stdin JSON
 * 출력: stdout JSON only
 * debug/log: stderr only
 *
 * 금지:
 *   - stdout에 JSON 외 텍스트 출력
 *   - 외부 네트워크 호출
 *   - 파일 시스템 쓰기
 *   - 서버 실행
 *   - AI/LLM 호출
 *
 * 이 결과는 오락과 자기성찰 용도이며
 * 의학, 투자, 법률 결정을 지시하지 않습니다.
 */

import { createRequire } from "module";
import { fileURLToPath } from "url";
import path from "path";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const require = createRequire(import.meta.url);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

class BridgeFailure extends Error {
  constructor(error_code, message, warnings) {
    super(message);
    this.result = { ok: false, error_code, message, warnings };
  }
}

function fail(error_code, message, warnings = []) {
  throw new BridgeFailure(error_code, message, warnings);
}

function dbg(...args) {
  // The reusable runtime never logs a request's calendar or chart fields.
  if (process.argv.includes("--worker")) return;
  process.stderr.write("[bazi_bridge] " + args.join(" ") + "\n");
}

// ---------------------------------------------------------------------------
// Input validation
// ---------------------------------------------------------------------------

function validateInput(raw) {
  if (!raw || typeof raw !== "object") {
    return { valid: false, code: "INVALID_INPUT", message: "입력이 객체가 아닙니다." };
  }

  const { birth_date, birth_time } = raw;

  if (!birth_date || typeof birth_date !== "string") {
    return { valid: false, code: "INVALID_INPUT", message: "birth_date 필드가 없거나 문자열이 아닙니다." };
  }
  const dateMatch = birth_date.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!dateMatch) {
    return {
      valid: false, code: "INVALID_INPUT",
      message: `birth_date 형식 오류: '${birth_date}'. YYYY-MM-DD 형식이어야 합니다.`,
    };
  }
  const [, yStr, mStr, dStr] = dateMatch;
  const year = parseInt(yStr, 10);
  const month = parseInt(mStr, 10);
  const day = parseInt(dStr, 10);

  if (year < 1800 || year > 2100) {
    return { valid: false, code: "UNSUPPORTED_DATE", message: `지원 범위(1800-2100) 외 연도: ${year}` };
  }
  if (month < 1 || month > 12) {
    return { valid: false, code: "INVALID_INPUT", message: `잘못된 월: ${month}` };
  }
  if (day < 1 || day > 31) {
    return { valid: false, code: "INVALID_INPUT", message: `잘못된 일: ${day}` };
  }

  // birth_time: HH:MM (optional)
  let hour = 0, minute = 0;
  if (birth_time) {
    if (typeof birth_time !== "string") {
      return { valid: false, code: "INVALID_INPUT", message: "birth_time이 문자열이 아닙니다." };
    }
    const timeMatch = birth_time.match(/^(\d{1,2}):(\d{2})$/);
    if (!timeMatch) {
      return {
        valid: false, code: "INVALID_INPUT",
        message: `birth_time 형식 오류: '${birth_time}'. HH:MM 형식이어야 합니다.`,
      };
    }
    hour = parseInt(timeMatch[1], 10);
    minute = parseInt(timeMatch[2], 10);
    if (hour > 23 || minute > 59) {
      return { valid: false, code: "INVALID_INPUT", message: `잘못된 시간: ${birth_time}` };
    }
  }

  return { valid: true, year, month, day, hour, minute };
}

// ---------------------------------------------------------------------------
// 오행 테이블
// ---------------------------------------------------------------------------

const HEAVENLY_STEMS = ["甲","乙","丙","丁","戊","己","庚","辛","壬","癸"];
const EARTHLY_BRANCHES = ["子","丑","寅","卯","辰","巳","午","未","申","酉","戌","亥"];

const STEM_ELEMENT = {
  "甲":"木","乙":"木","丙":"火","丁":"火","戊":"土",
  "己":"土","庚":"金","辛":"金","壬":"水","癸":"水",
};
const BRANCH_ELEMENT = {
  "子":"水","丑":"土","寅":"木","卯":"木","辰":"土","巳":"火",
  "午":"火","未":"土","申":"金","酉":"金","戌":"土","亥":"水",
};
const ELEMENT_KR = { "木":"목(木)","火":"화(火)","土":"토(土)","金":"금(金)","水":"수(水)" };
const ZODIAC_KR = ["쥐","소","호랑이","토끼","용","뱀","말","양","원숭이","닭","개","돼지"];

function countElements(chars4) {
  const count = { "木":0,"火":0,"土":0,"金":0,"水":0 };
  for (const gz of chars4) {
    if (gz && gz.length >= 2) {
      const stem = gz[0], branch = gz[1];
      if (STEM_ELEMENT[stem]) count[STEM_ELEMENT[stem]]++;
      if (BRANCH_ELEMENT[branch]) count[BRANCH_ELEMENT[branch]]++;
    }
  }
  return count;
}

// ---------------------------------------------------------------------------
// 세운(歲運)·월운(月運) — 입춘과 절기(節氣) 기준
// ---------------------------------------------------------------------------

// 절기월의 시작 절기 12개(인월부터 축월까지)와, 라이브러리가 다음 해 절기를
// 영문 키로 함께 돌려줄 때 쓰는 이름 대응표.
const JIE_SEQUENCE = ["立春", "惊蛰", "清明", "立夏", "芒种", "小暑",
                      "立秋", "白露", "寒露", "立冬", "大雪", "小寒"];
const JIE_ALIASES = {
  LI_CHUN: "立春", JING_ZHE: "惊蛰", QING_MING: "清明", LI_XIA: "立夏",
  MANG_ZHONG: "芒种", XIAO_SHU: "小暑", LI_QIU: "立秋", BAI_LU: "白露",
  HAN_LU: "寒露", LI_DONG: "立冬", DA_XUE: "大雪", XIAO_HAN: "小寒",
};
const MONTH_BRANCHES = "寅卯辰巳午未申酉戌亥子丑";
const PILLAR_RE = /^[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$/;

function solarMs(solar) {
  return Date.UTC(solar.getYear(), solar.getMonth() - 1, solar.getDay(),
                  solar.getHour(), solar.getMinute(), solar.getSecond());
}

function solarAtMs(Solar, ms) {
  const d = new Date(ms);
  return Solar.fromYmdHms(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate(),
                          d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds());
}

function dayHourPillars(lunar, LunarTime, hour, minute, second) {
  const time = LunarTime.fromYmdHms(lunar.getYear(), lunar.getMonth(), lunar.getDay(), hour, minute, second);
  return { day: lunar.getDayInGanZhi(), time: time.getGanZhi() };
}

function dayBefore(ymd) {
  const [y, m, d] = ymd.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d) - 86400000);
  return date.toISOString().slice(0, 10);
}

/** 절기 12개를 시각순으로 돌려준다. 라이브러리 표는 중국 표준시(UTC+8) 날짜다. */
function jieInstants(Solar, year) {
  const table = Solar.fromYmd(year, 6, 1).getLunar().getJieQiTable();
  const seen = new Map();
  for (const [key, solar] of Object.entries(table)) {
    const name = JIE_ALIASES[key] || key;
    if (!JIE_SEQUENCE.includes(name)) continue;
    const iso = solar.toYmdHms();
    if (!seen.has(iso)) seen.set(iso, { name, solar, iso });
  }
  return [...seen.values()].sort((a, b) => (a.iso < b.iso ? -1 : a.iso > b.iso ? 1 : 0));
}

function lichunOf(Solar, year) {
  return jieInstants(Solar, year).find(entry => entry.name === "立春" && entry.solar.getYear() === year)
    ?.solar || null;
}

/**
 * 기준 날짜가 속한 세운 연도(입춘~다음 입춘 전날)와 그해 12개 절기월을 계산한다.
 * 간지는 라이브러리의 정밀 년주/월주(getYearInGanZhiExact·getMonthInGanZhiExact)로
 * 뽑고, 기간은 절기 표의 절입일로 정한다. 계산하지 못하면 null.
 */
function buildSeun(Solar, referenceYmd) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(referenceYmd || "");
  if (!match) return null;
  const refYear = parseInt(match[1], 10);
  const thisLichun = lichunOf(Solar, refYear);
  if (!thisLichun) return null;
  const seunYear = referenceYmd >= thisLichun.toYmd() ? refYear : refYear - 1;
  if (seunYear < 1801 || seunYear > 2099) return null;

  const instants = jieInstants(Solar, seunYear);
  const startIndex = instants.findIndex(entry =>
    entry.name === "立春" && entry.solar.getYear() === seunYear);
  if (startIndex < 0) return null;
  const window = instants.slice(startIndex, startIndex + 13);
  const expected = [...JIE_SEQUENCE, "立春"].join(",");
  if (window.length !== 13 || window.map(entry => entry.name).join(",") !== expected) return null;

  const months = [];
  for (let i = 0; i < 12; i += 1) {
    const start = window[i].solar, end = window[i + 1].solar;
    const mid = solarAtMs(Solar, Math.floor((solarMs(start) + solarMs(end)) / 2));
    const pillar = mid.getLunar().getMonthInGanZhiExact();
    if (!PILLAR_RE.test(pillar)) return null;
    months.push({
      index: i,
      branch: MONTH_BRANCHES[i],
      pillar,
      start_date: start.toYmd(),
      end_date: dayBefore(end.toYmd()),
      start_at: start.toYmdHms().replace(" ", "T") + "+08:00",
    });
  }

  const seunStart = window[0].solar.toYmd();
  const seunEnd = dayBefore(window[12].solar.toYmd());
  const pillar = solarAtMs(Solar, solarMs(window[0].solar) + 86400000)
    .getLunar().getYearInGanZhiExact();
  if (!PILLAR_RE.test(pillar)) return null;
  const nextPillar = solarAtMs(Solar, solarMs(window[12].solar) + 86400000)
    .getLunar().getYearInGanZhiExact();
  if (!PILLAR_RE.test(nextPillar)) return null;

  const current = months.find(month =>
    month.start_date <= referenceYmd && referenceYmd <= month.end_date);
  return {
    basis: "lichun_and_jieqi_utc_plus_8",
    year: seunYear,
    pillar,
    start_date: seunStart,
    end_date: seunEnd,
    next_year: seunYear + 1,
    next_pillar: nextPillar,
    next_start_at: window[12].solar.toYmdHms().replace(" ", "T") + "+08:00",
    months,
    current_month_index: current ? current.index : null,
  };
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

function calculate(rawInput) {
  if (rawInput.length > 4096) {
    fail("INVALID_INPUT", "입력 JSON이 너무 큽니다 (4096바이트 초과).");
  }
  let parsed;
  try {
    parsed = JSON.parse(rawInput.trim());
  } catch (e) {
    fail("INVALID_INPUT", `JSON 파싱 실패: ${e.message}`);
  }

  // 2. 검증
  const validation = validateInput(parsed);
  if (!validation.valid) {
    fail(validation.code, validation.message);
  }
  const { year, month, day, hour, minute } = validation;
  const warnings = [];

  // 3. lunar-javascript 로드
  let Solar, LunarTime;
  try {
    const lj = require(path.join(__dirname, "node_modules", "lunar-javascript"));
    Solar = lj.Solar;
    LunarTime = lj.LunarTime;
    dbg("lunar-javascript loaded OK");
  } catch (e) {
    dbg("load error:", e.message);
    fail("DEPENDENCY_MISSING", `lunar-javascript 로드 실패: ${e.message}`);
  }

  // 4. Solar → Lunar 변환
  let solarObj, lunarObj;
  try {
    solarObj = Solar.fromYmd(year, month, day);
    lunarObj = solarObj.getLunar();
    dbg(`lunar: ${lunarObj.getYear()}-${lunarObj.getMonth()}-${lunarObj.getDay()}`);
  } catch (e) {
    dbg("Solar/Lunar error:", e.message);
    fail("ENGINE_ERROR", `날짜 변환 오류: ${e.message}`);
  }

  // Solar-term tables are returned in UTC+8 (qiAccurate's ONE_THIRD day).
  // The physical term instant is independent of the chosen day/hour clock.
  let termSolar = solarObj;
  if (parsed.term_reference) {
    const r = parsed.term_reference;
    termSolar = Solar.fromYmdHms(r.year, r.month, r.day, r.hour, r.minute, r.second);
  }
  const termLunar = termSolar.getLunar();
  const interval = parsed.term_interval || parsed.shichen_interval || [];
  const termCandidates = interval.map(r =>
    Solar.fromYmdHms(r.year, r.month, r.day, r.hour, r.minute, r.second).getLunar());
  const yearCandidates = [...new Set(termCandidates.map(l => l.getYearInGanZhiExact()))];
  const monthCandidates = [...new Set(termCandidates.map(l => l.getMonthInGanZhiExact()))];
  const uncertainPillars = [];
  if (parsed.term_interval) {
    if (yearCandidates.length > 1) uncertainPillars.push("year");
    if (monthCandidates.length > 1) uncertainPillars.push("month");
  }
  const solarClock = parsed.birth_time_known !== false && parsed.birth_time && parsed.solar_day_hour_clock;
  warnings.push(solarClock
    ? "일·시주는 경도와 균시차로 보정한 진태양시 기준입니다."
    : parsed.birth_time_known === false
    ? "일주는 출생지 민간 날짜 기준이며 경도·진태양시 보정은 적용하지 않았습니다."
    : "일·시주는 출생지 민간시 기준이며 경도·진태양시 보정은 적용하지 않았습니다.");
  if (!parsed.term_reference && (!parsed.term_interval || uncertainPillars.length)) {
    warnings.push("절기 비교의 출생 순간이 미확정 — 절기 경계의 년·월주와 대운은 불확실합니다.");
  }

  // 5. 사주 팔자 계산 — Lunar 인스턴스 직접 간지 접근
  let eightChar, civilDayHour;
  try {
    // 년주/월주/일주 — Lunar 인스턴스에서 직접 간지 접근
    // HARUJIDO_BAZI_SOLAR_TERM_MONTH=1 이면 절기 시각 기준 Exact 버전 사용
    const useExact = Boolean(parsed.term_reference) || process.env.HARUJIDO_BAZI_SOLAR_TERM_MONTH === '1';
    const yearGanZhi = parsed.term_interval ? (yearCandidates.length === 1 ? yearCandidates[0] : "") : useExact
      ? termLunar.getYearInGanZhiExact()
      : lunarObj.getYearInGanZhi();
    const monthGanZhi = parsed.term_interval ? (monthCandidates.length === 1 ? monthCandidates[0] : "") : useExact
      ? termLunar.getMonthInGanZhiExact()
      : lunarObj.getMonthInGanZhi();
    civilDayHour = dayHourPillars(lunarObj, LunarTime, hour, minute, 0);
    let dayHour = civilDayHour;
    if (solarClock) {
      // Python has already applied the entire correction. Read the supplied
      // wall-clock components in UTC mode so the Node host zone cannot shift them.
      const ms = Date.parse(solarClock + "Z");
      if (!Number.isFinite(ms) || new Date(ms).toISOString().slice(0, 19) !== solarClock) {
        fail("INVALID_INPUT", "진태양시 보정 시각 형식을 확인해 주세요.");
      }
      const clock = solarAtMs(Solar, ms);
      dayHour = dayHourPillars(clock.getLunar(), LunarTime, clock.getHour(), clock.getMinute(), clock.getSecond());
    }

    eightChar = {
      year: yearGanZhi,
      month: monthGanZhi,
      day: dayHour.day,
      time: parsed.birth_time_known === false ? "" : dayHour.time,
    };
    dbg("eight_char:", JSON.stringify(eightChar));
  } catch (e) {
    dbg("EightChar error:", e.message);
    fail("ENGINE_ERROR", `팔자 계산 오류: ${e.message}`);
  }

  // 6. 오행 분석
  const elementCount = countElements([
    eightChar.year, eightChar.month, eightChar.day, eightChar.time,
  ]);
  const elements = {};
  for (const [k, v] of Object.entries(elementCount)) {
    if (v > 0) elements[ELEMENT_KR[k] || k] = v;
  }

  // 7. 띠 계산 (입춘 기준이 아닌 음력 년도 기준)
  const lunarYear = lunarObj.getYear();
  const zodiacIdx = ((lunarYear - 4) % 12 + 12) % 12;
  const zodiac = ZODIAC_KR[zodiacIdx] + "띠";

  // 8. 음력 윤달 여부 — getLeapMonth() 는 없음, getMonth()가 음수면 윤달
  // lunar-javascript에서 윤달은 month가 음수로 표현됨
  const rawLunarMonth = lunarObj.getMonth();
  const isLeap = rawLunarMonth < 0;
  const absMonth = Math.abs(rawLunarMonth);
  const lunarMonthStr = isLeap ? `윤${absMonth}월` : `${absMonth}월`;

  // 절기 기반 기운(sect 2: 분 단위 환산). 구간은 라이브러리의 연도 기준.
  // 출생시각/전통 성별 입력이 없으면 임의 추정하지 않는다.
  let dayun = null;
  const gender = String(parsed.gender || "").trim().toLowerCase();
  const male = ["male", "m", "남", "남성"].includes(gender);
  const female = ["female", "f", "여", "여성"].includes(gender);
  if ((male || female) && parsed.birth_time_known !== false && parsed.birth_time) {
    try {
      const birth = parsed.term_reference ? termSolar : Solar.fromYmdHms(year, month, day, hour, minute, 0);
      const yun = birth.getLunar().getEightChar().getYun(male ? 1 : 0, 2);
      dayun = {
        backend: "lunar-javascript", sect: 2, interval_mode: "calendar_year",
        direction: yun.isForward() ? "forward" : "reverse",
        start_date: yun.getStartSolar().toYmd(),
        start_reference: parsed.term_reference ? yun.getStartSolar().toYmdHms() : null,
        cycles: yun.getDaYun(13).filter(c => c.getIndex() > 0).map(c => ({
          pillar: c.getGanZhi(), start_year: c.getStartYear(), end_year: c.getEndYear(),
        })),
      };
    } catch (e) {
      warnings.push("절기 기반 대운 계산 실패 — 대운 보정 생략");
    }
  }

  // 8b. 세운·월운 — 기준 날짜가 있을 때만 계산한다(없으면 웹이 사유를 표시).
  let seun = null;
  if (typeof parsed.seun_reference === "string" && parsed.seun_reference) {
    try {
      seun = buildSeun(Solar, parsed.seun_reference);
      if (!seun) warnings.push("세운·월운 계산을 하지 못했습니다 — 기준 날짜나 절기 표를 확인하지 못했습니다.");
    } catch (e) {
      dbg("seun error:", e.message);
      warnings.push("세운·월운 계산을 하지 못했습니다.");
    }
  }

  // 9. 결과
  const solarTermMode = parsed.term_interval ? !uncertainPillars.length :
    Boolean(parsed.term_reference) || process.env.HARUJIDO_BAZI_SOLAR_TERM_MONTH === '1';
  const shichenBoundary = parsed.shichen_interval && monthCandidates.length > 1;
  const result = {
    ok: true,
    engine: "lunar-javascript",
    solar_term_month_mode: solarTermMode,
    time_basis: {solar_terms: parsed.term_reference ? "birth_instant_utc_plus_8" :
                   parsed.term_interval && !uncertainPillars.length ? "civil_day_interval_confirmed" : "date_only_uncertain",
                 ...(shichenBoundary ? {shichen_boundary: yearCandidates.length > 1 ? "year_month" : "month"} : {}),
                 uncertain_pillars: uncertainPillars,
                 pillar_candidates: parsed.term_interval ? {year: yearCandidates, month: monthCandidates} : {},
                 day_hour: solarClock ? "true_solar_time" : "local_civil_time",
                 day_boundary: "midnight", true_solar_time: Boolean(solarClock),
                 hour_convention: "lunar_javascript_LunarTime", dayun: "sect_2_calendar_year_local"},
    input: {
      birth_date: parsed.birth_date,
      birth_time: parsed.birth_time || "00:00",
      birth_place: parsed.birth_place || "",
      timezone: parsed.timezone || "Asia/Seoul",
      gender: parsed.gender || "unknown",
    },
    solar: { year, month, day, hour, minute },
    lunar: {
      year: lunarYear,
      month: absMonth,
      month_str: lunarMonthStr,
      day: lunarObj.getDay(),
      is_leap: isLeap,
    },
    eight_char: eightChar,
    ...(solarClock ? {civil_day_hour: civilDayHour} : {}),
    elements,
    zodiac,
    dayun,
    seun,
    disclaimer: "이 결과는 오락과 자기성찰 용도이며 의학, 투자, 법률 결정을 지시하지 않습니다.",
    warnings,
  };

  return result;
}

function respond(rawInput) {
  try {
    return calculate(rawInput);
  } catch (e) {
    if (e instanceof BridgeFailure) return e.result;
    dbg("Unhandled:", e.message);
    return { ok: false, error_code: "ENGINE_ERROR", message: `예상치 못한 오류: ${e.message}`, warnings: [] };
  }
}

async function main() {
  if (process.argv.includes("--worker")) {
    // One outstanding request per pipe. No input/result registry or chart cache.
    // LunarYear's library cache contains only public calendar tables for a year.
    const { createInterface } = await import("node:readline");
    const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
    for await (let line of lines) {
      let response = JSON.stringify(respond(line)) + "\n";
      line = "";
      process.stdout.write(response);
      response = "";
    }
    return;
  }
  let rawInput = "";
  for await (const chunk of process.stdin) {
    rawInput += chunk;
    if (rawInput.length > 4096) {
      process.stdout.write(JSON.stringify({ ok: false, error_code: "INVALID_INPUT", message: "입력 JSON이 너무 큽니다 (4096바이트 초과).", warnings: [] }) + "\n");
      return;
    }
  }
  process.stdout.write(JSON.stringify(respond(rawInput)) + "\n");
}

main().catch((e) => {
  dbg("Unhandled:", e.message);
  process.stdout.write(JSON.stringify({ ok: false, error_code: "ENGINE_ERROR", message: `예상치 못한 오류: ${e.message}`, warnings: [] }) + "\n");
});
