"""Same-origin mobile web API. All user data lives outside the Telegram store."""
import base64
from datetime import date, datetime, timezone
from functools import lru_cache, wraps
import gzip
import hashlib
import hmac
from io import BytesIO
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from unicodedata import category, normalize
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from flask import Flask, g, jsonify, request, render_template, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

from . import feedback, metrics, service, stars, yut
from .chart_boundary import cacheable_time_frame, valid_premium_intro
from hermes_ext.harujido.natal_pillars import is_valid_pillar
from .storage import WebStore
from .rate_limit import FixedWindowLimiter
from .reading_cache import SessionReadingCache, profile_fingerprint


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def _finite_number(value):
    return type(value) is int or (isinstance(value, float) and math.isfinite(value))


def _strings(values):
    return isinstance(values, list) and all(isinstance(value, str) for value in values)


def _string_fields(record, *keys):
    return all(isinstance(record.get(key), str) for key in keys)


def _records(values, valid):
    return isinstance(values, list) and all(isinstance(value, dict) and valid(value) for value in values)


def _iso_day(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def _version_one(record):
    version = record.get("schema_version")
    return type(version) is int and version == 1


def _cacheable_daily(result):
    reading = result.get("reading")
    if (result.get("ok") is not True or result.get("computed") is not True
            or not _iso_day(result.get("date")) or not _nonempty_text(result.get("text"))
            or not isinstance(reading, dict) or not _strings(reading.get("keywords"))
            or not reading["keywords"] or not _finite_number(reading.get("score"))):
        return False
    if "sections" not in result:
        return True
    sections = result["sections"]
    return (isinstance(sections, dict) and _version_one(sections)
            and all(isinstance(sections.get(key), dict) for key in ("theme", "action", "caution"))
            and isinstance(sections.get("evidence"), list) and bool(sections["evidence"]))


def _cacheable_kline(result):
    candles = result.get("candles")
    return (result.get("ok") is True and result.get("computed") is not False
            and isinstance(result.get("text"), str)
            and _records(candles, lambda row: isinstance(row.get("date"), str)
                         and all(_finite_number(row.get(key)) for key in ("open", "close", "high", "low")))
            and bool(candles))


def _valid_natal_profile(section):
    pillars = section.get("pillars")
    master = section.get("day_master")
    nayin = section.get("day_pillar_nayin")
    counts = section.get("group_counts")
    return (isinstance(pillars, dict) and all(
        isinstance(pillar, dict) and _string_fields(pillar, "stem_ten_god", "branch_ten_god")
        and isinstance(pillar.get("stage"), dict) and _string_fields(pillar["stage"], "name", "hanja")
        for pillar in pillars.values())
        and isinstance(master, dict) and _string_fields(master, "name", "stem", "image")
        and isinstance(nayin, dict) and _string_fields(nayin, "name", "hanja", "image")
        and isinstance(counts, dict) and all(_finite_number(counts.get(key))
                                             for key in ("비겁", "식상", "재성", "관성", "인성")))


def _valid_marker_reading(section):
    summary = section.get("summary")
    return (isinstance(summary, dict) and _string_fields(summary, "headline", "text")
            and _records(section.get("groups"), lambda group: _string_fields(group, "title")
                         and _records(group.get("items"), lambda item: (
                             _string_fields(item, "label", "pillar_label", "reading")
                             and ("title" not in item or (isinstance(item["title"], str) and bool(item["title"].strip())))))))


def _valid_marker_rule(rule):
    status = rule.get("status")
    evidence = rule.get("evidence")
    marker = rule.get("id")
    positions = ("year", "month", "day", "time")
    if (not isinstance(marker, str) or status not in ("detected", "not_detected", "insufficient_input", "unsupported")
            or not isinstance(evidence, list) or (status == "detected") != bool(evidence)):
        return False

    def valid_match(match):
        if marker in ("wonjin_all_pairs", "special_gwimun", "noble_samgi"):
            sequence = marker == "noble_samgi"
            count = 3 if sequence else 2
            characters = "stems" if sequence else "branches"
            return (_strings(match.get("positions")) and len(match["positions"]) == count
                    and all(position in positions for position in match["positions"])
                    and _strings(match.get(characters)) and len(match[characters]) == count
                    and (not sequence or isinstance(match.get("kind"), str))
                    and (marker != "special_gwimun" or isinstance(match.get("adjacent"), bool)))
        if marker in ("special_goegang", "special_baekho"):
            return match.get("position") == "day" and _nonempty_text(match.get("pillar"))
        return (match.get("position") in positions
                and (_nonempty_text(match.get("branch")) or _nonempty_text(match.get("stem"))))

    return _records(evidence, valid_match)


_RELATION_SPEC = {
    "tiangan_he": ("stem", "harmony", (2,)),
    "tiangan_chong": ("stem", "clash", (2,)),
    "liu_he": ("branch", "harmony", (2,)),
    "san_he": ("branch", "harmony", (3,)),
    "fang_he": ("branch", "harmony", (3,)),
    "liu_chong": ("branch", "clash", (2,)),
    "xing": ("branch", "friction", (2, 3)),
    "po": ("branch", "friction", (2,)),
    "hai": ("branch", "friction", (2,)),
}


def _valid_natal_relations(section, pillars):
    coverage = section.get("coverage")
    positions = ("year", "month", "day", "time")
    available = [pos for pos in positions if is_valid_pillar(pillars.get(pos))]
    if (not _version_one(section) or section.get("rule_version") != "natal-relations-v1"
            or not isinstance(coverage, dict)
            or coverage.get("available_positions") != available
            or coverage.get("complete") is not (len(available) == 4)):
        return False

    seen_ids = set()
    available_set = set(available)

    def valid_item(item):
        if not all(_nonempty_text(item.get(key)) for key in (
            "id", "row", "group", "kind", "label", "short_label", "summary"
        )):
            return False
        if item["id"] in seen_ids:
            return False
        spec = _RELATION_SPEC.get(item["kind"])
        if spec is None or (item["row"], item["group"]) != spec[:2]:
            return False
        pos, chars, korean = item.get("positions"), item.get("chars"), item.get("chars_korean")
        if (not _strings(pos) or not _strings(chars) or not _strings(korean)
                or len(pos) not in spec[2] or len(chars) != len(pos) or len(korean) != len(pos)
                or any(not _nonempty_text(ch) for ch in chars)
                or any(not _nonempty_text(ko) for ko in korean)
                or len(set(pos)) != len(pos) or not set(pos) <= available_set):
            return False
        char_index = 0 if item["row"] == "stem" else 1
        if any(pillars[p][char_index] != ch for p, ch in zip(pos, chars, strict=True)):
            return False
        seen_ids.add(item["id"])
        return True

    return _records(section.get("items"), valid_item)


def _integer_fields(record, *keys):
    return all(type(record.get(key)) is int for key in keys)


_CHART_PILLAR = re.compile(r"[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]")


def _chart_pillar(value):
    return isinstance(value, str) and _CHART_PILLAR.fullmatch(value) is not None


def _period_pillar(record):
    return (_chart_pillar(record.get("pillar"))
            and _string_fields(record, "pillar_korean", "ten_god", "stem_element", "branch_element"))


def _valid_dayun(section):
    cycles = section.get("cycles")
    index = section.get("current_index")
    if not _strings(section.get("summary")) or not _integer_fields(section, "current_year"):
        return False
    if "current_index" in section and index is None:
        return cycles == []
    return (type(index) is int and _records(cycles, lambda cycle: _period_pillar(cycle)
                                            and _integer_fields(cycle, "index", "start_year", "end_year", "age_from", "age_to")
                                            and cycle.get("is_current") is True and cycle["index"] == index
                                            and cycle["start_year"] <= section["current_year"] <= cycle["end_year"])
            and len(cycles) == 1)


def _valid_seun(section):
    year, months = section.get("seun"), section.get("months")
    index, as_of = section.get("current_month_index"), section.get("as_of")
    return (isinstance(year, dict) and _period_pillar(year) and _integer_fields(year, "year")
            and _iso_day(year.get("start_date")) and _iso_day(year.get("end_date"))
            and type(index) is int and 0 <= index <= 11 and _iso_day(as_of)
            and _strings(section.get("summary"))
            and _records(months, lambda month: _period_pillar(month) and _nonempty_text(month.get("label"))
                         and _integer_fields(month, "index", "order") and month["index"] == index
                         and month["order"] == index + 1 and month.get("is_current") is True
                         and _iso_day(month.get("start_date")) and _iso_day(month.get("end_date"))
                         and year["start_date"] <= month["start_date"] <= as_of <= month["end_date"] <= year["end_date"])
            and len(months) == 1)


def _valid_ziwei(section):
    palaces = section.get("palaces")
    age, reference = section.get("nominal_age"), section.get("reference_date")
    return (((reference == "" and age is None) or (_iso_day(reference) and type(age) is int and age >= 1))
            and _records(palaces, lambda palace: palace.get("id") == "ming"
                         and _nonempty_text(palace.get("name"))
                         and _string_fields(palace, "hanja", "domain", "branch", "branch_korean",
                                            "ganzhi_korean", "daxian_ganzhi_korean", "reading")
                         and _chart_pillar(palace.get("ganzhi")) and _chart_pillar(palace.get("daxian_ganzhi"))
                         and _integer_fields(palace, "order", "branch_index", "daxian_age_from", "daxian_age_to")
                         and palace["order"] == 1 and 0 <= palace["branch_index"] <= 11
                         and palace["daxian_age_from"] <= palace["daxian_age_to"]
                         and all(isinstance(palace.get(key), bool)
                                 for key in ("is_body_palace", "is_empty", "is_current_daxian"))
                         and _records(palace.get("main_stars"), lambda star: _nonempty_text(star.get("hanja"))
                                      and _nonempty_text(star.get("korean"))
                                      and _string_fields(star, "brightness", "brightness_label", "sihua"))
                         and palace["is_empty"] == (not palace["main_stars"])
                         and (not palace["is_current_daxian"] or
                              age is not None and palace["daxian_age_from"] <= age <= palace["daxian_age_to"]))
            and len(palaces) == 1)


def _valid_solar_correction(section):
    if not isinstance(section.get("applied"), bool):
        return False
    if section.get("civil_time") and not isinstance(section["civil_time"], str):
        return False
    if not section["applied"]:
        return True
    changes = section.get("pillar_changes")
    return (_string_fields(section, "true_solar_time")
            and all(_finite_number(section.get(key)) for key in (
                "longitude", "standard_meridian", "longitude_offset_minutes", "equation_of_time_minutes",
                "daylight_saving_minutes", "total_offset_minutes"))
            and isinstance(changes, dict) and all(isinstance(change, dict) and _string_fields(change, "before", "after")
                                                  for change in changes.values()))


def _cacheable_chart(result):
    elements = result.get("elements")
    if (result.get("ok") is not True or result.get("computed") is not True
            or not isinstance(result.get("pillars"), dict) or not result["pillars"]
            or not isinstance(elements, dict) or not all(_finite_number(value) for value in elements.values())
            or not _strings(result.get("warnings"))):
        return False
    if ("time_frame" in result or "premium_intro" in result) and not (
        cacheable_time_frame(result.get("time_frame")) and valid_premium_intro(result.get("premium_intro"))
    ):
        return False
    for key, valid in (("dayun", _valid_dayun), ("seun", _valid_seun), ("ziwei", _valid_ziwei)):
        section = result.get(key)
        if section is not None and (not isinstance(section, dict) or not _version_one(section)
                                    or section.get("rule_version") != f"{key}-display-v1"
                                    or section.get("status") not in ("ready", "insufficient_input")
                                    or (section.get("status") == "ready" and not valid(section))):
            return False

    validators = {
        "natal_summary": lambda section: _string_fields(section, "headline", "disclaimer")
        and _records(section.get("lines"), lambda row: _string_fields(row, "label", "text", "basis")),
        "natal_profile": _valid_natal_profile,
        "natal_markers": lambda section: isinstance(section.get("coverage"), dict)
        and _strings(section["coverage"].get("available_positions"))
        and _records(section.get("rules"), _valid_marker_rule),
        "natal_relations": lambda section: _valid_natal_relations(section, result["pillars"]),
        "natal_marker_reading": _valid_marker_reading,
        "solar_time_correction": _valid_solar_correction,
    }
    return all(key not in result or result[key] is None or (isinstance(result[key], dict) and valid(result[key]))
               for key, valid in validators.items())


_PERSPECTIVES = {"bazi", "ziwei", "western", "vedic", "qimen"}
_TEMPORARY_READING_FAILURE = "이 체계는 지금 계산하지 못했어요."


def _cacheable_integrated(result):
    text, methods = result.get("text"), result.get("methods")
    if (result.get("ok") is not True or result.get("computed") is not True or not _version_one(result)
            or result.get("scope") != "natal" or result.get("kind") != "integrated"
            or not _nonempty_text(text) or len(text) > 100000 or not isinstance(result.get("title"), str)
            or not isinstance(result.get("cross_summary", ""), str)
            or not _strings(result.get("summary")) or not _strings(result.get("limitations"))):
        return False
    if not (_records(methods, lambda row: _string_fields(row, "method", "label", "reason")
                     and isinstance(row.get("takeaway", ""), str) and isinstance(row.get("used_in_reading"), bool)
                     and row.get("status") in ("ready", "partial", "unavailable")
                     and not row["reason"].startswith(_TEMPORARY_READING_FAILURE))
            and len(methods) == len(_PERSPECTIVES) and {row["method"] for row in methods} == _PERSPECTIVES):
        return False

    facts = result.get("evidence")
    if not _records(facts, lambda row: _string_fields(row, "id", "method", "label", "value")
                    and row["method"] in _PERSPECTIVES):
        return False
    evidence = {row["id"]: row["method"] for row in facts}
    if len(evidence) != len(facts):
        return False

    def valid_claim(claim):
        return (_string_fields(claim, "id", "text", "method", "rule_id") and claim["method"] in _PERSPECTIVES
                and claim.get("time_scope") == "natal" and _strings(claim.get("evidence_ids"))
                and bool(claim["evidence_ids"]) and all(evidence.get(key) == claim["method"] for key in claim["evidence_ids"]))

    def valid_theme(theme):
        claims = theme.get("claims")
        if not _string_fields(theme, "id", "title", "summary") or not _records(claims, valid_claim):
            return False
        claim_ids = {claim["id"] for claim in claims}
        return len(claim_ids) == len(claims) and all(
            _records(theme.get(key), lambda row: _string_fields(row, "text") and _strings(row.get("claim_ids"))
                     and claim_ids.issuperset(row["claim_ids"]) and _strings(row.get("methods"))
                     and _PERSPECTIVES.issuperset(row["methods"]))
            for key in ("agreements", "differences"))

    return _records(result.get("themes"), valid_theme)


_CONFIG_CONTROL = r"[\x00-\x1f\x7f-\x9f\u2028\u2029]"
_CONFIG_ENV_ARTIFACT = re.compile(rf"{_CONFIG_CONTROL}|HARUJIDO_|HERMES_|[A-Z][A-Z0-9_]{{2,}}=")
_SWALLOWED_ENV_ASSIGNMENT = re.compile(rf"{_CONFIG_CONTROL}|HARUJIDO_WEB_|[A-Z][A-Z0-9]*_[A-Z0-9_]+=")
_CONFIG_PLACEHOLDER = re.compile(
    r"미기재|운영\s*전\s*입력|입력\s*예정|판매\s*전\s*확정|보완\s*예정|\{\{.*?\}\}|\b(?:TODO|TBD|FIXME|PLACEHOLDER|CHANGEME)\b",
    re.IGNORECASE,
)
_BUSINESS_LABELS = re.compile(r"(?:상호|대표자|사업자등록번호|주소){2,}")
_INVALID_DOMAIN = re.compile(r"\.invalid(?![A-Za-z0-9-]|\.[A-Za-z0-9-])", re.IGNORECASE | re.ASCII)
_WHOIS_PROXY_EMAIL = re.compile(
    r"@(?:[^\s@.]+\.)*(?:whoisprivacyservices|whoisguard|privacyprotect|domainsbyproxy|"
    r"contactprivacy|withheldforprivacy|whoisproxy|privacyguardian)\.[a-z0-9-]+",
    re.IGNORECASE,
)
_DOMAIN_DOTS = str.maketrans("\u3002\uff0e\uff61", "...")
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ORIGIN_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Zs"}
_PRIVACY_KEYS = ("OPERATOR_NAME", "OPERATOR_BUSINESS_INFO", "PRIVACY_OFFICER",
                 "PRIVACY_CONTACT", "HOSTING_INFO", "PRIVACY_EFFECTIVE_DATE")
_OPTIONAL_BUSINESS_KEYS = ("MAIL_ORDER_NUMBER", "SUPPORT_PHONE")
_FEATURE_FLAGS = ("INTEGRATED_ENABLED", "BIRTH_LOCATION_ENABLED", "QIMEN_ENABLED", "CONCERN_PREVIEW_ENABLED",
                  "STARS_ENABLED")
_SECRET_ENV_NAME = "HARUJIDO_WEB_SECRET"
_WEB_ENV_KEYS = {
    "SECRET_KEY": _SECRET_ENV_NAME,
    "WEB_STORE": "HARUJIDO_WEB_STORE",
    "TRUSTED_PROXY_HOPS": "HARUJIDO_WEB_TRUSTED_PROXY_HOPS",
    **{key: f"HARUJIDO_WEB_{key}" for key in (
        "PUBLIC_ORIGIN", "VERSION", *_PRIVACY_KEYS, *_OPTIONAL_BUSINESS_KEYS, *_FEATURE_FLAGS
    )},
}


def _privacy_setting_forms(value):
    normalized = "".join(ch for ch in value if category(ch) != "Cf").translate(_DOMAIN_DOTS).strip()
    folded = normalize("NFKC", normalized).translate(_DOMAIN_DOTS)
    return normalized, folded


def _has_unbalanced_single_quotes(value):
    in_quote = False
    for index, char in enumerate(value):
        if char != "'":
            continue
        prev = value[index - 1] if index else ""
        nxt = value[index + 1:index + 2]
        if prev.isascii() and prev.isalpha() and nxt.isascii() and nxt.isalpha():
            continue
        prev2 = value[index - 2] if index >= 2 else ""
        if (not in_quote and prev2.isascii() and prev2.isalpha() and prev in ("s", "S")
                and nxt in (" ", "\t", ".", ",", ";", ":", ")")):
            continue
        in_quote = not in_quote
    return in_quote


def _has_broken_quotes(value):
    return (value.startswith("'") or value.endswith("'")
            or (value.startswith('"') and value.endswith('"'))
            or value.count('"') % 2 != 0 or _has_unbalanced_single_quotes(value))


def _has_privacy_env_artifact(raw, normalized, folded):
    return (any(_CONFIG_ENV_ARTIFACT.search(value) for value in (raw, normalized, folded))
            or _has_broken_quotes(normalized))


def _valid_public_privacy_setting(value):
    if not isinstance(value, str):
        return False
    normalized, folded = _privacy_setting_forms(value)
    if not normalized or _has_privacy_env_artifact(value, normalized, folded):
        return False
    return not any(
        _CONFIG_PLACEHOLDER.search(form) or _BUSINESS_LABELS.fullmatch(re.sub(r"[\W_]+", "", form))
        or _INVALID_DOMAIN.search(form) or _WHOIS_PROXY_EMAIL.search(form)
        for form in (normalized, folded)
    )


def _is_canonical_base64(value):
    if not value.isascii() or len(value) % 4 != 0 or not value.endswith("="):
        return False
    encoded = value.encode("ascii")
    for altchars, encoder in ((None, base64.b64encode), (b"-_", base64.urlsafe_b64encode)):
        try:
            raw = base64.b64decode(encoded, altchars=altchars, validate=True)
        except ValueError:
            continue
        if encoder(raw) == encoded:
            return True
    return False


def _is_corrupted_secret(value):
    if re.search(rf"{_CONFIG_CONTROL}|HARUJIDO_WEB_|HERMES_", value):
        return True
    if not _SWALLOWED_ENV_ASSIGNMENT.search(value):
        return False
    return not _is_canonical_base64(value)


def _validate_env_corruption(config, remaining_env, overrides):
    corrupted = []
    for key in (*_PRIVACY_KEYS, *_OPTIONAL_BUSINESS_KEYS):
        value = config[key]
        if isinstance(value, str) and value:
            normalized, folded = _privacy_setting_forms(value)
            if _has_privacy_env_artifact(value, normalized, folded) or (not normalized and value.strip()):
                corrupted.append(_WEB_ENV_KEYS[key])
    secret = config["SECRET_KEY"]
    if isinstance(secret, str) and _is_corrupted_secret(secret):
        corrupted.append(_SECRET_ENV_NAME)
    for key in ("VERSION", "WEB_STORE", "TRUSTED_PROXY_HOPS", *_FEATURE_FLAGS):
        value = config[key]
        if key == "WEB_STORE" and isinstance(value, os.PathLike):
            value = os.fsdecode(value)
        if isinstance(value, str) and _SWALLOWED_ENV_ASSIGNMENT.search(value):
            corrupted.append(_WEB_ENV_KEYS[key])
    corrupted.extend(
        key for key, value in sorted(remaining_env.items())
        if key not in overrides and _SWALLOWED_ENV_ASSIGNMENT.search(value)
    )
    if corrupted:
        raise RuntimeError("Corrupted Harujido environment settings: " + ", ".join(corrupted))


def _stable_idna_spelling(value):
    return all(ch.isascii() or (ch == ch.casefold() and ch == normalize("NFKC", ch)) for ch in value)


def _valid_punycode_label(label):
    payload = label.removeprefix("xn--")
    decoded = payload.encode("ascii").decode("punycode")
    if (not decoded or decoded.isascii() or decoded.encode("punycode").decode("ascii") != payload
            or decoded != normalize("NFC", decoded) or category(decoded[0]).startswith("M")
            or decoded.startswith("-") or decoded.endswith("-") or decoded[2:4] == "--"):
        return False
    for ch in decoded.translate(_DOMAIN_DOTS):
        if ch.isascii():
            if not ("a" <= ch <= "z" or "0" <= ch <= "9" or ch == "-"):
                return False
        elif (category(ch) in _ORIGIN_FORBIDDEN_CATEGORIES
              or (ch not in ("\u00df", "\u03c2") and not _stable_idna_spelling(ch))):
            return False

    # Preserve sharp s and final sigma while checking the rest with the IDNA2003 codec.
    masked = decoded.replace("\u00df", "a").replace("\u03c2", "a")
    if masked.isascii():
        return True
    try:
        return masked.encode("idna").decode("idna") == masked
    except UnicodeError:
        return False


def _ascii_origin_label(label):
    ascii_label = label.lower()
    if not label.isascii():
        if not _stable_idna_spelling(label):
            raise ValueError
        ascii_label = ascii_label.encode("idna").decode("ascii").lower()
        if ascii_label.encode("ascii").decode("idna") != label.lower():
            raise ValueError
    if not _DNS_LABEL.fullmatch(ascii_label) or (ascii_label.startswith("xn--") and not _valid_punycode_label(ascii_label)):
        raise ValueError
    return ascii_label


def _normalize_public_origin(origin):
    error = "HARUJIDO_WEB_PUBLIC_ORIGIN must be an HTTPS origin without a path"
    # urlsplit strips some control characters, so inspect the original setting first.
    if (not isinstance(origin, str) or not origin or _CONFIG_ENV_ARTIFACT.search(origin)
            or _CONFIG_PLACEHOLDER.search(origin) or re.search(r"""[\s"'\\%?#@]""", origin)
            or any(category(ch) in _ORIGIN_FORBIDDEN_CATEGORIES for ch in origin)):
        raise RuntimeError(error)
    try:
        parsed = urlsplit(origin)
        port = parsed.port
        raw_host = parsed.hostname or ""
        # Check the original spelling too, since urlsplit lowercases .hostname.
        if (parsed.scheme != "https" or parsed.netloc.startswith("[") or parsed.netloc.endswith(":")
                or parsed.path not in ("", "/") or (port is not None and not 1 <= port <= 65535)
                or not _stable_idna_spelling(parsed.netloc)):
            raise ValueError
        ascii_labels = [_ascii_origin_label(label) for label in raw_host.removesuffix(".").split(".")]
        domain = ".".join(ascii_labels)
        hostname = domain + ("." if raw_host.endswith(".") else "")
        # Browsers also parse 0x with no following digits as an IPv4 number.
        if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", ascii_labels[-1]):
            if str(IPv4Address(domain)) != domain:
                raise ValueError
            hostname = domain
    except ValueError:  # Includes UnicodeError from hostname decoding.
        raise RuntimeError(error) from None
    if len(domain) > 253 or ("." + domain).endswith((".invalid", ".example.com", ".example.net", ".example.org")):
        raise RuntimeError(error)
    port_part = f":{port}" if port is not None and port != 443 else ""
    return hostname, f"https://{hostname}{port_part}"


def _parse_trusted_proxy_hops(value, *, from_override: bool) -> int:
    if from_override:
        if type(value) is int and 0 <= value <= 8:
            return value
    elif isinstance(value, str):
        if value == "":
            return 0
        if re.fullmatch(r"[0-8]", value):
            return int(value)
    raise RuntimeError("HARUJIDO_WEB_TRUSTED_PROXY_HOPS must be an integer between 0 and 8")


def _parse_trusted_proxies(values) -> frozenset:
    error = "TRUSTED_PROXIES must contain valid IP addresses"
    if isinstance(values, (str, bytes)):
        raise RuntimeError(error)
    try:
        proxies = set()
        for raw in values:
            if isinstance(raw, str):
                ip = _parse_ip(raw)
            elif isinstance(raw, (IPv4Address, IPv6Address)) and not getattr(raw, "scope_id", None):
                ip = getattr(raw, "ipv4_mapped", None) or raw
            else:
                ip = None
            if ip is None:
                raise ValueError
            proxies.add(ip)
        return frozenset(proxies)
    except (TypeError, ValueError):
        raise RuntimeError(error) from None


def _parse_ip(raw):
    if not isinstance(raw, str) or not raw or raw != raw.strip() or "%" in raw:
        return None
    try:
        ip = ip_address(raw)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _peer_bucket_key(ip):
    if isinstance(ip, IPv4Address):
        return str(ip)
    return str(IPv6Network((ip, 64), strict=False))


def _rate_limit_peer(remote_addr, xff_headers, trusted_proxy_hops, trusted_proxies) -> str:
    remote_ip = _parse_ip(remote_addr)
    if remote_ip is None:
        return "unknown"
    if trusted_proxy_hops == 0 or remote_ip not in trusted_proxies:
        return _peer_bucket_key(remote_ip)
    if sum(len(header) for header in xff_headers) > 8192:
        return _peer_bucket_key(remote_ip)
    entries = [part.strip(" \t") for header in xff_headers for part in header.split(",")]
    if len(entries) >= trusted_proxy_hops:
        candidate = _parse_ip(entries[-trusted_proxy_hops])
        if candidate is not None:
            return _peer_bucket_key(candidate)
    return _peer_bucket_key(remote_ip)


def create_app(config=None):
    static = Path(__file__).parent / "static"
    app = Flask(__name__, static_folder=None, template_folder="static")
    app.config.update(
        COOKIE_SECURE=True, COOKIE_NAME="harujido_session", SESSION_LIFETIME=90 * 86400,
        MAX_CONTENT_LENGTH=8192, MAX_FORM_PARTS=20,
        NOW=None,
        CLEANUP_INTERVAL=60,
        CALCULATION_WAIT_SECONDS=5.0,
        READING_CACHE_MAX_SESSIONS=256, READING_CACHE_MAX_BYTES=32 * 1024 * 1024,
        READING_CACHE_TTL_SECONDS=86400,
        RATE_LIMIT_REQUESTS=120, RATE_LIMIT_WINDOW=60, RATE_LIMIT_CAPACITY=4096,
        RATE_LIMIT_INGRESS_REQUESTS=3600,
        FEEDBACK_RATE_LIMIT_REQUESTS=20, FEEDBACK_RATE_LIMIT_WINDOW=600,
        TRUSTED_PROXY_HOPS=0, TRUSTED_PROXIES=("127.0.0.1", "::1"),
    )
    remaining_env = {key: value for key, value in os.environ.items() if key.startswith("HARUJIDO_")}
    for key, env_key in _WEB_ENV_KEYS.items():
        app.config[key] = remaining_env.pop(env_key, "development" if key == "VERSION" else "")
    overrides = config or {}
    app.config.update(overrides)
    valid_effective_date = _iso_day(app.config["PRIVACY_EFFECTIVE_DATE"])
    public_origin = app.config["PUBLIC_ORIGIN"]
    if public_origin != "":
        host_for_trusted, public_origin = _normalize_public_origin(public_origin)
        app.config["PUBLIC_ORIGIN"] = public_origin
        # Configure the public address explicitly; never trust client-supplied proxy headers.
        app.config["TRUSTED_HOSTS"] = [host_for_trusted, "127.0.0.1", "localhost"]
        invalid_privacy = [
            _WEB_ENV_KEYS[key] for key in _PRIVACY_KEYS
            if not _valid_public_privacy_setting(app.config[key])
            or (key == "PRIVACY_EFFECTIVE_DATE" and not valid_effective_date)
        ]
        for key in _OPTIONAL_BUSINESS_KEYS:
            value = app.config[key]
            if value != "" and not _valid_public_privacy_setting(value):
                invalid_privacy.append(_WEB_ENV_KEYS[key])
        if invalid_privacy:
            raise RuntimeError(
                "HARUJIDO_WEB_PUBLIC_ORIGIN requires valid, non-empty privacy settings: "
                + ", ".join(invalid_privacy)
            )
    # A broken EnvironmentFile value may absorb the origin or be erased by normalization.
    _validate_env_corruption(app.config, remaining_env, overrides)
    trusted_proxy_hops = _parse_trusted_proxy_hops(
        app.config["TRUSTED_PROXY_HOPS"], from_override="TRUSTED_PROXY_HOPS" in overrides,
    )
    trusted_proxies = _parse_trusted_proxies(app.config["TRUSTED_PROXIES"])
    if trusted_proxy_hops and not trusted_proxies:
        raise RuntimeError("TRUSTED_PROXIES must contain valid IP addresses")
    app.config.update(TRUSTED_PROXY_HOPS=trusted_proxy_hops, TRUSTED_PROXIES=trusted_proxies)
    # Environment opt-in is exactly "1"; Python callers must supply actual True.
    for flag in _FEATURE_FLAGS:
        value = app.config[flag]
        app.config[flag] = value is True if flag in overrides else value == "1"
    if len(app.config["SECRET_KEY"]) < 32 or not app.config["WEB_STORE"]:
        raise RuntimeError("Set HARUJIDO_WEB_SECRET (at least 32 characters) and a separate HARUJIDO_WEB_STORE path")
    if public_origin and not app.config["COOKIE_SECURE"]:
        raise RuntimeError("Public hosting requires secure session cookies")
    if not valid_effective_date:
        app.config["PRIVACY_EFFECTIVE_DATE"] = ""
    limiter = FixedWindowLimiter(
        app.config["RATE_LIMIT_REQUESTS"], app.config["RATE_LIMIT_WINDOW"],
        app.config["RATE_LIMIT_CAPACITY"],
    )
    app.extensions["harujido_rate_limiter"] = limiter
    ingress = FixedWindowLimiter(
        app.config["RATE_LIMIT_INGRESS_REQUESTS"], app.config["RATE_LIMIT_WINDOW"],
        app.config["RATE_LIMIT_CAPACITY"],
    )
    app.extensions["harujido_ingress_limiter"] = ingress
    feedback_limiter = FixedWindowLimiter(
        app.config["FEEDBACK_RATE_LIMIT_REQUESTS"], app.config["FEEDBACK_RATE_LIMIT_WINDOW"],
        app.config["RATE_LIMIT_CAPACITY"],
    )
    app.extensions["harujido_feedback_limiter"] = feedback_limiter

    def current_day():
        return metrics.metric_day(app.config["NOW"])

    store = WebStore(app.config["WEB_STORE"])
    store.purge_expired(today=current_day())
    app.extensions["harujido_store"] = store

    def reading_cache_ttl():
        return min(app.config["READING_CACHE_TTL_SECONDS"], app.config["SESSION_LIFETIME"])

    reading_cache = SessionReadingCache(
        max_sessions=app.config["READING_CACHE_MAX_SESSIONS"],
        max_bytes=app.config["READING_CACHE_MAX_BYTES"],
        default_ttl=reading_cache_ttl(),
    )
    app.extensions["harujido_reading_cache"] = reading_cache
    if app.config.get("START_CLEANUP", not app.testing):
        stop = threading.Event()
        def cleanup():
            while not stop.wait(app.config["CLEANUP_INTERVAL"]):
                try:
                    store.purge_expired(today=current_day())
                    reading_cache.purge_expired(live_check=store.existing_session_ids)
                except Exception:
                    app.logger.error("harujido-web: expired session cleanup failed")
        worker = threading.Thread(target=cleanup, name="harujido-web-cleanup", daemon=True)
        worker.start()
        app.extensions["harujido_cleanup"] = (stop, worker)
    calculations = threading.BoundedSemaphore(4)
    # A browser that switches views cancels its request, but the calculation it
    # started still finishes here and holds a slot. Waiting briefly for a slot
    # turns that overlap into a slower answer instead of a "busy" failure that
    # would replace the visitor's reading. The wait stays bounded so overload is
    # still refused rather than queued without end.
    app.extensions["harujido_calculations"] = calculations

    def error(code, text, status, field=None):
        return jsonify(ok=False, computed=False, error=code, text=text, **({"field": field} if field else {})), status

    def csrf(token):
        return hmac.new(app.config["SECRET_KEY"].encode(), token.encode(), hashlib.sha256).hexdigest()

    def state_tag(token, profile):
        fingerprint = profile_fingerprint(profile) if profile else ""
        message = f"state:{store.key(token)}:{fingerprint}".encode()
        return hmac.new(app.config["SECRET_KEY"].encode(), message, hashlib.sha256).hexdigest()[:32]

    def state_response(response, token, profile, *, day=None):
        response.headers["X-Harujido-State"] = state_tag(token, profile)
        if profile:
            response.headers["X-Harujido-Reading-Day"] = day or service.local_today(
                profile, now=app.config["NOW"]).isoformat()
        return response

    def expired_session(code="session_expired"):
        reading_cache.invalidate(store.key(g.token))
        return error(code, "이용 세션이 만료됐습니다. 화면을 새로고침해 주세요.", 401)

    def limited_response(decision):
        response = jsonify(ok=False, computed=False, error=decision.error,
                           text="요청이 많습니다. 잠시 후 다시 시도해 주세요.")
        response.status_code = 429
        response.headers["Retry-After"] = str(decision.retry_after)
        return response

    def measure(token, event, view):
        try:
            store.record_event(token, current_day(), event, view)
        except Exception:
            # Measurement must not break registration or expose the input in logs.
            app.logger.warning("harujido-web: measurement unavailable")

    def persist_session():
        # Call only after the action, its origin and its input have been checked.
        if g.record.get("pending"):
            if not store.persist(g.token, today=current_day()):
                return False
            measure(g.token, *metrics.VISIT)
        return True

    def current_today_layout(view):
        return view in (metrics.EVIDENCE_FIRST, metrics.WIDE)

    def todays_choices(token, day):
        found = {"day": day, "premium_interest": [], "product_sample_interest": []}
        submitted = []
        try:
            for event, view in store.interests(token, day) if token else ():
                # Retired labels stay in old receipts; never offer them to the page.
                if event == feedback.RECEIPT:
                    if view == feedback.CAMPAIGN:
                        submitted.append(view)
                elif view in metrics.CLIENT_EVENTS[event]:
                    found[event].append(view)
        except Exception:
            # Display only: an unknown state must not block the session.
            app.logger.warning("harujido-web: interest state unavailable")
        return found, {"day": day, "campaigns": submitted}

    @app.before_request
    def boundaries():
        if not request.path.startswith("/api/"):
            return
        if isinstance(request.routing_exception, HTTPException):
            raise request.routing_exception
        if request.endpoint == "qimen_now" and not app.config["QIMEN_ENABLED"]:
            return error("feature_unavailable", "아직 제공하지 않는 풀이입니다.", 404)
        if request.endpoint == "concern_reading" and not app.config["CONCERN_PREVIEW_ENABLED"]:
            return error("feature_unavailable", "아직 제공하지 않는 프리뷰입니다.", 404)
        # A separate, higher transport ceiling bounds database lookups, including
        # forged cookies. Normal sessions behind one proxy have distinct budgets.
        peer = ("peer", _rate_limit_peer(
            request.remote_addr, request.headers.getlist("X-Forwarded-For"),
            trusted_proxy_hops, trusted_proxies,
        ))
        ingress_decision = ingress.consume(peer)
        if ingress_decision.error:
            return limited_response(ingress_decision)
        # The current board and recipient invite lookups use the peer budget
        # and need no session data, even when the browser sends its cookie.
        invite_lookup = request.endpoint in {"preview_compat_invite", "read_compat_invite"}
        session_free = invite_lookup or request.endpoint == "qimen_now"
        token = "" if session_free else request.cookies.get(app.config["COOKIE_NAME"], "")
        try:
            g.token, g.record = token, None if session_free else store.find(token)
        except Exception:
            if request.path == "/api/events" and request.method == "POST":
                return error("interest_unavailable", "관심을 기록하지 못했습니다. 잠시 후 다시 눌러 주세요.", 503)
            if request.path == "/api/feedback" and request.method == "POST":
                return error("feedback_unavailable", "의견을 기록하지 못했습니다. 잠시 후 다시 눌러 주세요.", 503)
            raise
        if not session_free and token and g.record is None:
            reading_cache.invalidate(store.key(token))
        # Only a live server-side session earns its own budget. Forged/expired
        # cookies stay in the peer budget selected above.
        identity = ("session", store.key(token)) if g.record is not None else peer
        decision = limiter.consume(identity)
        if decision.error:
            return limited_response(decision)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if invite_lookup:
                if not request.is_json:
                    return error("invalid_request", "요청 형식을 확인해 주세요.", 415)
            else:
                if g.record is None:
                    return error("session_required", "이용 세션이 만료됐습니다. 화면을 새로고침해 주세요.", 401)
                supplied_csrf = request.headers.get("X-CSRF-Token", "")
                if not supplied_csrf.isascii() or not hmac.compare_digest(supplied_csrf, csrf(token)):
                    return error("csrf_invalid", "요청을 확인하지 못했습니다. 화면을 새로고침해 주세요.", 403)
            origin = request.headers.get("Origin")
            expected_origin = public_origin or request.host_url.rstrip("/")
            needs_origin = request.endpoint in {"invite_reading", "new_year_keyword", "sundial", "submit_feedback"}
            if (origin or needs_origin) and (origin or "").rstrip("/") != expected_origin:
                return error("origin_invalid", "요청한 화면의 주소를 확인해 주세요.", 403)
            if request.endpoint == "submit_feedback":
                # Bound repeated submissions even when a client rotates session cookies.
                decision = feedback_limiter.consume(peer)
                if decision.error:
                    return limited_response(decision)

    def accepts_gzip():
        return request.accept_encodings.best_match(("gzip", "identity")) == "gzip"

    @app.after_request
    def private_response(response):
        # These first-screen bodies contain public markup or the calculated
        # reading. The session bootstrap has its own response with a CSRF token.
        if (request.endpoint in {"index", "chart", "reading", "integrated_reading",
                                 "concern_preview_page", "concern_reading", "new_year_page",
                                 "sundial_page", "yut_page", "stars_page"}
                and response.status_code == 200 and response.content_length):
            response.vary.add("Accept-Encoding")
            if accepts_gzip():
                response.set_data(gzip.compress(response.get_data(), compresslevel=6, mtime=0))
                response.headers["Content-Encoding"] = "gzip"
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        })
        if request.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
        if public_origin or request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        page = metrics.PAGE_VIEWS.get(request.endpoint)
        if (page and request.method == "GET" and response.status_code == 200 and response.mimetype == "text/html"
                and not metrics.is_known_crawler(request.headers.get("User-Agent"))):
            try:
                store.record_page_view(current_day(), page)
            except Exception:
                app.logger.warning("harujido-web: page measurement unavailable")
        return response

    @app.errorhandler(Exception)
    def fail_closed(exc):
        # Do not expose traceback, input, internal paths, or engine stderr.
        payload = dict(ok=False, computed=False, error="request_failed",
                       text="계산 결과가 아님\n요청을 처리하지 못했습니다. 입력을 확인하거나 잠시 후 다시 시도해 주세요.")
        if isinstance(exc, HTTPException):
            # Retain protocol headers such as 405 Allow while replacing the
            # framework's body, which can contain reflected client input.
            response = exc.get_response()
            response.set_data(app.json.dumps(payload))
            response.content_type = "application/json"
            return response
        return jsonify(payload), 500

    def calculation_slot(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not calculations.acquire(timeout=app.config["CALCULATION_WAIT_SECONDS"]):
                return error("busy", "계산 결과가 아님\n계산 요청이 많습니다. 잠시 후 다시 시도해 주세요.", 503)
            try:
                return fn(*args, **kwargs)
            finally:
                calculations.release()
        return wrapped

    def require_profile_session(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if g.record is None:
                return error("session_required", "계산 결과가 아님\n화면을 새로고침해 주세요.", 401)
            if not g.record["profile"]:
                return error("profile_required", "계산 결과가 아님\n출생정보를 먼저 등록해 주세요.", 409)
            return fn(*args, **kwargs)
        return wrapped

    def require_profile(fn):
        @wraps(fn)
        def checked(*args, **kwargs):
            # The visible birthday must match the profile used for a one-off
            # reading, even if the browser cannot relay changes between tabs.
            expected = request.headers.get("X-Harujido-State")
            profile = g.record["profile"]
            if expected is not None and (not expected.isascii()
                                         or not hmac.compare_digest(expected, state_tag(g.token, profile))):
                return error("profile_changed", "출생정보가 변경되었습니다. 다시 시도해 주세요.", 409)
            response = fn(*args, **kwargs)
            current = store.find(g.token)
            if current is None:
                return expired_session("session_required")
            if current["profile"] != profile:
                return error("profile_changed", "출생정보가 변경되었습니다. 다시 시도해 주세요.", 409)
            return response
        return require_profile_session(calculation_slot(checked))

    def cached_reading(endpoint_key, compute_fn, *, cacheable, natal=False, status_fn=lambda _: 200):
        now = app.config["NOW"] or datetime.now(timezone.utc)
        session_id = store.key(g.token)
        profile = g.record["profile"]
        day = service.local_today(profile, now=now).isoformat()
        scope_key = "natal" if natal else day
        fp = profile_fingerprint(profile)
        expires = store.session_expires(g.token)
        if expires is None or expires <= time.time():
            return expired_session("session_required")
        cached = reading_cache.get(session_id, fp, endpoint_key, scope_key)
        if cached is not None:
            return state_response(app.response_class(cached, mimetype="application/json"), g.token, profile, day=day)
        token = reading_cache.begin_compute(session_id)
        try:
            if not calculations.acquire(timeout=app.config["CALCULATION_WAIT_SECONDS"]):
                if expires <= time.time():
                    return expired_session("session_required")
                return error("busy", "계산 결과가 아님\n계산 요청이 많습니다. 잠시 후 다시 시도해 주세요.", 503)
            try:
                if expires <= time.time():
                    return expired_session("session_required")
                result = compute_fn(now)
            finally:
                calculations.release()
            current = store.find(g.token)
            expires = store.session_expires(g.token)
            remaining = expires - time.time() if expires is not None else 0
            if current is None or remaining <= 0:
                return expired_session("session_required")
            if not current["profile"]:
                reading_cache.invalidate(session_id)
                return error("profile_required", "계산 결과가 아님\n출생정보를 먼저 등록해 주세요.", 409)
            if profile_fingerprint(current["profile"]) != fp:
                reading_cache.invalidate_if_profile(session_id, fp)
                return error("profile_changed", "출생정보가 변경되었습니다. 다시 시도해 주세요.", 409)
            status = status_fn(result)
            try:
                payload = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except ValueError:
                return error("calculation_unavailable", "풀이를 계산하지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
            remaining = expires - time.time()
            if remaining <= 0:
                return expired_session("session_required")
            if status == 200 and cacheable(result):
                ttl = min(app.config["READING_CACHE_TTL_SECONDS"], remaining)
                reading_cache.put(session_id, fp, endpoint_key, scope_key, payload,
                                  token=token, ttl=ttl, expires_at=expires)
            response = app.response_class(payload, status=status, mimetype="application/json")
            return state_response(response, g.token, profile, day=day) if status == 200 else response
        finally:
            reading_cache.end_compute(session_id, token)

    def require_integrated(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not app.config["INTEGRATED_ENABLED"]:
                return error("feature_unavailable", "아직 제공하지 않는 풀이입니다.", 404)
            return fn(*args, **kwargs)
        return wrapped

    # This tree is also Flask's template folder. Publish only direct children
    # of the designated directories, and only in their public formats.
    asset_extensions = {
        ".": {".css", ".js"},
        "fonts": {".woff2"},
        "icons": {".png"},
        "share": {".png"},
        "2027": {".webp"},
    }
    named_assets = {
        "manifest.webmanifest", "fonts/OFL.txt", "fonts/Pretendard-OFL.txt",
        "icons/favicon.ico", "icons/favicon.svg",
        "icons/compass-full-light.svg", "icons/compass-full-dark.svg",
        "icons/compass-small-light.svg", "icons/compass-small-dark.svg",
        "icons/star-chart.svg",
    }

    @lru_cache(maxsize=32)
    def gzip_asset(path, mtime_ns):
        data = gzip.compress(path.read_bytes(), compresslevel=9, mtime=0)
        return data, hashlib.sha256(data).hexdigest()

    # Some browsers and launchers request these paths without reading <link>.
    @app.get("/favicon.ico", defaults={"filename": "icons/favicon.ico"})
    @app.get("/favicon.svg", defaults={"filename": "icons/favicon.svg"})
    @app.get("/apple-touch-icon.png", defaults={"filename": "icons/apple-touch-icon.png"})
    @app.get("/assets/<path:filename>", endpoint="static")
    def asset(filename):
        relative = Path(filename)
        path = static / relative
        if (relative.as_posix() != filename or relative.name.startswith(".")
                or (filename not in named_assets
                    and relative.suffix not in asset_extensions.get(relative.parent.as_posix(), ()))
                or path.parent.is_symlink() or path.is_symlink() or not path.is_file()):
            return error("feature_unavailable", "아직 제공하지 않는 프리뷰입니다.", 404)
        if relative.suffix not in {".css", ".js", ".svg"}:
            return send_from_directory(static, filename)
        if accepts_gzip():
            modified = path.stat()
            data, etag = gzip_asset(path, modified.st_mtime_ns)
            response = send_file(BytesIO(data), download_name=filename, etag=etag,
                                 last_modified=modified.st_mtime, conditional=True)
            response.headers["Content-Encoding"] = "gzip"
        else:
            response = send_from_directory(static, filename)
        response.vary.add("Accept-Encoding")
        return response

    def _business_context():
        mail_order = app.config["MAIL_ORDER_NUMBER"].strip() if isinstance(app.config["MAIL_ORDER_NUMBER"], str) else ""
        if not mail_order:
            return {
                "info": "",
                "mail_order_number": "",
                "contact": "",
                "phone": "",
                "line": "",
                "complete": False,
            }
        info = app.config["OPERATOR_BUSINESS_INFO"].strip() if isinstance(app.config["OPERATOR_BUSINESS_INFO"], str) else ""
        contact = app.config["PRIVACY_CONTACT"].strip() if isinstance(app.config["PRIVACY_CONTACT"], str) else ""
        phone = app.config["SUPPORT_PHONE"].strip() if isinstance(app.config["SUPPORT_PHONE"], str) else ""
        parts = []
        if info:
            parts.append(info)
        parts.append(f"통신판매업 신고번호 {mail_order}")
        if phone:
            parts.append(f"대표전화 {phone}")
        if contact:
            parts.append(f"문의 {contact}")
        return {
            "info": info,
            "mail_order_number": mail_order,
            "contact": contact,
            "phone": phone,
            "line": " · ".join(parts),
            "complete": bool(info and mail_order and contact and phone),
        }

    @app.context_processor
    def template_origin():
        return {
            "public_origin": public_origin or request.host_url.rstrip("/"),
            "business": _business_context(),
            "feedback_retention_days": feedback.RETENTION_DAYS,
            "lunar_preview_table": service.lunar_preview_table,
        }

    @app.get("/")
    def index():
        # Common metadata only: never load a session/profile for preview crawlers.
        return render_template(
            "index.html",
            integrated_enabled=app.config["INTEGRATED_ENABLED"],
            birth_location_enabled=app.config["BIRTH_LOCATION_ENABLED"],
            stars_enabled=app.config["STARS_ENABLED"],
        )

    @app.get("/preview/concern")
    @app.get("/preview/concern/")
    def concern_preview_page():
        if not app.config["CONCERN_PREVIEW_ENABLED"]:
            return error("feature_unavailable", "아직 제공하지 않는 프리뷰입니다.", 404)
        return render_template("concern-preview.html")

    @app.get("/invite/")
    def invite_page():
        # The opaque invite is in the fragment; this document is identical for everyone.
        return render_template("invite.html")

    @app.get("/2027")
    @app.get("/2027/")
    def new_year_page():
        return render_template("new-year.html", channels=sorted(metrics.ENTRY_CHANNELS),
                               feedback_max=feedback.MAX_LENGTH)

    @app.get("/sundial")
    @app.get("/sundial/")
    def sundial_page():
        return render_template("sundial.html", channels=sorted(metrics.ENTRY_CHANNELS))

    @app.get("/yut")
    @app.get("/yut/")
    def yut_page():
        # The browser throws the sticks; no draw ever reaches the server.
        return render_template("yut.html", channels=sorted(metrics.ENTRY_CHANNELS), lots=yut.LOTS, sources=yut.SOURCES)

    @app.get("/stars")
    @app.get("/stars/")
    def stars_page():
        if not app.config["STARS_ENABLED"]:
            return error("feature_unavailable", "아직 제공하지 않는 페이지입니다.", 404)
        # The browser finds the mansion; no birthday ever reaches the server.
        return render_template("stars.html", channels=sorted(metrics.ENTRY_CHANNELS), mansions=stars.MANSIONS,
                               full_moons=stars.FULL_MOONS, sources=stars.SOURCES)

    @app.get("/robots.txt")
    def robots():
        origin = public_origin or request.host_url.rstrip("/")
        body = f"User-agent: *\nDisallow: /api/\n\nSitemap: {origin}/sitemap.xml\n"
        return app.response_class(body, mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap():
        # Public, indexable pages only. Invites and previews declare noindex.
        origin = escape(public_origin or request.host_url.rstrip("/"))
        stars_path = ("/stars",) if app.config["STARS_ENABLED"] else ()
        urls = "".join(f"<url><loc>{origin}{path}</loc></url>"
                       for path in ("/", "/sundial", "/2027", "/yut", *stars_path, "/samples", "/terms", "/privacy"))
        body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
        return app.response_class(body, mimetype="application/xml")

    @app.get("/samples")
    @app.get("/samples/")
    def samples():
        # Public editorial examples: no session lookup, calculation, or profile.
        return render_template("samples.html")

    @app.get("/terms")
    @app.get("/terms/")
    def terms():
        # Public sale/refund/business/privacy notice: no session, no calculation.
        return render_template("terms.html")

    @app.get("/privacy")
    @app.get("/privacy/")
    def privacy():
        # Public privacy policy: no session lookup, no calculation, no metrics.
        return render_template(
            "privacy.html",
            privacy={key: app.config[key] or "미기재 — 운영 전 입력 예정" for key in _PRIVACY_KEYS},
            birth_location_enabled=app.config["BIRTH_LOCATION_ENABLED"],
            stars_enabled=app.config["STARS_ENABLED"],
            retention_days=(lambda days: int(days) if days.is_integer() else round(days, 2))(
                app.config["SESSION_LIFETIME"] / 86400),
            feedback_rate_window=feedback_limiter.window,
            rate_window=app.config["RATE_LIMIT_WINDOW"],
        )

    @app.get("/healthz")
    def health():
        return jsonify(status="ok", version=app.config["VERSION"])

    @app.get("/api/session")
    def bootstrap():
        day = current_day()
        token = g.token if g.record is not None else store.reserve(app.config["SESSION_LIFETIME"])
        expires = store.session_expires(token)
        if expires is None or expires <= time.time():
            return expired_session("session_required")
        if g.record is not None and not g.record.get("pending"):
            measure(token, *metrics.VISIT)
        if request.headers.get("X-Harujido-Session") == "metrics":
            # Public link arrivals only need the CSRF token, never a saved
            # profile, reading dates or a stale snapshot of today's choices.
            response = jsonify(ok=True, csrf=csrf(token))
        else:
            response = session_details(token, day)
        response.headers["X-Harujido-Session-Expires"] = str(expires)
        if g.record is None:
            response.set_cookie(app.config["COOKIE_NAME"], token, max_age=app.config["SESSION_LIFETIME"],
                                secure=app.config["COOKIE_SECURE"], httponly=True, samesite="Lax", path="/")
        return response

    def session_details(token, day):
        profile = g.record["profile"] if g.record else None
        stored_profile = profile
        if profile:
            # Older stored profiles were solar-only; do not mutate storage on read.
            profile = {"birth_calendar": "solar", "birth_leap_month": False,
                       "birth_date_input": profile["birth_date"], **profile}
        window = service.reading_window(profile, app.config["NOW"])
        interest, submitted = todays_choices(token if g.record and not g.record.get("pending") else None, day)
        response = jsonify(ok=True, profile=profile, csrf=csrf(token), storage="this_browser", retention_days=90,
                           reading_window=window, interest=interest, feedback=submitted)
        return state_response(response, token, stored_profile, day=window["min"])

    @app.post("/api/2027/keyword")
    @calculation_slot
    def new_year_keyword():
        # Single-use input, independent of any saved profile or reading cache.
        try:
            prompt = service.new_year_keyword(request.get_json(silent=True))
        except service.InvalidProfile as exc:
            return error("invalid_birth_date", str(exc), 400)
        if not prompt:
            return error("keyword_unavailable", "키워드를 계산하지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
        if store.find(g.token) is None:
            return expired_session()
        return jsonify(ok=True, computed=True, keyword=prompt["keyword"], question=prompt["question"], basis=prompt["basis"])

    @app.post("/api/sundial")
    @calculation_slot
    def sundial():
        # Like the yearly keyword: single-use input that never touches a saved profile.
        try:
            result = service.sundial(request.get_json(silent=True))
        except service.InvalidProfile as exc:
            return error("invalid_birth", str(exc), 400, getattr(exc, "field", None))
        if not result:
            return error("sundial_unavailable", "해시계 시각을 계산하지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
        if store.find(g.token) is None:
            return expired_session()
        return jsonify(ok=True, computed=True, **result)

    @app.put("/api/profile")
    def save_profile():
        source = request.headers.get("X-Harujido-Profile-Source")
        from_invite = source == "invite_recipient"
        creating = from_invite or source == "create"
        replace = source == "replace"
        # Pages opened before this contract send no source and keep the plain save.
        checked = replace or source == "edit"
        if checked:
            expected = request.headers.get("X-Harujido-State", "")
            if not g.record["profile"] or not expected.isascii() or not hmac.compare_digest(
                    expected, state_tag(g.token, g.record["profile"])):
                return error("profile_changed", "출생정보가 변경되었습니다. 다시 시도해 주세요.", 409)
        if creating and g.record["profile"]:
            return error("profile_exists", "이미 저장된 출생정보가 있습니다.", 409)
        try:
            profile = service.validate_birth(
                request.get_json(silent=True), allow_location=app.config["BIRTH_LOCATION_ENABLED"],
            )
        except service.InvalidProfile as exc:
            return error("invalid_profile", str(exc), 400, exc.field)
        if not replace and not app.config["BIRTH_LOCATION_ENABLED"] and g.record["profile"]:
            # Only an edit of the same person preserves hidden fields.
            profile.update({key: value for key, value in g.record["profile"].items()
                            if key in service.LOCATION_FIELDS})
        if not persist_session():
            return expired_session()
        if creating:
            saved = store.save(g.token, profile, only_if_empty=True)
        elif checked:
            saved = store.save(g.token, profile, expected_profile=g.record["profile"], replace=replace)
            if not saved and store.find(g.token):
                return error("profile_changed", "출생정보가 변경되었습니다. 다시 시도해 주세요.", 409)
        else:
            saved = store.save(g.token, profile)
        if not saved:
            if creating and store.find(g.token):
                return error("profile_exists", "이미 저장된 출생정보가 있습니다.", 409)
            return expired_session()
        reading_cache.invalidate(store.key(g.token))
        measure(g.token, *metrics.PROFILE_SAVED)
        if from_invite:
            measure(g.token, *metrics.INVITE_PROFILE_SAVED)
        window = service.reading_window(profile, app.config["NOW"])
        return state_response(jsonify(ok=True, profile=profile, reading_window=window), g.token, profile,
                              day=window["min"])

    @app.post("/api/events")
    def event():
        try:
            name, view = metrics.parse_event(request.get_json(silent=True))
        except ValueError:
            return error("invalid_event", "허용된 이용 단계만 기록할 수 있습니다.", 400)
        if (view == "integrated" and not app.config["INTEGRATED_ENABLED"]
                or view == metrics.STARS and not app.config["STARS_ENABLED"]):
            return error("invalid_event", "허용된 이용 단계만 기록할 수 있습니다.", 400)
        if name in (metrics.TODAY_VIEW, metrics.TODAY_EVIDENCE) and not current_today_layout(view):
            return error("invalid_event", "허용된 이용 단계만 기록할 수 있습니다.", 400)
        public_share = view in metrics.PUBLIC_SHARES and name in {"share_requested", "shared_link_visit"}
        if public_share or name in metrics.PRODUCT_SAMPLE_EVENTS or name in (metrics.TODAY_VIEW, metrics.TODAY_EVIDENCE):
            # These new actions require an explicit same-origin browser request.
            expected_origin = public_origin or request.host_url.rstrip("/")
            if request.headers.get("Origin", "").rstrip("/") != expected_origin:
                return error("origin_invalid", "요청한 화면의 주소를 확인해 주세요.", 403)
        if name in metrics.PRODUCT_SAMPLE_EVENTS:
            if name == "product_sample_interest" and g.record.get("pending"):
                return error("sample_not_viewed", "샘플을 먼저 읽은 뒤 관심을 표시해 주세요.", 409)
            try:
                if not persist_session():
                    return expired_session()
                result = store.record_sample_event(g.token, current_day, name, view)
            except Exception:
                app.logger.warning("harujido-web: sample measurement unavailable")
                return error("interest_unavailable", "관심을 기록하지 못했습니다. 잠시 후 다시 눌러 주세요.", 503)
            if result == "session_expired":
                return expired_session()
            if result == "sample_not_viewed":
                return error("sample_not_viewed", "샘플을 먼저 읽은 뒤 관심을 표시해 주세요.", 409)
            if result == "feedback_already_submitted":
                return error(result, "오늘 이미 의견을 보냈어요.", 409)
            if result not in {"inserted", "duplicate"}:
                return error("interest_unavailable", "관심을 기록하지 못했습니다. 잠시 후 다시 눌러 주세요.", 503)
            return jsonify(ok=True), 202
        if (not public_share and not g.record["profile"]
                and name not in {"form_started", "shared_link_visit", "channel_visit", "invite_reading_viewed"}):
            return error("profile_required", "출생정보를 먼저 등록해 주세요.", 409)
        if name == "premium_interest":
            # This explicit user action needs an honest acknowledgement. Other
            # funnel events remain best-effort so metrics cannot break readings.
            try:
                inserted = store.record_event(g.token, current_day(), name, view)
                if not inserted and store.find(g.token) is None:
                    return expired_session()
            except Exception:
                app.logger.warning("harujido-web: interest measurement unavailable")
                return error("interest_unavailable", "관심을 기록하지 못했습니다. 잠시 후 다시 눌러 주세요.", 503)
        else:
            try:
                if not persist_session():
                    return expired_session()
            except Exception:
                # A first visit has the same best-effort contract as later events.
                app.logger.warning("harujido-web: measurement unavailable")
                return jsonify(ok=True), 202
            measure(g.token, name, view)
        return jsonify(ok=True), 202

    @app.post("/api/feedback")
    def submit_feedback():
        if not request.is_json:
            return error("invalid_request", "요청 형식을 확인해 주세요.", 415)
        try:
            text = feedback.parse(request.get_json(silent=True, cache=False))
        except ValueError as exc:
            code = str(exc)
            if code == "empty_feedback":
                return error(code, "의견을 입력해 주세요.", 400, "text")
            if code == "feedback_too_long":
                return error(code, f"의견은 {feedback.MAX_LENGTH}자 이내로 입력해 주세요.", 400, "text")
            if code == "contact_in_feedback":
                return error(code, "이메일이나 전화번호가 있으면 보낼 수 없어요. 지우고 다시 보내 주세요.", 400, "text")
            if code == "invalid_campaign":
                return error(code, "의견을 보낼 리포트를 확인해 주세요.", 400, "campaign")
            return error("invalid_feedback", "의견 입력을 확인해 주세요.", 400, "text")
        if g.record.get("pending"):
            return error("sample_not_viewed", "미리보기를 먼저 연 뒤 의견을 남길 수 있어요.", 409)
        try:
            result = store.record_sample_event(
                g.token, current_day, feedback.RECEIPT, feedback.CAMPAIGN,
                feedback_text=text,
            )
        except Exception:
            app.logger.warning("harujido-web: feedback storage unavailable")
            return error("feedback_unavailable", "의견을 보내지 못했어요. 잠시 후 다시 눌러 주세요.", 503)
        if result == "session_expired":
            return expired_session()
        if result == "sample_not_viewed":
            return error(result, "미리보기를 먼저 연 뒤 의견을 남길 수 있어요.", 409)
        if result == "interest_already_recorded":
            return error(result, "오늘 이미 이 가격에 관심을 표시했어요.", 409)
        if result == "feedback_already_submitted":
            return error(result, "오늘 이미 의견을 보냈어요.", 409)
        if result != "inserted":
            return error("feedback_unavailable", "의견을 보내지 못했어요. 잠시 후 다시 눌러 주세요.", 503)
        return jsonify(ok=True), 201

    @app.delete("/api/profile")
    def delete_profile():
        session_id = store.key(g.token)
        reading_cache.invalidate(session_id)
        try:
            store.delete(g.token)
        finally:
            reading_cache.invalidate(session_id)
        response = jsonify(ok=True, text="출생정보와 이 브라우저의 이용 기록을 삭제했습니다.")
        response.delete_cookie(app.config["COOKIE_NAME"], path="/", secure=app.config["COOKIE_SECURE"], httponly=True, samesite="Lax")
        return response

    @app.post("/api/readings/invite")
    @calculation_slot
    def invite_reading():
        if g.record["profile"]:
            return error("profile_exists", "이미 저장된 출생정보가 있습니다.", 409)
        try:
            # Avoid retaining raw or decoded birth data for later request hooks.
            profile = service.validate_birth(request.get_json(silent=True, cache=False))
        except service.InvalidProfile as exc:
            return error("invalid_profile", str(exc), 400, exc.field)
        if app.config["INTEGRATED_ENABLED"]:
            kind, result = "integrated", service.integrated(profile)
        else:
            kind, result = "today", service.daily(profile, "today", app.config["NOW"])
        if not result.get("ok") or not result.get("computed"):
            return error("calculation_unavailable", "계산 결과가 아님\n풀이를 계산하지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
        return jsonify(ok=True, computed=True, kind=kind, text=result["text"])

    @app.get("/api/readings/integrated")
    @require_integrated
    @require_profile_session
    def integrated_reading():
        return cached_reading(
            "integrated", lambda now: service.integrated(g.record["profile"]), natal=True,
            status_fn=lambda r: 200 if r.get("computed") else 503,
            cacheable=_cacheable_integrated,
        )

    @app.post("/api/readings/concern")
    @require_profile
    def concern_reading():
        try:
            result = service.concern_preview(g.record["profile"], request.get_json(silent=True), app.config["NOW"])
        except service.InvalidProfile as exc:
            return error("invalid_concern", str(exc), 400)
        return jsonify(result), 200 if result["ok"] else 503

    @app.get("/api/readings/<day>")
    @require_profile_session
    def reading(day):
        if day not in ("today", "tomorrow", "week"):
            return error("invalid_period", "계산 결과가 아님\n풀이 날짜를 다시 선택해 주세요.", 400)
        return cached_reading(
            f"daily:{day}", lambda now: service.daily(g.record["profile"], day, now),
            cacheable=_cacheable_daily,
        )

    @app.get("/api/chart")
    @require_profile_session
    def chart():
        return cached_reading(
            "chart", lambda now: service.chart(g.record["profile"], now), cacheable=_cacheable_chart,
        )

    @app.post("/api/chart")
    @require_profile
    def compare_clocks():
        profile = g.record["profile"]
        try:
            result = service.solar_comparison(profile, request.get_json(silent=True))
        except service.InvalidProfile as exc:
            return error("invalid_profile", str(exc), 400)
        if not result["ok"]:
            return error("calculation_unavailable", "두 시각을 비교하지 못했어요.", 503)
        return state_response(jsonify(result), g.token, profile)

    @app.get("/api/qimen")
    @calculation_slot
    def qimen_now():
        board = service.qimen_now(app.config["NOW"], pan_style=request.args.get("pan_style", "拆補"))
        status_code = {"ready": 200, "unsupported_method": 400}.get(board["status"], 503)
        return jsonify(board), status_code

    @app.get("/api/kline")
    @require_profile_session
    def kline():
        return cached_reading(
            "kline", lambda now: service.kline(g.record["profile"], now), cacheable=_cacheable_kline,
        )

    @app.post("/api/readings/date")
    @require_profile
    def dated_reading():
        try:
            result = service.dated_reading(g.record["profile"], request.get_json(silent=True), app.config["NOW"])
        except service.InvalidProfile as exc:
            return error("invalid_date", str(exc), 400)
        return jsonify(result), 200 if result["ok"] else 503

    @app.post("/api/compat")
    @require_profile
    def compatibility():
        try:
            result = service.compatibility(g.record["profile"], request.get_json(silent=True))
        except service.InvalidProfile as exc:
            return error("invalid_partner", str(exc), 400)
        return jsonify(result), 200 if result["ok"] else 503

    def invalid_invite():
        return error("invalid_invite", "만료되었거나 취소된 초대 링크예요.", 404)

    @app.route("/api/compat/invite", methods=["GET", "POST", "DELETE"])
    def manage_compat_invite():
        if g.record is None:
            return expired_session("session_required")
        if request.method in ("GET", "HEAD"):
            active = store.has_invite(g.token)
            current = store.find(g.token)
            if current is None:
                return expired_session()
            return state_response(jsonify(ok=True, active=active), g.token, current["profile"])
        # Ownership comes solely from the verified session.
        if request.get_data() and request.get_json(silent=True) != {}:
            return error("invalid_request", "초대 링크 관리에는 추가 입력이 필요하지 않아요.", 400)
        if request.method == "DELETE":
            if not store.revoke_invite(g.token):
                return invalid_invite()
            return state_response(jsonify(ok=True), g.token, g.record["profile"])
        if not g.record["profile"]:
            return error("profile_required", "출생정보를 먼저 등록해 주세요.", 409)
        token = store.create_invite(g.token)
        if token is None:
            return expired_session()
        measure(g.token, *metrics.INVITE_CREATED)
        # Only a successful creation from this layout counts toward the layout total.
        # A stale tab or missing marker must never prevent creating a link.
        layout = request.headers.get("X-Harujido-Today-Layout")
        if current_today_layout(layout) and request.headers.get("Origin"):
            measure(g.token, metrics.TODAY_INVITE, layout)
        response = jsonify(ok=True, url="/invite/#" + token)
        response.status_code = 201
        return state_response(response, g.token, g.record["profile"])

    @app.post("/api/compat/invite/preview")
    def preview_compat_invite():
        payload = request.get_json(silent=True)
        if (not isinstance(payload, dict) or set(payload) != {"token"}
                or not store.invite_available(payload["token"])):
            return invalid_invite()
        # Free-form nicknames can themselves contain birth data.
        return jsonify(ok=True, label="초대한 분")

    @calculation_slot
    def calculate_invite(token, partner):
        profile = store.consume_invite_read(token)
        if profile is None:
            return invalid_invite()
        result = service.invite_compatibility(profile, partner)
        # A reserved read may finish at the cap, but never after revocation or TTL expiry.
        try:
            active = (store.record_invite_read(token, current_day())
                      if result["ok"] else store.invite_available(token, reserved=True))
        except Exception:
            app.logger.warning("harujido-web: invite measurement unavailable")
            active = store.invite_available(token, reserved=True)
        if not active:
            return invalid_invite()
        return jsonify(result), 200 if result["ok"] else 503

    @app.post("/api/compat/invite/read")
    def read_compat_invite():
        payload = request.get_json(silent=True)
        token = payload.pop("token", None) if isinstance(payload, dict) else None
        if not store.invite_available(token):
            return invalid_invite()
        try:
            partner = service.validate_compat_partner(payload)
        except service.InvalidProfile as exc:
            return error("invalid_partner", str(exc), 400, exc.field)
        return calculate_invite(token, partner)

    return app
