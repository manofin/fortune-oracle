"""Common previews and fixed-source visit metrics, without personal result URLs."""

from datetime import datetime, timezone
import re
import secrets
from html.parser import HTMLParser
from pathlib import Path
import struct
from xml.etree import ElementTree

import pytest

from _harujido_paths import repo_path
from test_harujido_web import app, session, PROFILE, PUBLIC_PRIVACY_CONFIG
from harujido_web import create_app
from metrics_report import read_counts


YEAR_REPORT = "new_year_2027_v1"
YEAR_EVENTS = ("share_requested", "shared_link_visit")


class Metadata(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.meta = {}
        self.canonical = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self.meta[attrs.get("property", attrs.get("name"))] = attrs.get("content")
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")


@pytest.mark.parametrize("page", [
    "index.html", "samples.html", "new-year.html", "privacy.html", "terms.html", "invite.html", "concern-preview.html",
])
def test_public_header_brand_mark_uses_og_palette(page):
    og_builder = Path(repo_path("scripts/build_harujido_web_og_image.py")).read_text(encoding="utf-8")
    palette = re.search(r"\[(.*)\]\.forEach\(\(color,i\)", og_builder)
    assert palette is not None
    expected = set(re.findall(r"#[0-9a-f]{6}", palette[1]))
    assert len(expected) == 5

    html = Path(repo_path(f"web/harujido_web/static/{page}")).read_text(encoding="utf-8")
    mark = re.search(r'<span class="brand-mark" aria-hidden="true">\s*(<svg\b.*?</svg>)\s*</span> 하루지도</a>',
                     html, re.DOTALL)
    assert mark is not None
    svg = ElementTree.fromstring(mark[1])
    assert svg.get("viewBox") == "0 0 44 44"
    assert svg.get("stroke-width") == "8"
    assert [arc.tag for arc in svg] == ["circle", "path", "path", "path", "path"]
    assert {arc.get("stroke") for arc in svg} == expected


def test_common_og_html_uses_configured_origin_without_session_or_query(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"),
                      "PUBLIC_ORIGIN": "https://harujido.example", **PUBLIC_PRIVACY_CONFIG})
    client = app.test_client()
    response = client.get("/?from=card&name=PRIVATE_CANARY", headers={"X-Forwarded-Host": "evil.example"})
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    html = response.get_data(as_text=True)
    assert "PRIVATE_CANARY" not in html and "evil.example" not in html
    data = Metadata(html)
    assert data.canonical == data.meta["og:url"] == "https://harujido.example/"
    assert data.meta["og:type"] == "website" and data.meta["og:locale"] == "ko_KR"
    assert data.meta["og:image"] == "https://harujido.example/assets/share/harujido-og.png"
    assert data.meta["og:site_name"] == "하루지도"
    assert data.meta["twitter:image"] == data.meta["og:image"]
    assert data.meta["og:image:width"] == "1200" and data.meta["og:image:height"] == "630"
    assert "개인 결과" in data.meta["og:image:alt"]
    for path, title in {
        "/invite/": "두 사람의 궁합 · 하루지도",
        "/privacy": "개인정보 처리방침 · 하루지도",
        "/samples": "리포트 예시 둘러보기 — 하루지도",
        "/terms": "판매·환불·사업자·개인정보 안내 — 하루지도",
    }.items():
        page = client.get(path + "?name=PRIVATE_CANARY")
        assert page.status_code == 200 and "Set-Cookie" not in page.headers
        body = page.get_data(as_text=True)
        assert "PRIVATE_CANARY" not in body
        assert f"<title>{title}</title>" in body
        meta = Metadata(body).meta
        assert meta["og:site_name"] == "하루지도"
        assert meta["og:title"] == meta["twitter:title"] == title
        assert meta["og:image"] == meta["twitter:image"] == data.meta["og:image"]
        assert "하루지도" in meta["og:image:alt"]
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert [tuple(r) for r in db.execute("SELECT event, view, count FROM metric_counts")] == [
            ("anonymous_page_view", "home", 1)]
    image = client.get("/assets/share/harujido-og.png")
    assert image.status_code == 200 and image.mimetype == "image/png"
    assert image.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", image.data[16:24]) == (1200, 630)
    assert "Set-Cookie" not in image.headers


def test_profile_never_changes_public_preview(app):
    client = app.test_client()
    before = client.get("/").data
    header = session(client)
    assert client.put("/api/profile", json=PROFILE, headers=header).status_code == 200
    assert client.get("/?from=card").data == before
    assert PROFILE["display_name"].encode() not in before
    assert PROFILE["birth_date"].encode() not in before


def test_new_year_public_link_and_og_are_static_and_identical_for_every_reader(tmp_path):
    origin = "https://harujido.kr"
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "share.sqlite3"), "PUBLIC_ORIGIN": origin,
                      **PUBLIC_PRIVACY_CONFIG})
    client = app.test_client()
    response = client.get("/2027?ref=share&session_id=PRIVATE_CANARY", headers={"X-Forwarded-Host": "wrong.example"})
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    html = response.text
    assert "PRIVATE_CANARY" not in html and "wrong.example" not in html
    assert html.count('id="year-share"') == 1
    assert html.index('id="feedback-form"') < html.index("친구에게 공유하기") < html.index("data-sample-status")
    assert 'id="year-share"' not in client.get("/samples").text
    data = Metadata(html)
    assert data.canonical == data.meta["og:url"] == origin + "/2027"
    assert data.meta["og:title"] == "2027년, 무엇에 집중하면 좋을까?"
    assert "신년 리포트" in data.meta["og:description"]
    assert data.meta["og:image"] == origin + "/assets/share/new-year-2027.png"
    assert data.meta["og:image:width"] == "1200" and data.meta["og:image:height"] == "630"
    image = client.get(data.meta["og:image"].removeprefix(origin))
    assert image.status_code == 200 and "Set-Cookie" not in image.headers
    assert image.mimetype == data.meta["og:image:type"] == "image/png"
    assert struct.unpack(">II", image.data[16:24]) == (1200, 630)
    counts = read_counts(app.config["WEB_STORE"])
    assert [(r["event"], r["view"], r["count"]) for r in counts] == [("anonymous_page_view", YEAR_REPORT, 1)]
    assert not client.get_cookie("harujido_session")
    token = client.get("/api/session", base_url=origin).json["csrf"]
    headers = {"X-CSRF-Token": token, "Origin": origin}
    assert client.put("/api/profile", base_url=origin, json=PROFILE, headers=headers).status_code == 200
    assert client.get("/2027/", base_url=origin).text == html


def test_share_bootstrap_only_returns_csrf_even_when_a_profile_is_saved(app):
    client = app.test_client()
    headers = {"X-Harujido-Session": "metrics"}
    first = client.get("/api/session", headers=headers)
    assert first.status_code == 200 and "Set-Cookie" in first.headers
    token = first.json["csrf"]
    assert first.json == {"ok": True, "csrf": token}
    write = {"X-CSRF-Token": token, "Origin": "http://localhost"}
    assert client.post("/api/events", json={"event": "shared_link_visit", "view": YEAR_REPORT},
                       headers=write).status_code == 202
    assert client.put("/api/profile", json=PROFILE, headers=write).status_code == 200
    again = client.get("/api/session", headers=headers)
    assert again.json == first.json and again.headers["Cache-Control"] == "no-store"
    assert all(header not in again.headers for header in ("Set-Cookie", "X-Harujido-State", "X-Harujido-Reading-Day"))
    assert client.get("/api/session").json["profile"]["display_name"] == PROFILE["display_name"]


def test_year_share_counts_are_kst_daily_distinct_and_do_not_store_request_data(app):
    client = app.test_client()
    headers = {**session(client), "Origin": "http://localhost", "User-Agent": "CanaryAgent/2027"}
    for instant in ((14, 59), (15, 0)):
        app.config["NOW"] = datetime(2026, 10, 28, *instant, tzinfo=timezone.utc)
        for event in YEAR_EVENTS:
            for _ in range(2):
                result = client.post("/api/events", json={"event": event, "view": YEAR_REPORT},
                                     headers=headers, environ_overrides={"REMOTE_ADDR": "198.51.100.7"})
                assert result.status_code == 202
    assert client.get("/api/session").json["profile"] is None
    assert client.delete("/api/profile", headers=headers).status_code == 200
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
    rows = [r for r in read_counts(app.config["WEB_STORE"]) if r["view"] == YEAR_REPORT]
    assert rows == [{"day": day, "event": event, "view": YEAR_REPORT, "count": 1}
                    for day in ("2026-10-28", "2026-10-29") for event in YEAR_EVENTS]
    raw = Path(app.config["WEB_STORE"]).read_bytes()
    assert all(marker not in raw for marker in (b"CanaryAgent", b"198.51.100.7", b"ref=share"))


@pytest.mark.parametrize("event", YEAR_EVENTS)
def test_year_share_requires_session_csrf_same_origin_and_exact_labels(app, event):
    client = app.test_client()
    payload = {"event": event, "view": YEAR_REPORT}
    assert client.post("/api/events", json=payload).status_code == 401
    token = session(client)
    origin = {"Origin": "http://localhost"}
    headers = {**token, **origin}
    for missing in (token, origin, {**token, "Origin": "https://other.example"}):
        assert client.post("/api/events", json=payload, headers=missing).status_code == 403
    for invalid in ({**payload, "url": "PRIVATE_CANARY"}, {**payload, "view": "precise_topic_v1"},
                    {**payload, "event": "share_handoff"}, {**payload, "event": "share_link_copied"}):
        assert client.post("/api/events", json=invalid, headers=headers).status_code == 400
    assert client.post("/api/events", json={"event": "share_requested", "view": "today"},
                       headers=headers).status_code == 409
    assert not [r for r in read_counts(app.config["WEB_STORE"]) if r["view"] == YEAR_REPORT]


def test_shared_visit_before_registration_is_deduplicated_and_deleted_with_session(app):
    event = {"event": "shared_link_visit", "view": "card"}
    for _ in range(2):
        client = app.test_client(); header = session(client)
        assert client.post("/api/events", json=event).status_code == 403
        for _ in range(3):
            assert client.post("/api/events", json=event, headers=header).status_code == 202
        assert client.get("/api/session").json["profile"] is None
        assert client.delete("/api/profile", headers=header).status_code == 200
        assert client.post("/api/events", json=event, headers=header).status_code == 401
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT count FROM metric_counts WHERE event='shared_link_visit' AND view='card'").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
    assert b"from=card" not in Path(app.config["WEB_STORE"]).read_bytes()


@pytest.mark.parametrize("event", [
    {"event": "shared_link_visit", "view": "unknown"},
    {"event": "shared_link_visit", "view": "https://personal.example/"},
    {"event": "shared_link_visit", "view": "card", "url": "https://personal.example/"},
    {"event": "shared_link_visit", "view": "card", "referrer": "PRIVATE_CANARY"},
    {"event": "shared_link_visit", "view": "card", "sender": "PRIVATE_CANARY"},
])
def test_source_metrics_reject_identifiers_and_unknown_values(app, event):
    client = app.test_client(); header = session(client)
    assert client.post("/api/events", json=event, headers=header).status_code == 400
    assert b"PRIVATE_CANARY" not in Path(app.config["WEB_STORE"]).read_bytes()


@pytest.mark.parametrize("channel", ["naver", "kakao", "insta", "friend", "x", "threads"])
def test_channel_visit_daily_and_private(app, channel):
    from datetime import timedelta
    client = app.test_client(); header = session(client)
    event = {"event": "channel_visit", "view": channel}
    for day in range(2):
        for _ in range(2):
            assert client.post("/api/events", json=event, headers={
                **header, "Referer": "https://private.example/PRIVATE_CANARY"
            }).status_code == 202
        app.config["NOW"] += timedelta(days=1)
    for field in ("url", "referrer", "sender"):
        assert client.post("/api/events", json={**event, field: "PRIVATE_CANARY"}, headers=header).status_code == 400
    assert client.post("/api/events", json={"event": "channel_visit", "view": "PRIVATE_CANARY"}, headers=header).status_code == 400
    with app.extensions["harujido_store"].connect() as db:
        assert [r[0] for r in db.execute("SELECT count FROM metric_counts WHERE event='channel_visit'")] == [1, 1]
        assert "PRIVATE_CANARY" not in "\n".join(db.iterdump())
    assert b"PRIVATE_CANARY" not in Path(app.config["WEB_STORE"]).read_bytes()


@pytest.mark.parametrize("query,channel,shared", [
    ("?c=" + c, c, False) for c in ("naver", "kakao", "insta", "friend", "x", "threads")
] + [
    ("?c=unknown&secret=PRIVATE_CANARY", None, False),
    ("?c=naver&c=kakao", None, False),
    ("?from=card", None, True),
    ("?from=card&c=friend&secret=PRIVATE_CANARY", "friend", True),
])
def test_entry_marker_client_filter(query, channel, shared):
    import json
    import subprocess
    source = Path("web/harujido_web/static/app.js").read_text()
    prefix = source.split('let csrf =')[0]
    script = """
const document = {body:{dataset:{}}};
const location = {search:QUERY, pathname:"/", hash:"#entry"};
let cleaned;
const history = {state:null, replaceState:(_s,_t,url)=>{cleaned=url;}};
""" .replace("QUERY", json.dumps(query))
    dispatch = '\n'.join(line for line in source.splitlines()
                         if 'if (sharedEntry &&' in line or 'if (channelEntry &&' in line)
    script += 'const events = []; const measure = (event, view) => events.push({event, view});\n'
    script += prefix + '\n' + dispatch + '\n' + dispatch
    script += '\nconsole.log(JSON.stringify({channel:channelEntry, shared:sharedEntry, cleaned, events}));'
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    events = [{"event": "shared_link_visit", "view": "card"}] if shared else []
    if channel:
        events.append({"event": "channel_visit", "view": channel})
    assert json.loads(result.stdout) == {"channel": channel, "shared": shared, "cleaned": "/#entry", "events": events}
