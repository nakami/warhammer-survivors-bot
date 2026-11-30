import cv2
import numpy as np
import pytest

from warhammer_survivors_bot.steering import Steering
from warhammer_survivors_bot.vision import _TEMPLATE_POS, PLAYER_POS, Objects, Screen, Vision


@pytest.fixture(scope="module")
def vision() -> Vision:
    return Vision()


def _frame_with(vision: Vision, screen: Screen) -> np.ndarray:
    img = np.zeros((1080, 1920, 3), np.uint8)
    tpl = vision.templates[screen]
    x, y = _TEMPLATE_POS[screen]
    img[y:y + tpl.shape[0], x:x + tpl.shape[1]] = tpl
    return img


@pytest.mark.parametrize("screen", list(_TEMPLATE_POS))
def test_each_template_is_recognised(vision: Vision, screen: Screen) -> None:
    detected, score = vision.screen(_frame_with(vision, screen))
    assert detected == screen
    assert score > 0.95


def test_black_frame_is_loading(vision: Vision) -> None:
    img = np.zeros((1080, 1920, 3), np.uint8)
    img[990:1030, 1640:1760] = 255  # the small "Loading" label
    assert vision.screen(img)[0] == Screen.LOADING


def test_unrecognised_frame_is_unknown(vision: Vision) -> None:
    assert vision.screen(np.full((1080, 1920, 3), 90, np.uint8))[0] == Screen.UNKNOWN


def test_wrong_resolution_is_unknown(vision: Vision) -> None:
    assert vision.screen(np.zeros((720, 1280, 3), np.uint8))[0] == Screen.UNKNOWN


def test_steering_backs_off_from_touching_enemy() -> None:
    px, py = PLAYER_POS
    objs = Objects(enemies=[(px + 60, py, 800)])  # within contact range
    assert "left" in Steering().decide(objs).direction


def test_steering_keeps_close_but_does_not_close_in() -> None:
    px, py = PLAYER_POS
    objs = Objects(enemies=[(px + 120, py, 800)])  # about the engage distance
    assert "right" not in Steering().decide(objs, health=0.9).direction


def test_steering_walks_towards_safe_xp() -> None:
    px, py = PLAYER_POS
    objs = Objects(xp=[(px, py - 200)])
    assert Steering().decide(objs).direction == "up"


def test_steering_engages_distant_enemy_when_healthy() -> None:
    px, py = PLAYER_POS
    objs = Objects(enemies=[(px + 450, py, 400)])
    assert Steering().decide(objs, health=0.9).direction == "right"


def test_steering_does_not_engage_when_hurt() -> None:
    px, py = PLAYER_POS
    objs = Objects(enemies=[(px + 450, py, 400)])
    assert "right" not in Steering().decide(objs, health=0.3).direction


def test_standing_still_is_not_sticky() -> None:
    px, py = PLAYER_POS
    steering = Steering()
    steering.previous = "stay"
    objs = Objects(enemies=[(px + 450, py, 400)])
    assert steering.decide(objs, health=0.9).direction != "stay"


def test_steering_escapes_through_the_gap_when_surrounded() -> None:
    import math
    px, py = PLAYER_POS
    # Enemies all around at ~150 px, except straight up (the gap).
    enemies = []
    for deg in range(0, 360, 20):
        if 240 <= deg <= 300:  # screen y points down: 270 deg = up
            continue
        a = math.radians(deg)
        enemies.append((int(px + 150 * math.cos(a)), int(py + 150 * math.sin(a)), 400))
    decision = Steering().decide(Objects(enemies=enemies), health=0.9)
    assert decision.encirclement > 0.7
    assert decision.direction == "up"


def test_wall_memory_blocks_a_direction_where_we_got_stuck() -> None:
    steering = Steering()
    steering.previous = "right"
    for i in range(10):  # pushing right but not moving for 0.5 s
        steering.record_motion((0.0, 0.0), now=100.0 + i * 0.05)
    assert "right" in steering.blocked(now=100.6)
    # Even after the short block expired, the remembered spot keeps "right" unattractive.
    assert steering.wall_ahead(Objects(), 1.0, 0.0, now=105.0) > 0.5
    assert steering.wall_ahead(Objects(), -1.0, 0.0, now=105.0) == 0.0



def test_creeping_along_a_wall_counts_as_stuck() -> None:
    steering = Steering()
    steering.previous = "up"
    for i in range(6):  # 1 px per 0.1 s upwards: pressed against a wall (seen 12:44)
        steering.record_motion((0.0, -1.2), now=200.0 + i * 0.1)
    assert "up" not in steering.blocked(now=200.6)  # a short slowdown is fine
    for i in range(6, 10):
        steering.record_motion((0.0, -1.2), now=200.0 + i * 0.1)
    assert "up" in steering.blocked(now=201.0)
    walking = Steering()
    walking.previous = "up"
    for i in range(10):  # normal walking speed, ~200 px/s
        walking.record_motion((0.0, -20.0), now=200.0 + i * 0.1)
    assert "up" not in walking.blocked(now=201.0)

def _bar(img: np.ndarray, x: int, y: int, fill: float = 1.0, width: int = 128) -> None:
    """Draw a health bar: grey frame, dark band, red fill from the left (BGR)."""
    img[y - 8:y + 12, x - 6:x + width + 6] = (100, 100, 100)
    img[y - 2:y + 6, x - 2:x + width + 2] = (20, 20, 20)
    img[y:y + 4, x:x + int(width * fill)] = (30, 30, 200)


def test_elite_is_found_by_its_health_bar(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)  # brown ground
    _bar(img, 600, 700, fill=0.4)  # damaged elite
    elites = vision.objects(img).elites
    assert len(elites) == 1
    ex, ey, size = elites[0]
    assert size == pytest.approx(1.0, abs=0.1)
    assert abs(ex - 664) < 5 and ey < 700


def test_player_health_bar_is_not_an_elite(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    _bar(img, 922, 548, width=76)  # the player's bar
    assert vision.objects(img).elites == []


def test_steering_backs_off_from_an_elite_in_contact_range() -> None:
    px, py = PLAYER_POS
    objs = Objects(enemies=[(px + 100, py, 900)], elites=[(px + 100, py, 1.0)])
    decision = Steering().decide(objs, health=1.0)
    assert "left" in decision.direction
    assert decision.engage is None  # the elite's own sprite is not an engage target


def test_steering_closes_in_on_a_distant_elite_when_healthy() -> None:
    px, py = PLAYER_POS
    objs = Objects(elites=[(px + 400, py, 1.0)])
    assert "right" in Steering().decide(objs, health=1.0).direction


def test_steering_does_not_close_in_on_an_elite_when_hurt() -> None:
    px, py = PLAYER_POS
    objs = Objects(elites=[(px + 400, py, 1.0)])
    assert "right" not in Steering().decide(objs, health=0.2).direction


def test_charging_elite_widens_the_ring_and_is_dodged_sideways() -> None:
    px, py = PLAYER_POS
    steering = Steering()
    steering.decide(Objects(elites=[(px + 400, py, 1.0)]), now=10.0, health=1.0)
    for k in range(1, 4):  # comes 60 px closer every 0.1 s = 600 px/s
        decision = steering.decide(Objects(elites=[(px + 400 - 60 * k, py, 1.0)]),
                                   now=10.0 + 0.1 * k, health=1.0)
    assert steering.elite_approach[0] > 250
    # Away from it (straight or diagonally); with the wider margin a charge this
    # close is outrun rather than side-stepped.
    assert decision.direction in ("left", "up-left", "down-left")


def _skull(img: np.ndarray, x: int, y: int) -> None:
    img[y - 9:y + 9, x - 9:x + 9] = (110, 110, 110)  # grey pickup


def test_own_gun_is_not_an_xp_target(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    px, py = PLAYER_POS
    _skull(img, px + 50, py - 20)   # where the gun is
    _skull(img, px + 250, py)
    assert [round(x) for x, _ in vision.objects(img).xp] == [pytest.approx(px + 250, abs=2)]


def test_xp_on_pink_creep_is_found(vision: Vision) -> None:
    hsv = np.full((1080, 1920, 3), (170, 134, 160), np.uint8)
    img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    _skull(img, 400, 400)
    assert len(vision.objects(img).xp) == 1


def _marker(img: np.ndarray, x: int, y: int) -> None:
    """The green "V" above a chest (BGR)."""
    pts = np.array([[x - 20, y - 18], [x - 8, y - 18], [x, y - 4], [x + 8, y - 18],
                    [x + 20, y - 18], [x + 3, y + 20], [x - 3, y + 20]])
    cv2.fillPoly(img, [pts], (80, 220, 20))


def test_marked_chest_is_found_below_its_marker(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    _marker(img, 600, 300)
    cv2.circle(img, (1300, 300), 32, (80, 220, 20), 6)  # pointer ring: not a chest
    chests = vision.objects(img).chests
    assert len(chests) == 1
    assert abs(chests[0][0] - 600) <= 3 and abs(chests[0][1] - 380) <= 6


def test_steering_walks_to_chest_and_gives_up_eventually() -> None:
    px, py = PLAYER_POS
    steering = Steering()
    objs = Objects(chests=[(px + 300, py)])
    decision = steering.decide(objs, now=100.0)
    assert decision.chest and "right" in decision.direction
    for t in range(1, 20):
        decision = steering.decide(objs, now=100.0 + t)
    assert decision.chest is None  # patience ran out


def test_boss_bar_is_found_and_marked_larger(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    _bar(img, 500, 800, fill=0.2, width=290)  # long, mostly empty bar
    (ex, ey, size), = vision.objects(img).elites
    assert size > 2.0 and abs(ex - 645) < 8 and ey < 800 - 60


def test_steering_keeps_further_from_a_boss_than_from_an_elite() -> None:
    from warhammer_survivors_bot.steering import _elite_inner
    assert _elite_inner(2.3) > 1.4 * _elite_inner(1.0)


def test_own_gun_is_not_an_enemy(vision: Vision) -> None:
    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    px, py = PLAYER_POS
    hsv_gun = np.uint8([[[135, 120, 140]]])  # blue-violet, inside the enemy range
    gun = cv2.cvtColor(hsv_gun, cv2.COLOR_HSV2BGR)[0, 0]
    for side in (-1, 1):
        img[py - 45:py - 22, px + side * 50 - 22:px + side * 50 + 22] = gun
    assert vision.objects(img).enemies == []
    img[py - 20:py + 20, px + 150:px + 190] = gun  # a real enemy further out
    assert len(vision.objects(img).enemies) == 1


def test_decision_explains_itself() -> None:
    px, py = PLAYER_POS
    assert Steering().decide(Objects(chests=[(px + 300, py)])).plan == "get chest"
    assert Steering().decide(Objects(enemies=[(px + 60, py, 800)])).plan == "avoid enemies"
    assert Steering().decide(Objects(elites=[(px + 400, py, 1.0)]),
                             health=1.0).plan == "close in on elite"


def test_skrappa_spill_profile_sees_shields_and_skulls_on_grass(vision: Vision) -> None:
    from warhammer_survivors_bot.vision import BASTION, SKRAPPA_SPILL
    grass = cv2.cvtColor(np.full((1080, 1920, 3), (50, 40, 65), np.uint8), cv2.COLOR_HSV2BGR)
    img = np.ascontiguousarray(np.broadcast_to(grass[0, 0], (1080, 1920, 3)))
    shield = cv2.cvtColor(np.uint8([[[20, 220, 220]]]), cv2.COLOR_HSV2BGR)[0, 0]
    cv2.circle(img, (1300, 500), 13, tuple(int(c) for c in shield), -1)   # a goblin's shield
    _skull(img, 700, 300)                                                  # grey XP skull
    try:
        vision.profile = SKRAPPA_SPILL
        objs = vision.objects(img)
        assert len(objs.enemies) == 1 and len(objs.xp) == 1
    finally:
        vision.profile = BASTION


def test_corridor_edge_is_learned_and_avoided() -> None:
    px, py = PLAYER_POS
    walls = np.zeros((1080 // 4, 1920 // 4), np.uint8)
    walls[: (py - 150) // 4, :] = 255          # tree wall across the whole view, above
    steering = Steering()
    steering.corridor = "horizontal"
    objs = Objects(obstacles=walls, xp=[(px, py - 120)])  # XP just below the wall
    steering.decide(objs, now=1.0, health=1.0)
    assert "top" in steering.edges
    # Even without the wall in view any more, the edge stays known: enemies below
    # must not push the player up into the dead end, and XP there is skipped.
    steering.world[1] -= 60   # moved up a little
    objs = Objects(enemies=[(px, py + 110, 900)], xp=[(px, py - 100)])
    decision = steering.decide(objs, now=2.0, health=1.0)
    assert decision.target is None
    assert "up" not in decision.direction


def test_walls_count_as_blocked_directions() -> None:
    px, py = PLAYER_POS
    walls = np.zeros((1080 // 4, 1920 // 4), np.uint8)
    walls[: (py - 70) // 4, :] = 255          # wall right above the player
    steering = Steering()
    occ = steering.sectors(Objects(obstacles=walls), px, py, now=1.0)
    assert sum(occ) >= 4                      # the upper quarter is closed


def test_moves_out_of_a_pocket_at_the_wall_before_it_closes() -> None:
    px, py = PLAYER_POS
    walls = np.zeros((1080 // 4, 1920 // 4), np.uint8)
    walls[: (py - 70) // 4, :] = 255          # wall above
    # A pack closing in from the left and the lower left, open to the right.
    enemies = [(px - 200, py + 40, 600), (px - 180, py + 170, 600), (px - 60, py + 230, 600)]
    decision = Steering().decide(Objects(obstacles=walls, enemies=enemies), now=1.0, health=1.0)
    # Never into the wall; with only three enemies, stepping towards them (into
    # aura range) is fine since damage is a main objective.
    assert "up" not in decision.direction


def test_approaches_a_pack_for_damage_but_backs_off_when_too_close() -> None:
    px, py = PLAYER_POS
    far = [(px - 450 + 25 * (i % 6), py - 60 + 25 * (i // 6), 500) for i in range(36)]
    steering = Steering()
    directions = [steering.decide(Objects(enemies=far), now=i * 0.1, health=1.0).direction
                  for i in range(20)]
    assert all("left" in d for d in directions[-5:])      # towards the aura ring
    near = [(px - 90 - 25 * (i % 6), py - 60 + 25 * (i // 6), 500) for i in range(36)]
    steering = Steering()
    directions = [steering.decide(Objects(enemies=near), now=i * 0.1, health=1.0).direction
                  for i in range(20)]
    assert all("right" in d for d in directions[-5:])     # out of contact range


def test_a_blob_staying_next_to_the_player_is_a_follower(vision: Vision) -> None:
    px, py = PLAYER_POS
    vision.reset_tracks()
    follower, goblin = (px - 90, py + 10, 400), (px + 150, py, 400)
    for i in range(50):  # 5 s at 10 fps: the follower stays, goblins come and go
        kept = vision._drop_followers([follower, (goblin[0] - 2 * i, goblin[1], 400)],
                                      now=100.0 + 0.1 * i)
    assert (follower[0], follower[1]) not in [(x, y) for x, y, _ in kept]
    assert len(kept) == 1                 # the approaching goblin is still an enemy
    vision.reset_tracks()


def test_escapes_through_the_widest_gap_when_surrounded() -> None:
    import math as m
    px, py = PLAYER_POS
    # Enemies all around at 170 px, except a gap towards the lower right (45 deg).
    enemies = []
    for k in range(24):
        a = 2 * m.pi * k / 24
        if abs(((a - m.pi / 4) + m.pi) % (2 * m.pi) - m.pi) < 0.45:
            continue
        enemies.append((int(px + 170 * m.cos(a)), int(py + 170 * m.sin(a)), 500))
    steering = Steering()
    for i in range(5):
        decision = steering.decide(Objects(enemies=enemies), now=1.0 + 0.1 * i, health=1.0)
    assert steering.route is not None
    assert decision.direction == "down-right"


def test_brings_a_group_into_the_aura_but_not_into_contact() -> None:
    px, py = PLAYER_POS
    group = [(px + 260 + 20 * (i % 3), py - 20 + 20 * (i // 3), 400) for i in range(9)]
    steering = Steering()
    assert "right" in steering.decide(Objects(enemies=group), now=1.0, health=1.0).direction
    # Already in the ring (~120 px): no closing in to contact.
    close = [(px + 120 + 20 * (i % 3), py - 20 + 20 * (i // 3), 400) for i in range(9)]
    assert "right" not in Steering().decide(Objects(enemies=close), now=1.0, health=1.0).direction


def test_never_closes_in_on_a_boss_and_keeps_a_wide_berth() -> None:
    px, py = PLAYER_POS
    steering = Steering()
    decision = steering.decide(Objects(elites=[(px + 330, py, 2.2)]), now=1.0, health=1.0)
    assert decision.ring is None
    assert "right" not in decision.direction


def test_shrunk_render_is_recognised() -> None:
    from warhammer_survivors_bot import window

    img = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    assert not window.render_shrunk(img)
    img[1049:] = 255  # the game drew 1912x1049 inside its 1920x1080 window
    img[:, 1912:] = 255
    assert window.render_shrunk(img)


def test_sliding_along_a_wall_marks_that_side() -> None:
    steering = Steering()
    steering.previous = "up-right"
    for i in range(8):  # moving up at full diagonal speed, right stalled: wall on the right
        steering.record_motion((0.3, -14.0), now=300.0 + i * 0.1)
    assert "right" in steering.blocked(now=300.8)
    assert "up" not in steering.blocked(now=300.8)
    assert steering.wall_ahead(Objects(), 1.0, 0.0, now=305.0) > 0.5


def test_great_parch_hud_is_not_a_wall_and_dice_are_not_enemies() -> None:
    from warhammer_survivors_bot import vision as V

    v = Vision()
    v.profile = V.GREAT_PARCH
    hsv = np.zeros((1080, 1920, 3), np.uint8)
    hsv[...] = (126, 27, 48)                 # blue-grey ground
    hsv[10:40, 150:1770] = (85, 200, 200)    # turquoise XP bar
    img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    assert not v.objects(img).wall_outlines()
    hsv[700:740, 600:640] = (3, 210, 180)    # a bright red die
    hsv[700:740, 1300:1350] = (3, 200, 70)   # a dark red swarm rat
    o = v.objects(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR))
    assert [abs(x - 1325) < 20 for x, _, _ in o.enemies] == [True]


def test_red_crack_on_dark_ground_is_not_an_elite() -> None:
    img = np.full((1080, 1920, 3), (52, 45, 44), np.uint8)  # dark ground, no grey frame
    img[600:604, 500:620] = (30, 60, 220)                  # orange-red lava streak
    assert Vision._elites(cv2.cvtColor(img, cv2.COLOR_BGR2HSV)) == []
