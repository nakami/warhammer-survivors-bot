import numpy as np

from warhammer_survivors_bot import levelup
from warhammer_survivors_bot.levelup import Card, LevelUp

GREEN = (80, 230, 40)  # BGR, bright green like the game's titles and NEW badge


def _frame(cards: list[tuple[bool, bool]], weapons: int, passives: int) -> np.ndarray:
    """Synthetic level-up screen: (is_new, is_weapon) per card, plus inventory."""
    img = np.full((1080, 1920, 3), 10, np.uint8)
    for (cx, _), (is_new, is_weapon) in zip(levelup.CARD_CENTERS, cards):
        img[380:400, cx - 80:cx + 80] = GREEN                       # title text
        if is_new:
            img[792:822, cx - 75:cx + 75] = GREEN                    # NEW badge
        else:
            for x in range(cx - 75, cx + 75, 19):                    # level squares
                img[796:817, x:x + 14] = GREEN
                img[799:814, x + 3:x + 11] = 10
        if is_weapon:
            img[748:772, cx - 60:cx + 60:4] = 255                    # tag text stripes
    for x, y in levelup._WEAPON_SLOTS[:weapons] + levelup._PASSIVE_SLOTS[:passives]:
        img[y - 14:y + 14:3, x - 14:x + 14] = 220                    # icon detail
    return img


def test_reader_on_synthetic_screen() -> None:
    state = levelup.read(_frame([(True, True), (True, False), (False, True), (False, False)],
                                weapons=2, passives=1))
    assert [(c.is_new, c.is_weapon) for c in state.cards] == [
        (True, True), (True, False), (False, True), (False, False)]
    assert (state.weapons, state.passives) == (2, 1)


def test_reader_skips_missing_cards() -> None:
    state = levelup.read(_frame([(True, True), (True, False), (True, True)], 0, 0))
    assert [c.index for c in state.cards] == [0, 1, 2]


def _state(cards: list[tuple[bool, bool]], weapons: int = 1) -> LevelUp:
    return LevelUp([Card(i, n, w) for i, (n, w) in enumerate(cards)], weapons, 0)


def test_prefers_upgrading_owned_weapon() -> None:
    state = _state([(True, True), (False, False), (False, True)])
    assert levelup.choose(state).index == 2


def test_new_weapon_beats_passives_while_under_budget() -> None:
    state = _state([(False, False), (True, True)], weapons=1)
    assert levelup.choose(state).index == 1


def test_no_new_weapons_over_budget() -> None:
    state = _state([(True, True), (True, False)], weapons=levelup.WEAPON_BUDGET)
    assert levelup.choose(state).index == 1


def test_tie_goes_left_and_empty_is_none() -> None:
    assert levelup.choose(_state([(True, True), (True, True)])).index == 0
    assert levelup.choose(LevelUp([], 0, 0)) is None


def test_highlighted_card() -> None:
    img = _frame([(True, True), (True, True), (True, True)], 0, 0)
    cx = levelup.CARD_CENTERS[1][0]
    img[380:800, cx - 160:cx - 154] = GREEN
    img[380:800, cx + 154:cx + 160] = GREEN
    assert levelup.highlighted(img) == 1
    assert levelup.highlighted(_frame([(True, True)], 0, 0)) is None


def test_main_weapon_first_then_the_evolution_passive() -> None:
    from warhammer_survivors_bot.levelup import Card, LevelUp, choose
    state = LevelUp([Card(0, True, True), Card(1, True, False, evolves=True),
                     Card(2, False, True, is_main=True)], weapons=2, passives=1)
    assert choose(state).index == 2
    state = LevelUp([Card(0, False, True), Card(1, True, False, evolves=True)], 2, 1)
    assert choose(state).index == 1


def test_follower_portrait_next_to_the_icon() -> None:
    import numpy as np
    from warhammer_survivors_bot import levelup

    gray = np.full((1080, 1920), 40, np.uint8)        # plain card background
    cx = levelup.CARD_CENTERS[1][0]
    assert not levelup.has_follower(gray, cx)
    gray[455:490:2, cx - 80:cx - 54] = 200            # a portrait: lots of contrast
    assert levelup.has_follower(gray, cx)
