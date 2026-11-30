import types

from warhammer_survivors_bot import controls


class FakePad:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def press_button(self, b): self.events.append(("press", b))
    def release_button(self, b): self.events.append(("release", b))
    def directional_pad(self, d): self.events.append(("dpad", d))
    def left_joystick_float(self, x, y): self.events.append(("stick", x, y))
    def update(self): pass
    def reset(self): self.events.append(("reset",))


def _controller() -> tuple[controls.Controller, FakePad]:
    names = {n for n in [*controls._DS4_BUTTONS.values(), *controls._DS4_DPAD.values(),
                         "DS4_BUTTON_DPAD_NONE"]}
    vg = types.SimpleNamespace(DS4_BUTTONS=types.SimpleNamespace(**{n: n for n in names}),
                               DS4_DPAD_DIRECTIONS=types.SimpleNamespace(**{n: n for n in names}))
    ctl, pad = controls.Controller(log=lambda m: None), FakePad()
    ctl._vg, ctl._pad = vg, pad
    return ctl, pad


def test_buttons_map_to_dualshock(monkeypatch) -> None:
    monkeypatch.setattr(controls.time, "sleep", lambda s: None)
    ctl, pad = _controller()
    ctl.confirm()
    ctl.pause()
    assert pad.events == [("press", "DS4_BUTTON_CROSS"), ("release", "DS4_BUTTON_CROSS"),
                          ("press", "DS4_BUTTON_OPTIONS"), ("release", "DS4_BUTTON_OPTIONS")]
    pad.events.clear()
    ctl._tap("DPAD_LEFT")
    assert pad.events == [("dpad", "DS4_BUTTON_DPAD_WEST"), ("dpad", "DS4_BUTTON_DPAD_NONE")]


def test_stick_y_points_down_like_the_screen() -> None:
    ctl, pad = _controller()
    ctl.move("up")
    assert pad.events[-1] == ("stick", 0.0, -1.0)
    ctl.move("down-right")
    assert pad.events[-1] == ("stick", 0.707, 0.707)
