"""Five synthetic boundary inputs. Only the DE440s-dependent facts are replayed."""
from datetime import datetime

import pytest

from hermes_ext.fortune_oracle import integrated_report, qimen_chaibu, vedic_bridge, western_bridge
from hermes_ext.fortune_oracle.astro_method_card import AstroMethodCard
from hermes_ext.fortune_oracle.solar_terms import SOLAR_TERMS, SolarTermInstant
from integrated_invariants import assert_report_grid, record_adapter_facts

# Projections of the real astronomy bridge outputs for these synthetic clocks in
# Asia/Seoul. Values are in degrees; preserve the sign when rounding the fixtures.
# The wide sweep obtains all these values from the kernel on every chart.
STANDARD = ("1996-04-18", "09:30")
EMPTY_TIED = ("2002-09-14", "04:30")
LATE_ZI = ("2026-02-04", "23:30")
LICHUN = ("2026-02-04", "06:00")
SKY = {
    STANDARD: ((28.2629, 72.8452, 47.1573, 1.2567),
               (("Mesha", 5.3186), ("Vrishabha", 19.0388), ("Mesha", 23.3509), ("Meena", 7.4503)),
               "清明", "1996-04-04T12:01:59+00:00"),
    EMPTY_TIED: ((170.8337, 214.3571, 193.192, 88.3869),
                 (("Vrishchika", 27.6507), ("Tula", 10.4668), ("Kanya", 19.3017), ("Mithuna", 4.4966)),
                 "白露", "2002-09-07T19:31:02+00:00"),
    LATE_ZI: ((315.7799, 322.6985, 325.8583, 359.0019),
              (("Simha", 25.4532), ("Makara", 28.4749), ("Kumbha", 1.6347), ("Meena", 4.7783)),
              "立春", "2026-02-03T20:02:07+00:00"),
    LICHUN: ((315.0407, 321.7841, 324.5659, 358.9279),
             (("Simha", 15.7573), ("Makara", 27.5605), ("Kumbha", 0.3423), ("Meena", 4.7043)),
             "立春", "2026-02-03T20:02:07+00:00"),
}


@pytest.mark.parametrize("case", [STANDARD, EMPTY_TIED, (STANDARD[0], ""), LATE_ZI, LICHUN],
                         ids=["standard", "empty-ming-tied-elements", "unknown-time", "late-zi", "lichun"])
def test_boundary_archetype(monkeypatch, case):
    day, clock = case
    profile = dict(birth_date=day, birth_time=clock, gender="female", timezone="Asia/Seoul",
                   latitude=36.0, longitude=127.0)

    def western(birth):
        assert birth.birth_datetime == f"{day}T{clock}"
        rows = [dict(name=name, longitude=lon) for name, lon in
                zip(("Sun", "Venus", "Mercury", "Saturn"), SKY[case][0], strict=True)]
        return AstroMethodCard(method="western", status="runnable", backend="skyfield-jpl-de440s",
                               calculation_mode="computed", facts={"planet_positions": rows})

    def vedic(birth):
        assert birth.birth_datetime == f"{day}T{clock}"
        rows = [dict(name=name, rashi=rashi, degree=degree) for name, (rashi, degree) in
                zip(("Moon", "Venus", "Mercury", "Saturn"), SKY[case][1], strict=True)]
        return AstroMethodCard(method="vedic", status="runnable", backend="skyfield-jpl-de440s-lahiri",
                               calculation_mode="computed", facts={"graha_positions": rows})

    def current_term(local):
        assert local.strftime("%Y-%m-%d %H:%M") == f"{day} {clock}"
        hanja, instant = SKY[case][2:]
        term = next(t for t in SOLAR_TERMS if t.hanja == hanja)
        return SolarTermInstant(term, datetime.fromisoformat(instant))

    monkeypatch.setattr(western_bridge, "calculate_western_method_card", western)
    monkeypatch.setattr(vedic_bridge, "calculate_vedic_method_card", vedic)
    monkeypatch.setattr(qimen_chaibu, "current_solar_term", current_term)
    cards = record_adapter_facts(monkeypatch)
    result = integrated_report.build_integrated_report(profile)
    assert_report_grid(result, unknown_time=not clock)
    if case == STANDARD:
        assert cards["ziwei"]["ming_gong"]["main_stars"]
    elif case == EMPTY_TIED:
        assert cards["ziwei"]["ming_gong"]["is_empty"]
        for theme in (t for t in result["themes"] if t["id"] in {"temperament", "relationships"}):
            ziwei = [c for c in theme["claims"] if c["method"] == "ziwei"]
            assert ziwei and all(c["id"].startswith("ziwei.borrowed_ming_") for c in ziwei)
        assert "대궁 차성" in result["text"]
        resources = next(t for t in result["themes"] if t["id"] == "resources")
        assert len([c for c in resources["claims"] if c["method"] == "bazi"]) > 1
    elif not clock:
        assert set(cards["bazi"]["eight_char"]) == {"year", "month", "day"}
    else:
        pillars = cards["bazi"]["eight_char"]
        board = cards["qimen"]
        assert board["jie_qi"] == "立春"
        assert board["four_pillars"] == {"year": pillars["year"], "month": pillars["month"],
                                         "day": pillars["day"], "hour": pillars["time"]}
        assert (pillars["year"], pillars["month"], pillars["day"]) == ("丙午", "庚寅", "己酉")
        assert pillars["time"] == ("丙子" if case == LATE_ZI else "丁卯")
