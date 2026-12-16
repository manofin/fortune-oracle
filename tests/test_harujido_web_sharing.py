"""Common previews and fixed-source visit metrics, without personal result URLs."""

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
    "index.html", "samples.html", "privacy.html", "terms.html", "invite.html", "concern-preview.html",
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
        assert db.execute("SELECT count(*) FROM metric_counts").fetchone()[0] == 0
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
