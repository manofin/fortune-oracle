"""Self-contained Ziwei board for print and progressive enhancement."""
from html import escape
import json

# Branch index -> one-based column and row
POSITIONS = ((3, 4), (2, 4), (1, 4), (1, 3), (1, 2), (1, 1),
             (2, 1), (3, 1), (4, 1), (4, 2), (4, 3), (4, 4))


def render_ziwei_board_css() -> str:
    rules = "".join(f'.zw-grid>[data-branch="{i}"]{{grid-area:{y}/{x}}}\n'
                    for i, (x, y) in enumerate(POSITIONS))
    return rules + """\
.zw-board{color:var(--ink,#192f29);background:var(--white,#fffdf7);font:inherit;font-size:clamp(12px,2vw,15px);line-height:1.45;overflow-wrap:anywhere;break-inside:avoid}
.zw-grid{position:relative;display:grid;grid-template:repeat(4,1fr)/repeat(4,minmax(0,1fr));gap:1px;background:var(--control,#748374);border:1px solid var(--control,#748374)}
.zw-board button{transition:none;color:inherit;font:inherit;cursor:pointer}
.zw-grid>[data-branch],.zw-center{display:flex;align-items:center;justify-content:center;flex-direction:column;min-width:0;padding:5px 1px;text-align:center;background:var(--white,#fffdf7);border:0}
.zw-grid span,.zw-grid b,.zw-grid i{position:relative;z-index:1;max-width:stretch}
.zw-grid [data-sanfang]{box-shadow:inset 0 0 0 2px var(--green,#174d3d)}
.zw-grid [data-selected],.zw-center{background:var(--soft,#e8ede3)}
.zw-grid [data-selected]{outline:3px double var(--accent,#a6422d);outline-offset:-4px}
.zw-center{grid-area:2/2/4/4;gap:.5em;padding:6px}
.zw-board i{display:inline-block;font:inherit;font-weight:600;border:1px solid;border-radius:4px;padding:0 2px;margin:1px;color:var(--green,#174d3d)}
.zw-board [data-period-badge]{border-style:dashed;color:var(--accent,#a6422d)}
.zw-board svg{position:absolute;inset:0;width:stretch;height:stretch;pointer-events:none;stroke:var(--accent,#a6422d);fill:var(--accent,#a6422d);opacity:.28}
.zw-board line{stroke-width:1.5;stroke-dasharray:5 4;vector-effect:non-scaling-stroke}
.zw-tabs{display:flex;gap:4px;margin-block:12px}
.zw-tabs button{flex:1;min-height:44px;background:var(--white,#fffdf7);border:1px solid var(--control,#748374);border-radius:5px}
.zw-tabs button[aria-pressed=true]{background:var(--green,#174d3d);color:var(--on-green,#fffdf5);text-decoration:underline}
.zw-tabs button:disabled{cursor:default;border-style:dashed;color:var(--muted,#53675c)}
.zw-board button:focus-visible{outline:3px solid var(--accent,#a6422d);outline-offset:-3px}
.zw-board [aria-live]{padding-block:10px;min-height:3em}
@media print{.zw-tabs{display:none}.zw-board{font-size:10pt}}
"""


def _e(value):
    return escape(str(value), quote=True)


def _name(star):
    return star if isinstance(star, str) else star.get("korean") or star.get("name", "")


def _star(star):
    detail = star if isinstance(star, dict) else {}
    label = detail.get("brightness_label")
    badge = detail.get("sihua", "")
    return (f'<span data-star="{_e(_name(star))}">{_e(_name(star))}'
            + (f'({_e(label)})' if label else '')
            + (f'<i>{_e(badge.removeprefix("화"))}</i>' if badge else '') + '</span>')


def _svg(selected):
    points = []
    for offset in (0, 4, 8, 6):
        x, y = POSITIONS[(selected + offset) % 12]
        points.append((100*x-50, 100*y-50))
    lines = ''.join(f'<line x1="{points[a][0]}" y1="{points[a][1]}" x2="{points[b][0]}" y2="{points[b][1]}"/>'
                    for a, b in ((0, 1), (1, 2), (2, 0), (0, 3)))
    dots = ''.join(f'<circle cx="{x}" cy="{y}" r="3"/>' for x, y in points)
    return ('<svg viewBox="0 0 400 400" preserveAspectRatio="none" aria-hidden="true" pointer-events="none">'
            + lines + dots + '</svg>')


def render_ziwei_board_html(ziwei_report, *, period_overlay=None, interactive=False,
                            board_id="ziwei-board-grid", caption=None) -> str:
    """Overlay keys daxian/yearly map Korean star names to short labels, plus year/summary."""
    report = ziwei_report
    overlay = period_overlay or {}
    if overlay.get("reference_date") and overlay.get("yearly"):
        annual = overlay["yearly"]
        overlay = {"year": overlay["reference_date"][:4], "summary": annual["ganzhi"],
                   "yearly": {item["star"]: item["label"][1:] for item in annual["sihua"]}}
    encoded = _e(json.dumps(overlay if interactive else {}, ensure_ascii=False, separators=(',', ':')))
    parts = [f'<div class="zw-board" data-ziwei-board id="{_e(board_id)}" data-overlays="{encoded}">']
    if caption:
        parts.append(f'<strong>{_e(caption)}</strong>')
    if interactive:
        parts.append('<div class="zw-tabs" role="group" aria-label="사화 시점">')
        for key, label in (("natal", "본명"), ("daxian", "대한"), ("yearly", "유년")):
            pressed = key == "natal"
            disabled = '' if pressed or overlay.get(key) else ' disabled'
            parts.append(f'<button type="button" data-period="{key}" aria-pressed="{str(pressed).lower()}"{disabled}>{label}</button>')
        parts.append('</div>')
    parts.append('<div class="zw-grid">')
    palaces = report["palaces"]
    ming = next(p for p in palaces if p["id"] == "ming")
    selected = ming["branch_index"]
    body = next((p["branch"] for p in palaces if p.get("is_body_palace") or
                 p["id"] == report.get("body_palace_id")), "—")
    center = [f'{report.get("wuxing_ju", "")} {report.get("wuxing_ju_korean", "")}',
              f'명궁 {ming["branch"]} · 신궁 {body}']
    for key, label in (("soul_star", "명주"), ("body_star", "신주")):
        if report.get(key):
            center.append(f'{label} {report[key]}')
    current = report.get("current_daxian")
    if current:
        center.append(f'현재 대한 · {current["palace_name"]} {current["ganzhi"]} '
                      f'허세 {current["age_from"]}~{current["age_to"]}세')
    if overlay.get("year"):
        center.append(f'{overlay["year"]}년 유년 {overlay.get("summary", "")}')
    parts.append('<div class="zw-center">' + ''.join(f'<span>{_e(line)}</span>' for line in center) + '</div>')
    tag = 'button' if interactive else 'div'
    for p in palaces:
        i = p["branch_index"]
        active = i == selected
        state = ' data-selected' if active else ' data-sanfang' if (i-selected) % 12 in (4, 6, 8) else ''
        if interactive:
            state += f' type="button" aria-pressed="{str(active).lower()}"'
        age = f'{p["daxian_age_from"]}~{p["daxian_age_to"]}세'
        stars = p["main_stars"]
        names = '·'.join(map(_name, stars or p.get("borrowed_stars", [])))
        reading = names if stars else '공궁 · 차성: ' + (names or '없음')
        summary = _e(f'{p["name"]} {p["ganzhi"]} · {reading} · 대한 {age}')
        if active:
            initial = summary
        parts.append(f'<{tag} data-branch="{i}" data-summary="{summary}"{state}>'
                     f'<b>{_e(p["name"])}</b><span>{_e(p["ganzhi"])}</span><span>{_e(age)}</span>')
        for flag, label in ((active, "명"), (p.get("is_body_palace"), "신"), (p.get("is_current_daxian"), "현대한")):
            if flag:
                parts.append(f'<i>{label}</i>')
        parts.append(''.join(map(_star, stars)) if stars else f'<span>{_e(reading)}</span>')
        parts.extend(map(_star, p.get("aux_star_details") or p.get("aux_stars") or []))
        parts.append(f'</{tag}>')
    parts.append(_svg(selected) + '</div>')
    if interactive:
        parts.append(f'<div aria-live="polite">{initial}</div>')
    return ''.join(parts) + '</div>'
