"""Small, first-party funnel: fixed labels only, never reading or profile fields."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo

# Match only explicit search crawler and link-preview tokens (never broad app
# names like "kakao", "naver", "facebook", "twitter", "daum", or "line") so
# in-app browsers such as KAKAOTALK keep counting as real visits.
_KNOWN_CRAWLER_UA = re.compile(
    r"(?:googlebot|adsbot-google|google-inspectiontool|googleother"
    r"|\byeti\b|naverbot|\bblueno\b|daumoa|\bdaum/|\bdaum-preview\b"
    r"|bingbot|bingpreview|msnbot|duckduckbot|applebot|yandexbot|baiduspider|\bslurp\b"
    r"|petalbot|bytespider|ahrefsbot|semrushbot|mj12bot|dotbot"
    r"|gptbot|oai-searchbot|claudebot|perplexitybot|amazonbot"
    r"|kakaotalk-scrap|facebookexternalhit|facebookcatalog|meta-externalagent"
    r"|twitterbot|slackbot|discordbot|telegrambot|linkedinbot|pinterestbot"
    r"|line-poker|skypeuripreview)",
    re.IGNORECASE,
)


def is_known_crawler(user_agent):
    """Classify known crawlers/preview fetchers in memory; never store or log UA."""
    if not isinstance(user_agent, str) or not user_agent:
        return False
    return _KNOWN_CRAWLER_UA.search(user_agent[:1024]) is not None


READING_VIEWS = {"today", "tomorrow", "month", "dday", "compat", "integrated"}
ENTRY_CHANNELS = {"naver", "kakao", "insta", "friend", "x", "threads"}
SHARE_VIEWS = {"today", "tomorrow", "dday"}
# The two narrow layouts are compared separately from the unchanged wider view.
# Store only the layout shown, never a device identifier or pixel dimensions.
EVIDENCE_FIRST = "narrow_evidence_first"
INVITE_FIRST = "narrow_invite_first"
WIDE = "wide_evidence_first"
TODAY_LAYOUTS = {EVIDENCE_FIRST, INVITE_FIRST, WIDE}
TODAY_VIEW = "today_layout_viewed"
TODAY_EVIDENCE = "today_evidence_opened"
TODAY_INVITE = "today_invite_created"
TODAY_ACTIONS = (TODAY_EVIDENCE, TODAY_INVITE)
# Five topic preferences; "question" is the free-choice one.
# 자미두수 12궁 and 서양 점성술 are not separate interest topics (issue #20).
PREMIUM_THEMES = {"relationships", "resources", "career", "study", "question"}
# Only the campaign sample presents a price. Keep its daily receipts separate.
NEW_YEAR_REPORT = "new_year_2027_v1"
# The public clock comparison. Its counts carry no time, city or result.
SUNDIAL = "sundial_v1"
# The yut draw stays in the browser; only page and share totals are counted.
YUT = "yut_v1"
# Birth mansions are found in the browser; only page and share totals are counted.
STARS = "stars_v1"
PUBLIC_SHARES = {NEW_YEAR_REPORT, SUNDIAL, YUT, STARS}
# Only these server endpoints can contribute a count. Never store a request URL.
PAGE_VIEW = "anonymous_page_view"
PAGE_VIEWS = {"index": "home", "new_year_page": NEW_YEAR_REPORT, "sundial_page": SUNDIAL,
              "yut_page": YUT, "stars_page": STARS}
PRODUCT_SAMPLES = {"precise_topic_v1", "single_question_v1", NEW_YEAR_REPORT}
RETIRED_PRODUCT_SAMPLES = {"self_manual_v1", "conversation_guide_v1", "four_perspectives_v1"}
PRODUCT_SAMPLE_EVENTS = {"product_sample_viewed", "product_sample_interest"}
# Labels the browser may no longer send but that existing daily totals still hold.
# Only aggregate restore reads these; /api/events rejects them.
RETIRED_EVENT_VIEWS = {"premium_interest": {"western", "ziwei"},
                       **{event: RETIRED_PRODUCT_SAMPLES for event in PRODUCT_SAMPLE_EVENTS}}
VISIT = ("visit", "entry")
PROFILE_SAVED = ("profile_saved", "entry")
INVITE_CREATED = ("invite_created", "invite")
INVITE_FRIEND_READ = ("invite_friend_read", "invite")
INVITE_READ = ("invite_read", "invite")
INVITE_PROFILE_SAVED = ("invite_profile_saved", "invite")
SERVER_EVENTS = {event: {view} for event, view in (
    VISIT, PROFILE_SAVED, INVITE_CREATED, INVITE_FRIEND_READ, INVITE_READ, INVITE_PROFILE_SAVED,
)}
SERVER_EVENTS[TODAY_INVITE] = TODAY_LAYOUTS
SERVER_EVENTS[PAGE_VIEW] = set(PAGE_VIEWS.values())

CLIENT_EVENTS = {
    "form_started": {"entry"},
    "invite_reading_viewed": {"invite"},
    # A fixed link marker, not a sender ID or proof of a social-network share.
    "shared_link_visit": {"card"} | PUBLIC_SHARES,
    "channel_visit": ENTRY_CHANNELS,
    "reading_viewed": READING_VIEWS,
    TODAY_VIEW: TODAY_LAYOUTS,
    TODAY_EVIDENCE: TODAY_LAYOUTS,
    # Theme interest only: no contact details or promise of a launch notification.
    "premium_interest": PREMIUM_THEMES,
    **{event: PRODUCT_SAMPLES for event in PRODUCT_SAMPLE_EVENTS},
    # Public pages count the share click only, never the handoff or the card's contents.
    "share_requested": SHARE_VIEWS | PUBLIC_SHARES,
    **{event: SHARE_VIEWS for event in (
        "share_card_opened", "share_handoff", "share_cancelled",
        "share_download_requested", "share_link_copied", "share_failed",
    )},
}


def parse_event(payload):
    if not isinstance(payload, dict) or set(payload) != {"event", "view"}:
        raise ValueError("Only event and view are accepted")
    event, view = payload["event"], payload["view"]
    if (not isinstance(event, str) or not isinstance(view, str)
            or view not in CLIENT_EVENTS.get(event, set())):
        raise ValueError("Unknown event/view pair")
    return event, view


def metric_day(now=None):
    """All aggregates use one reporting zone, independent of birth time zones."""
    return (now or datetime.now(ZoneInfo("Asia/Seoul"))).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
