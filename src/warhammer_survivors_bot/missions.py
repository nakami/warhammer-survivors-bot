"""Mission (map) selection: the list on the left of the mission screen.

Each mission is a row in a fixed list; locked ones show "???" and can be
highlighted too, so the bot only ever moves to known rows. The highlighted
row has a green title (Warhammer 40,000; Age of Sigmar screens are not
recognised yet).
"""

from __future__ import annotations

import cv2
import numpy as np

from warhammer_survivors_bot.settings import AOS, WH40K

ROW_Y = [160, 246, 333, 420, 507, 594]   # row centers
ROW_X = 318

# Unlocked missions (2026-11-29) -> row. Newly unlocked missions get preselected
# by the game, so the bot always selects one explicitly.
ROWS: dict[str, dict[str, int]] = {
    WH40K: {"Imperial Bastion": 0, "Gallowdark": 1, "Desert Wasteland": 5},
    AOS: {"The Great Parch": 0, "Skrappa Spill": 1},
}
# Maps the vision is tuned for (colours of ground, enemies and pickups).
TUNED = {"Imperial Bastion"}
DEFAULT = "Imperial Bastion"

_TITLE_GREEN = ((45, 150, 150), (85, 255, 255))


def highlighted(img: np.ndarray) -> int | None:
    """Row whose title is green (selected), or None."""
    hsv = cv2.cvtColor(img[100:640, 120:400], cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, *_TITLE_GREEN)
    scores = [float(green[y - 116:y - 84, 15:260].mean()) / 255 for y in ROW_Y]
    best = int(np.argmax(scores))
    return best if scores[best] > 0.01 else None


def center(row: int) -> tuple[int, int]:
    return ROW_X, ROW_Y[row]


def name_at(universe: str, row: int | None) -> str | None:
    for name, r in ROWS.get(universe, {}).items():
        if r == row:
            return name
    return None
