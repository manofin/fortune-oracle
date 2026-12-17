"""Optional report feedback. Keep free text out of the fixed-label events API."""
from datetime import date, timedelta
from unicodedata import category


CAMPAIGN = "new_year_2027_v1"
RECEIPT = "product_sample_feedback"
MAX_LENGTH = 500
RETENTION_DAYS = 180


def first_day(today, days=RETENTION_DAYS):
    """Inclusive KST calendar window, with the submission day counted as day one."""
    return (date.fromisoformat(today) - timedelta(days=days - 1)).isoformat()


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
    return text.strip()
