from warhammer_survivors_bot import __version__


def test_version() -> None:
    assert __version__ == "0.1.0"


def test_focus_hack_keeps_its_methods() -> None:
    from warhammer_survivors_bot.focus_hack import FocusHack
    for name in ("attach", "detach", "set_input_isolation", "_on_message"):
        assert callable(getattr(FocusHack, name))
