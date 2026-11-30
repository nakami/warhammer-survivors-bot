"""Interpret captured frames: which screen is shown, and where things are.

Everything here works on plain screenshots of the game window (BGR images at
1920x1080 client resolution).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from importlib import resources

import math
import time

import cv2
import numpy as np

from warhammer_survivors_bot.settings import AOS, WH40K

REFERENCE_SIZE = (1920, 1080)
PLAYER_POS = (960, 505)  # the camera keeps the player centered


class Screen(Enum):
    UNKNOWN = "unknown"
    LOADING = "loading"  # (almost) black screen between menus and runs
    WARNING = "warning"
    TITLE = "title"
    UNIVERSE = "universe"
    MAIN_MENU = "main_menu"
    CHARACTER_SELECT = "character_select"
    MISSION_SELECT = "mission_select"
    LEVEL_UP = "level_up"
    PAUSED = "paused"
    IN_RUN = "in_run"
    GAME_OVER = "game_over"
    RECAP = "recap"
    ENHANCEMENTS = "enhancements"
    ENHANCEMENTS_MENU = "enhancements_menu"  # the shop opened from the main menu (Back only)
    OBJECTIVES_MENU = "objectives_menu"  # objectives opened from the main menu (Back only)
    WARGEAR = "wargear"  # chest dialog: "Wargear Acquired!" -> opening -> Accept
    EQUIPMENT_LIST = "equipment_list"  # "Full Equipment List" overlay (B / Esc closes)
    OBJECTIVES = "objectives"  # "Completed Objectives" after a run
    DISCONNECTED = "disconnected"  # "Player disconnected" dialog (controller went away)
    CREDITS = "credits"  # opened from the main menu (Back only)


# Template name -> top-left position (x, y) where it appears in the reference frame.
# Order matters: overlays (level up, paused) must be checked before IN_RUN,
# because the in-run HUD stays visible underneath them.
_TEMPLATE_POS: dict[Screen, tuple[int, int]] = {
    Screen.DISCONNECTED: (805, 452),
    Screen.EQUIPMENT_LIST: (810, 152),
    Screen.LEVEL_UP: (850, 140),
    Screen.PAUSED: (875, 135),
    Screen.WARGEAR: (885, 110),
    Screen.IN_RUN: (1732, 150),
    Screen.WARNING: (850, 680),
    Screen.TITLE: (745, 650),
    Screen.UNIVERSE: (611, 861),  # "Completion / Time Played": either universe selected
    Screen.MAIN_MENU: (105, 25),
    Screen.CHARACTER_SELECT: (105, 25),
    Screen.MISSION_SELECT: (105, 25),
    Screen.GAME_OVER: (760, 455),
    Screen.RECAP: (105, 25),
    Screen.ENHANCEMENTS: (105, 22),
    Screen.ENHANCEMENTS_MENU: (107, 29),
    Screen.OBJECTIVES_MENU: (105, 25),
    Screen.OBJECTIVES: (105, 22),
    Screen.CREDITS: (105, 25),
}
_SEARCH_MARGIN = 30
_MATCH_THRESHOLD = 0.8

# HSV colour ranges (OpenCV: H 0-180), tuned on the Imperial Bastion map.
ENEMY_HSV = ((115, 60, 30), (165, 255, 200))
XP_BLUE_HSV = ((92, 140, 80), (108, 255, 255))
XP_GREY_HSV = ((0, 0, 60), (180, 35, 170))
GROUND_HSV = ((4, 100, 80), (16, 200, 200))   # the orange-brown wasteland floor
# Ground items worth walking to (supply chests) are marked by a bright green "V".
MARKER_HSV = ((62, 170, 140), (84, 255, 255))
CHEST_BELOW_MARKER = 80     # px from the marker's center down to the chest
CREEP_HSV = ((158, 60, 80), (180, 210, 220))    # pink tyranid creep, also walkable
# The character's own gun and armour plates pass the grey "skull" test. Pickups
# this close are collected anyway, so nothing that near counts as a target.
SELF_RADIUS = 75
WALL_HSV = ((22, 30, 30), (55, 175, 150))     # olive-green walls and bunkers
WALL_BASE = 48      # px of a free-standing tree (from its bottom) that block
OBSTACLE_SCALE = 4  # obstacle mask is computed at 1/4 resolution

# Regions ignored for object detection: (x0, y0, x1, y1)
_IGNORE = [
    (0, 0, 1920, 110),      # top HUD: XP bar, timer, counters
    (0, 0, 40, 1080),       # dark screen edges (vignette), never the playfield
    (1880, 0, 1920, 1080),
    (100, 50, 400, 160),    # weapon slots
    (1720, 140, 1830, 245),  # pause button
    (915, 440, 1005, 570),  # the player sprite and health bar
    (875, 450, 1045, 500),  # the player's gun (left or right, blue-violet like enemies)
]


Range = tuple[tuple[int, int, int], tuple[int, int, int]]
FOLLOWER_RADIUS = 220.0   # px around the player where followers walk
FOLLOWER_SECONDS = 4.0    # this long next to the player without a break
FOLLOWER_STEP = 70.0      # px a tracked blob may move between frames
FOLLOWER_SIZE = 60.0      # px around a follower's blob that belong to it
FOLLOWER_APPROACH = 50.0  # px closer than when first seen: an approaching enemy
FOLLOWER_SEARCH = 300     # px around the player searched for known followers
# Looks (3 poses each): searched around the player at most every
# FOLLOWER_GLOBAL_EVERY s, one look at a time; once found, only near the last
# position (cheap). On 1,100 recorded frames real followers in other poses
# scored 0.34-0.6 and other things up to ~0.4, so a look is taken only when a
# level-up card announced a follower (portrait on the card) or the map has
# one anyway, and in a new place only at a higher score than when tracking.
FOLLOWER_MATCH = 0.55     # first sighting
FOLLOWER_TRACK = 0.45     # near the last position
FOLLOWER_HOLD = 0.5       # s a follower's last position is kept when not matched
FOLLOWER_GLOBAL_EVERY = 0.4
FOLLOWER_LOCAL = 50       # px around the last box searched when tracking


@dataclass(frozen=True)
class MapProfile:
    """Colours of one map: what enemies, walkable ground and walls look like."""
    name: str
    enemy: tuple[Range, ...]
    ground: tuple[Range, ...]          # pickups only count on this (not on walls)
    wall: tuple[Range, ...]
    self_box: tuple[int, int, int, int] = (915, 440, 1005, 570)  # player sprite
    xp_grey: Range = XP_GREY_HSV       # grey skulls
    xp_min_area: int = 25              # px; skull-sized blobs only
    xp_max_aspect: float = 99.0        # skulls are round; weapons and rings are thin
    # "horizontal": the map is a long band bounded above and below; the bot learns
    # where the edges are and keeps to the middle.
    corridor: str | None = None
    wall_base_only: bool = False       # free-standing walls block only at their base
    # Friendly followers that look like enemies in places (colour of a part only
    # they have); enemy blobs on or next to such a part are dropped.
    friend: tuple[Range, ...] = ()
    friend_min_area: int = 600
    friend_max_sat: int = 0            # followers' colour is muted; 0 = no limit
    enemy_min_area: int = 120          # smaller colour blobs are not enemies
    follower_looks: bool = False       # search known followers' looks (costs ~15 ms)
    # Enemy blobs whose red is this bright (median HSV value) are pickups (red
    # dice), not enemies; 0 = off.
    enemy_max_red_value: int = 0
    # Scenery that has enemy or follower colours (templates/scenery/<name>.png).
    scenery: tuple[str, ...] = ()
    # Chests found by their look (templates/scenery/<name>.png) instead of the
    # green marker triangle (Age of Sigmar marks them with a gold chevron).
    chest_look: str = ""


# Imperial Bastion: purple Tyranids on orange-brown ground and pink creep.
BASTION = MapProfile("Imperial Bastion", enemy=(ENEMY_HSV,), ground=(GROUND_HSV, CREEP_HSV),
                     wall=(WALL_HSV,))
# Skrappa Spill (Age of Sigmar): goblins on dark green grass. Their round
# yellow-orange shields are the clearest feature (bodies are nearly as dark as
# the grass); the dark purple trees are obstacles, not enemies.
SKRAPPA_SPILL = MapProfile(
    "Skrappa Spill",
    # Yellow-orange shields, and the dark rust-red shields of the red-robed goblins
    # (hue 0-12 only: the red mushrooms are pinkish, hue ~174).
    enemy=(((12, 140, 140), (30, 255, 255)), ((0, 165, 30), (12, 255, 130)),
           ((160, 100, 20), (180, 255, 62))),  # their dark maroon robes (mushrooms: V ~90)
    # Grass, and grass tinted teal inside Lorai's aura.
    ground=(((35, 20, 40), (70, 80, 95)), ((66, 25, 60), (95, 95, 160))),
    # Dark, textured tree trunks (V ~24); the smooth dark dirt patches (V ~48)
    # are walkable.
    wall=(((118, 25, 8), (158, 90, 36)),),
    wall_base_only=True,
    self_box=(905, 390, 1015, 570),  # Lorai's golden staff reaches above her head
    # Skulls here: ~200-260 px, round, very grey (saturation ~11); the goblins'
    # sickles and the aura ring are thin and slightly tinted.
    xp_grey=((0, 0, 70), (180, 20, 150)),
    xp_min_area=80,
    xp_max_aspect=1.6,
    corridor="horizontal",  # tree walls along the top and bottom
    follower_looks=True,    # the gunslinger (gold armour, flaming hair) is common here
    # The archer follower's golden armour passes as a goblin shield; its dark
    # blue cloak is unique on this map.
    friend=(((104, 120, 40), (122, 255, 200)),),
)
# The Great Parch (Age of Sigmar): red-brown rats on grey stone. A large
# orange-brown companion walks next to the player (hue ~16 vs ~2 for rats);
# big green crystals are obstacles. Grey skulls are greyer and lighter than
# the stone (saturation <= 15, brightness 85-147 vs 19-32 / 44-68).
GREAT_PARCH = MapProfile(
    "The Great Parch",
    # Rats: pink tails and eyes; beige-grey bodies; purple-red in Lorai's blue
    # aura; the dark red swarm rats. Red dice share that red but are brighter.
    enemy=(((0, 55, 45), (8, 200, 175)), ((174, 55, 45), (180, 200, 175)),
           ((5, 35, 70), (25, 130, 200)), ((150, 60, 30), (180, 255, 160)),
           ((0, 150, 35), (8, 255, 125))),
    ground=(((105, 10, 35), (155, 45, 85)),),
    wall=(((55, 120, 90), (90, 255, 255)),),
    self_box=(905, 390, 1015, 570),
    xp_grey=((0, 0, 75), (180, 16, 165)),
    xp_min_area=60,
    xp_max_aspect=1.6,
    friend=(((8, 45, 40), (25, 200, 240)),),
    friend_min_area=3000,   # the companion ~6,700 px; a rat at most ~1,800
    friend_max_sat=135,     # the companion's median ~100, lava cracks ~165
    enemy_min_area=400,     # rats >= ~560 px; brown debris on the stone 120-220
    enemy_max_red_value=140,  # dice ~165-185, rats ~55-90
    scenery=("great_parch_bell",),  # a bronze bell stuck in the ground
    chest_look="great_parch_chest",  # green-framed, crystal green: not a wall
)
PROFILES = {p.name: p for p in (BASTION, SKRAPPA_SPILL, GREAT_PARCH)}


def profile_for(mission: str | None) -> MapProfile:
    """Colour profile of a map; Imperial Bastion's for maps not calibrated yet."""
    return PROFILES.get(mission or "", BASTION)


def _load_followers() -> dict[str, list[np.ndarray]]:
    """Known followers' looks (head and torso crops, several poses), each also
    mirrored, at half resolution; grouped by name (``ranger_0.png`` -> ranger)."""
    root = resources.files("warhammer_survivors_bot") / "templates" / "followers"
    out: dict[str, list[np.ndarray]] = {}
    if root.is_dir():
        for item in sorted(root.iterdir(), key=lambda i: i.name):
            if item.name.endswith(".png"):
                img = cv2.imdecode(np.frombuffer(item.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
                img = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
                name = item.name[:-4].rsplit("_", 1)[0]
                out.setdefault(name, []).extend([img, cv2.flip(img, 1)])
    return out


def _grey_frame(hsv: np.ndarray, x: int, w: int, *row_sets: range) -> bool:
    """Is any of these rows (above or below a bar) light grey along the bar?"""
    for rows in row_sets:
        for r in rows:
            if 0 <= r < hsv.shape[0]:
                line = hsv[r, x:x + w]
                if np.median(line[:, 2]) >= 65 and np.median(line[:, 1]) <= 45:
                    return True
    return False


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Intersection over the smaller box's area."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / max(1, small)


def _inside(p: tuple[float, float], box: tuple[int, int, int, int]) -> bool:
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def _load_scenery(name: str) -> tuple[np.ndarray, np.ndarray] | None:
    """A scenery look (templates/scenery/<name>.png) at half and quarter resolution."""
    item = resources.files("warhammer_survivors_bot") / "templates" / "scenery" / f"{name}.png"
    if not item.is_file():
        return None
    img = cv2.imdecode(np.frombuffer(item.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    return tuple(cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                 for f in (0.5, 0.25))


# Half resolution, the bell: 0.61-0.99 (also half in the dark edge), else <= 0.5.
# Searched coarsely at quarter resolution first (bell >= 0.49 there), then
# checked at half resolution around the best spot (13 ms -> ~6 ms).
SCENERY_MATCH = 0.58
SCENERY_COARSE = 0.4
CHEST_MATCH = 0.56  # half resolution, greyscale: chests >= 0.68, everything else <= 0.44


def _load_templates() -> dict[Screen, np.ndarray]:
    root = resources.files("warhammer_survivors_bot") / "templates"
    out = {}
    for screen in _TEMPLATE_POS:
        data = (root / f"{screen.value}.png").read_bytes()
        out[screen] = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return out


def _load_variants(base: dict[Screen, np.ndarray]
                   ) -> dict[Screen, list[tuple[str | None, np.ndarray]]]:
    """Per screen: (universe, template). Age of Sigmar has its own (gold) UI theme;
    its variant is <screen>_aos.png where the screen looks different there."""
    root = resources.files("warhammer_survivors_bot") / "templates"
    out = {}
    for screen, tpl in base.items():
        out[screen] = [(WH40K, tpl)]
        aos = root / f"{screen.value}_aos.png"
        if aos.is_file():
            img = cv2.imdecode(np.frombuffer(aos.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            out[screen].append((AOS, img))
        # Other looks of the same screen in any universe (e.g. a dialog drawn
        # over the pause menu): <screen>_alt*.png.
        for item in sorted(root.iterdir(), key=lambda i: i.name):
            if item.name.startswith(f"{screen.value}_alt") and item.name.endswith(".png"):
                img = cv2.imdecode(np.frombuffer(item.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
                out[screen].append((None, img))
    return out


def selected_universe(img: np.ndarray) -> str | None:
    """Universe screen: the selected card's title is yellow."""
    hsv = cv2.cvtColor(img[118:309, 118:470], cv2.COLOR_BGR2HSV)
    yellow = cv2.inRange(hsv, (18, 120, 170), (38, 255, 255))
    wh40k, aos = yellow[0:27].mean() / 255, yellow[164:191].mean() / 255
    if max(wh40k, aos) < 0.05:
        return None
    return WH40K if wh40k > aos else AOS


UNIVERSE_CARDS = {WH40K: (335, 180), AOS: (335, 340)}  # card centers (click targets)
UNIVERSE_ROWS = {WH40K: 0, AOS: 1}


ELITE_BAR_TOP = 90          # px; above this is the HUD (XP bar)
ELITE_BAR_WIDTH = 128       # an elite's full bar; bosses have longer ones (~290)
ELITE_BODY_ABOVE_BAR = 55   # the sprite's center is this far above its bar
PLAYER_BAR = (900, 530, 1020, 570)  # the player's own health bar (x0, y0, x1, y1)


def _body_offset(size: float) -> int:
    """How far above its bar an elite's (size 1) or boss's body center is."""
    return int(ELITE_BODY_ABOVE_BAR + 25 * (size - 1.0))


@dataclass
class Objects:
    enemies: list[tuple[int, int, int]] = field(default_factory=list)  # x, y, area
    xp: list[tuple[int, int]] = field(default_factory=list)
    # Elites and bosses, located by their own health bar: x, y of the body and a
    # size (bar length / an elite's bar length: ~1 for elites, ~2.3 for bosses).
    elites: list[tuple[int, int, float]] = field(default_factory=list)
    # Chests / supply drops marked by the game: x, y of the item (below its marker).
    chests: list[tuple[int, int]] = field(default_factory=list)
    # Walls/buildings at 1/OBSTACLE_SCALE resolution (uint8, 255 = blocked), if computed.
    obstacles: np.ndarray | None = None
    # Boxes (x0, y0, x1, y1) around recognised followers (not enemies).
    followers: list[tuple[int, int, int, int]] = field(default_factory=list)

    def wall_outlines(self, min_area: int = 30) -> list[list[tuple[int, int]]]:
        """Simplified outlines of the obstacle areas in screen pixels (for display)."""
        if self.obstacles is None:
            return []
        contours, _ = cv2.findContours(self.obstacles, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for c in contours:
            if cv2.contourArea(c) < min_area:
                continue
            c = cv2.approxPolyDP(c, 1.5, True)
            out.append([(int(x) * OBSTACLE_SCALE, int(y) * OBSTACLE_SCALE) for x, y in c[:, 0]])
        return out

    def blocked_at(self, x: float, y: float, radius: int = 12) -> float:
        """Fraction of obstacle pixels in a small box around full-res (x, y)."""
        if self.obstacles is None:
            return 0.0
        sx, sy, r = int(x) // OBSTACLE_SCALE, int(y) // OBSTACLE_SCALE, max(1, radius // OBSTACLE_SCALE)
        h, w = self.obstacles.shape
        if not (0 <= sx < w and 0 <= sy < h):
            return 0.0
        box = self.obstacles[max(0, sy - r):sy + r + 1, max(0, sx - r):sx + r + 1]
        return float(box.mean()) / 255.0


class Vision:
    def __init__(self) -> None:
        self.templates = _load_templates()
        self.variants = _load_variants(self.templates)
        self.universe: str | None = None  # from the UI theme of the last recognised screen
        self.profile = BASTION             # colours of the map being played
        # Followers: detections that stay next to the player for long. Enemies there
        # die in the aura or close in; followers stick around at their distance.
        # Tracks: [x, y, first seen, last seen, distance when first seen]
        self._near_tracks: list[list[float]] = []
        self._follower_looks = _load_followers()
        self._follower_tracks: dict[str, tuple[tuple[int, int, int, int], float]] = {}
        self._follower_turn = 0
        self._follower_search_t = 0.0
        # Followers announced by level-up cards this run (set by the bot).
        self.followers_expected = 0
        self._kernel = np.ones((3, 3), np.uint8)
        self._scenery: dict[str, np.ndarray | None] = {}

    def screen(self, img: np.ndarray) -> tuple[Screen, float]:
        """Classify the frame. Returns the screen and the match score."""
        h, w = img.shape[:2]
        if (w, h) != REFERENCE_SIZE:
            return Screen.UNKNOWN, 0.0
        for screen, (x, y) in _TEMPLATE_POS.items():
            best: tuple[float, str] | None = None
            for universe, tpl in self.variants[screen]:
                th, tw = tpl.shape[:2]
                m = _SEARCH_MARGIN
                region = img[max(0, y - m): y + th + m, max(0, x - m): x + tw + m]
                score = float(cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED).max())
                if score < _MATCH_THRESHOLD:
                    continue
                # The in-run HUD stays visible (dimmed) under every overlay, and the
                # match score ignores brightness: only count it as "in run" when the
                # pause button is at full brightness (max 255 vs <= 71 when dimmed).
                if screen == Screen.IN_RUN and int(region.max()) < 150:
                    continue
                if best is None or score > best[0]:
                    best = (score, universe)  # both themes may pass: take the closer one
            if best is not None:
                if best[1] is not None and any(u == AOS for u, _ in self.variants[screen]):
                    self.universe = best[1]  # themed screen: tells the universe
                return screen, best[0]
        # Loading screens are black apart from a small "Loading" label.
        if float(img[::4, ::4].mean()) < 3.0:
            return Screen.LOADING, 1.0
        return Screen.UNKNOWN, 0.0

    def _mask(self, hsv: np.ndarray, *ranges: Range) -> np.ndarray:
        mask = cv2.inRange(hsv, ranges[0][0], ranges[0][1])
        for lo, hi in ranges[1:]:
            mask |= cv2.inRange(hsv, lo, hi)
        for x0, y0, x1, y1 in (*_IGNORE, self.profile.self_box):
            mask[y0:y1, x0:x1] = 0
        return mask

    def objects(self, img: np.ndarray) -> Objects:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        out = Objects()

        enemy = self._mask(hsv, *self.profile.enemy)
        enemy = cv2.morphologyEx(enemy, cv2.MORPH_OPEN, self._kernel)  # drop thin lines
        enemy = cv2.dilate(enemy, self._kernel, iterations=2)
        n, _, stats, cents = cv2.connectedComponentsWithStats(enemy)
        scenery = self._scenery_boxes(img)
        friends = [f for f in self._friends(hsv) + self._followers_by_look(img)
                   if not any(_inside(((f[0] + f[2]) / 2, (f[1] + f[3]) / 2), b) for b in scenery)]
        out.followers = friends
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            x, y = int(cents[i][0]), int(cents[i][1])
            if area < self.profile.enemy_min_area or any(
                    _inside((x, y), b) for b in (*friends, *scenery)):
                continue
            if self.profile.enemy_max_red_value and self._bright_red(hsv, stats[i]):
                continue
            out.enemies.append((x, y, area))
        out.enemies = self._drop_followers(out.enemies)

        ground = cv2.inRange(hsv, *self.profile.ground[0])
        for lo, hi in self.profile.ground[1:]:
            ground |= cv2.inRange(hsv, lo, hi)
        grey = self._mask(hsv, self.profile.xp_grey)
        xp = self._mask(hsv, XP_BLUE_HSV) | grey
        xp = cv2.morphologyEx(xp, cv2.MORPH_OPEN, self._kernel)
        n, _, stats, cents = cv2.connectedComponentsWithStats(xp)
        for i in range(1, n):
            area = stats[i, cv2.CC_STAT_AREA]
            w, h = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
            if not (self.profile.xp_min_area <= area <= 600 and w <= 40 and h <= 40):
                continue  # skull-sized blobs only
            if max(w, h) > self.profile.xp_max_aspect * max(1, min(w, h)):
                continue
            # Real pickups lie on open ground; rivets/metal on walls and bunkers do not.
            x0, y0 = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
            ring = ground[max(0, y0 - 12):y0 + h + 12, max(0, x0 - 12):x0 + w + 12]
            if ring.size and ring.mean() / 255.0 >= 0.25:
                out.xp.append((int(cents[i][0]), int(cents[i][1])))

        out.elites = self._elites(hsv)
        if self.profile.chest_look:
            boxes = self._find_chests(img)
            out.chests = [((x0 + x1) // 2, (y0 + y1) // 2) for x0, y0, x1, y1 in boxes]
            out.obstacles = self._obstacles(hsv, cut=boxes)
        else:
            out.chests = self._chests(hsv)
            out.obstacles = self._obstacles(hsv)
        px, py = PLAYER_POS
        out.xp = [(x, y) for x, y in out.xp
                  if out.blocked_at(x, y, radius=16) == 0.0
                  and (x - px) ** 2 + (y - py) ** 2 >= SELF_RADIUS ** 2
                  # the dark frame of an elite's health bar looks like a grey skull
                  and not any(abs(x - ex) < 85 * size and abs(y - ey - _body_offset(size)) < 18
                              for ex, ey, size in out.elites)]
        return out

    def reset_tracks(self) -> None:
        self._near_tracks = []
        self._follower_tracks = {}

    def _followers_by_look(self, img: np.ndarray) -> list[tuple[int, int, int, int]]:
        """Boxes around followers with a known look (templates/followers/)."""
        want = self.followers_expected or (1 if self.profile.follower_looks else 0)
        if not self._follower_looks or not want:
            return []
        now = time.monotonic()

        def match(name: str, x0: int, y0: int, x1: int, y1: int):
            x0, y0 = max(0, x0), max(0, y0)
            region = cv2.resize(img[y0:y1, x0:x1], None, fx=0.5, fy=0.5,
                                interpolation=cv2.INTER_AREA)
            best = (0.0, None)
            for tpl in self._follower_looks[name]:
                if region.shape[0] < tpl.shape[0] or region.shape[1] < tpl.shape[1]:
                    continue
                _, score, _, (x, y) = cv2.minMaxLoc(
                    cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED))
                if score > best[0]:
                    h, w = tpl.shape[:2]
                    # The template covers head and torso: widen to the whole sprite.
                    fx, fy = x0 + 2 * x, y0 + 2 * y
                    best = (score, (fx - 15, fy - 10, fx + 2 * w + 15, fy + 2 * h + 40))
            return best

        # Known followers: only near where they were.
        for name, (box, seen) in list(self._follower_tracks.items()):
            m = FOLLOWER_LOCAL
            score, found = match(name, box[0] + 15 - m, box[1] + 10 - m,
                                 box[2] - 15 + m, box[3] - 40 + m)
            if score >= FOLLOWER_TRACK:
                self._follower_tracks[name] = (found, now)
            elif now - seen > FOLLOWER_HOLD:
                del self._follower_tracks[name]
        # Missing ones: one look at a time, around the player, now and then.
        missing = [n for n in self._follower_looks if n not in self._follower_tracks]
        if (len(self._follower_tracks) < want and missing
                and now - self._follower_search_t >= FOLLOWER_GLOBAL_EVERY):
            self._follower_search_t = now
            name = missing[self._follower_turn % len(missing)]
            self._follower_turn += 1
            px, py = PLAYER_POS
            score, found = match(name, px - FOLLOWER_SEARCH, py - FOLLOWER_SEARCH,
                                 px + FOLLOWER_SEARCH, py + FOLLOWER_SEARCH)
            # Not one already tracked under another look (same spot).
            if score >= FOLLOWER_MATCH and not any(
                    _overlap(found, box) > 0.5 for box, _ in self._follower_tracks.values()):
                self._follower_tracks[name] = (found, now)
        return [box for box, _ in self._follower_tracks.values()]

    def _drop_followers(self, enemies: list[tuple[int, int, int]],
                        now: float | None = None) -> list[tuple[int, int, int]]:
        """Forget blobs that have stayed within FOLLOWER_RADIUS of the player for
        FOLLOWER_SECONDS without a break (followers; the camera keeps the player
        centred, so a follower keeps roughly the same screen position)."""
        now = time.monotonic() if now is None else now
        px, py = PLAYER_POS
        near = [(x, y) for x, y, _ in enemies if math.hypot(x - px, y - py) < FOLLOWER_RADIUS]
        tracks = []
        for x, y in near:
            best = min(self._near_tracks, default=None,
                       key=lambda t: math.hypot(t[0] - x, t[1] - y))
            if best is not None and math.hypot(best[0] - x, best[1] - y) < FOLLOWER_STEP                     and now - best[3] < 0.6:
                tracks.append([x, y, best[2], now, best[4]])
            else:
                tracks.append([x, y, now, now, math.hypot(x - px, y - py)])
        # keep tracks briefly when a blob flickers out for a frame
        tracks += [t for t in self._near_tracks if 0 < now - t[3] < 0.6
                   and not any(math.hypot(t[0] - u[0], t[1] - u[1]) < FOLLOWER_STEP for u in tracks)]
        self._near_tracks = tracks
        # Enemies close in; a follower keeps its distance.
        followers = [(t[0], t[1]) for t in tracks if now - t[2] >= FOLLOWER_SECONDS
                     and math.hypot(t[0] - px, t[1] - py) > t[4] - FOLLOWER_APPROACH]
        return [e for e in enemies
                if not any(math.hypot(e[0] - fx, e[1] - fy) < FOLLOWER_SIZE for fx, fy in followers)]

    def _scenery_boxes(self, img: np.ndarray) -> list[tuple[int, int, int, int]]:
        """Where known scenery with enemy/follower colours is (one of each look)."""
        boxes = []
        quarter = None
        for name in self.profile.scenery:
            if name not in self._scenery:
                self._scenery[name] = _load_scenery(name)
            if self._scenery[name] is None:
                continue
            t, tq = self._scenery[name]
            if quarter is None:
                quarter = cv2.resize(img, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
            _, coarse, _, (qx, qy) = cv2.minMaxLoc(
                cv2.matchTemplate(quarter, tq, cv2.TM_CCOEFF_NORMED))
            if coarse < SCENERY_COARSE:
                continue
            h, w = t.shape[:2]
            # Half resolution, only around the coarse spot (+-8 px there).
            x0, y0 = max(0, 2 * qx - 8), max(0, 2 * qy - 8)
            x1, y1 = min(img.shape[1], 4 * (qx + 2) + 2 * w + 16), min(img.shape[0], 4 * (qy + 2) + 2 * h + 16)
            region = cv2.resize(img[2 * y0:y1, 2 * x0:x1], None, fx=0.5, fy=0.5,
                                interpolation=cv2.INTER_AREA)
            if region.shape[0] < h or region.shape[1] < w:
                continue
            _, score, _, (rx, ry) = cv2.minMaxLoc(cv2.matchTemplate(region, t, cv2.TM_CCOEFF_NORMED))
            x, y = x0 + rx, y0 + ry
            if score >= SCENERY_MATCH:
                h, w = t.shape[:2]
                # The template is the bell's body; the whole sprite reaches further.
                boxes.append((2 * x - 40, 2 * y - 70, 2 * (x + w) + 40, 2 * (y + h) + 60))
        return boxes

    def _find_chests(self, img: np.ndarray, limit: int = 3) -> list[tuple[int, int, int, int]]:
        """Boxes around chests with a known look (a few at most)."""
        name = self.profile.chest_look
        if name not in self._scenery:
            self._scenery[name] = _load_scenery(name)
        if self._scenery[name] is None:
            return []
        # Greyscale: faster than colour and separates better (the green and the
        # red chests share their pattern).
        t = cv2.cvtColor(self._scenery[name][0], cv2.COLOR_BGR2GRAY)
        h, w = t.shape[:2]
        small = cv2.cvtColor(cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
                             cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(small, t, cv2.TM_CCOEFF_NORMED)
        boxes = []
        for _ in range(limit):
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < CHEST_MATCH:
                break
            if not any(_inside((2 * x + w, 2 * y + h), b) for b in [(0, 0, 1920, 110), *_IGNORE[3:5]]):
                boxes.append((2 * x - 6, 2 * y - 6, 2 * (x + w) + 6, 2 * (y + h) + 6))
            scores[max(0, y - h):y + h, max(0, x - w):x + w] = -1
        return boxes

    def _bright_red(self, hsv: np.ndarray, stat) -> bool:
        """Is the red in this blob as bright as a red die's?"""
        x, y, w, h = (int(v) for v in stat[:4])
        crop = hsv[y:y + h, x:x + w]
        red = ((crop[..., 0] <= 8) | (crop[..., 0] >= 172)) & (crop[..., 1] >= 120)
        if red.sum() < 30:
            return False
        return float(np.median(crop[..., 2][red])) > self.profile.enemy_max_red_value

    def _friends(self, hsv: np.ndarray) -> list[tuple[int, int, int, int]]:
        """Boxes (x0, y0, x1, y1) around followers, widened to cover the whole sprite."""
        if not self.profile.friend:
            return []
        # Not self._mask: a follower standing at the player overlaps the player box.
        mask = cv2.inRange(hsv, *self.profile.friend[0])
        for lo, hi in self.profile.friend[1:]:
            mask |= cv2.inRange(hsv, lo, hi)
        for x0, y0, x1, y1 in _IGNORE:
            mask[y0:y1, x0:x1] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        boxes = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            cx, cy = x + w / 2, y + h / 2
            px, py = PLAYER_POS
            # Followers walk with the player; a same-coloured rock or statue far
            # away is not one.
            if area >= self.profile.friend_min_area and math.hypot(cx - px, cy - py) < 260:
                if self.profile.friend_max_sat:
                    blob = labels[y:y + h, x:x + w] == i
                    if np.median(hsv[y:y + h, x:x + w, 1][blob]) > self.profile.friend_max_sat:
                        continue  # glowing lava cracks, not a follower's clothes
                boxes.append((x - 60, y - 30, x + w + 60, y + h + 30))
        return boxes

    @staticmethod
    def _elites(hsv: np.ndarray) -> list[tuple[int, int, float]]:
        """Elites and bosses carry a health bar (red fill from the left, a 2-3 px
        dark band above and below it, then a grey border) below the sprite; normal
        enemies have none. Black-box analysis showed most deaths are an elite or
        boss walking into the player, so they need their own handling."""
        red = cv2.inRange(hsv, (0, 120, 90), (8, 255, 255)) | cv2.inRange(
            hsv, (170, 120, 90), (180, 255, 255))
        red[:ELITE_BAR_TOP] = 0
        x0, y0, x1, y1 = PLAYER_BAR
        red[y0:y1, x0:x1] = 0
        red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))
        # Speed: only horizontal runs >= 24 px can be a bar; blood splatter and
        # small red sprites (hundreds of blobs) are dropped before labelling.
        runs = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((1, 24), np.uint8))
        rows = np.flatnonzero(runs.any(axis=1))
        if not len(rows):
            return []
        red[:max(0, rows[0] - 14)] = 0
        red[rows[-1] + 15:] = 0
        red = cv2.bitwise_and(red, cv2.dilate(runs, np.ones((15, 31), np.uint8)))
        n, _, stats, _ = cv2.connectedComponentsWithStats(red)
        out = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if not (2 <= h <= 12 and w >= 24 and w >= 4 * h and area >= 0.6 * w * h):
                continue
            value = hsv[..., 2]
            above, below = value[max(0, y - 3):y, x:x + w], value[y + h:y + h + 3, x:x + w]
            if not above.size or not below.size:
                continue
            # Darkest pixel per column within 3 px: the band is only 2 px in some bars.
            if (above.min(axis=0) <= 60).mean() < 0.5 or (below.min(axis=0) <= 60).mean() < 0.5:
                continue  # a red streak (blood, effects), not a framed bar
            # Outside the dark band a light grey frame (value 70-115, no colour).
            # On dark ground (The Great Parch) red-orange lava cracks also have a
            # dark band, but only ground beyond it (value ~45).
            if not _grey_frame(hsv, x, w, range(y - 7, y - 2), range(y + h + 2, y + h + 7)):
                continue
            # The empty (dark) part of the bar continues right of the fill.
            row = value[y + h // 2, x + w + 3:x + w + 400]
            light = np.nonzero(row > 60)[0]
            empty = int(light[0]) if light.size else int(row.size)
            length = w + 3 + empty if empty >= 5 else w
            size = max(1.0, length / ELITE_BAR_WIDTH)
            out.append((x + length // 2, y - _body_offset(size), round(size, 2)))
        return out

    @staticmethod
    def _chests(hsv: np.ndarray) -> list[tuple[int, int]]:
        """Downward-pointing green triangles (wide top, narrow bottom). The
        larger rings with a chest icon (pointers) are rejected by size/shape."""
        green = cv2.inRange(hsv, MARKER_HSV[0], MARKER_HSV[1])
        green[:ELITE_BAR_TOP + 20] = 0
        green = cv2.dilate(green, np.ones((5, 5), np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(green)
        out = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if not (20 <= w <= 52 and 20 <= h <= 52 and area >= 0.3 * w * h):
                continue
            blob = labels[y:y + h, x:x + w] == i
            quarter = max(1, h // 4)
            top = np.ptp(np.nonzero(blob[:quarter].any(axis=0))[0]) + 1
            bottom = np.ptp(np.nonzero(blob[-quarter:].any(axis=0))[0]) + 1
            if top >= 1.6 * bottom and top >= 0.75 * w:
                out.append((x + w // 2, y + h // 2 + CHEST_BELOW_MARKER))
        return out

    def _obstacles(self, hsv: np.ndarray,
                   cut: list[tuple[int, int, int, int]] = ()) -> np.ndarray:
        """Walls and bunkers: large olive-green surfaces.

        Grey is deliberately not used: walkable concrete floors are grey too.
        Grey buildings are handled by the motion-based stuck detection instead.
        """
        k = OBSTACLE_SCALE
        small = cv2.resize(hsv, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_NEAREST)
        mask = cv2.inRange(small, *self.profile.wall[0])
        for lo, hi in self.profile.wall[1:]:
            mask |= cv2.inRange(small, lo, hi)
        # The HUD is not the map (the turquoise XP bar matched The Great Parch's
        # crystal green); the player's own boxes are walkable anyway.
        for x0, y0, x1, y1 in (*_IGNORE[:5], *cut):
            x0, y0 = max(0, x0), max(0, y0)
            mask[y0 // k:-(-y1 // k), x0 // k:-(-x1 // k)] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        # Keep only large regions: walls/buildings, not skulls, sprites or sparks.
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        keep = np.zeros(n, np.uint8)
        keep[1:][stats[1:, cv2.CC_STAT_AREA] >= 120] = 255
        out = keep[labels]
        if self.profile.wall_base_only:
            # Free-standing trees: the player walks behind the sprite, only the
            # trunk base blocks. Wall bands spanning most of the view's width (the
            # map's edges) stay whole.
            for i in range(1, n):
                x, y, w, h, area = (int(v) for v in stats[i])
                if not keep[i] or w >= 0.5 * out.shape[1]:
                    continue
                cut = max(y, y + h - WALL_BASE // k)
                region = out[y:cut, x:x + w]
                region[labels[y:cut, x:x + w] == i] = 0
        # Never treat the player's own sprite as an obstacle.
        px, py = PLAYER_POS
        out[(py - 60) // k:(py + 60) // k, (px - 40) // k:(px + 40) // k] = 0
        return out

    @staticmethod
    def health(img: np.ndarray) -> float | None:
        """Fraction of the player's health bar that is red (0..1)."""
        bar = img[546:556, 922:998]
        hsv = cv2.cvtColor(bar, cv2.COLOR_BGR2HSV)
        red = cv2.inRange(hsv, (0, 120, 90), (8, 255, 255)) | cv2.inRange(
            hsv, (170, 120, 90), (180, 255, 255))
        cols = (red > 0).any(axis=0)
        if not cols.any():
            return None
        return float(cols.mean())
