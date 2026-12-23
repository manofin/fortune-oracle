import json
from html import unescape
import re

from test_harujido_ziwei_report import FORBIDDEN_TERMS, _report
from hermes_ext.harujido.ziwei_board_html import render_ziwei_board_css, render_ziwei_board_html


def test_print_geometry_and_borrowing():
    report = _report()
    page = render_ziwei_board_html(report)
    css = render_ziwei_board_css()
    for row, indices in enumerate(((5, 6, 7, 8), (4, None, None, 9),
                                   (3, None, None, 10), (2, 1, 0, 11)), 1):
        for column, i in enumerate(indices, 1):
            if i is not None:
                assert f'[data-branch="{i}"]{{grid-area:{row}/{column}}}' in css
                assert page.count(f'data-branch="{i}"') == 1
    assert '<button' not in page and page.count('<line ') == page.count('<circle ') == 4
    assert 'x1="250" y1="350" x2="150" y2="50"' in page
    assert 'cx="50" cy="150"' in page and 'cx="350" cy="50"' in page
    for p in report['palaces']:
        if p['is_empty']:
            assert '공궁 · 차성: ' + '·'.join(s['korean'] for s in p['borrowed_stars']) in page
        for star in p['aux_stars'] or []:
            assert f'data-star="{star}"' in page
    assert not any(term in page for term in FORBIDDEN_TERMS)


def test_interactive_escaping_and_details():
    report = _report()
    attack = '"></script><img src=x onerror="bad">'
    report['palaces'][0]['aux_star_details'] = [
        dict(korean='문곡', brightness_label='왕', sihua='화과'), dict(korean=attack)]
    overlay = {'yearly': {'문곡': attack}}
    page = render_ziwei_board_html(report, interactive=True, board_id=attack,
                                   caption=attack, period_overlay=overlay)
    assert page.count('<button') == 15 and page.count('disabled') == 1
    assert '문곡(왕)<i>과</i>' in page and 'aria-live="polite"' in page
    assert '</script>' not in page and '<img' not in page and 'onerror="' not in page
    assert json.loads(unescape(re.search('data-overlays="([^"]*)"', page)[1])) == overlay
