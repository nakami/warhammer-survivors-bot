"""How dangerous is the current moment? A 0..1 risk level plus a mood emoji.

Rebuilt from data (telemetry, ~57,000 frames after the "phantom enemy" fix,
label: hit within the next 2 s). What did *not* predict hits: the distance to
the nearest ordinary enemy and their number - the steering keeps them off, so a
screen full of enemies is not dangerous by itself. What did:

- **damage right now**: health lost over the last few seconds,
- **elites and bosses close by** (40,000: 8-12 % hit rate within 300 px,
  2 % beyond 500 px; Age of Sigmar: 95 % within 120 px),
- **being surrounded** (Age of Sigmar: 47 % at 40-60 % encirclement vs 14 %),
- **low health**: any further hit matters more.

The parts combine like independent probabilities, so no single mild signal
can push the level high, but two real threats together do.
"""

from __future__ import annotations

import collections
import math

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

DAMAGE_WINDOW = 5.0     # s of health history that count as "taking damage now"
DAMAGE_FULL = 0.20      # health lost in that window that counts as fully alarming


def _ramp(x: float, zero: float, full: float) -> float:
    """0 at ``zero``, 1 at ``full`` (either direction), clipped."""
    return min(1.0, max(0.0, (x - zero) / (full - zero)))


def parts(objs: Objects, encirclement: float, health: float | None,
          recent_loss: float) -> dict[str, float]:
    """The four signals, each 0..1."""
    px, py = PLAYER_POS
    elite = min((math.hypot(ex - px, ey - py) / size for ex, ey, size in objs.elites),
                default=math.inf)
    return {
        "damage": _ramp(recent_loss, 0.0, DAMAGE_FULL),
        "elite": _ramp(elite, 450.0, 130.0),
        "surrounded": _ramp(encirclement, 0.3, 0.7),
        "low health": 0.0 if health is None else _ramp(health, 0.6, 0.15),
    }


WEIGHTS = {"damage": 0.85, "elite": 0.6, "surrounded": 0.5, "low health": 0.45}


def combine(p: dict[str, float]) -> float:
    calm = 1.0
    for name, value in p.items():
        calm *= 1.0 - WEIGHTS[name] * value
    return 1.0 - calm


class RiskMeter:
    """Keeps the recent health history and turns each frame into a risk level."""

    def __init__(self) -> None:
        self._health: collections.deque = collections.deque()  # (time, health)
        self.level = 0.0
        self.parts: dict[str, float] = {}

    def reset(self) -> None:
        self.__init__()

    def update(self, now: float, objs: Objects, encirclement: float,
               health: float | None) -> float:
        if health is not None:
            self._health.append((now, health))
        while self._health and now - self._health[0][0] > DAMAGE_WINDOW:
            self._health.popleft()
        loss, prev = 0.0, None
        for _, h in self._health:
            if prev is not None and h < prev:
                loss += prev - h
            prev = h
        self.parts = parts(objs, encirclement, health, loss)
        target = combine(self.parts)
        # Rise fast, calm down over ~2 s: a hit should show at once.
        alpha = 0.5 if target > self.level else 0.1
        self.level += alpha * (target - self.level)
        return self.level


def assess(objs: Objects, encirclement: float, health: float | None,
           recent_loss: float = 0.0) -> float:
    """Risk of a single moment (no history); see RiskMeter for the live value."""
    return combine(parts(objs, encirclement, health, recent_loss))


def mood(risk: float) -> tuple[str, str]:
    for upper, emoji, label in MOODS:
        if risk < upper:
            return emoji, label
    return MOODS[-1][1], MOODS[-1][2]
