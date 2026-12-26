"""Optional report feedback. Keep free text out of the fixed-label events API."""
from datetime import date, timedelta
import re
from unicodedata import category, normalize


CAMPAIGN = "new_year_2027_v1"
RECEIPT = "product_sample_feedback"
MAX_LENGTH = 500
RETENTION_DAYS = 180
# has_contact() normalizes first, so U+318D arrives as U+119E.
_DOTS = r".·\-\u119e\u2010-\u2015\u2022\u2027\u2212\u30fb"
_GAP = rf"[\s()/_{_DOTS}]{{0,3}}"
# Not "02. ", which starts a list item.
_SEP = rf"(?:(?!\.\s)\s?[){_DOTS}]\s?|\s)"
_EMAIL = re.compile(
    r"[\w.+\-]@(?:[\w\-]+\.)+[^\W\d_]{2}"
    r"|[A-Za-z0-9._+\-](?:@\s?|\s@\s)(?:[\w\-]+\s?\.\s?)+[A-Za-z]{2}"
    # "SNS @haru.jido" is a handle, so a space before @ alone needs a common ending.
    r"|[A-Za-z0-9._+\-]\s@(?:[\w\-]+\.)+(?:com|net|org|kr|co|io|me)(?![a-z0-9])", re.IGNORECASE)
# Mobile numbers however they are split; 010 takes eight more digits, so "010101 1200" is a birth date.
# Other numbers need a separator after the prefix or none at all, and no unit: "02) 5000-9000원".
_PHONE = re.compile(
    rf"(?<!\d)(?:0|\+?{_GAP}82{_GAP}0?{_GAP})(?:10{_GAP}\d|1[16789]{_GAP}\d?)\d{{3}}{_GAP}\d{{4}}(?!\d)"
    rf"|(?<!\d)(?:0|\+\s?82{_SEP}?\(?0?{_SEP}?)(?:2|[3-6]\d|50\d|70|80)"
    rf"(?:\d{{7,8}}|{_SEP}\d{{3,4}}{_SEP}?\d{{4}})(?!\d|\s?원(?!하)|년|쪽(?!으로|에))")


def first_day(today, days=RETENTION_DAYS):
    """Inclusive KST calendar window, with the submission day counted as day one."""
    return (date.fromisoformat(today) - timedelta(days=days - 1)).isoformat()


def has_contact(text):
    """Spot an email address or phone number typed by mistake. Names and spelled-out numbers still pass."""
    plain = "".join(c for c in normalize("NFKC", text) if category(c) != "Cf")
    return bool(_EMAIL.search(plain) or _PHONE.search(plain))


def parse(payload):
    if not isinstance(payload, dict) or set(payload) != {"campaign", "text"}:
        raise ValueError("invalid_feedback")
    if payload["campaign"] != CAMPAIGN:
        raise ValueError("invalid_campaign")
    text = payload["text"]
    if not isinstance(text, str):
        raise ValueError("invalid_feedback")
    # A textarea uses LF. Count Unicode code points, including spaces, before trimming.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_LENGTH:
        raise ValueError("feedback_too_long")
    if any(category(c) in {"Cc", "Cs"} and c not in "\n\t" for c in text):
        raise ValueError("invalid_feedback")
    # Require a visible base character. Marks (including emoji variation selectors)
    # can accompany text, but fillers, Braille blank and marks alone are empty.
    if not any(c not in "\u115f\u1160\u3164\uffa0\u2800" and category(c)[0] in "LNPS" for c in text):
        raise ValueError("empty_feedback")
    if has_contact(text):
        raise ValueError("contact_in_feedback")
    return text.strip()
