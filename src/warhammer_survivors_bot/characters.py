"""Character selection: where each unlocked character sits in the grid, and
which slot is highlighted.

Both universes use the same 4-column grid at the same screen positions. The
highlighted slot has a coloured frame about 45 px around its center
(yellow-green in Warhammer 40,000, cyan in Age of Sigmar).
"""

from __future__ import annotations

import cv2
import numpy as np

from warhammer_survivors_bot.settings import AOS, WH40K

SLOT_X = [172, 287, 403, 518]      # slot centers (columns)
SLOT_Y = [176, 291, 406, 521]      # slot centers (rows)

# Unlocked characters (2026-11-29) -> (row, column). Locked ones show a padlock.
SLOTS: dict[str, dict[str, tuple[int, int]]] = {
    WH40K: {
        "Malum Caedo": (0, 0),
        "Trooper Bartosz Kozlowski": (0, 1),
        "Brother Luca Amasius": (0, 2),
        "Sister Superior Amalia Novena": (0, 3),
        "Canoness Aurora Veritas": (1, 0),
        "Captain Tor Garadon": (1, 2),
        "Black Templars Castellan": (2, 2),
    },
    AOS: {
        "Neave Blacktalon": (0, 0),
        "Armand Callis": (0, 1),
        "Lorai, Child of the Abyss": (0, 2),
        "Juntar Bernskyn": (0, 3),
        "Shakana Goldenblade": (1, 0),
    },
}

_FRAME_HSV = ((40, 110, 100), (105, 255, 255))


def center(slot: tuple[int, int]) -> tuple[int, int]:
    return SLOT_X[slot[1]], SLOT_Y[slot[0]]


def highlighted(img: np.ndarray) -> tuple[int, int] | None:
    """The slot with the coloured selection frame, or None if none stands out."""
    hsv = cv2.cvtColor(img[100:600, 100:600], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, *_FRAME_HSV).astype(np.float32) / 255.0
    best, best_score = None, 0.1
    for r, y in enumerate(SLOT_Y):
        for c, x in enumerate(SLOT_X):
            box = mask[y - 150:y - 49, x - 150:x - 49].copy()  # 101 px around the center
            if box.shape != (101, 101):
                continue
            box[10:-10, 10:-10] = np.nan
            score = float(np.nanmean(box))
            if score > best_score:
                best, best_score = (r, c), score
    return best


def name_at(universe: str, slot: tuple[int, int] | None) -> str | None:
    for name, pos in SLOTS.get(universe, {}).items():
        if pos == slot:
            return name
    return None
