from pathlib import Path

import numpy as np

from warhammer_survivors_bot import characters
from warhammer_survivors_bot.settings import AOS, WH40K


def _grid(selected: tuple[int, int], bgr=(40, 200, 120)) -> np.ndarray:
    img = np.full((1080, 1920, 3), 30, np.uint8)
    x, y = characters.center(selected)
    img[y - 46:y + 46, x - 46:x + 46] = bgr        # coloured frame ...
    img[y - 40:y + 40, x - 40:x + 40] = 60          # ... around the portrait
    return img


def test_highlighted_slot_is_found_in_both_colour_schemes() -> None:
    assert characters.highlighted(_grid((1, 2))) == (1, 2)
    assert characters.highlighted(_grid((0, 3), bgr=(230, 220, 40))) == (0, 3)  # cyan
    assert characters.highlighted(np.full((1080, 1920, 3), 30, np.uint8)) is None


def test_slots_are_unique_and_named() -> None:
    for universe in (WH40K, AOS):
        slots = list(characters.SLOTS[universe].values())
        assert len(slots) == len(set(slots))
    assert characters.name_at(WH40K, (0, 3)) == "Sister Superior Amalia Novena"
    assert characters.name_at(AOS, (0, 2)) == "Lorai, Child of the Abyss"
