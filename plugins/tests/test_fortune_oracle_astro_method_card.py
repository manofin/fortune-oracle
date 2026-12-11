"""Fortune Oracle — Astro Method Card Tests (Phase 38B)."""

import sys
from pathlib import Path
import os
import math
import random
import pytest

_plugins_dir = str(Path(__file__).resolve().parents[1])
if _plugins_dir not in sys.path:
    sys.path.insert(0, _plugins_dir)

from hermes_ext.fortune_oracle.astro_method_card import (
    AstroMethodCard,
    DISCLAIMER,
    STATUS_RUNNABLE,
    STATUS_PARTIAL,
    STATUS_BLOCKED,
    ERR_DEPENDENCY_MISSING,
    ERR_CALCULATION_FAILED,
    ERR_INSUFFICIENT_BIRTH_DATA,
    format_sign_degree,
)


@pytest.mark.parametrize("places", [1, 2])
def test_generated_and_finite_grid_positions_never_round_into_the_next_sign(places):
    # Public 4aaca8a fixed 29.999... -> 30.0°, which falsely suggests the
    # next sign. Keep the concrete regression, then test every millidegree
    # plus random binary floats and the largest representable value below 30.
    assert format_sign_degree(29.99999, places).startswith("29.")
    rng = random.Random(0x4AACA8A + places)
    degrees = [i / 1000 for i in range(30000)]
    degrees += [rng.uniform(0, 30) for _ in range(2000)]
    degrees += [math.nextafter(30.0, 0.0)]
    previous = -1.0
    for degree in sorted(degrees):
        rendered = format_sign_degree(degree, places)
        assert rendered.endswith("°")
        displayed = float(rendered.removesuffix("°").removesuffix("…"))
        assert 0 <= displayed < 30
        assert displayed >= previous
        # Ordinary rounding is within half a display unit. At the upper
        # boundary the ellipsis marks a truncated value within one unit.
        tolerance = (1 if "…" in rendered else .5) * 10 ** -places
        assert abs(displayed - degree) <= tolerance + 1e-12
        previous = displayed

# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

class TestAstroMethodCardConstruction:
    def test_defaults(self):
        card = AstroMethodCard()
        assert card.method == ""
        assert card.status == STATUS_BLOCKED
        assert card.facts == {}
        assert card.interpretation == ""
        assert card.confidence == 0.0
        assert card.blockers == []
        assert card.warnings == []
        assert card.disclaimer == DISCLAIMER

# ---------------------------------------------------------------------------
# Factory methods
# ---------------------------------------------------------------------------

class TestBlockedFactory:
    def test_blocked(self):
        card = AstroMethodCard.blocked(
            method="western",
            error_code=ERR_DEPENDENCY_MISSING,
            message="Skyfield not installed",
        )
        assert card.status == STATUS_BLOCKED
        assert card.confidence == 0.0
        assert len(card.blockers) == 1
        assert "DEPENDENCY_MISSING" in card.blockers[0]

    def test_blocked_with_custom_blockers(self):
        card = AstroMethodCard.blocked(
            method="vedic",
            error_code=ERR_INSUFFICIENT_BIRTH_DATA,
            message="location missing",
            blockers=["no lat/lon"],
        )
        assert card.blockers == ["no lat/lon"]

class TestPartialFactory:
    def test_partial(self):
        card = AstroMethodCard.partial(
            method="western",
            facts={"planets": ["Sun Aries"]},
            interpretation="태양은 양자리입니다.",
            warnings=["house 계산 불가"],
        )
        assert card.status == STATUS_PARTIAL
        assert card.facts == {"planets": ["Sun Aries"]}
        assert card.confidence == 0.5
        assert len(card.warnings) == 1

class TestRunnableFactory:
    def test_runnable(self):
        card = AstroMethodCard.runnable(
            method="vedic",
            facts={"grahas": ["Surya Mesha"]},
            interpretation="수리야는 메샤 라시에 있습니다.",
            confidence=0.8,
        )
        assert card.status == STATUS_RUNNABLE
        assert card.confidence == 0.8

# ---------------------------------------------------------------------------
# is_ok
# ---------------------------------------------------------------------------

class TestIsOk:
    def test_runnable_is_ok(self):
        card = AstroMethodCard(status=STATUS_RUNNABLE)
        assert card.is_ok() is True

    def test_partial_is_ok(self):
        card = AstroMethodCard(status=STATUS_PARTIAL)
        assert card.is_ok() is True

    def test_blocked_is_not_ok(self):
        card = AstroMethodCard(status=STATUS_BLOCKED)
        assert card.is_ok() is False

# ---------------------------------------------------------------------------
# add_warning
# ---------------------------------------------------------------------------

class TestAddWarning:
    def test_add_warning(self):
        card = AstroMethodCard()
        card.add_warning("test warning")
        assert "test warning" in card.warnings

    def test_duplicate_warning(self):
        card = AstroMethodCard()
        card.add_warning("test")
        card.add_warning("test")
        assert card.warnings.count("test") == 1

    def test_empty_warning(self):
        card = AstroMethodCard()
        card.add_warning("")
        assert card.warnings == []

# ---------------------------------------------------------------------------
# DISCLAIMER
# ---------------------------------------------------------------------------

class TestDisclaimer:
    def test_disclaimer_present(self):
        card = AstroMethodCard()
        assert "자기성찰" in card.disclaimer
        assert "확정적 판단" in card.disclaimer
        assert "의학" in card.disclaimer
