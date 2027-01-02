from copy import deepcopy
from unittest.mock import patch
import subprocess

import pytest
from hermes_ext.harujido import compatibility as module
from hermes_ext.harujido.bazi_bridge import BaziResult
from hermes_ext.harujido.reading_localization import localize_reading

A = {'birth_date':'1990-05-15','birth_time':'07:30','birth_place':'PRIVATE PLACE','name_hanja':'PRIVATE NAME'}
B = {'birth_date':'1988-03-02','birth_time':'22:10'}
CHART_A = {'year':'甲子','month':'乙丑','day':'丙寅','time':'丁卯'}
CHART_B = {'year':'戊辰','month':'己酉','day':'庚午','time':'辛未'}


def chart(pillars):
    return BaziResult(ok=True,engine='fixture',eight_char=deepcopy(pillars))


def test_only_cross_chart_evidence_no_intra_chart_relations():
    original_a,original_b = chart(CHART_A),chart(CHART_B)
    with patch.object(module,'calculate_bazi_from_profile',side_effect=[original_a,original_b]) as calc:
        result = module.build_compatibility(A,B)
    assert calc.call_count == 2
    assert result['ok'] and result['status'] == 'runnable'
    assert len(result['cross_relations']) == 3
    assert all(m['relation'] == '육충' for m in result['cross_relations'])
    # A's 子丑 and B's 辰酉 are internal harmonies, never comparison evidence.
    assert not any(m['relation'] == '육합' for m in result['cross_relations'])
    assert result['day_master_relation'] == 'wealth'  # 丙火 controls 庚金
    assert original_a.eight_char == CHART_A and original_b.eight_char == CHART_B
    assert 'score' not in result
    for private in ('1990-05-15','07:30','PRIVATE PLACE','PRIVATE NAME'):
        assert private not in str(result)


def test_unknown_time_is_removed_from_pillars_and_elements():
    missing = {**A,'birth_time':None}
    with patch.object(module,'calculate_bazi_from_profile',side_effect=[chart(CHART_A),chart(CHART_B)]) as calc:
        result = module.build_compatibility(missing,B)
    assert result['status'] == 'partial'
    assert 'birth_time' not in calc.call_args_list[0].args[0]
    assert 'time' not in result['charts'][0]['pillars']
    assert sum(result['charts'][0]['elements'].values()) == 6
    assert sum(result['charts'][1]['elements'].values()) == 8
    assert all(m['a_pillar'] != 'time' for m in result['cross_relations'])
    assert '시주 오행은 제외' in result['text']


def test_swapping_profiles_swaps_evidence_without_changing_pairs():
    with patch.object(module,'calculate_bazi_from_profile',side_effect=[chart(CHART_A),chart(CHART_B)]):
        ab = module.build_compatibility(A,B)
    with patch.object(module,'calculate_bazi_from_profile',side_effect=[chart(CHART_B),chart(CHART_A)]):
        ba = module.build_compatibility(B,A)
    pairs_ab = {(m['a_pillar'],m['b_pillar'],tuple(m['branches']),m['relation']) for m in ab['cross_relations']}
    pairs_ba = {(m['b_pillar'],m['a_pillar'],tuple(reversed(m['branches'])),m['relation']) for m in ba['cross_relations']}
    assert pairs_ab == pairs_ba
    assert ba['day_master_relation'] == 'pressure'


@pytest.mark.parametrize('profile', [None,{}, {'birth_date':'1990-02-30'},
    {'birth_date':'19900515'}, {'birth_date':'1990-05-15','birth_time':'24:00'},
    {'birth_date':'1990-05-15','birth_time':123}])
def test_invalid_profile_blocks_before_calculation(profile):
    with patch.object(module,'calculate_bazi_from_profile') as calc:
        result = module.build_compatibility(profile,B)
    assert result['ok'] is False
    assert not calc.called
    assert 'charts' not in result


def test_second_chart_failure_never_returns_half_comparison_or_private_error():
    with patch.object(module,'calculate_bazi_from_profile',side_effect=[chart(CHART_A),RuntimeError('PRIVATE SECRET')]):
        result = module.build_compatibility(A,B)
    assert result['ok'] is False and result['status'] == 'blocked'
    assert 'PRIVATE' not in str(result) and 'charts' not in result
    with patch.object(module,'calculate_bazi_from_profile',return_value=chart({'year':'甲子','month':'乙丑','day':''})):
        assert module.build_compatibility(A,B)['ok'] is False


def test_real_two_chart_route_runs_node_once_per_person():
    with patch('hermes_ext.harujido.bazi_bridge.subprocess.run',wraps=subprocess.run) as node:
        result = module.build_compatibility(
            {'birth_date': '1990-05-15', 'birth_time': '07:30'},
            {'birth_date': '1988-03-02', 'birth_time': '22:10'},
        )
    assert result['ok']
    assert node.call_count == 2
    assert all(c['backend'] == 'lunar-javascript' for c in result['charts'])
    assert result['evidence']['comparison'] == 'cross_chart_only'
    assert '1990-05-15' not in str(result)


@pytest.mark.parametrize('a_profile,b_profile,zones', [
    (
        {'birth_date': '1990-05-15', 'birth_time': '07:30', 'timezone': 'America/New_York'},
        {'birth_date': '1988-03-02', 'birth_time': '22:10', 'timezone': 'Asia/Seoul'},
        ['America/New_York', 'Asia/Seoul'],
    ),
    (
        {'birth_date': '1990-05-15', 'timezone': 'America/New_York'},
        {'birth_date': '1988-03-02', 'timezone': 'Asia/Seoul'},
        ['America/New_York', 'Asia/Seoul'],
    ),
])
def test_each_profile_preserves_its_explicit_birth_timezone(a_profile, b_profile, zones):
    with patch.object(module, 'calculate_bazi_from_profile', side_effect=[chart(CHART_A), chart(CHART_B)]) as calc:
        result = localize_reading(module.build_compatibility(a_profile, b_profile), 'en')
    assert result['ok']
    assert [call.args[0]['timezone'] for call in calc.call_args_list] == zones
    assert [item['birth_timezone'] for item in result['charts']] == zones
    assert all(item['timezone_source'] == 'explicit' for item in result['charts'])
    assert 'America/New_York' in result['text']
    assert '1990-05-15' not in str(result)


@pytest.mark.parametrize('zone', ['Invalid/Zone', '', None, 123])
def test_invalid_explicit_timezone_never_falls_back(zone):
    with patch.object(module, 'calculate_bazi_from_profile') as calc:
        assert not module.build_compatibility({**A, 'timezone': zone}, B)['ok']
    calc.assert_not_called()


def test_two_explicit_profiles_and_default_disclosure_do_not_mutate_inputs():
    a, b = deepcopy(A), {**B, 'timezone': 'America/Chicago'}
    originals = deepcopy((a, b))
    with patch.object(module, 'calculate_bazi_from_profile', side_effect=[chart(CHART_A), chart(CHART_B)]) as calc:
        result = localize_reading(module.build_compatibility(a, b), 'en')
    assert result['ok'] and calc.call_count == 2
    assert (a, b) == originals
    assert result['charts'][0]['timezone_source'] == 'default'
    assert 'Asia/Seoul (default; not supplied)' in result['text']


def test_real_same_instant_in_two_birth_zones_has_same_solar_term_pillars():
    result = module.build_compatibility(
        {'birth_date': '2024-02-04', 'birth_time': '03:20', 'timezone': 'America/New_York'},
        {'birth_date': '2024-02-04', 'birth_time': '17:20', 'timezone': 'Asia/Seoul'},
    )
    assert result['ok']
    a, b = result['charts']
    assert a['pillars']['year'] == b['pillars']['year']
    assert a['pillars']['month'] == b['pillars']['month']
