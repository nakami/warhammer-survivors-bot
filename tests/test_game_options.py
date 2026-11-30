"""The options sequence against a small simulated options menu."""
import numpy as np

from warhammer_survivors_bot import game_options as go

DISPLAY_ROWS = {6: 710, 7: 786, 8: 862}   # row index -> checkbox y
GAMEPLAY_ROWS = {0: 252, 1: 328}


class FakeMenu:
    def __init__(self, display_ticks, damage_numbers, start_row=0):
        self.tab, self.row = "favourites", start_row
        self.ticks = {("display", r): t for r, t in zip(DISPLAY_ROWS, display_ticks)}
        self.ticks[("gameplay", 0)] = damage_numbers
        self.ticks[("gameplay", 1)] = True
        self.presses: list[str] = []
        self.left = False

    def tap(self, button: str) -> None:
        self.presses.append(button)
        if button == "Y":
            self.tab = "favourites"
        elif button == "RIGHT_SHOULDER":
            self.tab = {"favourites": "display", "display": "audio", "audio": "gameplay"}[self.tab]
            self.row = 0
        elif button == "DPAD_DOWN":
            self.row += 1
        elif button == "DPAD_UP":
            self.row -= 1
        elif button == "A":
            key = (self.tab, self.row)
            assert key in self.ticks, f"A pressed on a non-checkbox row: {key}"
            self.ticks[key] = not self.ticks[key]
        elif button == "B":
            self.left = True

    def grab(self) -> np.ndarray:
        img = np.full((1080, 1920, 3), 220, np.uint8)  # parchment
        rows = DISPLAY_ROWS if self.tab == "display" else GAMEPLAY_ROWS if self.tab == "gameplay" else {}
        for r, y in rows.items():
            x = go.BOX_X
            img[y - 22:y + 22, x - 22:x + 22] = (40, 120, 170)       # frame
            img[y - 18:y + 18, x - 18:x + 18] = (10, 20, 28)         # dark inside
            if r == self.row:
                img[y - 18:y - 12, x - 18:x + 18] = (40, 120, 170)   # selection look
            if self.ticks.get((self.tab, r)):
                img[y - 6:y + 6, x - 10:x + 10] = (200, 230, 240)    # tick
        return img


def _run(menu):
    logs = []
    ok = go.apply(menu.tap, menu.grab, logs.append)
    return ok, logs


def test_sets_everything_that_is_off(monkeypatch) -> None:
    monkeypatch.setattr(go.time, "sleep", lambda s: None)
    menu = FakeMenu(display_ticks=[False, True, False], damage_numbers=True)
    ok, _ = _run(menu)
    assert ok and menu.left
    assert [menu.ticks[("display", r)] for r in DISPLAY_ROWS] == [True, True, True]
    assert menu.ticks[("gameplay", 0)] is False
    assert menu.presses.count("A") == 3


def test_leaves_correct_options_alone(monkeypatch) -> None:
    monkeypatch.setattr(go.time, "sleep", lambda s: None)
    menu = FakeMenu(display_ticks=[True, True, True], damage_numbers=False)
    ok, _ = _run(menu)
    assert ok and "A" not in menu.presses and menu.left


def test_gives_up_when_the_cursor_is_elsewhere(monkeypatch) -> None:
    monkeypatch.setattr(go.time, "sleep", lambda s: None)
    menu = FakeMenu(display_ticks=[False, False, False], damage_numbers=True)
    real_tap = menu.tap

    def tap(button):  # the cursor does not start where expected
        real_tap(button)
        if button == "RIGHT_SHOULDER" and menu.tab == "display":
            menu.row = 3
    menu.tap = tap
    ok, logs = _run(menu)
    assert not ok and "A" not in menu.presses and menu.left
    assert any("cannot confirm" in m for m in logs)


def test_nothing_is_pressed_when_the_options_do_not_open(monkeypatch) -> None:
    monkeypatch.setattr(go.time, "sleep", lambda s: None)
    menu = FakeMenu(display_ticks=[False, False, False], damage_numbers=True)
    logs = []
    ok = go.apply(menu.tap, menu.grab, logs.append, on_main_menu=lambda img: True)
    assert not ok and menu.presses == ["Y"]
