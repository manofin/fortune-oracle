"""Platform-independent orchestration for Ziwei deep narrative generation."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Optional

from .deep_transport import deep_enabled
from .ziwei_bridge import calculate_ziwei_chart
from .ziwei_deep_llm import LLM_MODEL, generate_deep_narrative_with_critique

PROVIDER_KIND = "local_openai_compatible"
_GENERIC_NAME = "사용자"
# 같은 줄의 "지혜님", "지혜 씨는"만 호칭으로 본다. "씨앗"·"씨름" 같은 일반 단어는 제외한다.
_HONORIFIC = r"[ \t]*(?:님|씨(?!앗|름|줄|실|족|알|눈|방|암))"


def _error_result(
    status: str,
    error: str,
    *,
    source: Optional[str] = None,
    model: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "status": status,
        "text": None,
        "error": error,
        "source": source,
        "model": model,
    }


def _contains_sensitive_profile_text(
    text: str,
    profile: Mapping[str, Any],
    *,
    birth_date: str,
    birth_time: Any,
) -> bool:
    """Return True if raw birth details or an addressed user name appear in generated prose.

    이름은 모델에 보내지 않으므로 본문의 같은 글자는 대개 일반 단어다("지혜", "마음").
    "지혜님", "지혜 씨"처럼 호칭이 붙은 경우만 이름으로 본다.
    """
    full_text_tokens: list[str] = []
    if birth_date:
        full_text_tokens.append(birth_date)
    if isinstance(birth_time, str) and birth_time:
        full_text_tokens.append(birth_time)
    raw_hanja = profile.get("name_hanja")
    if isinstance(raw_hanja, str) and raw_hanja.strip():
        full_text_tokens.append(raw_hanja.strip())
    if any(token in text for token in full_text_tokens):
        return True

    for key in ("display_name", "name"):
        raw_name = profile.get(key)
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        if len(name) < 2 or name == _GENERIC_NAME:
            continue
        # 이름이 "마음"이면 붙여 쓴 "마음씨"는 일반 단어다.
        common_word = r"(?!마음씨)" if name == "마음" else ""
        if re.search(rf"(?<![가-힣A-Za-z0-9]){common_word}{re.escape(name)}{_HONORIFIC}", text):
            return True
    return False


def prepare_ziwei_deep_narrative(
    *,
    profile: Optional[Mapping[str, Any]] = None,
    temperature: float = 0.7,
    max_retries: int = 1,
    use_critic: bool = False,
) -> dict[str, Any]:
    """Calculate Ziwei facts and generate a deep narrative without platform formatting.

    Returns a structured dictionary with ``ok``, ``status``, ``text``, ``error``,
    ``source``, and ``model``. Raw birth inputs, exception messages, and draft
    validation details are never included in the returned payload.
    """
    try:
        if not deep_enabled():
            return _error_result("disabled", "deep_analysis_disabled")
        if not isinstance(profile, Mapping):
            return _error_result("missing_birth_date", "missing_birth_date")

        raw_birth_date = profile.get("birth_date")
        birth_date = raw_birth_date.strip() if isinstance(raw_birth_date, str) else ""
        if not birth_date:
            return _error_result("missing_birth_date", "missing_birth_date")

        raw_birth_time = profile.get("birth_time")
        birth_time = raw_birth_time.strip() if isinstance(raw_birth_time, str) else raw_birth_time
        if isinstance(birth_time, bool) or birth_time is None or birth_time == "":
            return _error_result("missing_birth_time", "missing_birth_time")

        # Preserve strict calendar/is_leap_month validation semantics in the chart bridge.
        chart_facts = calculate_ziwei_chart(
            birth_date,
            birth_time,
            gender=profile.get("gender"),
            calendar=profile.get("calendar", "solar"),
            is_leap_month=profile.get("is_leap_month", False),
        )
        if not isinstance(chart_facts, Mapping) or chart_facts.get("ok") is not True:
            return _error_result("chart_failed", "ziwei_chart_failed")

        raw_display_name = profile.get("display_name")
        raw_name = profile.get("name")
        display_name = raw_display_name.strip() if isinstance(raw_display_name, str) else ""
        fallback_name = raw_name.strip() if isinstance(raw_name, str) else ""
        name = display_name or fallback_name or _GENERIC_NAME

        gen = generate_deep_narrative_with_critique(
            chart_facts=dict(chart_facts),
            name=name,
            temperature=temperature,
            max_retries=max_retries,
            use_critic=use_critic,
        )
        if (
            isinstance(gen, Mapping)
            and gen.get("ok") is True
            and isinstance(gen.get("text"), str)
            and gen["text"].strip()
            and not _contains_sensitive_profile_text(
                gen["text"],
                profile,
                birth_date=birth_date,
                birth_time=birth_time,
            )
        ):
            return {
                "ok": True,
                "status": "ok",
                "text": gen["text"],
                "error": None,
                "source": PROVIDER_KIND,
                "model": LLM_MODEL,
                "retries": int(gen.get("retries", 0) or 0),
                "used_critique": bool(gen.get("used_critique", False)),
            }
        return _error_result(
            "generation_failed",
            "generation_failed",
            source=PROVIDER_KIND,
            model=LLM_MODEL,
        )
    except Exception:
        return _error_result("error", "unexpected_error")
