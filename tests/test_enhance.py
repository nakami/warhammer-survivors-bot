import numpy as np

from warhammer_survivors_bot import enhance
from warhammer_survivors_bot.enhance import Cell, Shop


def _shop(states: dict[str, str], selected=(0, 0)) -> Shop:
    cells = {}
    for name, (r, c) in enhance.POSITION.items():
        cells[name] = Cell(name, r, c, states.get(name, "expensive"))
    return Shop(cells, selected)


def test_never_corruption_or_scrolled_rows() -> None:
    names = {n for row in enhance.GRID for n in row}
    assert "Corruption" not in names and "Corruption" not in enhance.PRIORITY
    assert set(enhance.PRIORITY) == names


def test_priority_order() -> None:
    shop = _shop({"Wounds": "affordable", "Strength": "affordable", "Skill": "affordable"})
    assert enhance.next_purchase(shop).name == "Strength"
    shop = _shop({"Wounds": "affordable", "Skill": "affordable", "Strength": "max"})
    assert enhance.next_purchase(shop).name == "Wounds"


def test_nothing_affordable() -> None:
    assert enhance.next_purchase(_shop({"Save": "max"})) is None


def test_step_towards() -> None:
    assert enhance.step_towards((0, 0), (1, 1)) == "DOWN"
    assert enhance.step_towards((1, 0), (1, 1)) == "RIGHT"
    assert enhance.step_towards((2, 3), (0, 3)) == "UP"
    assert enhance.step_towards((0, 2), (0, 0)) == "LEFT"
    assert enhance.step_towards((1, 1), (1, 1)) is None


def test_inactive_and_skipped_items_are_not_bought() -> None:
    cells = {name: enhance.Cell(name, r, c, "affordable")
             for name, (r, c) in enhance.POSITION.items()}
    shop = enhance.Shop(cells, (0, 0))
    first = enhance.next_purchase(shop).name
    assert enhance.next_purchase(shop, {first}).name != first

    img = np.zeros((1080, 1920, 3), np.uint8)
    top, cx = enhance.ROW_TOPS[0], enhance.COLS[0]
    img[top + 172:top + 200, cx - 65:cx + 65] = (0, 0, 220)  # red "Inactive" banner
    assert enhance.read(img).cells["Strength"].state == "inactive"
