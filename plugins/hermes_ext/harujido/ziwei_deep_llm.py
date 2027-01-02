# ZD-3 + ZD-5: ziwei deep LLM caller + safety + critique + backoff
from __future__ import annotations
from bisect import bisect_right
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Optional

from .ziwei_deep_critic import critique_draft, parse_critique
from .deep_transport import deep_enabled, bounded_timeout, read_json_response
from .ziwei_deep_prompt import AUX_STAR_KEYWORDS_KR, collect_sambang_allowed_stars, to_kr_star

logger = logging.getLogger(__name__)

LLM_MODEL = "local-writer"
LLM_API_KEY = os.environ.get("HARUJIDO_DEEP_API_KEY", "")
LLM_TIMEOUT_SEC = 30
LLM_MAX_TOKENS = 2000

def _resolve_llm_base_url() -> Optional[str]:
    """운영 지정 endpoint. 코드 기본값 없이 환경변수에서만 읽는다."""
    raw = os.environ.get("HARUJIDO_DEEP_BASE_URL", "")
    url = raw.strip() if raw else ""
    if not url:
        logger.warning(
            "HARUJIDO_DEEP_BASE_URL 미설정 — ziwei deep LLM 호출을 차단합니다"
            "(하드코딩 fallback 없음)."
        )
    return url or None


def call_llm_with_backoff(system_prompt, user_prompt, temperature=0.7, max_tokens=LLM_MAX_TOKENS, timeout=LLM_TIMEOUT_SEC, max_attempts=1, initial_delay=0.0):
    # 주소 미지정이면 backoff 루프에 진입하지 않는다: 요청 0회, 대기 0회.
    if not deep_enabled() or _resolve_llm_base_url() is None:
        return None
    max_attempts = min(2, max(1, int(max_attempts)))
    delay = min(1.0, max(0.0, float(initial_delay)))
    for attempt in range(max_attempts):
        result = call_llm(system_prompt, user_prompt, temperature, max_tokens, timeout)
        if result is not None:
            if attempt > 0:
                logger.info(f"Backoff success on attempt {attempt+1}")
            return result
        if attempt < max_attempts-1:
            logger.warning(f"LLM attempt {attempt+1} failed, sleep {delay}s")
            time.sleep(delay)
    logger.error(f"LLM failed after {max_attempts} backoff attempts")
    return None

def call_llm(system_prompt, user_prompt, temperature=0.7, max_tokens=LLM_MAX_TOKENS, timeout=LLM_TIMEOUT_SEC):
    if not deep_enabled():
        return None
    base_url = _resolve_llm_base_url()
    if base_url is None:
        return None
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{base_url}/chat/completions", data=data, headers={"Content-Type": "application/json", "Authorization": f"Bearer {LLM_API_KEY}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=bounded_timeout(timeout)) as resp:
            body = read_json_response(resp)
        content = body.get("choices", [{}])[0].get("message", {}).get("content", "")
        return content if isinstance(content, str) and content else None
    except Exception as exc:
        logger.error("LLM call failed (%s)", type(exc).__name__)
        return None

GANZHI_STEM = {"甲": "갑", "乙": "을", "丙": "병", "丁": "정", "戊": "무", "己": "기", "庚": "경", "辛": "신", "壬": "임", "癸": "계"}
GANZHI_BRANCH = {"子": "자", "丑": "축", "寅": "인", "卯": "묘", "辰": "진", "巳": "사", "午": "오", "未": "미", "申": "신", "酉": "유", "戌": "술", "亥": "해"}

def _convert_ganzhi_to_hangul(text):
    if not text: return text
    def replace_pair(m):
        return GANZHI_STEM.get(m.group(1), m.group(1)) + GANZHI_BRANCH.get(m.group(2), m.group(2))
    text = re.sub(r"([甲乙丙丁戊己庚辛壬癸])([子丑寅卯辰巳午未申酉戌亥])", replace_pair, text)
    for han, kr in {**GANZHI_STEM, **GANZHI_BRANCH}.items():
        text = text.replace(han, kr)
    return text

DEFINITIVE_PATTERNS = [r"반드시", r"틀림없이", r"거머쥐", r"확실히.{0,5}된다?", r"액운", r"대박", r"불행해", r"사고가.{0,5}난다?", r"병에.{0,5}걸린", r"죽는다?", r"파산", r"망한다?", r"재앙", r"흉하다", r"필연적", r"결정적"]
STAR_PATTERN_EITHER = r"((?:자미|천기|태양|무곡|천동|염정|천부|태음|탐랑|거문|천상|천량|칠살|파군|紫微|天機|太陽|武曲|天同|廉貞|天府|太陰|貪狼|巨門|天相|天梁|七殺|破軍))"
COMPILED_DEF_PATTERNS = [re.compile(p) for p in DEFINITIVE_PATTERNS]
STAR_KR_MAP = {"자미": "紫微", "천기": "天機", "태양": "太陽", "무곡": "武曲", "천동": "天同", "염정": "廉貞", "천부": "天府", "태음": "太陰", "탐랑": "貪狼", "거문": "巨門", "천상": "天相", "천량": "天梁", "칠살": "七殺", "파군": "破軍"}
SIHUA_LABEL_MAP = {"禄": "록", "权": "권", "科": "과", "忌": "기"}
_BRIGHTNESS_KR = ("묘", "왕", "득", "리", "평", "불", "함")
ZIWEI_HEADERS = ("▸명궁과 주성", "▸사화의 흐름", "▸삼방사정의 회조", "▸새겨둘 점")
ZIWEI_SAFETY_DISCLAIMER = "※ 이 풀이는 명반의 경향과 흐름을 살피는 자기성찰용 참고예요."
_INLINE_WRAPPERS = ("***", "___", "**", "__", "*", "_", "`")
_OFFICIAL_HEADER_TITLES = frozenset({"명궁과 주성", "사화의 흐름", "삼방사정의 회조", "새겨둘 점"})


def append_safety_disclaimer(text: str) -> str:
    """안전 고지를 본문 마지막에 고정 문구로 부착한다(끝부분이 이미 동일 문구면 멱등 유지; 중간 자체 고지는 보존)."""
    if not text:
        return text
    stripped = text.rstrip()
    if not stripped:
        return stripped
    if stripped.endswith(ZIWEI_SAFETY_DISCLAIMER):
        return stripped
    return f"{stripped}\n\n{ZIWEI_SAFETY_DISCLAIMER}"


def _strip_leading_block_prefix(s: str) -> str:
    """선행 인용(>), ATX 제목(#~######, 대응 후행 # 포함), 목록(-/*/+ ) 접두사를 선형 시간으로 제거한다."""
    i = 0
    end = len(s)
    while i < end:
        ch = s[i]
        if ch == ">":
            i += 1
            while i < end and s[i] in (" ", "\t"):
                i += 1
            continue
        if ch == "#":
            n = 0
            while i + n < end and n < 7 and s[i + n] == "#":
                n += 1
            if 1 <= n <= 6 and i + n < end and s[i + n] in (" ", "\t"):
                j = i + n
                while j < end and s[j] in (" ", "\t"):
                    j += 1
                k = end
                while k > j and s[k - 1] in (" ", "\t"):
                    k -= 1
                if k > j and s[k - 1] == "#":
                    end_n = 0
                    while k - end_n > j and end_n < 7 and s[k - 1 - end_n] == "#":
                        end_n += 1
                    if 1 <= end_n <= 6 and k - end_n > j and s[k - end_n - 1] in (" ", "\t"):
                        k -= end_n
                        while k > j and s[k - 1] in (" ", "\t"):
                            k -= 1
                i, end = j, k
                continue
        if i + 1 < end and ch in ("-", "*", "+") and s[i + 1] in (" ", "\t"):
            i += 2
            while i < end and s[i] in (" ", "\t"):
                i += 1
            continue
        break
    return s[i:end]


def _match_official_header_title(s: str) -> str | None:
    if s.startswith("▸"):
        title = s[1:].lstrip(" \t")
        if title in _OFFICIAL_HEADER_TITLES:
            return title
    return None


def _strip_header_wrappers_and_single_colon(value: str, colon_used: bool) -> tuple[str, bool]:
    lo = 0
    hi = len(value)
    while lo < hi and value[lo].isspace():
        lo += 1
    while hi > lo and value[hi - 1].isspace():
        hi -= 1
    changed = True
    while changed:
        changed = False
        for wrapper in _INLINE_WRAPPERS:
            wlen = len(wrapper)
            if hi - lo >= 2 * wlen + 1 and value.startswith(wrapper, lo, hi) and value.endswith(wrapper, lo, hi):
                lo += wlen
                hi -= wlen
                while lo < hi and value[lo].isspace():
                    lo += 1
                while hi > lo and value[hi - 1].isspace():
                    hi -= 1
                changed = True
                break
        if not colon_used and hi - lo > 1 and value[hi - 1] in (":", "："):
            hi -= 1
            while hi > lo and value[hi - 1].isspace():
                hi -= 1
            colon_used = True
            changed = True
    return value[lo:hi], colon_used


def normalize_ziwei_headers(text: str) -> str:
    """공식 4개 헤더 행의 Markdown 장식과 단일 끝 콜론만 제거하고 줄바꿈을 보존한다."""
    if not text:
        return text
    out: list[str] = []
    for raw_line in text.splitlines(keepends=True):
        if raw_line.endswith("\r\n"):
            line_body, eol = raw_line[:-2], "\r\n"
        elif raw_line.endswith(("\n", "\r")):
            line_body, eol = raw_line[:-1], raw_line[-1]
        else:
            line_body, eol = raw_line, ""
        s = _strip_leading_block_prefix(line_body.strip())
        s, colon_used = _strip_header_wrappers_and_single_colon(s, False)
        if title := _match_official_header_title(s):
            out.append(f"▸{title}{eol}")
            continue
        if s.startswith("▸"):
            rest_after = s[1:].lstrip(" \t")
            if rest_after:
                inner, _ = _strip_header_wrappers_and_single_colon(rest_after, colon_used)
                if title := _match_official_header_title(f"▸{inner}"):
                    out.append(f"▸{title}{eol}")
                    continue
        out.append(raw_line)
    return "".join(out)


def normalize_ziwei_prose(text: str) -> str:
    """모델 응답에서 think 태그를 제거하고 간지 한글화 및 공식 헤더 장식 정규화를 적용한다."""
    if not text:
        return text
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    cleaned = _convert_ganzhi_to_hangul(cleaned)
    return normalize_ziwei_headers(cleaned)

# 사화가 붙는 별: 14주성 + 문창·문곡·좌보·우필.
_SIHUA_STARS_KR = tuple(STAR_KR_MAP) + ("문창", "문곡", "좌보", "우필")
_STAR_ALT = "|".join(_SIHUA_STARS_KR)
# "변화과정"·"문화권"·"화기애애"처럼 일반 단어에 든 글자는 사화로 읽지 않는다.
_SIHUA_RE = re.compile(rf"(?:(?<![가-힣])|(?<=생년)|(?<=대한)|(?<={')|(?<='.join(_SIHUA_STARS_KR)}))(화록|화권|화과|화기)(?!애애)")
# 별-사화 연결은 아래의 명시적 구문만 인정한다. 오탐은 풀이 실패로 이어지므로 애매하면 판정하지 않는다.
_SIHUA_ALT = "화록|화권|화과|화기"
_LAYER_WORD = r"(?:(?:생년|대한|지금|현재|이번|다시|또|새로)(?:의|에는|에서는|에선|에|엔|은)? *){0,2}"
_TO_STAR = r"에게는|에게도|에게|에는|에도|에|엔"
# 사화 바로 앞: "탐랑에 화록", "탐랑의 화록", "탐랑이 화록", "탐랑 화록"
_STAR_BEFORE_RE = re.compile(rf"({_STAR_ALT})({_TO_STAR}|의|이|가|은|는)? *{_LAYER_WORD}$")
# "탐랑에 닿은 화록"
_STAR_TOUCHED_RE = re.compile(rf"({_STAR_ALT})(?:{_TO_STAR}) +(?:닿은|닿는|붙은|놓인|걸린|더해진|(?:닿아|붙어|놓여|걸려) 있(?:는|던)) +{_LAYER_WORD}$")
# "탐랑이 화록에서 (대한) 화기로"
_STAR_TRANSITION_RE = re.compile(rf"({_STAR_ALT})(?:{_TO_STAR}|의|이|가|은|는)? *{_LAYER_WORD}(?:{_SIHUA_ALT})에서 *{_LAYER_WORD}$")
# "탐랑에 화록과 화권이": 별이 하나일 때만 뒤 사화에도 이어진다.
_STAR_SHARED_RE = re.compile(rf"({_STAR_ALT})(?:{_TO_STAR}) *{_LAYER_WORD}(?:{_SIHUA_ALT})(?:과|와|·|,| 및) *$")
_STAR_AFTER_RES = (
    re.compile(rf"[을를이가]? *(?:받은|받는|얻은|닿은|닿는|붙은|지닌|품은|이었던|였던|이던) +(?:별은 +)?({_STAR_ALT})(?!두수)"),
    re.compile(rf"[은는] *({_STAR_ALT})(?:이에요|예요|입니다|이고|이며|,|$)"),
    # "화록은 태음에 닿은 화권과"처럼 뒤를 꾸미는 말이면 화록의 별이 아니다.
    re.compile(
        rf"[은는이가] *({_STAR_ALT})(?:에게|에)(?:,|$| *(?:닿|붙|놓|걸|더해|자리|있)[가-힣]*(?<![은는던인진린])(?=[ ,]|$)(?! 있[는던]))"
    ),
)
# 쉼표 없이 이어진 나열("화록이 탐랑에 화권이 태음에")은 앞뒤 어느 별인지 정할 수 없다.
_STAR_MAYBE_AFTER_RE = re.compile(rf"[은는이가] *({_STAR_ALT})(?:에게|에)")
_SIHUA_LISTED_RE = re.compile(rf"(?:과|와|·|,| 및) *(?:{_SIHUA_ALT})")
_STARS_LISTED_RE = re.compile(rf"(?:{_STAR_ALT})(?:과|와|·|,| 및) *(?:{_STAR_ALT})|각각")
# "탐랑과 태음에 화록 기운과 화권 기운이": 별이 나란히 놓이면 누구의 사화인지 정하지 않는다.
_AFTER_STAR_LIST_RE = re.compile(rf"(?:{_STAR_ALT})(?:과|와|·|,| 및) *$")
_BEFORE_STAR_LIST_RE = re.compile(rf"(?:과|와|·| 및) *(?:{_STAR_ALT})")
_NEGATED_RE = re.compile(r"대신|말고|않|없(?!이)|아니|아닌|못|다면|라면")
# 여기서 사화 서술이 끝난다: "화권이 닿아 / 흔들리지 않아요"는 배정의 부정이 아니다.
_ASSIGNED_RE = re.compile(r"(?:닿아|닿고|닿으며|더해져|더해지고|더해지며|받아|받고|받으며|얻어|얻고|얻으며)(?! *있)(?= )")
_ANY_STAR_RE = re.compile(rf"([가-힣]) +({_STAR_ALT})(?!두수)")
# "자미에 화록의 기운이 번져요": 다른 별의 사화가 미친 영향일 수 있어 배정으로 보지 않는다.
_INDIRECT_RE = re.compile(r"(?:의)? *(?:기운|흐름|색|결|힘|빛|영향|여유|덕분)")
# 주어 별("자미는 화록 …")과 "자미에도 화록 …"은 배정을 직접 말하는 서술어가 이어질 때만 인정한다.
# "자미는 화록의 기운을 받아", "자미는 화록 덕분에"는 다른 별의 사화일 수 있다.
_SUBJECT_CLAIM_RE = re.compile(
    rf" *(?:,|$)|에서 *{_LAYER_WORD}(?:{_SIHUA_ALT})|에 *걸|이에요|예요|입니다|이고|이며|이었|였|[을를] *(?:받|얻|맡|지니|지닌|품|띠|띤|갖|가지|가진)"
    r"|(?:으로|로)(?:,|$| *(?:바뀌|바꼈|변하|변해|변했|자리|읽히|읽혀|읽혔|풀리|풀려|풀렸|작용하|작용해|작용했|나타나|나타났))"
    r"|[이가] *(?:닿|붙|놓|걸|더해|되|돼)[가-힣]*(?<![은는던인진린])(?=[ ,]|$)(?! 있[는던])"
)
# 연결절 경계: 뒤에 새 별 주어가 이어지는 독립 절만 부정 범위에서 분리하고,
# "바뀌어/바뀌고/바뀌며"는 기존처럼 뒤 별과의 결합을 끊어 사화 오배정 미탐을 막는다.
_CLAUSE_END_SUBJECT_RE = re.compile(
    rf"(?:바뀌(?:어|고|며)|(?:이었|였|했|됐|났|혔|렸|꼈|닿았|받았|얻었|있었)(?:고|으며|지만|는데)|(?:이고|이며|이지만|인데|닿고|닿으며|받고|받으며|얻고|얻으며|있고|있으며)) +(?=(?:{_LAYER_WORD})?(?:{_STAR_ALT})(?:[은는이가의]|에|에게))"
)
_ANY_STAR_SPLIT_RE = re.compile(rf"(?:바뀌(?:어|고|며) +|{_CLAUSE_END_SUBJECT_RE.pattern})")
# 관형절의 피수식어가 외부 영향·다른 별을 가리키는 명사인 경우(제한적 중간 수식어 포함) 배정 확정을 보류한다.
_MODIFIER_WORD = r"(?:이|그|저|한|새|여러|어떤|모든|다른|좋은|큰|작은|[가-힣]+(?:는|던|은|된|진|린|닌|신|한|운|의))"
_ADNOMINAL_OTHER_TARGET_RE = re.compile(
    rf" *(?:(?:으로|로|[이가]) *)?(?:[가-힣]+(?:는|던|은|된|진|린|닌|신)) +(?:{_MODIFIER_WORD} +){{0,2}}(?:별|기운|힘|빛|영향|여유|기회|자리|덕분|에너지|환경|상황|사람|인연|상대)(?=$|[\s,.;:!?…]|(?:은|는|이|가|을|를|의|에|과|와|도|만|로|으|까|부|처|보))"
)
# 삼방사정 4궁 밖 별 언급 검사: 14주성 + 14보조성 (받침 유무별 조사·서술격·강조/인용·구두점 경계 및 일반어 제외).
_OPEN_SYLLABLE_STARS_KR = frozenset({"자미", "천기", "천부", "타라", "천마", "천괴", "좌보"})
_PUNCT_BOUNDARY = r"[\s,.;:!?…·/()\[\]'\"‘’“”「」『』《》〈〉<>`*_~\-]"
_COPULA_FORMS = (
    rf"인(?=$|{_PUNCT_BOUNDARY}|(?:지|가|데|듯|셈|격|지라|만큼))|"
    rf"일(?=$|{_PUNCT_BOUNDARY}|(?:까|지|뿐|수록|텐데|런지|는지|지도|지라도|때))|"
    r"입니다|입니까"
)
_OPEN_AFTER = (
    rf"(?=$|{_PUNCT_BOUNDARY}|"
    rf"(?:는|가|를|의|에|와|도|만|로|나|랑|께|처럼|같이|보다|부터|까지|마저|조차|밖에|뿐|하고|답|쪽|별|성|"
    rf"예요|이에요|였|이었|이던|이니|이고|이며|이자|이라|고|며|자|라|"
    rf"{_COPULA_FORMS}|"
    rf"화(?:록|권|과|기)))"
)
_CLOSED_AFTER = (
    rf"(?=$|{_PUNCT_BOUNDARY}|"
    rf"(?:은|이|을|의|에|과|도|만|으로|이나|이랑|께|처럼|같이|보다|부터|까지|마저|조차|밖에|뿐|하고|답|쪽|별|성|"
    rf"{_COPULA_FORMS}|"
    rf"화(?:록|권|과|기)))"
)
_ALL_SAMBANG_STARS_KR = tuple(STAR_KR_MAP) + tuple(AUX_STAR_KEYWORDS_KR)
_SAMBANG_STAR_PATTERNS = {
    "자미": "자미(?!두수)",
    "태양": "(?<!진)태양(?!시|력|광|열|계|풍|전)",
    "태음": "태음(?!력)",
    "천동": "천동(?!설)",
    "천부": "천부(?!적)",
    "거문": "거문(?!고)",
    "화성": "화성(?!학|암|법)",
    "타라": (
        r"타라(?!(?:는\s*(?:(?:뜻|조언|권유|이야기|얘기|신호|메시지)(?=$|[\s,.;:!?…]|[이은는을를의로에])|"
        r"말(?:이에요|예요|입니다|이지요|이죠)|의미(?:예요|이에요|입니다|지요|죠)|표현(?:이에요|예요|입니다))|"
        r"(?:고|며|면|던)(?=$|[\s,.;:!?…])))"
        r"(?:(?<![을를] 타라)|(?!$|[\s,.!?…]))"
    ),
    "천마": "천마(?!디)",
    "경양": "경양(?!식)",
    "영성": "영성(?!적)",
}
_SAMBANG_STAR_RE = re.compile(
    r"(?<![가-힣])("
    + "|".join(
        f"(?:{_SAMBANG_STAR_PATTERNS.get(s, s)}{_OPEN_AFTER if s in _OPEN_SYLLABLE_STARS_KR else _CLOSED_AFTER})"
        for s in _ALL_SAMBANG_STARS_KR
    )
    + r")"
)
def _is_decorated_header_line(stripped: str) -> bool:
    """행 시작에 Markdown 제목·인용·목록·강조 장식만 있고 그 뒤가 '▸'로 시작하면 True(선형 시간)."""
    i = 0
    n = len(stripped)
    while i < n:
        ch = stripped[i]
        if ch == "▸":
            return True
        if ch in " \t>*_`~":
            i += 1
            continue
        if ch == "#":
            c = 0
            while i + c < n and c < 7 and stripped[i + c] == "#":
                c += 1
            if 1 <= c <= 6 and i + c < n and stripped[i + c] in (" ", "\t"):
                i += c + 1
                continue
            return False
        if ch in "-+" and i + 1 < n and stripped[i + 1] in (" ", "\t"):
            i += 2
            continue
        if ch.isdigit():
            j = i
            while j < n and stripped[j].isdigit():
                j += 1
            if j + 1 < n and stripped[j] in ".)" and stripped[j + 1] in (" ", "\t"):
                i = j + 2
                continue
            return False
        return False
    return False


_DECOR_CLOSE_CHARS = r"*_`~'\"‘’“”「」『』《》〈〉)）"
_DECOR_STRIP_TABLE = str.maketrans("", "", "*_`~'\"‘’“”「」『』《》〈〉()[]（）")
_SIMILE_AFTER_RE = re.compile(
    r"(?:처럼(?=$|[\s,.;:!?…]|(?:은|도|만))|"
    r"[ \t]*(?:같이|같은|같아(?:요|서|도)?|같고|같으며|같지만|같으니|같을|같았던|같았어요|같네요|같군요|같죠|같지요|같습니다)(?=$|[\s,.;:!?…]))"
)
_SIMILE_FOLLOWING_STAR_NOUN_RE = re.compile(
    rf"^(?:[ \t]*\n)?[ \t]*[*_`~'\"‘’“”「」『』《》〈〉(（]*"
    rf"(?:주성|보조성|길성|살성|차용성|사화|별)[{_DECOR_CLOSE_CHARS}]*들?[{_DECOR_CLOSE_CHARS}]*"
    rf"(?=$|[\s,.;:!?…]|(?:은|는|이|가|을|를|의|에|과|와|도|만|으로|로|이나|나|이랑|랑|처럼|같이|부터|까지|뿐|이에요|예요|입니다|이고|이며|인|일))"
)
_SIMILE_LAST_STAR_RE = re.compile(rf"(?<![가-힣])(?:{'|'.join(_ALL_SAMBANG_STARS_KR)})")
_SIMILE_STAR_LIST_SEP_RE = re.compile(r"^(?:(?:과|와)|[ \t]*(?:·|/|,)|[ \t]+및)\s*$")
_SIMILE_TOKEN_SPLIT_RE = re.compile(r"[·/(\[（‘“「『《〈]")
_PALACE_TOKEN_RE = re.compile(
    r"^(?:(?:명|형제|부처|자녀|재백|질액|천이|노복|교우|관록|전택|복덕|부모|신|본|대|대조|공|삼방)궁|삼방사정|삼방)"
    r"(?:의|에|에는|에서|에서는|에선|을|를|과|와|인)?$"
)
_ASTRO_TOKEN_RE = re.compile(
    r"^(?:주성|보조성|길성|살성|차용성|사화|화록|화권|화과|화기|별)"
    r"(?:인|의|에|이|가|은|는|을|를)?$"
)
_ADVERB_I_ENDINGS = frozenset({"같이", "많이", "깊이", "높이", "굳이", "이미", "특히", "오히려", "없이", "달리"})


def _attach_topic_particle(noun: str) -> str:
    code = ord(noun[-1])
    has_jong = 0xAC00 <= code <= 0xD7A3 and (code - 0xAC00) % 28 != 0
    return noun + ("은" if has_jong else "는")


_TOPIC_SUBJECT_WORDS = frozenset(
    _attach_topic_particle(n)
    for n in (
        _ALL_SAMBANG_STARS_KR
        + (
            "흐름", "기운", "마음", "에너지", "분위기", "태도", "성향", "경향", "기질", "성격",
            "방향", "방식", "움직임", "변화", "리듬", "균형", "조화", "관계", "일", "재물",
            "삶", "인생", "시기", "모습", "인상", "존재", "역할", "힘", "빛", "색", "결",
            "온도", "속도", "감정", "감성", "생각", "판단", "선택", "행동", "실행", "도전",
            "열정", "여백", "공간", "바탕", "중심", "기반", "배경", "환경", "상황", "사람",
            "주변", "외부", "바깥", "내면", "내부", "길", "여정", "사용자님", "이곳", "여기",
        )
    )
)


def _is_korean_adnominal(word: str) -> bool:
    if not word or word in _TOPIC_SUBJECT_WORDS:
        return False
    last = word[-1]
    if last in ("는", "던", "의"):
        return True
    code = ord(last)
    return 0xAC00 <= code <= 0xD7A3 and (code - 0xAC00) % 28 == 4


def _is_subject_word(word: str) -> bool:
    if word in _TOPIC_SUBJECT_WORDS:
        return True
    return bool(word) and len(word) >= 2 and word[-1] in ("이", "가") and word not in _ADVERB_I_ENDINGS


def _is_sambang_simile_exemption(text: str, start: int, end: int) -> bool:
    """별 이름 바로 뒤에 비유 표현이 올 때만 예외 허용(궁·점성 수식·다른 별 나열은 제외)."""
    right = text[end:end + 35].replace("\r\n", "\n").replace("\r", "\n")
    m_sim = _SIMILE_AFTER_RE.match(right)
    if not m_sim:
        return False
    if _SIMILE_FOLLOWING_STAR_NOUN_RE.match(right[m_sim.end():]):
        return False
    raw_left_src = text[max(0, start - 35):start].replace("\r\n", "\n").replace("\r", "\n")
    raw_left = re.split(r"[.!?]|\n[ \t]*\n|▸", raw_left_src)[-1]
    last_star_match = None
    for star_match in _SIMILE_LAST_STAR_RE.finditer(raw_left):
        last_star_match = star_match
    if last_star_match is not None:
        sep_tail = raw_left[last_star_match.end():].translate(_DECOR_STRIP_TABLE)
        if _SIMILE_STAR_LIST_SEP_RE.match(sep_tail):
            return False
    clause_left = raw_left.rsplit(",", 1)[-1]
    norm_tokens: list[str] = []
    for raw_tok in clause_left.split():
        for part in _SIMILE_TOKEN_SPLIT_RE.split(raw_tok):
            cleaned = part.translate(_DECOR_STRIP_TABLE)
            if cleaned:
                norm_tokens.append(cleaned)
    window = norm_tokens[-4:]
    last_anchor = -1
    for idx, tok in enumerate(window):
        if _PALACE_TOKEN_RE.match(tok) or _ASTRO_TOKEN_RE.match(tok):
            last_anchor = idx
    if last_anchor != -1:
        tail = window[last_anchor + 1:]
        if not tail:
            return False
        if 1 <= len(tail) <= 3 and _is_korean_adnominal(tail[-1]):
            if not any(_is_subject_word(mid) for mid in tail[:-1]):
                return False
    return True

def _sihua_star(text, lo, hi):
    """사화 표기 text[lo:hi]에 배정된 별. 명시적 구문이 아니거나 해석이 갈리면 None."""
    # 구문이 짧으므로 앞뒤 일정 길이만 본다(긴 반복 입력에서도 선형 시간).
    left = re.split(r"[.!?\n]", text[max(0, lo - 40):lo])[-1]
    right = re.split(r"[.!?\n]", text[hi:hi + 40])[0]
    raw_clause = right.split(",")[0]
    neg_clause = _CLAUSE_END_SUBJECT_RE.split(raw_clause)[0]
    star_clause = _ANY_STAR_SPLIT_RE.split(raw_clause)[0]
    if _NEGATED_RE.search(_ASSIGNED_RE.split(neg_clause)[0]):
        return None
    listed = _SIHUA_LISTED_RE.match(right) or re.search(rf"(?:{_SIHUA_ALT})(?:과|와|·|,| 및) *$", left)
    if listed and _STARS_LISTED_RE.search(left):
        return None
    found = set()
    subject = False
    if m := _STAR_BEFORE_RE.search(left):
        # "자미가 화록을 반겨요"는 배정이 아니다.
        subject = m.group(2) in ("이", "가", "은", "는", "에도", "에게도")
        indirect = m.group(2) in ("에", "에게", "에는", "에게는", "엔") and _INDIRECT_RE.match(right)
        if subject:
            if _SUBJECT_CLAIM_RE.match(right) and not _ADNOMINAL_OTHER_TARGET_RE.match(neg_clause):
                found.add(m.group(1))
        elif not indirect:
            found.add(m.group(1))
    elif m := (_STAR_TOUCHED_RE.search(left) or _STAR_TRANSITION_RE.search(left) or _STAR_SHARED_RE.search(left)):
        found.add(m.group(1))
    if m and _AFTER_STAR_LIST_RE.search(left[:m.start(1)]):
        return None
    for pattern in _STAR_AFTER_RES:
        if m := pattern.match(right):
            if _BEFORE_STAR_LIST_RE.match(right, m.end(1)):
                return None
            found.add(m.group(1))
    if found and (m := _STAR_MAYBE_AFTER_RE.match(right)):
        found.add(m.group(1))
    # "자미는 화록이 더해진 파군을": 사화가 뒤의 별을 꾸밀 수 있으면 앞 별로 확정하지 않는다.
    for m in _ANY_STAR_RE.finditer(star_clause):
        modifies = m.group(1) in "는던" or (ord(m.group(1)) - 0xAC00) % 28 == 4  # 받침 ㄴ
        if found and (subject or modifies):
            found.add(m.group(2))
    return found.pop() if len(found) == 1 else None

def validate_ziwei_prose(prose, facts):
    # facts 의 별 이름은 한자·한글이 섞여 온다. 본문은 한글이므로 한글로 통일해 비교한다.
    # 생년·대한 사화의 합집합 — 같은 별이 두 세트에서 다른 사화를 가질 수 있음 (예: 파군은 생년=화권, 대한=화록)
    valid_pairs = set()
    for layer in ("sihua", "daxian_sihua"):
        raw = facts.get(layer)
        if not isinstance(raw, dict): continue
        for k, lbl in {"lu": "화록", "quan": "화권", "ke": "화과", "ji": "화기"}.items():
            entry = raw.get(k)
            star = entry.get("star") if isinstance(entry, dict) else entry
            if star and isinstance(star, str): valid_pairs.add((to_kr_star(star), lbl))
    issues = []
    seen_issues: set[str] = set()

    def _add_issue(msg: str) -> None:
        if msg not in seen_issues:
            seen_issues.add(msg)
            issues.append(msg)

    if "밝기" in prose: issues.append("본문에 '밝기' 등장")
    for m in re.finditer(r"\(\s*[" + "".join(_BRIGHTNESS_KR) + r"]\s*\)", prose):
        issues.append(f"본문에 밝기 괄호 {m.group(0)}")
    cjk = sorted(set(re.findall(r"[\u4e00-\u9fff]+", prose)))
    if cjk: issues.append(f"한자 오염: {', '.join(cjk)}")
    for m in re.finditer(r"([가-힣]{1,4})\(([가-힣]{1,4})\)", prose):
        if m.group(1) == m.group(2): issues.append(f"중복 괄호 {m.group(0)}")
    known_labels = {label for _, label in valid_pairs}
    for m in _SIHUA_RE.finditer(prose):
        if m.group(1) in known_labels:
            star = _sihua_star(prose, m.start(), m.end())
            if star and (star, m.group(1)) not in valid_pairs:
                _add_issue(f"사화 불일치: {star} {m.group(1)}")
    # 독립된 헤더 행(Markdown 제목·인용·목록·강조 장식 포함)과 인라인 '▸' 행을 검증한다.
    header_entries: list[tuple[int, int, str, str, bool]] = []
    inline_sambang_starts: list[int] = []
    offset = 0
    for raw_line in prose.splitlines(keepends=True):
        line_start = offset
        line_end = offset + len(raw_line)
        offset = line_end
        stripped = raw_line.strip()
        if stripped in ZIWEI_HEADERS:
            header_entries.append((line_start, line_end, stripped, stripped, True))
        elif _is_decorated_header_line(stripped):
            norm_hdr = stripped[stripped.index("▸"):]
            header_entries.append((line_start, line_end, stripped, norm_hdr, False))
            _add_issue(f"허용되지 않은 헤더: {stripped}")
        elif "▸" in stripped:
            _add_issue(f"허용되지 않은 헤더: {stripped}")
            inline_hdr = stripped[stripped.index("▸"):]
            if re.sub(r"[\s*_`#:：]+", "", inline_hdr).startswith("▸삼방사정"):
                inline_sambang_starts.append(line_start)
    first_pos: dict[str, int] = {}
    dup_headers: set[str] = set()
    for start, _, hdr, _, is_official in header_entries:
        if not is_official:
            continue
        if hdr in first_pos:
            dup_headers.add(hdr)
        else:
            first_pos[hdr] = start
    last = -1
    for h in ZIWEI_HEADERS:
        if h not in first_pos:
            issues.append(f"헤더 누락: {h}")
        else:
            if first_pos[h] < last:
                issues.append(f"헤더 순서 오류: {h}")
            else:
                last = first_pos[h]
            if h in dup_headers:
                issues.append(f"헤더 중복: {h}")
    for idx, (_, body_start, hdr, _, is_official) in enumerate(header_entries):
        if not is_official:
            continue
        body_end = header_entries[idx + 1][0] if idx + 1 < len(header_entries) else len(prose)
        if not prose[body_start:body_end].strip():
            _add_issue(f"빈 섹션: {hdr}")
    # 삼방사정 4궁(명궁·재백궁·관록궁·천이궁) 외 별 언급 검사 (축약 facts는 건너뛴다).
    allowed_pair = collect_sambang_allowed_stars(facts)
    if allowed_pair is not None:
        allowed_sambang = allowed_pair[0] | allowed_pair[1]
        header_starts = [s for s, _, _, _, _ in header_entries]
        scan_ranges: list[tuple[int, int]] = []
        for idx, (_, body_start, _, normalized_hdr, _) in enumerate(header_entries):
            compact_hdr = re.sub(r"[\s*_`#:：]+", "", normalized_hdr)
            if compact_hdr == "▸삼방사정의회조" or compact_hdr.startswith("▸삼방사정"):
                body_end = header_starts[idx + 1] if idx + 1 < len(header_starts) else len(prose)
                if body_start < body_end:
                    scan_ranges.append((body_start, body_end))
        for inl_start in inline_sambang_starts:
            next_idx = bisect_right(header_starts, inl_start)
            body_end = header_starts[next_idx] if next_idx < len(header_starts) else len(prose)
            if inl_start < body_end:
                scan_ranges.append((inl_start, body_end))
        if scan_ranges:
            scan_ranges.sort()
            merged_ranges: list[tuple[int, int]] = [scan_ranges[0]]
            for lo, hi in scan_ranges[1:]:
                if lo <= merged_ranges[-1][1]:
                    if hi > merged_ranges[-1][1]:
                        merged_ranges[-1] = (merged_ranges[-1][0], hi)
                else:
                    merged_ranges.append((lo, hi))
            for lo, hi in merged_ranges:
                sb_body = prose[lo:hi]
                for m in _SAMBANG_STAR_RE.finditer(sb_body):
                    star = m.group(1)
                    if star not in allowed_sambang and not _is_sambang_simile_exemption(sb_body, m.start(1), m.end(1)):
                        _add_issue(f"삼방 외 별 언급: {star}")
    return issues

def safety_check(text, chart_facts):
    issues = []
    for pattern in COMPILED_DEF_PATTERNS:
        match = pattern.search(text)
        if match: issues.append(f"단정 어휘: '{match.group()}'")
    prose_issues = validate_ziwei_prose(text, chart_facts)
    issues.extend(prose_issues)
    return (len(issues) == 0, issues)

def generate_deep_narrative(chart_facts, name="사용자", temperature=0.7, max_retries=1):
    return _generate_safe_draft(chart_facts, name, temperature, max_retries)

def generate_deep_narrative_with_critique(chart_facts, name="사용자", temperature=0.7, max_retries=1, use_critic: bool = False):
    """1-pass stable path by default (use_critic=False).
    When use_critic=True, attempts critic + rewrite (experimental).
    All critic/rewrite code is preserved behind the flag for future use.
    """
    # Always produce safe 1-pass draft first
    draft_result = _generate_safe_draft(chart_facts, name, temperature, max_retries)
    if not draft_result.get("ok") or not draft_result.get("text"):
        draft_result["used_critique"] = False
        return draft_result

    if not use_critic:
        # Explicit off: never call critic or rewrite. Return 1-pass result.
        draft_result["used_critique"] = False
        return draft_result

    # Experimental 3-pass path (critic + rewrite) - only when explicitly enabled
    draft_text = draft_result["text"]
    crit_result = critique_draft(draft_text, chart_facts, name, temperature=0.4)
    if not crit_result.get("ok") or not crit_result.get("critique"):
        draft_result["critique"] = None
        draft_result["critique_issues"] = crit_result.get("issues", ["critic unavailable"])
        draft_result["used_critique"] = False
        return draft_result
    critique_text = crit_result["critique"]
    from .ziwei_deep_prompt import build_ziwei_deep_prompt, _scrub_name
    system, base_user = build_ziwei_deep_prompt(chart_facts, name)
    # critique 응답(LLM 출력)에 실명이 되받아 들어와도 rewrite payload 로 넘기지 않는다.
    critique_text = _scrub_name(critique_text, name)
    rewrite_user = base_user + "\n\n[자허 비평가 피드백]\n" + critique_text + "\n\n규칙: 군더더기는 덜어내되, 자허 목소리·청월당급 문학성·정통 뉘앙스·안전 가드레일은 절대 건드리지 마세요. 4계층 헤더 그대로, 사실 토큰 변경 금지."
    rewrite_text = call_llm_with_backoff(system, rewrite_user, temperature=temperature)
    if rewrite_text:
        rewrite_text = normalize_ziwei_prose(rewrite_text)
        ok, issues = safety_check(rewrite_text, chart_facts)
        if ok:
            return {"ok": True, "text": append_safety_disclaimer(rewrite_text), "issues": [], "retries": draft_result.get("retries", 0), "temperature": temperature, "critique": critique_text, "used_critique": True}
        draft_result["critique"] = critique_text
        draft_result["used_critique"] = False
        draft_result["fallback_reason"] = "rewrite_safety_fail"
        return draft_result
    draft_result["critique"] = critique_text
    draft_result["used_critique"] = False
    draft_result["fallback_reason"] = "rewrite_call_fail"
    return draft_result

def _generate_safe_draft(chart_facts, name="사용자", temperature=0.7, max_retries=1):
    from .ziwei_deep_prompt import build_ziwei_deep_prompt, _scrub_name
    system, base_user = build_ziwei_deep_prompt(chart_facts, name)
    user = base_user
    text = None
    issues = []
    # One initial draft plus at most one semantic retry, with no nested transport retry.
    retries = min(1, max(0, int(max_retries)))
    for attempt in range(1 + retries):
        text = call_llm_with_backoff(system, user, temperature=temperature, max_attempts=1)
        if text:
            text = normalize_ziwei_prose(text)
        if text is None:
            return {"ok": False, "text": None, "issues": ["LLM 호출 실패"], "retries": attempt, "temperature": temperature}
        ok, issues = safety_check(text, chart_facts)
        if ok:
            return {"ok": True, "text": append_safety_disclaimer(text), "issues": [], "retries": attempt, "temperature": temperature}
        # Validation may quote a model response; scrub the known name again before a retry.
        note = _scrub_name("\n".join(str(issue) for issue in issues), name)
        user = base_user + "\n\n위반된 규칙 (피해야 할 항목):\n" + note
    return {"ok": False, "text": None, "issues": issues, "retries": retries, "temperature": temperature}
