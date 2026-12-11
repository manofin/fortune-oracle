"""Bounded, mutation-safe ephemeris reuse without retaining birth inputs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest

from hermes_ext.fortune_oracle import ephemeris, oracle_method_adapters as adapters
from hermes_ext.fortune_oracle.astro_input import AstroBirthInput
from hermes_ext.fortune_oracle.oracle_method_card import OracleMethodCard


MOMENT = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("wall,zone,expected", [
    ("1992-08-14T10:30", "Asia/Seoul", datetime(1992, 8, 14, 1, 30, tzinfo=timezone.utc)),
    ("2024-07-01T08:00", "America/New_York", datetime(2024, 7, 1, 12, tzinfo=timezone.utc)),
])
def test_birth_chart_callers_supply_canonical_utc(wall, zone, expected):
    actual = ephemeris.birth_utc(AstroBirthInput(birth_datetime=wall, timezone=zone))
    assert actual == expected and actual.tzinfo is timezone.utc


@pytest.fixture
def sample(monkeypatch):
    kernel, timescale = object(), object()
    calls = []

    def calculate(moment, loaded_kernel, loaded_timescale):
        calls.append((moment, loaded_kernel, loaded_timescale))
        return [{"name": "Sun", "longitude": float(moment.hour), "speed": 1.0,
                 "retrograde": False, "target": 10}], moment

    monkeypatch.setattr(ephemeris, "resources", lambda: (kernel, timescale))
    monkeypatch.setattr(ephemeris, "_calculate_positions", calculate)
    return calls


def test_reuse_is_opt_in_and_cannot_retain_or_mutate_another_result(sample):
    with ephemeris.reuse_positions():
        cache = ephemeris._position_reuse.get()
        rows, instant = ephemeris.positions(MOMENT)
        rows[0]["longitude"] = -999
        rows.append({"name": "private consumer annotation"})
        second, second_instant = ephemeris.positions(MOMENT)
        assert second == [{"name": "Sun", "longitude": 12.0, "speed": 1.0,
                           "retrograde": False, "target": 10}]
        assert instant == second_instant == MOMENT
        second[0].clear()
        assert ephemeris.positions(MOMENT)[0][0]["name"] == "Sun"
        assert len(sample) == 1
    assert cache == {} and ephemeris._position_reuse.get() is None
    ephemeris.positions(MOMENT)
    ephemeris.positions(MOMENT)
    assert len(sample) == 3  # No cache survives the multi-method reading.


def test_different_instants_do_not_share_positions_and_only_one_is_retained(sample):
    with ephemeris.reuse_positions():
        for offset in (0, 1, 0):
            moment = MOMENT + timedelta(hours=offset)
            assert ephemeris.positions(moment)[0][0]["longitude"] == float(moment.hour)
            assert len(ephemeris._position_reuse.get()) == 1
    assert len(sample) == 3


@pytest.mark.parametrize("zone,wall", [
    ("America/New_York", (2024, 11, 3, 1, 30)),
    ("Australia/Lord_Howe", (2024, 4, 7, 1, 45)),
])
def test_local_fold_instants_and_wall_clock_speed_samples_are_not_reused(sample, monkeypatch, zone, wall):
    # Independent timestamp oracle: the two folds compare equal in Python,
    # but their UTC centers differ. Legacy sampling also adds/subtracts an
    # hour in the supplied zone, which need not mean two elapsed UTC hours.
    def oracle(moment):
        center = moment.astimezone(timezone.utc)
        before = (moment - timedelta(hours=1)).astimezone(timezone.utc)
        after = (moment + timedelta(hours=1)).astimezone(timezone.utc)
        return [{"longitude": center.timestamp(), "speed": (after - before).total_seconds()}], center

    calls = []

    def calculate(moment, *_):
        calls.append(moment)
        return oracle(moment)

    monkeypatch.setattr(ephemeris, "_calculate_positions", calculate)
    first = datetime(*wall, tzinfo=ZoneInfo(zone), fold=0)
    second = first.replace(fold=1)
    assert first == second
    assert first.astimezone(timezone.utc) != second.astimezone(timezone.utc)
    with ephemeris.reuse_positions():
        for moment in (first, second, first, second):
            assert ephemeris.positions(moment) == oracle(moment)
        assert ephemeris._position_reuse.get() == {}
    assert len(calls) == 4

    # Normalizing only the key would be incorrect: the very same instant in
    # UTC has a different centered speed window than the local fold input.
    utc = first.astimezone(timezone.utc)
    assert oracle(first)[0][0]["speed"] != oracle(utc)[0][0]["speed"]
    with ephemeris.reuse_positions():
        assert ephemeris.positions(first) == oracle(first)
        assert ephemeris.positions(utc) == oracle(utc)
        assert ephemeris.positions(utc) == oracle(utc)
    assert len(calls) == 6  # Only the repeated canonical UTC input was shared.


def test_nested_scope_restores_outer_scope_and_exception_discards_inner_data(sample):
    with ephemeris.reuse_positions():
        outer = ephemeris.positions(MOMENT)
        with pytest.raises(RuntimeError):
            with ephemeris.reuse_positions():
                inner_cache = ephemeris._position_reuse.get()
                ephemeris.positions(MOMENT)
                raise RuntimeError("abort this reading")
        assert inner_cache == {}
        assert ephemeris.positions(MOMENT) == outer
        assert len(sample) == 2
    assert ephemeris._position_reuse.get() is None


def test_failed_calculation_is_retried_in_the_same_scope(sample, monkeypatch):
    calculate = ephemeris._calculate_positions
    attempts = []

    def fail_once(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise ephemeris.EphemerisUnavailable("JPL kernel could not be read")
        return calculate(*args)

    monkeypatch.setattr(ephemeris, "_calculate_positions", fail_once)
    with ephemeris.reuse_positions():
        with pytest.raises(ephemeris.EphemerisUnavailable):
            ephemeris.positions(MOMENT)
        assert ephemeris.positions(MOMENT) == ephemeris.positions(MOMENT)
    assert len(attempts) == 2 and len(sample) == 1


def test_cache_hit_revalidates_resources_and_replaced_kernel_is_recomputed(sample, monkeypatch):
    resources = ephemeris.resources()
    with ephemeris.reuse_positions():
        ephemeris.positions(MOMENT)
        monkeypatch.setattr(ephemeris, "resources", lambda: (object(), resources[1]))
        ephemeris.positions(MOMENT)
        assert len(sample) == 2

        def unavailable():
            raise ephemeris.EphemerisUnavailable("JPL DE440s is not provisioned")

        monkeypatch.setattr(ephemeris, "resources", unavailable)
        with pytest.raises(ephemeris.EphemerisUnavailable):
            ephemeris.positions(MOMENT)
        assert len(sample) == 2


def test_concurrent_readings_keep_separate_scopes(sample):
    ready = Barrier(2)

    def reading(_):
        with ephemeris.reuse_positions():
            first = ephemeris.positions(MOMENT)
            ready.wait(timeout=5)
            return ephemeris.positions(MOMENT) == first

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(reading, range(2))) == [True, True]
    assert len(sample) == 2 and ephemeris._position_reuse.get() is None


def test_bulk_adapter_reuses_positions_and_discards_them_before_return(sample, monkeypatch):
    def calculated(method):
        rows, _ = ephemeris.positions(MOMENT)
        return OracleMethodCard(method=method, label_ko=method, status="runnable",
                                backend="synthetic", calculation_mode="computed",
                                facts={"positions": rows})

    monkeypatch.setattr(adapters, "adapt_bazi", lambda _: OracleMethodCard.blocked("bazi", "test", "test"))
    monkeypatch.setattr(adapters, "adapt_ziwei", lambda _: OracleMethodCard.blocked("ziwei", "test", "test"))
    monkeypatch.setattr(adapters, "adapt_western", lambda *args, **kwargs: calculated("western"))
    monkeypatch.setattr(adapters, "adapt_vedic", lambda *args, **kwargs: calculated("vedic"))
    first = adapters.adapt_all(object())
    assert first[1].facts == first[2].facts and len(sample) == 1
    first[1].facts["positions"][0]["name"] = "changed in one method"
    assert first[2].facts["positions"][0]["name"] == "Sun"
    adapters.adapt_all(object())
    assert len(sample) == 2 and ephemeris._position_reuse.get() is None
