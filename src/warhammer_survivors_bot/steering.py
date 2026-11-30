"""Decide which direction to move, given detected enemies and XP pickups.

Each of the 8 directions (plus standing still) is scored by looking ahead to
where the player would be. Distances are screen pixels between the player's
center and an enemy blob's center; they were measured from telemetry
(docs/game-notes.md): every health loss happened with an enemy closer than
~80 px, never further away.

Risk model - staying close to enemies is needed (proximity weapons: auras,
melee, flamers), being *surrounded* is what kills:

- danger: steep repulsion only near contact range (SAFE_DISTANCE);
- encirclement: the share of 16 directions around the player that contain
  an enemy within ESCAPE_RADIUS. The more surrounded, the larger the engage
  distance, the weaker the urge to engage, the higher the caution, and the
  stronger the bonus for heading into a free gap (an escape route);
- engage: while healthy, hold the nearest enemy at the engage distance;
- XP: walk towards the best reachable pickup (near, several together, not
  next to an enemy, no wall in between); the previous target is preferred;
- walls: olive walls seen in the frame, plus a memory of places where the
  player got stuck (works for any obstacle, whatever its colour), kept in
  world coordinates obtained by integrating the camera motion;
- small bonuses/penalties: keep the current direction, don't stand still.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import cv2
import numpy as np

from warhammer_survivors_bot.vision import OBSTACLE_SCALE, PLAYER_POS, Objects

# (dx, dy) unit directions in screen space (y grows downwards).
DIRECTIONS: dict[str, tuple[float, float]] = {
    "stay": (0.0, 0.0),
    "up": (0.0, -1.0), "down": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0),
    "up-left": (-0.707, -0.707), "up-right": (0.707, -0.707),
    "down-left": (-0.707, 0.707), "down-right": (0.707, 0.707),
}

LOOKAHEAD = (40.0, 90.0, 160.0)   # px ahead the player is assumed to be
# How much the danger at each lookahead point counts. A decision lasts ~0.1 s
# (a few px of movement) and is revised constantly, so being 160 px further in
# a direction is a mild warning, not a reason to never step towards a group
# (which kept the bot out of its aura's reach).
DANGER_DISCOUNT = {40.0: 1.0, 90.0: 0.35, 160.0: 0.08}
CONTACT_DISTANCE = 80.0           # measured: damage only below this
# Doing damage: the starting weapons (Amalia's Shield of Faith, Lorai's
# Nebulous Sea-Fog) are auras. Prefer moves that bring many enemies into the
# ring between contact range and the aura's edge (weighted by size).
AURA_RADIUS = 150.0
AURA_INNER = 95.0                 # closer than this is contact, not a hit
DAMAGE_WEIGHT = 1.5               # per enemy brought into the ring (learned)
DAMAGE_CAP = 10.0                 # enemy weight counted at most
AURA_REACH = 200.0                # beyond the ring, value fades out over this
SAFE_DISTANCE = 105.0             # danger rises steeply below this
ENGAGE_DISTANCE = 125.0           # preferred distance to the nearest enemy (open space)
ENGAGE_BACKOFF = 100.0            # added to it when fully surrounded
ENGAGE_WEIGHT = 1.0
ENGAGE_WEIGHT_WITH_XP = 0.3       # engaging matters less while collecting XP
ENGAGE_MIN_HEALTH = 0.5
ESCAPE_RADIUS = 230.0             # enemies within this count for encirclement
SECTORS = 16
WALL_SECTOR_PROBE = (60.0, 110.0, 170.0)  # px: a wall this close blocks that direction
# Planning ahead: how many directions stay open a bit further on. Against a
# wall, enemies close the remaining gaps fast; prefer moves that keep options.
SPACE_AHEAD = 160.0
SPACE_WEIGHT = 3.0
# Getting away from a pack early: the direction away from all enemies within
# PRESSURE_RADIUS (nearer and bigger ones count more, elites a lot), smoothed
# over ~1 s so the bot keeps going instead of dithering frame by frame.
PRESSURE_RADIUS = 600.0
PRESSURE_FULL = 0.12              # pressure at which the pull is at full weight
PRESSURE_WEIGHT = 1.5
PRESSURE_SMOOTH = 0.15            # per frame (~10 fps)
# Escape routes when surrounded: straight paths out in ROUTE_ANGLES headings,
# scored by their narrowest spot (clearance to the nearest enemy's edge along
# the path); the widest one wins and is kept unless another is clearly wider.
ROUTE_TRIGGER = 0.35              # encirclement from which a route is planned
ROUTE_ANGLES = 32
ROUTE_LENGTH = 360.0
ROUTE_STEP = 30.0
ROUTE_WEIGHT = 6.0
ROUTE_KEEP = 0.8                  # keep the current route while >= 80 % as wide
ESCAPE_WEIGHT = 4.0               # bonus for heading into a free gap, x encirclement
CROWD_RADIUS = 220.0              # mild preference for open space further ahead
CROWD_WEIGHT = 0.03
TARGET_WEIGHT = 3.0               # reward for closing in on the XP target
XP_SAFETY = 95.0                  # pickups with an enemy closer than this are skipped
# Elites and bosses (see Vision._elites) hit hard, but only on contact: in the
# telemetry, hits came at < 90 px from an elite's body center and never at
# 90-150 px. Short-range weapons need the player close, so keep them in a ring:
# just outside contact range (+ a margin, + how fast they come at us), pulled
# back in when healthy and too far, pushed out steeply when too close.
ELITE_CONTACT = 80.0              # px for an elite (size 1); scales with size
ELITE_MARGIN = 90.0               # safety margin outside contact range (learned)
# Overnight black boxes: elites close the last 100 px within 0.5-1 s and one
# contact costs 60-90 % health; bosses (big sprite, ~2.2x bar) charge from the
# ring the bot kept them in. So: no closing in on bosses at all, a much wider
# berth for them, and closing in on an elite only while it is not approaching.
BOSS_SIZE = 1.8
BOSS_EXTRA = 150.0
RING_MAX_APPROACH = 40.0          # px/s; an elite coming closer faster: back off
ELITE_WEIGHT = 4.0
ELITE_ENGAGE_WEIGHT = 1.5         # pull back into the ring when too far away
ELITE_REACTION = 0.4              # s of approach speed added to the ring
ELITE_CHARGE_SPEED = 250.0        # px/s towards us: treat as a charge, sidestep
DODGE_WEIGHT = 3.0
ELITE_TRACK = 90.0                # px an elite may move between frames (matching)
ELITE_BODY = 90.0                 # enemy blobs this close to an elite are part of it
CHEST_WEIGHT = 3.0                # reward for closing in on a marked chest
CHEST_PATIENCE = 15.0             # s of chasing one before giving up for a while
CHEST_COOLDOWN = 45.0
XP_CLUSTER = 90.0                 # pickups this close together count as a group
CONTINUITY = 0.25
BLOCKED_PENALTY = 5.0
BLOCKED_SECONDS = 2.0
STUCK_SECONDS = 0.25
# Walking speed is ~200 px/s. Against a wall the view can still creep a few px
# per frame (sliding, being pushed), which once kept the bot pressing into a
# bunker wall for 5 s while an elite hit it: below this it counts as stuck.
STUCK_SPEED = 50.0                # px/s along the intended direction
CREEP_SECONDS = 0.75              # creeping this long counts as stuck (17x in 80 min of play)
# Moving diagonally into a wall, the character slides along it: one axis moves,
# the other barely does. That side is then a wall (27x in 2 h of play).
SLIDE_SECONDS = 0.4
AXIS_NAMES = {("x", 1): "right", ("x", -1): "left", ("y", 1): "down", ("y", -1): "up"}
WALL_PENALTY = 6.0
# Corridor maps (MapProfile.corridor): the edges above and below run along the
# whole map. Their height (world y) is learned from wall rows spanning the view
# or from getting stuck vertically; nearing one costs more and more.
EDGE_MARGIN = 260.0               # px from an edge where the cost starts
EDGE_WEIGHT = 6.0
EDGE_ROW_FILL = 0.6               # wall share of a screen row that counts as an edge
WALL_PROBES = (35.0, 60.0, 90.0)  # px along a direction checked for walls
FEET_OFFSET = 25                  # the sprite's feet are below the screen center
MEMORY_CELL = 24                  # px, grid of the stuck-place memory
MEMORY_SECONDS = 90.0


# Score parts and how the overlay/log names a decision dominated by each.
PLAN_LABELS = {
    "chest": "get chest", "xp": "collect XP", "engage": "engage enemies",
    "ring": "close in on elite", "enemies": "avoid enemies", "elite": "avoid elite",
    "escape": "escape through gap", "dodge": "dodge charge", "walls": "avoid walls",
    "space": "keep space", "pressure": "get away from the pack",
    "route": "escape route", "damage": "hit enemies in the aura",
    "other": "",
}


@dataclass
class Decision:
    direction: str
    score: float
    nearest_enemy: float                 # px, inf if none
    target: tuple[int, int] | None       # chosen XP pickup
    engage: tuple[int, int] | None = None  # enemy being kept at engage distance
    encirclement: float = 0.0            # 0 = open space, 1 = surrounded
    chest: tuple[int, int] | None = None  # marked chest being walked to
    ring: tuple[tuple[int, int], float] | None = None  # elite kept at this distance
    plan: str = ""                        # what the decision is mainly about


class MotionTracker:
    """Estimates how far the camera (= the player) moved between two frames."""

    def __init__(self) -> None:
        self._prev: np.ndarray | None = None

    def update(self, img: np.ndarray) -> tuple[float, float] | None:
        # Ground area only (skip HUD); downscale for speed.
        gray = cv2.cvtColor(img[120:1000, 120:1800], cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, None, fx=0.25, fy=0.25).astype(np.float32)
        prev, self._prev = self._prev, small
        if prev is None:
            return None
        (sx, sy), _ = cv2.phaseCorrelate(prev, small)
        # The world shifts opposite to the player's motion; scale back to full res.
        return -sx * 4.0, -sy * 4.0


def _danger(d: float) -> float:
    """Repulsion of one enemy at distance d: ~1 at SAFE_DISTANCE, steep below."""
    # Steep: hardly anything outside SAFE_DISTANCE (the aura ring must stay
    # attractive), a lot inside it.
    return (SAFE_DISTANCE / max(d, 20.0)) ** 8


def _elite_inner(size: float, approach: float = 0.0) -> float:
    """Closest an elite (size 1) or a larger boss should come: its contact
    range, a margin, and the distance it covers in our reaction time."""
    boss = BOSS_EXTRA if size >= BOSS_SIZE else 0.0
    return (ELITE_CONTACT * size + ELITE_MARGIN + boss
            + min(150.0, max(0.0, approach) * ELITE_REACTION))


def occupied_sectors(objs: Objects) -> list[bool]:
    """Which of SECTORS directions around the player contain an enemy nearby."""
    px, py = PLAYER_POS
    occ = [False] * SECTORS
    for ex, ey, _ in objs.enemies:
        if math.hypot(ex - px, ey - py) < ESCAPE_RADIUS:
            angle = math.atan2(ey - py, ex - px) % (2 * math.pi)
            occ[int(angle / (2 * math.pi) * SECTORS) % SECTORS] = True
    return occ


def _sector_of(dx: float, dy: float) -> int:
    return int((math.atan2(dy, dx) % (2 * math.pi)) / (2 * math.pi) * SECTORS) % SECTORS


class Steering:
    def __init__(self) -> None:
        self.previous = "stay"
        self._blocked: dict[str, float] = {}
        self._stuck_since: float | None = None
        self._last_motion_t: float | None = None
        self._creep_since: float | None = None
        self._slide_since: dict[str, float | None] = {"x": None, "y": None}
        self.motion = MotionTracker()
        self.last_shift: tuple[float, float] | None = None  # player motion, last frame
        self.world = [0.0, 0.0]  # integrated player position (px since run start)
        self._memory: dict[tuple[int, int], float] = {}  # stuck places -> expiry
        self._last_target: tuple[int, int] | None = None
        self._chest_since: float | None = None
        self._chest_seen = 0.0
        self._chest_ignore_until = 0.0
        self.parts: dict[str, dict[str, float]] = {}  # direction -> score parts
        self.corridor: str | None = None  # set from the map profile
        self.edges: dict[str, float] = {}  # "top"/"bottom" -> world y of the edge
        self.pressure = (0.0, 0.0)  # smoothed push away from the enemies
        self.route: tuple[float, float] | None = None  # (heading rad, clearance px)
        self._edge_readings: dict[str, list[float]] = {}
        # Elite tracking (world coordinates) to estimate how fast each one comes.
        self._elite_prev: list[tuple[float, float, float, float]] = []  # wx, wy, t, approach
        self.elite_approach: list[float] = []  # px/s towards us, per current elite

    def reset(self) -> None:
        """Forget everything run-specific (call when a new run starts)."""
        self.__init__()

    # ---- motion, walls ---------------------------------------------------------
    def observe_motion(self, img: np.ndarray, now: float | None = None) -> None:
        """Call once per in-run frame, before :meth:`decide`."""
        self.record_motion(self.motion.update(img), now)

    def record_motion(self, shift: tuple[float, float] | None, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.last_shift = shift
        if shift is None:
            return
        if math.hypot(*shift) < 80:  # ignore glitches (e.g. a screen transition)
            self.world[0] += shift[0]
            self.world[1] += shift[1]
        dt = None if self._last_motion_t is None else now - self._last_motion_t
        self._last_motion_t = now
        if self.previous == "stay":
            self._stuck_since = None
            return
        dx, dy = DIRECTIONS[self.previous]
        self._check_slide(shift, dx, dy, dt, now)
        progress = shift[0] * dx + shift[1] * dy  # px moved along intended direction
        creeping = bool(dt and 0 < dt < 0.5 and 1.0 <= progress < STUCK_SPEED * dt)
        if creeping:
            self._creep_since = self._creep_since or now
        else:
            self._creep_since = None
        if progress < 1.0 or (creeping and now - self._creep_since > CREEP_SECONDS):
            self._stuck_since = self._stuck_since or now
            if creeping or now - self._stuck_since > STUCK_SECONDS:
                self._creep_since = None
                self._blocked[self.previous] = now + BLOCKED_SECONDS
                self._remember_obstacle(dx, dy, now)
                if self.corridor == "horizontal" and dy:
                    self._set_edge("top" if dy < 0 else "bottom",
                                   self.world[1] + FEET_OFFSET + dy * 30.0)
                self._stuck_since = None
        else:
            self._stuck_since = None

    def _check_slide(self, shift: tuple[float, float], dx: float, dy: float,
                     dt: float | None, now: float) -> None:
        """Diagonal move where one axis keeps going and the other stalls: a wall on that side."""
        if not (dx and dy and dt and 0 < dt < 0.5):
            self._slide_since = {"x": None, "y": None}
            return
        speed = {"x": shift[0] * math.copysign(1, dx), "y": shift[1] * math.copysign(1, dy)}
        wanted = {"x": abs(dx), "y": abs(dy)}
        for axis, other in (("x", "y"), ("y", "x")):
            stalled = speed[axis] < STUCK_SPEED * wanted[axis] * dt
            sliding = speed[other] >= STUCK_SPEED * wanted[other] * dt
            if not (stalled and sliding):
                self._slide_since[axis] = None
                continue
            since = self._slide_since[axis] = self._slide_since[axis] or now
            if now - since > SLIDE_SECONDS:
                sign = int(math.copysign(1, dx if axis == "x" else dy))
                self._blocked[AXIS_NAMES[(axis, sign)]] = now + BLOCKED_SECONDS
                self._remember_obstacle(sign if axis == "x" else 0.0,
                                        sign if axis == "y" else 0.0, now)
                if axis == "y" and self.corridor == "horizontal":
                    self._set_edge("top" if sign < 0 else "bottom",
                                   self.world[1] + FEET_OFFSET + sign * 30.0)
                self._slide_since[axis] = None

    def _cell(self, wx: float, wy: float) -> tuple[int, int]:
        return int(wx // MEMORY_CELL), int(wy // MEMORY_CELL)

    def _remember_obstacle(self, dx: float, dy: float, now: float) -> None:
        for d in (30.0, 50.0):
            cell = self._cell(self.world[0] + dx * d, self.world[1] + FEET_OFFSET + dy * d)
            self._memory[cell] = now + MEMORY_SECONDS

    def _remembered(self, sx: float, sy: float, now: float) -> bool:
        """Is screen point (sx, sy) (feet level) a remembered obstacle?"""
        wx = self.world[0] + sx - PLAYER_POS[0]
        wy = self.world[1] + sy - PLAYER_POS[1]
        return self._memory.get(self._cell(wx, wy), 0.0) > now

    def blocked(self, now: float | None = None) -> list[str]:
        now = time.monotonic() if now is None else now
        return [d for d, until in self._blocked.items() if until > now]

    @staticmethod
    def _clear_path(objs: Objects, start: tuple[float, float], end: tuple[float, float]) -> bool:
        """True if no wall lies on the straight line between two points."""
        dist = math.hypot(end[0] - start[0], end[1] - start[1])
        steps = max(1, int(dist // 30))
        for i in range(1, steps + 1):
            t = i / steps
            x = start[0] + (end[0] - start[0]) * t
            y = start[1] + (end[1] - start[1]) * t
            if objs.blocked_at(x, y, radius=8) > 0.3:
                return False
        return True

    def wall_ahead(self, objs: Objects, dx: float, dy: float, now: float | None = None) -> float:
        """0..1: how strongly a wall blocks moving in direction (dx, dy)."""
        if not (dx or dy):
            return 0.0
        now = time.monotonic() if now is None else now
        px, py = PLAYER_POS
        worst = 0.0
        for d in WALL_PROBES:
            x, y = px + dx * d, py + FEET_OFFSET + dy * d
            frac = max(objs.blocked_at(x, y, radius=14),
                       1.0 if self._remembered(x, y, now) else 0.0)
            worst = max(worst, frac * (1.0 if d < 70 else 0.5))
        return worst

    # ---- decision --------------------------------------------------------------
    def _pick_target(self, objs: Objects) -> tuple[int, int] | None:
        px, py = PLAYER_POS
        best, best_value = None, 0.0
        # Where the previous target should be now (the camera moved with the player).
        prev = None
        if self._last_target is not None:
            sx, sy = self.last_shift or (0.0, 0.0)
            prev = (self._last_target[0] - sx, self._last_target[1] - sy)
        for gx, gy in objs.xp:
            if any(math.hypot(ex - gx, ey - gy) < XP_SAFETY for ex, ey, _ in objs.enemies):
                continue
            if any(math.hypot(ex - gx, ey - gy) < _elite_inner(size) + 40.0
                   for ex, ey, size in objs.elites):
                continue
            if not self._clear_path(objs, (px, py + FEET_OFFSET), (gx, gy)):
                continue
            if self.edges and self.edge_cost(gy) > 0.5:
                continue  # in the dead-end strip along a corridor's edge
            group = sum(1 for ox, oy in objs.xp if math.hypot(ox - gx, oy - gy) < XP_CLUSTER)
            value = (1.0 + 0.4 * (group - 1)) / (1.0 + math.hypot(gx - px, gy - py) / 200.0)
            if prev is not None and math.hypot(gx - prev[0], gy - prev[1]) < 40:
                value *= 1.3  # stick with the current target
            if value > best_value:
                best, best_value = (gx, gy), value
        self._last_target = best
        return best

    def _pick_chest(self, objs: Objects, now: float) -> tuple[int, int] | None:
        """Nearest marked chest, unless an elite guards it or we have been
        trying in vain (unreachable, or it cannot be opened)."""
        px, py = PLAYER_POS
        if self._chest_since is not None and now - self._chest_seen > 3.0:
            self._chest_since = None  # lost sight: start counting anew
        if now < self._chest_ignore_until or CHEST_WEIGHT <= 0:
            return None
        chests = [c for c in objs.chests if not (self.edges and self.edge_cost(c[1]) > 0.8)]
        chests = [c for c in chests
                  if all(math.hypot(c[0] - x, c[1] - y) >= _elite_inner(size) + 40.0
                         for x, y, size in objs.elites)]
        if not chests:
            return None
        self._chest_seen = now
        if self._chest_since is None:
            self._chest_since = now
        elif now - self._chest_since > CHEST_PATIENCE:
            self._chest_since, self._chest_ignore_until = None, now + CHEST_COOLDOWN
            return None
        return min(chests, key=lambda c: math.hypot(c[0] - px, c[1] - py))

    def _approach(self, i: int) -> float:
        return self.elite_approach[i] if i < len(self.elite_approach) else 0.0

    def _track_elites(self, objs: Objects, now: float) -> None:
        """Match elites with the previous frame (world coordinates, so our own
        movement does not count) and estimate how fast each comes towards us."""
        px, py = PLAYER_POS
        wx0, wy0 = self.world
        current, speeds = [], []
        for ex, ey, _ in objs.elites:
            wx, wy = wx0 + ex - px, wy0 + ey - py
            approach = 0.0
            prev = min(self._elite_prev, default=None,
                       key=lambda p: math.hypot(p[0] - wx, p[1] - wy))
            if prev is not None and math.hypot(prev[0] - wx, prev[1] - wy) < ELITE_TRACK:
                dt = now - prev[2]
                if 0.0 < dt < 1.0:
                    d = math.hypot(wx0 - wx, wy0 - wy) or 1.0
                    ux, uy = (wx0 - wx) / d, (wy0 - wy) / d  # towards the player
                    v = ((wx - prev[0]) * ux + (wy - prev[1]) * uy) / dt
                    approach = 0.6 * prev[3] + 0.4 * v  # smoothed
            current.append((wx, wy, now, approach))
            speeds.append(approach)
        self._elite_prev, self.elite_approach = current, speeds

    def _score(self, name: str, objs: Objects, target: tuple[int, int] | None,
               blocked: list[str], caution: float, engage: tuple[int, int] | None,
               encircle: float, free: list[bool], now: float,
               chest: tuple[int, int] | None = None,
               ring: tuple[tuple[int, int], float] | None = None) -> float:
        """Score of moving in direction ``name``; its parts (what pulls or pushes
        which way) are kept in self.parts[name] to explain the decision."""
        dx, dy = DIRECTIONS[name]
        px, py = PLAYER_POS
        parts = dict.fromkeys(PLAN_LABELS, 0.0)
        engage_distance = ENGAGE_DISTANCE + ENGAGE_BACKOFF * encircle
        engage_weight = (ENGAGE_WEIGHT_WITH_XP if target is not None or chest is not None
                         else ENGAGE_WEIGHT)
        engage_weight *= 1.0 - encircle
        # Engaging is for single enemies and small groups, not for walking into a pack.
        engage_weight *= max(0.4, 1.0 - math.hypot(*self.pressure) / PRESSURE_FULL)
        for ahead in LOOKAHEAD:
            qx, qy = px + dx * ahead, py + dy * ahead
            for ex, ey, area in objs.enemies:
                d = math.hypot(ex - qx, ey - qy)
                weight = min(area / 400.0, 3.0)  # bigger blobs = bigger/more enemies
                parts["enemies"] -= (caution * weight * _danger(d)
                                     * DANGER_DISCOUNT.get(ahead, 1.0))
                if ahead == LOOKAHEAD[-1] and d < CROWD_RADIUS:
                    parts["enemies"] -= CROWD_WEIGHT * weight
            for i, (ex, ey, size) in enumerate(objs.elites):
                d = math.hypot(ex - qx, ey - qy)
                inner = _elite_inner(size, self._approach(i))
                parts["elite"] -= caution * ELITE_WEIGHT * (inner / max(d, 20.0)) ** 6
            if ring is not None:
                (rx, ry), ring_distance = ring
                r0 = abs(math.hypot(rx - px, ry - py) - ring_distance)
                r1 = abs(math.hypot(rx - qx, ry - qy) - ring_distance)
                parts["ring"] += ELITE_ENGAGE_WEIGHT * (1.0 - encircle) * (r0 - r1) / ahead
            if target is not None:
                d0 = math.hypot(target[0] - px, target[1] - py)
                d1 = math.hypot(target[0] - qx, target[1] - qy)
                # Averaged over the lookahead points: XP must not outweigh damage.
                parts["xp"] += TARGET_WEIGHT * (d0 - d1) / ahead / len(LOOKAHEAD)
            if chest is not None:
                c0 = math.hypot(chest[0] - px, chest[1] - py)
                c1 = math.hypot(chest[0] - qx, chest[1] - qy)
                parts["chest"] += CHEST_WEIGHT * (c0 - c1) / ahead
            if ahead == LOOKAHEAD[0] and DAMAGE_WEIGHT > 0:
                parts["damage"] += DAMAGE_WEIGHT * (self._in_aura(objs, qx, qy)
                                                   - self._in_aura(objs, px, py))
            if engage is not None and engage_weight > 0:
                e0 = abs(math.hypot(engage[0] - px, engage[1] - py) - engage_distance)
                e1 = abs(math.hypot(engage[0] - qx, engage[1] - qy) - engage_distance)
                parts["engage"] += engage_weight * (e0 - e1) / ahead
        if dx or dy:
            # A charging elite: step sideways out of its line rather than back.
            for i, (ex, ey, size) in enumerate(objs.elites):
                speed = self._approach(i)
                if speed >= ELITE_CHARGE_SPEED:  # the faster, the more sideways
                    d = math.hypot(px - ex, py - ey) or 1.0
                    ux, uy = (px - ex) / d, (py - ey) / d
                    parts["dodge"] += (DODGE_WEIGHT * min(3.0, speed / ELITE_CHARGE_SPEED)
                                       * abs(dx * uy - dy * ux))
            # Escape routes: the more surrounded, the more a free gap is worth.
            s = _sector_of(dx, dy)
            gap = free[s] + 0.5 * (free[(s - 1) % SECTORS] + free[(s + 1) % SECTORS])
            parts["escape"] += ESCAPE_WEIGHT * encircle * gap / 2.0
        else:
            # Don't stand still (common advice): a small cost always, a big one
            # when an enemy is about to reach us.
            parts["other"] -= 0.3
            if any(math.hypot(ex - px, ey - py) < SAFE_DISTANCE
                   for ex, ey, _ in objs.enemies) or any(
                    math.hypot(ex - px, ey - py) < _elite_inner(size) + 40.0
                    for ex, ey, size in objs.elites):
                parts["other"] -= 1.0
        parts["space"] += SPACE_WEIGHT * getattr(self, "_open_ahead", {}).get(name, 0.0)
        if self.route is not None and (dx or dy):
            urgency = min(1.0, (encircle - ROUTE_TRIGGER + 0.1) / 0.35)
            along = dx * math.cos(self.route[0]) + dy * math.sin(self.route[0])
            parts["route"] += ROUTE_WEIGHT * urgency * along
        mag = math.hypot(*self.pressure)
        if mag > 1e-6 and (dx or dy):
            along = (dx * self.pressure[0] + dy * self.pressure[1]) / mag
            parts["pressure"] += PRESSURE_WEIGHT * min(1.0, mag / PRESSURE_FULL) * along
        if name == self.previous and name != "stay":  # don't let idling become sticky
            parts["other"] += CONTINUITY
        if name in blocked:
            parts["walls"] -= BLOCKED_PENALTY
        parts["walls"] -= WALL_PENALTY * self.wall_ahead(objs, dx, dy, now)
        if self.edges:
            parts["walls"] -= EDGE_WEIGHT * (self.edge_cost(py + dy * LOOKAHEAD[1])
                                             - self.edge_cost(py))
        self.parts[name] = parts
        return sum(parts.values())

    def _plan(self, best: str) -> str:
        """Why this direction: the part that favours it most over the average
        alternative (e.g. "get chest", "avoid elite")."""
        if best == "stay":
            return "hold position"
        others = [self.parts[n] for n in DIRECTIONS if n != best]
        gains = {k: self.parts[best][k] - sum(o[k] for o in others) / len(others)
                 for k in PLAN_LABELS if k != "other"}
        key = max(gains, key=gains.__getitem__)
        return PLAN_LABELS[key] if gains[key] > 0.05 else "roam"

    def _set_edge(self, side: str, world_y: float) -> None:
        """Edges are the median of the recent readings: single misreadings (dark
        ground along the trees looks like wall) must not move them."""
        readings = self._edge_readings.setdefault(side, [])
        readings.append(world_y)
        del readings[:-15]
        edge = sorted(readings)[len(readings) // 2]
        other = self.edges.get("bottom" if side == "top" else "top")
        if other is not None and abs(other - edge) < 2 * EDGE_MARGIN:
            return  # implausibly narrow corridor: a misreading
        self.edges[side] = edge

    def observe_edges(self, objs: Objects) -> None:
        """Corridor maps: a wall row spanning most of the view above or below the
        player is the map's edge."""
        if self.corridor != "horizontal" or objs.obstacles is None:
            return
        k = OBSTACLE_SCALE
        fill = objs.obstacles[:, 40 // k:1880 // k].mean(axis=1) / 255.0
        full = fill >= EDGE_ROW_FILL
        feet = (PLAYER_POS[1] + FEET_OFFSET) // k
        first, last = 120 // k, len(full) - 1
        # The wall band touching the top of the view ends at the top edge (the dark
        # ground along the trees also looks like wall, so a band reaching the player
        # is ambiguous and ignored); likewise from the bottom.
        if full[first]:
            r = first
            while r < last and full[r + 1]:
                r += 1
            if r < feet - 60 // k:
                self._set_edge("top", self.world[1] + r * k - PLAYER_POS[1])
        if full[last]:
            r = last
            while r > first and full[r - 1]:
                r -= 1
            if r > feet + 60 // k:
                self._set_edge("bottom", self.world[1] + r * k - PLAYER_POS[1])

    def edge_cost(self, screen_y: float) -> float:
        """0 in the open middle, rising to 1 at a known edge (and beyond)."""
        wy = self.world[1] + screen_y - PLAYER_POS[1] + FEET_OFFSET
        cost = 0.0
        if "top" in self.edges:
            cost = max(cost, (EDGE_MARGIN - (wy - self.edges["top"])) / EDGE_MARGIN)
        if "bottom" in self.edges:
            cost = max(cost, (EDGE_MARGIN - (self.edges["bottom"] - wy)) / EDGE_MARGIN)
        return min(1.5, max(0.0, cost)) ** 2

    def _route_clearance(self, objs: Objects, angle: float, now: float,
                         blobs: np.ndarray | None = None) -> float:
        """Narrowest clearance (px) along a straight path out; -1 if a wall or
        map edge cuts it off early. ``blobs``: rows of (x, y, radius)."""
        px, py = PLAYER_POS
        dx, dy = math.cos(angle), math.sin(angle)
        if blobs is None:
            blobs = self._route_blobs(objs)
        steps = np.arange(ROUTE_STEP, ROUTE_LENGTH + 1, ROUTE_STEP)
        end = len(steps)
        for i, d in enumerate(steps):  # walls / edges cut the path short
            qx, qy = px + dx * d, py + dy * d
            if (objs.blocked_at(qx, qy + FEET_OFFSET, radius=14) > 0.5
                    or self._remembered(qx, qy + FEET_OFFSET, now)
                    or (self.edges and self.edge_cost(qy) >= 0.9)):
                if d < 6 * ROUTE_STEP:
                    return -1.0
                end = i
                break
        if not len(blobs):
            return ROUTE_LENGTH
        qx = px + dx * steps[:end, None]
        qy = py + dy * steps[:end, None]
        dist = np.hypot(blobs[None, :, 0] - qx, blobs[None, :, 1] - qy) - blobs[None, :, 2]
        return float(min(ROUTE_LENGTH, dist.min()))

    @staticmethod
    def _route_blobs(objs: Objects) -> np.ndarray:
        rows = [(ex, ey, math.sqrt(area) / 2) for ex, ey, area in objs.enemies]
        rows += [(ex, ey, 45.0 * size) for ex, ey, size in objs.elites]
        return np.array(rows, dtype=float).reshape(-1, 3)

    def _plan_route(self, objs: Objects, encircle: float, now: float) -> None:
        if encircle < ROUTE_TRIGGER:
            self.route = None
            return
        blobs = self._route_blobs(objs)
        options = [(self._route_clearance(objs, 2 * math.pi * k / ROUTE_ANGLES, now, blobs),
                    2 * math.pi * k / ROUTE_ANGLES) for k in range(ROUTE_ANGLES)]
        best_clear, best_angle = max(options)
        if self.route is not None:
            kept = self._route_clearance(objs, self.route[0], now, blobs)
            if kept >= ROUTE_KEEP * best_clear and kept > 0:
                self.route = (self.route[0], kept)
                return
        self.route = (best_angle, best_clear) if best_clear > 0 else None

    @staticmethod
    def _in_aura(objs: Objects, x: float, y: float) -> float:
        """Enemy weight in the damage ring around (x, y)."""
        total = 0.0
        for ex, ey, area in objs.enemies:
            d = math.hypot(ex - x, ey - y)
            if d <= AURA_INNER:
                continue
            # Full value in the ring; fading out over AURA_REACH beyond it, so
            # heading towards a group that is still out of reach pays off too.
            reach = 1.0 if d < AURA_RADIUS else max(0.0, 1.0 - (d - AURA_RADIUS) / AURA_REACH)
            total += reach * min(area / 400.0, 3.0)
        return min(total, DAMAGE_CAP)

    def _update_pressure(self, objs: Objects) -> None:
        px, py = PLAYER_POS
        vx = vy = 0.0
        for ex, ey, area in objs.enemies:
            d = math.hypot(px - ex, py - ey)
            if 1.0 < d < PRESSURE_RADIUS:
                w = min(area / 400.0, 3.0) / max(d, 80.0)
                vx, vy = vx + w * (px - ex) / d, vy + w * (py - ey) / d
        for ex, ey, size in objs.elites:
            d = math.hypot(px - ex, py - ey)
            if 1.0 < d < PRESSURE_RADIUS * 1.3:
                w = 4.0 * size / max(d, 80.0)
                vx, vy = vx + w * (px - ex) / d, vy + w * (py - ey) / d
        a = PRESSURE_SMOOTH
        self.pressure = ((1 - a) * self.pressure[0] + a * vx,
                         (1 - a) * self.pressure[1] + a * vy)

    def sectors(self, objs: Objects, x: float, y: float, now: float) -> list[bool]:
        """Occupied directions around (x, y): an enemy within ESCAPE_RADIUS, or a
        wall, remembered obstacle or known map edge close by in that direction."""
        occ = [False] * SECTORS
        for ex, ey, _ in objs.enemies:
            if math.hypot(ex - x, ey - y) < ESCAPE_RADIUS:
                occ[_sector_of(ex - x, ey - y)] = True
        for s in range(SECTORS):
            if occ[s]:
                continue
            a = (s + 0.5) / SECTORS * 2 * math.pi
            dx, dy = math.cos(a), math.sin(a)
            for d in WALL_SECTOR_PROBE:
                qx, qy = x + dx * d, y + FEET_OFFSET + dy * d
                if (objs.blocked_at(qx, qy, radius=14) > 0.5 or self._remembered(qx, qy, now)
                        or (self.edges and self.edge_cost(qy - FEET_OFFSET) >= 0.9)):
                    occ[s] = True
                    break
        return occ

    def decide(self, objs: Objects, now: float | None = None,
               health: float | None = None) -> Decision:
        """Pick a direction. ``health`` (0..1) makes the player more careful when low."""
        now = time.monotonic() if now is None else now
        self.observe_edges(objs)
        px, py = PLAYER_POS
        occ = self.sectors(objs, px, py, now)
        encircle = sum(occ) / SECTORS
        self._plan_route(objs, encircle, now)
        open_now = 1.0 - encircle
        self._open_ahead = {}
        for name, (dx, dy) in DIRECTIONS.items():
            if dx or dy:
                ahead = self.sectors(objs, px + dx * SPACE_AHEAD, py + dy * SPACE_AHEAD, now)
                self._open_ahead[name] = 1.0 - sum(ahead) / SECTORS - open_now
        free = [not o for o in occ]
        caution = 1.0 if health is None else 1.0 + 2.0 * max(0.0, 0.6 - health) / 0.6
        caution *= 1.0 + encircle
        self._track_elites(objs, now)
        self._update_pressure(objs)
        target = self._pick_target(objs)
        chest = self._pick_chest(objs, now)
        blocked = self.blocked(now)
        px, py = PLAYER_POS
        engage = None
        # Engage normal enemies only, never an elite's own sprite.
        foes = [e for e in objs.enemies
                if all(math.hypot(e[0] - x, e[1] - y) >= ELITE_BODY * size
                       for x, y, size in objs.elites)]
        if foes and (health is None or health >= ENGAGE_MIN_HEALTH):
            ex, ey, _ = min(foes, key=lambda e: math.hypot(e[0] - px, e[1] - py))
            engage = (ex, ey)
        # Keep the nearest elite/boss in its ring while healthy enough to fight.
        ring = None
        if objs.elites and (health is None or health >= ENGAGE_MIN_HEALTH):
            i = min(range(len(objs.elites)),
                    key=lambda k: math.hypot(objs.elites[k][0] - px, objs.elites[k][1] - py))
            ex, ey, size = objs.elites[i]
            if size < BOSS_SIZE and self._approach(i) < RING_MAX_APPROACH:
                ring = ((ex, ey), _elite_inner(size, self._approach(i)) + 25.0)
        scores = {name: self._score(name, objs, target, blocked, caution, engage,
                                    encircle, free, now, chest, ring)
                  for name in DIRECTIONS}
        best = max(scores, key=scores.__getitem__)
        self.previous = best
        plan = self._plan(best)
        nearest = min(
            (math.hypot(ex - px, ey - py) for ex, ey, _ in objs.enemies), default=math.inf
        )
        return Decision(best, scores[best], nearest, target, engage, encircle, chest,
                        ring, plan)
