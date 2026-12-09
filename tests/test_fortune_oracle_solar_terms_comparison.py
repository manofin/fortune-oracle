"""Compare every 2024–2027 term with the UTC+8 clock used by the Bazi bridge."""
from datetime import datetime
import json
from statistics import median
import subprocess
import sys

import pytest
from _fo_paths import repo_path

sys.path.insert(0, repo_path("plugins"))

from hermes_ext.fortune_oracle.bazi_bridge import _SCRIPTS_DIR
from hermes_ext.fortune_oracle.solar_terms import solar_terms_for_year

YEARS = range(2024, 2028)

# getJieQiTable() uses simplified Chinese and includes adjacent years. In a
# June-based table the current December solstice is DONG_ZHI; 冬至 is last year's.
NODE_KEYS_BY_LONGITUDE = (
    "春分", "清明", "谷雨", "立夏", "小满", "芒种", "夏至", "小暑",
    "大暑", "立秋", "处暑", "白露", "秋分", "寒露", "霜降", "立冬",
    "小雪", "大雪", "DONG_ZHI", "小寒", "大寒", "立春", "雨水", "惊蛰",
)


def comparison_deltas():
    """Return signed Skyfield minus lunar-javascript seconds by year and longitude."""
    script = """
        const { Solar } = require('lunar-javascript');
        const tables = {};
        for (const arg of process.argv.slice(1)) {
            const year = Number(arg);
            const table = Solar.fromYmd(year, 6, 1).getLunar().getJieQiTable();
            tables[year] = {};
            for (const [name, solar] of Object.entries(table)) {
                if (solar.getYear() === year) {
                    tables[year][name] = solar.toYmdHms() + '+08:00';
                }
            }
        }
        process.stdout.write(JSON.stringify(tables));
    """
    result = subprocess.run(
        ["node", "-e", script, *map(str, YEARS)], cwd=_SCRIPTS_DIR,
        check=True, capture_output=True, text=True, timeout=15,
    )
    tables = json.loads(result.stdout)
    deltas = {}
    for year in YEARS:
        table = tables[str(year)]
        assert set(table) == set(NODE_KEYS_BY_LONGITUDE), year
        reference = {index * 15: datetime.fromisoformat(table[key])
                     for index, key in enumerate(NODE_KEYS_BY_LONGITUDE)}
        events = solar_terms_for_year(year)
        assert len(events) == 24, year
        for event in events:
            degrees = event.term.longitude
            deltas[year, degrees] = (event.instant - reference[degrees]).total_seconds()
    assert len(deltas) == 96
    return deltas


@pytest.mark.astronomy
def test_all_terms_against_lunar_javascript():
    """For 1.7.7, median |Δ| = 0.5466355 s and max |Δ| = 2.587778 s (2024 상강)."""
    deltas = comparison_deltas()
    furthest = max(deltas, key=lambda key: abs(deltas[key]))
    assert abs(deltas[furthest]) < 3.0, (furthest, deltas[furthest])
    assert median(abs(delta) for delta in deltas.values()) < 1.0
