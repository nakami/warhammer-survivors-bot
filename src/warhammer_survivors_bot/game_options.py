"""Set the game's own options that keep the picture clean for the bot.

Damage numbers off (they look like enemies and health bars); reduced flashing,
no blood and reduced screen shake on. The options are shared by both
universes and look alike there (same rows and checkbox positions, other
colours), so checkboxes are read by shape, not colour:

- ticked: a bright tick inside the dark box (about a third of it bright);
- the cursor: the selected box looks different. Before pressing A the bot
  checks that exactly the intended box changed its look when the cursor
  moved there, so it never presses a dropdown or "Apply Graphics Settings".

Controller only (the bot's virtual controller); runs from the main menu,
where Y opens the options.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import cv2
import numpy as np

BOX_X = 1758                       # checkbox center x (1920x1080)
# Display tab: rows from the top (the cursor starts on row 0, Resolution).
DISPLAY = {"Reduce Flashing VFX": (6, 710), "Disable blood": (7, 786),
           "Reduce Screen Shake": (8, 862)}
# Gameplay tab: row 0 is Damage Numbers (wanted off), row 1 the cursor option.
DAMAGE_NUMBERS_Y, NEXT_ROW_Y = 252, 328


def ticked(img: np.ndarray, y: int) -> bool:
    inner = cv2.cvtColor(img[y - 12:y + 12, BOX_X - 12:BOX_X + 12], cv2.COLOR_BGR2HSV)
    return float((inner[..., 2] > 150).mean()) > 0.15  # ticked ~0.35, empty 0.0


def _box(img: np.ndarray, y: int) -> np.ndarray:
    return img[y - 30:y + 30, BOX_X - 30:BOX_X + 30].astype(np.int16)


def changed(a: np.ndarray, b: np.ndarray, y: int) -> bool:
    """Does the checkbox at row y look different in the two pictures?"""
    # Selected vs not (Age of Sigmar): 6.3; the same box unchanged: ~1.
    return float(np.abs(_box(a, y) - _box(b, y)).mean()) > 3.0


def apply(tap: Callable[[str], None], grab: Callable[[], np.ndarray],
          log: Callable[[str], None],
          on_main_menu: Callable[[np.ndarray], bool] = lambda img: False) -> bool:
    """From the main menu: open the options, set them, go back. True if all set.

    ``on_main_menu`` tells whether a picture still shows the main menu: if Y
    did not open the options, nothing else is pressed (the D-pad would move
    the main menu's cursor, e.g. onto Credits)."""
    def press(button: str, wait: float = 0.35) -> None:
        tap(button)
        time.sleep(wait)

    press("Y", 1.5)                      # Options, Favourites tab
    if on_main_menu(grab()):
        log("Game options: the options did not open; trying again next Start.")
        return False
    press("RIGHT_SHOULDER", 1.0)         # Display tab, cursor on Resolution
    ok = True
    try:
        start = grab()
        before, row = start, 0
        for name, (target, y) in DISPLAY.items():
            for _ in range(target - row):
                press("DPAD_DOWN")
            row = target
            now = grab()
            others = [oy for _, oy in DISPLAY.values() if oy != y]
            # The cursor must be on this box: it changed, the others did not.
            if not changed(start, now, y) or any(changed(before, now, oy) for oy in others
                                                 if oy > y):
                log(f"Game options: cannot confirm the cursor on '{name}'; leaving them.")
                return False
            if ticked(now, y):
                log(f"Game options: '{name}' is already on.")
            else:
                press("A", 0.6)
                ok &= ticked(grab(), y)
                log(f"Game options: switched '{name}' on.")
            before = grab()
        press("RIGHT_SHOULDER", 0.6)
        press("RIGHT_SHOULDER", 1.0)     # Gameplay tab, cursor on Damage Numbers
        press("DPAD_DOWN", 0.5)
        away = grab()
        press("DPAD_UP", 0.5)
        here = grab()
        if not changed(away, here, DAMAGE_NUMBERS_Y):
            log("Game options: cannot confirm the cursor on 'Damage Numbers'; leaving it.")
            return False
        if ticked(here, DAMAGE_NUMBERS_Y):
            press("A", 0.6)
            ok &= not ticked(grab(), DAMAGE_NUMBERS_Y)
            log("Game options: switched 'Damage Numbers' off.")
        else:
            log("Game options: 'Damage Numbers' is already off.")
        return ok
    finally:
        press("B", 1.5)                  # back to the main menu
