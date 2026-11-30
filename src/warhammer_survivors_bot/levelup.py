"""Read the Level Up screen and choose a card.

What can be read reliably from pixels (1920x1080 client area):

- each card's **NEW** badge (bright green banner): the item is not owned yet,
  otherwise the card upgrades an owned item;
- each card's **damage-type tag** (e.g. "Fire", "Default"): only weapons have
  one, passives (e.g. "Glue") do not;
- the inventory panel above the cards: 6 weapon slots (left) and 6 passive
  slots (right), so the number of owned weapons/passives is known.

Policy (survivors-like rule of thumb: focus on a few weapons and level them):
upgrade owned weapons > new weapon while below the weapon budget (3) > upgrade
passives > new passives > new weapons beyond the budget.
"""

from __future__ import annotations

from dataclasses import dataclass

from importlib import resources

import cv2
import numpy as np

from warhammer_survivors_bot.settings import AOS, WH40K

CARD_CENTERS = [(425, 600), (782, 600), (1138, 600), (1495, 600)]
_WEAPON_SLOTS = [(x, y) for y in (241, 293) for x in (597, 699, 803)]
_PASSIVE_SLOTS = [(x, y) for y in (241, 293) for x in (1068, 1172, 1276)]
# Few weapons, levelled to max (8): evolutions need a max-level weapon
# (see docs/game-knowledge.md), and spreading upgrades is a common mistake.
WEAPON_BUDGET = 3


@dataclass(frozen=True)
class Card:
    index: int
    is_new: bool
    is_weapon: bool
    is_main: bool = False  # the starting weapon (same icon as the first weapon slot)
    evolves: bool = False  # the passive the starting weapon needs to evolve
    follower: bool = False  # a new weapon carried by a follower (portrait next to the icon)

    @property
    def kind(self) -> str:
        if self.is_main:
            return "upgrade main weapon"
        if self.evolves:
            return f"{'new' if self.is_new else 'upgrade'} evolution passive"
        return f"{'new' if self.is_new else 'upgrade'} {'weapon' if self.is_weapon else 'passive'}"


@dataclass(frozen=True)
class LevelUp:
    cards: list[Card]
    weapons: int
    passives: int


def _occupied(gray: np.ndarray, slots: list[tuple[int, int]]) -> int:
    return sum(gray[y - 14:y + 14, x - 14:x + 14].std() > 20 for x, y in slots)


# Accent colours (HSV) per universe: card titles, the NEW banner, the selection
# frame. Warhammer 40,000 uses green for all three; Age of Sigmar gold titles,
# a blue NEW banner and a cyan frame.
_TITLE = {WH40K: ((50, 150, 150), (80, 255, 255)), AOS: ((15, 120, 150), (32, 255, 255))}
_NEW = {WH40K: ((50, 150, 150), (80, 255, 255)), AOS: ((95, 150, 150), (112, 255, 255))}
_FRAME = {WH40K: ((45, 80, 80), (85, 255, 255)), AOS: ((85, 80, 80), (110, 255, 255))}


def read(img: np.ndarray, universe: str = WH40K) -> LevelUp:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    title = cv2.inRange(hsv, *_TITLE[universe])
    banner = cv2.inRange(hsv, *_NEW[universe])
    cards = []
    slot = img[226:256, 582:612]  # first weapon slot: the character's starting weapon
    main = _icon_feature(slot) if gray[226:256, 582:612].std() > 15 else None
    for i, (cx, _) in enumerate(CARD_CENTERS):
        # A card is present if its title row has coloured text.
        if title[375:405, cx - 160:cx + 160].mean() < 0.01 * 255:
            continue
        # NEW is a solid banner; upgrade cards show a row of outlined level
        # squares at the same spot, which fills far less of the area.
        is_new = banner[795:818, cx - 55:cx + 55].mean() > 0.55 * 255
        is_weapon = gray[742:778, cx - 90:cx + 90].std() > 20
        is_main = bool(main is not None and _icon_match(main, img, cx) >= MAIN_MATCH)
        evolves = any(_icon_match(f, img, cx) >= EVOLVE_MATCH for f in _evolve_features())
        cards.append(Card(i, bool(is_new), bool(is_weapon or is_main) and not evolves,
                          is_main, evolves, has_follower(gray, cx)))
    return LevelUp(cards, int(_occupied(gray, _WEAPON_SLOTS)),
                   int(_occupied(gray, _PASSIVE_SLOTS)))


def has_follower(gray: np.ndarray, cx: int) -> bool:
    """Weapons carried by a follower (Boltstorm Pistol, Tempest Axes, Lasgun, ...)
    show the follower's portrait left of the icon when first offered. On 5,600
    recorded cards that spot varied by <= 5 (plain card) or >= 45 (portrait)."""
    return float(gray[455:490, cx - 80:cx - 54].std()) > 25


def highlighted(img: np.ndarray, universe: str = WH40K) -> int | None:
    """Index of the card with the selection highlight (controller/keyboard focus)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, *_FRAME[universe])
    best, best_val = None, 0.15
    for i, (cx, _) in enumerate(CARD_CENTERS):
        strip = np.hstack([green[380:800, cx - 162:cx - 152], green[380:800, cx + 152:cx + 162]])
        val = strip.mean() / 255.0
        if val > best_val:
            best, best_val = i, val
    return best


# The starting weapons played so far (Shield of Faith, Nebulous Sea-Fog) are auras
# that grow with their level: upgrading them comes first. Recognised by comparing
# a card's icon with the first weapon slot (colour, 12x12); on 4,800 recorded cards
# matches scored 0.75-0.85 and everything else below 0.70.
MAIN_MATCH = 0.72


def _icon_feature(icon: np.ndarray) -> np.ndarray:
    t = cv2.resize(icon, (12, 12), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    t -= t.mean()
    return t / (np.linalg.norm(t) + 1e-6)


def _icon_match(main: np.ndarray, img: np.ndarray, cx: int) -> float:
    box = img[432:512, cx - 40:cx + 40]
    return max(float(main @ _icon_feature(box[m:80 - m, m:80 - m])) for m in (8, 11, 14, 17, 20))


# Evolutions (atma.gg databook): Shield of Faith (40,000) and Nebulous Sea-Fog
# (Age of Sigmar) evolve at level 8 with Bugman's Tankard (any level) when a chest
# is opened (Emperor's Wrath / Aquatic Illusions). Icons are screenshot crops;
# on 3,400 recorded cards the Tankard matched >= 0.95, everything else < 0.5.
EVOLVE_ICONS = ["bugmans_tankard.png"]
EVOLVE_MATCH = 0.85
_EVOLVE_CACHE: list[np.ndarray] = []


def _evolve_features() -> list[np.ndarray]:
    if not _EVOLVE_CACHE:
        root = resources.files("warhammer_survivors_bot") / "templates" / "items"
        for name in EVOLVE_ICONS:
            icon = cv2.imdecode(np.frombuffer((root / name).read_bytes(), np.uint8),
                                cv2.IMREAD_COLOR)
            _EVOLVE_CACHE.append(_icon_feature(icon))
    return _EVOLVE_CACHE


def score(card: Card, state: LevelUp) -> float:
    if card.is_main:
        return 5.0
    if card.evolves and card.is_new:
        return 4.5  # any level is enough: take it once, then the weapon again
    if card.is_weapon and not card.is_new:
        return 4.0
    if card.is_weapon and state.weapons < WEAPON_BUDGET:
        return 3.0
    if not card.is_new:
        return 2.0
    if not card.is_weapon:
        return 1.0
    return 0.5


def choose(state: LevelUp) -> Card | None:
    """Best card by policy; ties go to the leftmost card."""
    if not state.cards:
        return None
    return max(state.cards, key=lambda c: (score(c, state), -c.index))
