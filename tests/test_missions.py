import numpy as np

from warhammer_survivors_bot import missions
from warhammer_survivors_bot.settings import WH40K


def _list(selected: int) -> np.ndarray:
    img = np.full((1080, 1920, 3), 25, np.uint8)
    for row, y in enumerate(missions.ROW_Y):
        colour = (60, 230, 60) if row == selected else (220, 220, 220)  # BGR: green title
        img[y - 8:y + 8, 140:330] = colour
    return img


def test_highlighted_row_is_the_green_title() -> None:
    assert missions.highlighted(_list(5)) == 5
    assert missions.highlighted(_list(0)) == 0
    assert missions.highlighted(np.full((1080, 1920, 3), 25, np.uint8)) is None


def test_known_missions() -> None:
    assert missions.name_at(WH40K, 0) == "Imperial Bastion"
    assert missions.name_at(WH40K, 3) is None  # locked
    assert missions.DEFAULT in missions.TUNED
