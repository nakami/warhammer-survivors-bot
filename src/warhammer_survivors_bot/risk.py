"""How dangerous is the current moment? A 0..1 risk level plus a mood emoji.

Inputs come from what the bot already sees each frame:
- contact: how close the nearest enemy is, relative to the measured contact
  distance (~80 px; nothing at >= 1.6 x SAFE_DISTANCE),
- encirclement: share of directions around the player blocked by enemies,
- elites/bosses: how close the nearest one is (they hit hard on contact),
- health: low health amplifies a threat (but is no threat by itself).
"""

from __future__ import annotations

import math

from warhammer_survivors_bot.steering import CONTACT_DISTANCE, SAFE_DISTANCE
from warhammer_survivors_bot.vision import PLAYER_POS, Objects

# (upper bound of the level, emoji, label)
MOODS = [
    (0.2, "\U0001F60E", "relaxed"),    # smiling face with sunglasses
    (0.4, "\U0001F642", "focused"),    # slightly smiling face
    (0.6, "\U0001F62C", "tense"),      # grimacing face
    (0.8, "\U0001F630", "danger"),     # anxious face with sweat
    (1.01, "\U0001F631", "critical"),  # face screaming in fear
]
GAME_OVER = ("\U0001F480", "game over")   # skull
IDLE = ("\U0001F4A4", "not in a run")     # zzz


def features(nearest: float, encirclement: float, enemies: int,
             nearest_elite: float) -> list[float]:
    """Inputs of the fitted risk model (see scripts/fit_risk.py); distances in px."""
    close = min(1.5, max(0.0, (200.0 - nearest) / 120.0))
    elite = min(1.5, max(0.0, (250.0 - nearest_elite) / 160.0))
    return [close, close * close, encirclement, close * encirclement,
            math.log1p(enemies) / 5.0, elite]


def assess(objs: Objects, encirclement: float, health: float | None) -> float:
    """Risk level 0 (nothing around) .. 1 (about to be overrun)."""
    px, py = PLAYER_POS
    nearest = min((math.hypot(ex - px, ey - py) for ex, ey, _ in objs.enemies),
                  default=math.inf)
    far = SAFE_DISTANCE * 1.6
    contact = min(1.0, max(0.0, (far - nearest) / (far - CONTACT_DISTANCE)))
    hurt = 0.0 if health is None else min(1.0, max(0.0, (0.7 - health) / 0.6))
    # Distance to the nearest elite/boss in units of an elite's size: contact
    # damage starts below ~90 px, so 1 at 90 px, 0 beyond 300 px.
    elite = min((math.hypot(ex - px, ey - py) / size for ex, ey, size in objs.elites),
                default=math.inf)
    elite_close = min(1.0, max(0.0, (300.0 - elite) / 210.0))
    # Independent threats combine like probabilities: any one can be dangerous,
    # several together more so, but none of the milder ones saturates alone.
    threat = 1.0 - ((1.0 - 0.75 * contact) * (1.0 - 0.6 * encirclement)
                    * (1.0 - 0.8 * elite_close))
    # Low health makes a threat worse; on its own (nobody near) it is no risk.
    risk = threat * (0.9 + 0.4 * hurt)
    return min(1.0, risk)


def mood(risk: float) -> tuple[str, str]:
    for upper, emoji, label in MOODS:
        if risk < upper:
            return emoji, label
    return MOODS[-1][1], MOODS[-1][2]
