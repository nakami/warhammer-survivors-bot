import math

from warhammer_survivors_bot import risk
from warhammer_survivors_bot.vision import PLAYER_POS, Objects


def _ring(radius: float, count: int):
    px, py = PLAYER_POS
    return [(int(px + radius * math.cos(2 * math.pi * i / count)),
             int(py + radius * math.sin(2 * math.pi * i / count)), 400) for i in range(count)]


def test_empty_screen_is_relaxed() -> None:
    value = risk.assess(Objects(), 0.0, 0.95)
    assert risk.mood(value)[1] == "relaxed"


def test_many_enemies_at_a_distance_are_still_relaxed() -> None:
    value = risk.assess(Objects(enemies=_ring(150, 40)), 0.2, 0.95)
    assert risk.mood(value)[1] == "relaxed"


def test_taking_damage_is_alarming() -> None:
    meter = risk.RiskMeter()
    for i, hp in enumerate([0.95, 0.9, 0.82, 0.75, 0.7, 0.68]):
        level = meter.update(i * 0.5, Objects(), 0.0, hp)
    assert risk.mood(level)[1] in ("danger", "critical")


def test_calms_down_after_the_damage_stops() -> None:
    meter = risk.RiskMeter()
    for i, hp in enumerate([0.95, 0.8, 0.7]):
        meter.update(i * 0.5, Objects(), 0.0, hp)
    for i in range(30):  # 15 s without damage
        level = meter.update(2.0 + i * 0.5, Objects(), 0.0, 0.7)
    assert risk.mood(level)[1] == "relaxed"


def test_nearby_elite_and_being_surrounded_raise_risk() -> None:
    px, py = PLAYER_POS
    calm = risk.assess(Objects(), 0.0, 1.0)
    elite = risk.assess(Objects(elites=[(px + 120, py, 1.0)]), 0.0, 1.0)
    both = risk.assess(Objects(elites=[(px + 120, py, 1.0)]), 0.8, 1.0)
    assert calm < 0.05 and elite >= 0.5 and both > elite


def test_low_health_alone_is_mild() -> None:
    assert risk.mood(risk.assess(Objects(), 0.0, 0.15))[1] in ("focused", "tense")


def test_moods_cover_the_whole_range() -> None:
    labels = [risk.mood(v / 10)[1] for v in range(11)]
    assert labels[0] == "relaxed" and labels[-1] == "critical"
