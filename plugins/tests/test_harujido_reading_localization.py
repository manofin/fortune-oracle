from copy import deepcopy
from itertools import product
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

import pytest

from hermes_ext.harujido.compatibility import build_compatibility
from hermes_ext.harujido.daily_reading import prepare_kline_reading
from hermes_ext.harujido.divination import build_tarot_reading, build_iching_reading
from hermes_ext.harujido.reading_localization import localize_reading,TAROT_EN,HEXAGRAM_EN


def english(text):
    assert not re.search('[가-힣]',text)


def test_every_card_has_english_name_and_both_orientations_without_redraw():
    assert len(TAROT_EN) == 78
    assert len({c[0] for c in TAROT_EN}) == 78
    assert TAROT_EN[8][0] == 'Strength' and TAROT_EN[11][0] == 'Justice'
    for index in range(78):
        ko = build_tarot_reading('질문',draws=[(index,False),((index+1)%78,True),((index+2)%78,False)])
        original = deepcopy(ko)
        with patch('hermes_ext.harujido.divination.SystemRandom',side_effect=AssertionError('must not draw')):
            en = localize_reading(ko,'en')
        assert ko == original
        assert [(c['id'],c['reversed']) for c in en['cards']] == [(c['id'],c['reversed']) for c in ko['cards']]
        assert en['evidence'] == ko['evidence']
        english(en['text'])
        assert all(c['interpretation'] for c in en['cards'])


def test_every_hexagram_preserves_lines_numbers_and_changing_evidence():
    assert len(HEXAGRAM_EN) == len({h[0] for h in HEXAGRAM_EN}) == 64
    for values in product((6,9),repeat=6):
        ko = build_iching_reading('질문',lines=list(values))
        original = deepcopy(ko)
        en = localize_reading(ko,'en')
        assert ko == original
        for key in ('lines','coins','changing_lines','evidence'):
            assert en[key] == ko[key]
        assert en['hexagram']['number'] == ko['hexagram']['number']
        assert en['transformed']['number'] == ko['transformed']['number']
        assert en['transformed']['lines'] == ko['transformed']['lines']
        english(en['text'])
    fixed = localize_reading(build_iching_reading('question', lines=[7,8,7,8,7,8]), 'en')
    assert fixed['hexagram']['name'] == 'After Completion'
    assert 'No changing lines' in fixed['text']


def test_english_compatibility_preserves_two_real_charts_and_cross_evidence():
    from hermes_ext.harujido import bazi_bridge
    a = {'birth_date':'1990-05-15','birth_time':'07:30'}
    b = {'birth_date':'1988-03-02','birth_time':'22:10'}
    with patch.object(bazi_bridge.subprocess,'run',wraps=subprocess.run) as node:
        ko = build_compatibility(a, b)
        en = localize_reading(build_compatibility(a, b), 'en')
    assert node.call_count == 4  # Two independent user requests, exactly two charts each.
    for key in ('charts','cross_relations','day_master_relation','evidence','status'):
        assert ko[key] == en[key]
    english(en['text'])
    assert 'success probability' in en['text']
    assert '1990-05-15' not in en['text'] and '07:30' not in en['text']
    partial = localize_reading(build_compatibility({'birth_date':'1990-05-15'}, {'birth_date':'1988-03-02'}), 'en')
    assert partial['status'] == 'partial' and 'hour pillar' in partial['text']


def test_english_kline_candles_keep_ohlc_and_localize_text():
    from hermes_ext.harujido import kline
    profile = {'birth_date':'1990-05-15','birth_time':'07:30','gender':'male'}
    ko = kline.build_monthly_kline(profile,2026,10)
    en = kline.build_monthly_kline({**profile,'language':'en'},2026,10)
    assert [(c.date,c.open,c.close,c.high,c.low) for c in ko] == [(c.date,c.open,c.close,c.high,c.low) for c in en]
    assert all(not re.search('[가-힣]',c.label+c.dayun_theme) for c in en)
    text = kline.render_month_kline({**profile,'language':'en'},year=2026,month=10)
    english(text)
    assert 'Oct 2026' in text and 'interpretive index' in text
    assert '31 days' in text
    annual = kline.render_life_kline({**profile,'language':'en'},year=2026)
    english(annual)
    assert '12 months' in annual
    assert 'no K-line' in kline.render_month_kline({'language':'en'})


def test_english_png_has_translated_labels_caption_and_verified_image(tmp_path):
    from hermes_ext.harujido import chart_renderer,core
    from matplotlib.text import Text
    from PIL import Image
    profile = {'birth_date':'1990-05-15','birth_time':'07:30','gender':'male','language':'en'}
    captured = []
    original = Text.set_text
    def capture(self,text):
        if text:
            captured.append(str(text))
        return original(self,text)
    with patch.object(Text,'set_text',capture):
        path = chart_renderer.render_month_card_png(profile,year=2026,month=10,output_path=tmp_path/'english.png')
    english('\n'.join(captured))
    assert any('Average' in t for t in captured)
    assert any('calendar years' in t for t in captured)
    image = Image.open(path).convert('RGB')
    assert image.width > 800 and image.height > 400
    assert any(low != high for low,high in image.getextrema())
    # Caption is checked with the real renderer, not a hand-built mock response.
    response = core.render_kline_card(profile=profile,year=2026,month=10)
    english(response)
    assert response.startswith('MEDIA:') and '2026-10 K-line card' in response
    Path(response.splitlines()[0][6:]).unlink()
    english(core.render_kline_card(profile={'language':'en'}))


def test_kline_command_route_honors_calendar_and_calls_chart_once():
    from datetime import datetime,timezone
    from hermes_ext.harujido import bazi_bridge
    profile = {'birth_date':'1990-05-15','birth_time':'07:30','gender':'male'}
    now = datetime(2026,1,1,1,tzinfo=timezone.utc)
    with patch.object(bazi_bridge.subprocess,'run',wraps=subprocess.run) as node:
        result = prepare_kline_reading(profile, command='month_kline', language='en',
                                       reading_timezone='America/Los_Angeles', now=now)
    assert node.call_count == 1 and result['ok']
    assert result['candles'][0]['date'] == '2025-12-01'
    assert result['candles'][-1]['date'] == '2025-12-31'
    english(result['text'])
    assert prepare_kline_reading(profile, command='month_kline', args='2026-13', language='en')['ok'] is False
    assert prepare_kline_reading(profile, command='year_kline', args='2026', language='en')['ok'] is True


@pytest.mark.parametrize('language', ['ko', 'en'])
def test_iching_speech_text_describes_same_draw_in_words(language):
    source = build_iching_reading('PUBLIC_TEST', lines=[7, 8, 9, 8, 7, 6])
    reading = localize_reading(source, language) if language == 'en' else source
    assert reading['lines'] == [7, 8, 9, 8, 7, 6]
    assert reading['changing_lines'] == [3, 6]
    assert reading['hexagram']['number'] == 63 and reading['transformed']['number'] == 42
    assert '━' in reading['text'] and '━' not in reading['speech_text']
    assert 'PUBLIC_TEST' not in reading['speech_text']
    if language == 'en':
        assert 'Line 6: old yin, changing.' in reading['speech_text']
        assert 'Line 3: old yang, changing.' in reading['speech_text']
        assert 'Line 2: young yin, unchanging.' in reading['speech_text']
        assert 'Line 1: young yang, unchanging.' in reading['speech_text']
    else:
        assert '6효: 노음, 변화하는 음효.' in reading['speech_text']
        assert '3효: 노양, 변화하는 양효.' in reading['speech_text']
