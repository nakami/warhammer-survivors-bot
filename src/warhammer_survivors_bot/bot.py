"""The automatic player: capture -> understand -> act, on a background thread."""

from __future__ import annotations

import collections
import ctypes
import json
import math
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

import cv2

from warhammer_survivors_bot import characters, enhance, game_options, missions, learning, levelup, risk, runstate, window
from warhammer_survivors_bot.capture import CaptureError, Capturer
from warhammer_survivors_bot.runlog import RunHistory, RunRecord
from warhammer_survivors_bot.controls import Controller, KeyboardMouse
from warhammer_survivors_bot.settings import LABELS, WH40K, Settings
from warhammer_survivors_bot.steering import DIRECTIONS, Steering
from warhammer_survivors_bot.vision import (PLAYER_POS, UNIVERSE_CARDS, UNIVERSE_ROWS, Screen,
                                           Vision, profile_for, selected_universe)

# Screens passed with one action on the way to a new run: (controls method, log message).
_MENU_ACTIONS: dict[Screen, tuple[str, str]] = {
    Screen.WARNING: ("confirm", ""),
    Screen.TITLE: ("title", ""),
    Screen.MAIN_MENU: ("main_menu_start", "Main menu: starting a new run."),
    Screen.CHARACTER_SELECT: ("confirm", "Character select: keeping last character."),
    Screen.MISSION_SELECT: ("confirm", "Mission select: starting last mission."),
    Screen.GAME_OVER: ("confirm", "Game over: continuing."),
    # Opened from the main menu (e.g. by the player): leave with Back (B / Esc),
    # never anything else there (Y would refund every enhancement).
    Screen.ENHANCEMENTS_MENU: ("back", "Enhancements (opened from the menu): going back."),
    Screen.OBJECTIVES_MENU: ("back", "Objectives (opened from the menu): going back."),
    Screen.CREDITS: ("back", "Credits: going back."),
    Screen.OBJECTIVES: ("confirm", "Completed objectives: continuing."),
    Screen.RECAP: ("confirm", "Recap: continuing."),
}

STOP_HOTKEY_VK = 0x77  # F8
_user32 = ctypes.WinDLL("user32")

Log = Callable[[str], None]
Status = Callable[[dict], None]


class Bot:
    def __init__(self, log: Log = print, status: Status = lambda s: None,
                 debug_dir: Path = Path("screenshots"),
                 settings: Settings | None = None, overlay_every: float = 0.0,
                 source: str = "script", telemetry: Path | None = None,
                 record_every: float = 0.0) -> None:
        # Tuning aids: per-frame CSV of what the bot saw/did during runs, and raw
        # frames saved every `record_every` seconds to <debug_dir>/frames/.
        self.telemetry = telemetry
        self.record_every = record_every
        # Spend all affordable coins at the next shop visit only, whatever the
        # 'buy enhancements' setting says; switches itself off afterwards.
        self.buy_once = False
        # Game options (settings.game_options) are checked once per bot start.
        self.options_checked = False
        # What the bot sees and intends this frame (for the overlay); None outside runs.
        self.view: dict | None = None
        self.character = ""  # last character seen highlighted at character select
        self.mission = ""    # last mission seen highlighted at mission select
        # Who started this bot; shown by the control window ("control window"
        # for its own runs, anything else is displayed as a test/script run).
        self.source = source
        # Save an annotated frame every N seconds during runs (0 = off); for tuning.
        self.overlay_every = overlay_every
        # Read on every frame, so toggles take effect while the bot is running.
        self.settings = settings or Settings()
        # Every log line also goes to the shared run-state log, so the control
        # window can show it when this bot runs in another process.
        self._log = lambda m: (log(m), runstate.append_log(f"{time.strftime('%H:%M:%S')}  {m}"))
        self._status = status
        self._debug_dir = debug_dir
        self._stop = threading.Event()
        self._pause = threading.Event()  # set: hold still, game paused, inputs released
        self._thread: threading.Thread | None = None
        self._controller: Controller | None = None  # kept between runs (see Controller)
        self.controls: KeyboardMouse | Controller = KeyboardMouse(log)

    # ---- lifecycle -------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._pause.clear()
        self.options_checked = False
        self._thread = threading.Thread(target=self._run, name="bot", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def pause(self) -> None:
        """Hold still: pause the game (in a run) and hand the inputs back to the player."""
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def _select_controls(self) -> None:
        if self.settings.background_mode:
            if self._controller is None:
                self._controller = Controller(self._log)
            self.controls = self._controller
        else:
            self.controls = KeyboardMouse(self._log)
        self.controls.open()
        self._log(f"Input: {self.controls.name}"
                  + ("" if self.controls.needs_focus else " (works while the game is unfocused)"))

    # ---- debug output ----------------------------------------------------------
    def _save_debug(self, img, name: str) -> None:
        self._debug_dir.mkdir(exist_ok=True)
        path = self._debug_dir / f"{name}_{time.strftime('%Y%m%d-%H%M%S')}.png"
        cv2.imwrite(str(path), img)
        self._log(f"Saved screenshot {path}")

    def _save_overlay(self, img, objs, decision, hp) -> None:
        """Annotated frame: what the bot detected and which way it decided to go."""
        vis = img.copy()
        for ex, ey, area in objs.enemies:
            r = max(8, int(area ** 0.5 / 2))
            cv2.rectangle(vis, (ex - r, ey - r), (ex + r, ey + r), (255, 0, 255), 2)
        for gx, gy in objs.xp:
            cv2.circle(vis, (gx, gy), 6, (255, 255, 0), 2)
        for ex, ey, size in objs.elites:
            cv2.circle(vis, (ex, ey), int(60 * size), (0, 0, 255), 4)
        for cx, cy in objs.chests:
            cv2.rectangle(vis, (cx - 35, cy - 30), (cx + 35, cy + 30), (0, 255, 0), 3)
        for x0, y0, x1, y1 in objs.followers:
            cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 255, 255), 3)
        if decision.target:
            cv2.circle(vis, decision.target, 16, (0, 255, 0), 3)
        px, py = PLAYER_POS
        dx, dy = DIRECTIONS[decision.direction]
        cv2.arrowedLine(vis, (px, py), (int(px + dx * 120), int(py + dy * 120)),
                        (0, 255, 255), 4, tipLength=0.3)
        hp_s = "?" if hp is None else f"{hp:.0%}"
        cv2.putText(vis, f"{decision.direction} hp={hp_s} foes={len(objs.enemies)} "
                    f"xp={len(objs.xp)}", (120, 1060), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    (255, 255, 255), 2)
        folder = self._debug_dir / "overlay"
        folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(folder / f"ov_{time.strftime('%H%M%S')}.jpg"), vis,
                    [cv2.IMWRITE_JPEG_QUALITY, 80])

    def _save_blackbox(self, frames, record) -> None:
        """The last seconds before a game over: frames + status + run summary."""
        if not frames:
            return
        folder = self._debug_dir / "blackbox" / time.strftime("%Y%m%d-%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        statuses = []
        for i, (t, jpg, st) in enumerate(frames):
            (folder / f"frame_{i:02d}.jpg").write_bytes(jpg)
            statuses.append({"t": round(t, 2), **st})
        from dataclasses import asdict
        (folder / "info.json").write_text(json.dumps(
            {"run": asdict(record), "frames": statuses}, indent=1), encoding="utf-8")
        self._log(f"Saved the last {len(frames) / 2:.0f} s before game over to {folder}")
        frames.clear()

    def _save_levelup(self, img) -> None:
        """Keep level-up screens (small JPEGs) to verify and improve the card reader."""
        folder = self._debug_dir / "levelups"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"levelup_{time.strftime('%Y%m%d-%H%M%S')}.jpg"
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 85])

    def _pause_if_in_run(self) -> None:
        """Leave a running game paused, so the character does not die unattended."""
        hwnd = window.find_window()
        if hwnd is None:
            return
        if self.controls.needs_focus and not window.is_foreground(hwnd):
            window.focus(hwnd)  # clicking Stop in the UI moves focus away from the game
            time.sleep(0.3)
            if not window.is_foreground(hwnd):
                return
        capturer = Capturer()
        try:
            img = capturer.grab(hwnd)
        except CaptureError:
            return
        finally:
            capturer.close()
        if Vision().screen(img)[0] == Screen.IN_RUN:
            self.controls.pause()
            self._log("Paused the game.")

    # ---- main loop -------------------------------------------------------------
    def _run(self) -> None:
        try:
            self._loop()
        except Exception as exc:  # surface errors in the UI instead of dying silently
            self._log(f"ERROR: {exc!r}")
            raise
        finally:
            learning.restore_defaults()
            try:
                self.controls.release()
                self._pause_if_in_run()
            finally:
                self.controls.close()
                runstate.clear()
                rec = getattr(self, "_record", None)
                if rec is not None and rec.end == "running":
                    rec.end = "stopped"
                    RunHistory().save(rec)
                self._status({"state": "stopped"})
                self._log("Bot stopped.")

    def _loop(self) -> None:
        other = runstate.current()
        if other and other["pid"] != os.getpid():
            self._log(f"Another bot is already running ({other['source']}, PID "
                      f"{other['pid']}); not starting a second one.")
            return
        started_wall = time.time()
        runstate.heartbeat(self.source, started_wall, "starting")
        self._log("Bot started. Press F8 or Stop to halt.")
        if window.find_window() is None:
            self._log("Game window not found. Start the game first.")
            return
        self._select_controls()
        ctl = self.controls
        ctl_needs_focus = ctl.needs_focus
        vision = Vision()
        steering = Steering()
        capturer = Capturer()

        last_screen: Screen | None = None
        last_action = 0.0
        last_report = 0.0
        unknown_since: float | None = None
        unknown_saved = False
        was_foreground = True
        frames, fps_t0, fps = 0, time.monotonic(), 0.0
        run_started: float | None = None
        told_waiting: set[Screen] = set()
        screen_since = 0.0
        last_overlay = 0.0
        last_levelup: levelup.LevelUp | None = None
        last_beat = 0.0
        last_front = _user32.GetForegroundWindow()  # to notice the game coming to the front
        last_record = 0.0
        last_status: dict = {}
        risk_level = 0.0
        mood = risk.IDLE
        risk_meter = risk.RiskMeter()
        history = RunHistory()
        self._record: RunRecord | None = None   # summary of the current/last run
        last_frame_t = time.monotonic()
        camera_v = (0.0, 0.0)      # px/s the view scrolls (= player movement)
        last_run_frame = 0.0
        last_saved = 0.0
        hit_counter = risk.HitCounter()
        last_resize = 0.0
        last_chest = -100.0
        learner: learning.Learner | None = None
        seen_menu = False          # a run started after a menu counts as "fresh"
        blackbox: collections.deque = collections.deque(maxlen=24)  # ~12 s at 2 fps
        last_box = 0.0
        tel = None
        tel_path = self.telemetry
        if tel_path is None and self.settings.record_test_data:
            tel_path = (self._debug_dir / "telemetry"
                        / f"session_{time.strftime('%Y%m%d-%H%M%S')}.csv")
            tel_path.parent.mkdir(parents=True, exist_ok=True)
            self._log(f"Recording test data to {tel_path}")
        if tel_path is not None:
            new = not tel_path.exists()
            tel = open(tel_path, "a", encoding="utf-8", buffering=1)  # line-buffered
            if new:
                tel.write("t,hp,nearest,enemies,xp,direction,moved_x,moved_y,target_dist,"
                          "blocked,encircle,elites,nearest_elite,chest\n")
        beat_state = "starting"
        holding = False  # paused from the control window
        shop_done = False          # finished buying for this shop visit
        shop_bought = 0
        shop_skip: set[str] = set()  # buying these had no effect
        shop_pending: tuple[str, object, float] | None = None  # name, ranks before, time

        while not self._stop.is_set():
            if time.monotonic() - last_beat > 0.5:
                runstate.heartbeat(self.source, started_wall, beat_state, last_status)
                last_beat = time.monotonic()
                # Nothing of ours should bring the game to the front in background
                # mode; log it when it happens, with what was in front before.
                front = _user32.GetForegroundWindow()
                game = window.find_window()
                if front != last_front and game and front == game and not ctl_needs_focus:
                    title = window._title(last_front) if last_front else "nothing"
                    self._log(f"NOTE: the game window came to the front (before: "
                              f"{title[:40]!r}, screen: {beat_state}).")
                last_front = front
                if runstate.stop_requested():
                    self._log("Stop requested from the control window.")
                    break
            if _user32.GetAsyncKeyState(STOP_HOTKEY_VK) & 0x8000:
                self._log("F8 pressed.")
                break

            hwnd = window.find_window()
            if hwnd is None:
                self._log("Game window disappeared.")
                break
            if self._pause.is_set():
                if not holding:
                    ctl.release()
                    try:
                        in_run = vision.screen(capturer.grab(hwnd))[0] == Screen.IN_RUN
                    except CaptureError:
                        in_run = False
                    if in_run:
                        ctl.pause()  # the game's own pause menu: nothing happens meanwhile
                        time.sleep(0.3)
                    ctl.close()  # remove the focus hook: the player's inputs work normally
                    self._log("Paused" + (" (game paused)" if in_run else "")
                              + "; press Resume to continue.")
                    holding, beat_state = True, "paused"
                    self._status({"state": "paused"})
                time.sleep(0.2)
                continue
            if holding:
                ctl.open()
                holding = False
                last_action = time.monotonic()
                self._log("Resumed.")
            if ctl.needs_focus and not window.is_foreground(hwnd):
                # Keyboard/mouse input would go to another application: wait.
                if was_foreground:
                    ctl.release()
                    self._log("Game not in foreground; waiting (click the game to resume).")
                    self._status({"state": "waiting for focus"})
                was_foreground = False
                time.sleep(0.2)
                continue
            if not was_foreground:
                self._log("Game focused again; resuming.")
                was_foreground = True

            try:
                img = capturer.grab(hwnd)
                captured_at = time.monotonic()
            except CaptureError as exc:
                ctl.release()
                self._status({"state": "cannot see game"})
                self._log(f"Capture failed ({exc}); retrying.")
                time.sleep(1.0)
                continue
            if window.render_shrunk(img) and time.monotonic() - last_resize > 10.0:
                self._log("The game draws smaller than its window (after the monitor slept?); "
                          "resizing it by 1 px and back.")
                window.refresh_size(hwnd)
                last_resize = time.monotonic()
                continue
            screen, _ = vision.screen(img)
            now = time.monotonic()

            frames += 1
            if now - fps_t0 >= 1.0:
                fps, frames, fps_t0 = frames / (now - fps_t0), 0, now

            if screen != last_screen:
                self._log(f"Screen: {screen.value}")
                told_waiting.clear()
                screen_since = now
                shop_done, shop_bought, shop_pending = False, 0, None
                shop_skip.clear()
                if screen == Screen.IN_RUN and run_started is None:
                    run_started = now
                    steering.reset()  # new run: forget remembered walls etc.
                    vision.reset_tracks()
                    vision.followers_expected = 0
                    risk_meter.reset()
                    vision.profile = profile_for(self.mission or s.mission)
                    steering.corridor = vision.profile.corridor
                    self._log(f"Vision: colour profile {vision.profile.name}.")
                    self._record = RunRecord(source=self.source, fresh=seen_menu,
                                             character=self.character,
                                             mission=self.mission)
                    seen_menu = False
                    blackbox.clear()
                    if self.settings.learning_mode:
                        path = learning.learning_file(self.character, self.mission)
                        if learner is None or learner.path != path:
                            learner = learning.Learner(path)
                        config = learner.choose()
                        learner.apply(config)
                        self._record.config = config
                        self._log("Learning mode: this run uses " + ", ".join(
                            f"{k.lower()}={v:g}" for k, v in config.items()))
                    else:
                        learning.restore_defaults()  # hand-tuned values
                    history.save(self._record)
                    hit_counter = risk.HitCounter()
                if screen in (Screen.MAIN_MENU, Screen.CHARACTER_SELECT,
                              Screen.MISSION_SELECT):
                    seen_menu = True
                rec = self._record
                if rec is not None and rec.end == "running":
                    if screen == Screen.LEVEL_UP:
                        rec.level_ups += 1
                    elif screen == Screen.WARGEAR and now - last_chest > 6.0:
                        rec.chests += 1  # one chest shows several dialog stages
                    elif screen == Screen.GAME_OVER:
                        rec.end = "game over"
                        history.save(rec)
                        self._save_blackbox(blackbox, rec)
                        # The learner was chosen for this run's character and map.
                        if learner is not None and rec.config and rec.fresh:
                            value = learning.reward(rec.play_seconds, rec.level, rec.chests)
                            learner.update(rec.config, value,
                                           {"play": rec.play_seconds, "level": rec.level,
                                            "chests": rec.chests,
                                            "character": rec.character or None,
                                            "mission": rec.mission or None})
                            self._log(f"Learning mode: run reward {value:.1f} "
                                      f"({len(learner.history)} runs learned for "
                                      f"{rec.character or 'unknown'} on "
                                      f"{rec.mission or 'unknown'}).")
                        elif learner is not None and rec.config:
                            self._log("Learning mode: run was resumed mid-way, "
                                      "not used for learning.")
                    if screen == Screen.WARGEAR:
                        last_chest = now
                if screen in (Screen.MAIN_MENU, Screen.MISSION_SELECT):
                    run_started = None
                last_screen = screen
                unknown_since = now if screen == Screen.UNKNOWN else None
                unknown_saved = False

            # Situation assessment for the UI: smoothed risk while in a run.
            if screen in (Screen.GAME_OVER, Screen.RECAP, Screen.OBJECTIVES):
                mood, risk_level = risk.GAME_OVER, 1.0
            elif screen in (Screen.MAIN_MENU, Screen.CHARACTER_SELECT, Screen.MISSION_SELECT,
                            Screen.UNIVERSE, Screen.TITLE, Screen.WARNING,
                            Screen.ENHANCEMENTS, Screen.LOADING):
                mood, risk_level = risk.IDLE, 0.0
            status = {"state": screen.value, "fps": round(fps, 1)}
            rec = self._record
            character = (rec.character if rec is not None and rec.end == "running"
                         else self.character)
            mission = rec.mission if rec is not None and rec.end == "running" else self.mission
            status["playing"] = (f"{character or 'unknown character'} on "
                                 f"{mission or 'an unknown map'}")
            beat_state = screen.value
            menu_ready = now - last_action > 1.5
            s = self.settings

            def wait_for_user(reason: str) -> None:
                if screen not in told_waiting:
                    self._log(f"{screen.value}: {reason}; leaving this screen to you.")
                    told_waiting.add(screen)

            if screen != Screen.IN_RUN:
                self.view = None
            if ctl.moving and (screen != Screen.IN_RUN or not s.move):
                ctl.release()

            if screen == Screen.IN_RUN and not s.move:
                status["direction"] = "off"
            elif screen == Screen.IN_RUN:
                objs = vision.objects(img)
                steering.observe_motion(img, now)
                shift, dt = steering.last_shift, captured_at - last_run_frame
                if shift is not None and 0.0 < dt < 0.5 and math.hypot(*shift) < 80:
                    camera_v = (0.5 * camera_v[0] + 0.5 * shift[0] / dt,
                                0.5 * camera_v[1] + 0.5 * shift[1] / dt)
                last_run_frame = captured_at
                hp = vision.health(img)
                decision = steering.decide(objs, now, hp)
                ctl.move(decision.direction)
                risk_level = risk_meter.update(now, objs, decision.encirclement, hp)
                mood = risk.mood(risk_level)
                px_, py_ = PLAYER_POS
                self.view = {  # replaced as a whole: safe to read from the UI thread
                    "enemies": [(x, y) for x, y, _ in objs.enemies
                                if (x - px_) ** 2 + (y - py_) ** 2 < 320 ** 2],
                    "elites": list(objs.elites), "chests": list(objs.chests),
                    "elite_speed": list(zip([(x, y) for x, y, _ in objs.elites],
                                             steering.elite_approach)),
                    "xp_target": decision.target, "chest": decision.chest,
                    "engage": decision.engage, "ring": decision.ring,
                    "direction": decision.direction, "plan": decision.plan,
                    "risk": risk_level, "mood_label": mood[1],
                    "encircle": decision.encirclement,
                    "route": steering.route,
                    "walls": objs.wall_outlines(),
                    "followers": list(objs.followers),
                    # Learned corridor edges, as screen y (world y relative to the player).
                    "edges": [e - steering.world[1] + PLAYER_POS[1] for e in steering.edges.values()],
                    # For drawing between frames: when it was seen, how the view moves.
                    "captured_at": captured_at, "camera_v": camera_v,
                }
                if (s.learning_mode or s.record_test_data) and now - last_box > 0.5:
                    # Full resolution: elite health bars and outlines blur at half size.
                    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok:
                        blackbox.append((time.time(), jpg.tobytes(), dict(status)))
                    last_box = now
                rec = self._record
                if rec is not None and rec.end == "running":
                    rec.observe(min(0.5, now - last_frame_t), hp, risk_level)
                    if hit_counter.update(now, hp):
                        rec.hits += 1
                    if now - last_saved > 10.0:
                        history.save(rec)
                        last_saved = now
                status.update(direction=decision.direction, enemies=len(objs.enemies),
                              xp=len(objs.xp), health=None if hp is None else round(hp * 100))
                if now - last_report > 3.0:
                    near = ("-" if decision.nearest_enemy == float("inf")
                            else f"{decision.nearest_enemy:.0f}")
                    hp_s = "?" if hp is None else f"{hp:.0%}"
                    blocked = ",".join(steering.blocked(now))
                    self._log(f"{decision.direction:<10} foes {len(objs.enemies):<3} "
                              f"xp {len(objs.xp):<3} near {near:<4} hp {hp_s} "
                              f"surr {decision.encirclement:.0%}"
                              + (f"  ELITE x{len(objs.elites)}" if objs.elites else "")
                              + ("  BOSS" if any(e[2] >= 1.8 for e in objs.elites) else "")
                              + (f"  [{decision.plan}]" if decision.plan else "")
                              + (f"  wall: {blocked}" if blocked else ""))
                    last_report = now
                if tel is not None:
                    sh = steering.last_shift or (0.0, 0.0)
                    td = ("" if decision.target is None else
                          f"{((decision.target[0] - PLAYER_POS[0]) ** 2 + (decision.target[1] - PLAYER_POS[1]) ** 2) ** 0.5:.0f}")
                    near = "" if decision.nearest_enemy == float("inf") else f"{decision.nearest_enemy:.0f}"
                    elite = min((((x - PLAYER_POS[0]) ** 2 + (y - PLAYER_POS[1]) ** 2) ** 0.5
                                 for x, y, _ in objs.elites), default=None)
                    tel.write(f"{time.time():.2f},{'' if hp is None else f'{hp:.3f}'},{near},"
                              f"{len(objs.enemies)},{len(objs.xp)},{decision.direction},"
                              f"{sh[0]:.1f},{sh[1]:.1f},{td},"
                              f"{'|'.join(steering.blocked(now))},{decision.encirclement:.2f},"
                              f"{len(objs.elites)},{'' if elite is None else f'{elite:.0f}'},"
                              f"{'' if decision.chest is None else 1}\n")
                record_every = self.record_every or (30.0 if s.record_test_data else 0.0)
                if record_every and now - last_record > record_every:
                    folder = self._debug_dir / "frames"
                    folder.mkdir(parents=True, exist_ok=True)
                    cv2.imwrite(str(folder / f"f_{time.strftime('%H%M%S')}.jpg"), img,
                                [cv2.IMWRITE_JPEG_QUALITY, 85])
                    last_record = now
                every = self.overlay_every or (5.0 if s.debug_overlays else 0.0)
                if every and now - last_overlay > every:
                    self._save_overlay(img, objs, decision, hp)
                    last_overlay = now
            elif screen == Screen.EQUIPMENT_LIST and menu_ready:
                self._log("'Full Equipment List' is open: closing it.")
                ctl.back()
                last_action = now
            elif screen == Screen.DISCONNECTED and menu_ready:
                self._log("'Player disconnected' dialog: closing it.")
                ctl.confirm()
                last_action = now
            elif screen == Screen.GAME_OVER and run_started is not None:
                survived = int(now - run_started)
                self._log(f"GAME OVER after ~{survived // 60}:{survived % 60:02d} of play.")
                run_started = None
            elif screen == Screen.LEVEL_UP:
                if not s.pick_level_ups:
                    wait_for_user(f"'{LABELS['pick_level_ups']}' is off")
                else:
                    # The cards fade and slide in, so only act once two frames
                    # >1 s into the screen read the same (or after 4 s regardless).
                    state = levelup.read(img, vision.universe or WH40K)
                    settled = (now - screen_since > 1.0 and state == last_levelup
                               and bool(state.cards))
                    last_levelup = state
                    # Controller navigation takes several small steps; clicks need
                    # time for the highlight-then-confirm sequence.
                    ready = now - last_action > (0.35 if not ctl.needs_focus else 1.5)
                    if (settled or now - screen_since > 4.0) and ready:
                        card = levelup.choose(state)
                        index = card.index if card else 0
                        if screen not in told_waiting:  # once per level-up screen
                            self._save_levelup(img)
                            offered = ", ".join(c.kind for c in state.cards) or "unreadable"
                            self._log(f"Level up: offered [{offered}], own {state.weapons} "
                                      f"weapons / {state.passives} passives; taking card "
                                      f"{index + 1}"
                                      + (f" ({card.kind})." if card else " (fallback)."))
                            told_waiting.add(screen)
                            if card is not None and card.follower:
                                vision.followers_expected += 1
                                self._log(f"Level up: this weapon brings a follower "
                                          f"({vision.followers_expected} expected now).")
                        ctl.select_card(index, levelup.highlighted(img, vision.universe or WH40K),
                                        levelup.CARD_CENTERS)
                        last_action = now
            elif screen == Screen.WARGEAR:
                if not s.open_chests:
                    wait_for_user(f"'{LABELS['open_chests']}' is off")
                elif menu_ready:
                    self._log("Wargear chest: confirming (Open / Accept).")
                    ctl.confirm()
                    last_action = now
            elif screen == Screen.PAUSED and menu_ready:
                self._log("Game is paused: resuming.")
                ctl.resume()
                last_action = now
            elif (screen == Screen.ENHANCEMENTS and (s.buy_enhancements or self.buy_once)
                    and not shop_done):
                if shop_pending is not None:
                    # Only count a purchase once the coin counter changed.
                    name, before, t_buy = shop_pending
                    changed = cv2.absdiff(enhance.coins_patch(img), before).mean() > 0.5
                    if changed:
                        shop_bought += 1
                        self._log(f"Enhancements: bought a rank of {name}.")
                        if self._record is not None:
                            self._record.purchases += 1
                            history.save(self._record)
                        shop_pending = None
                        last_action = now
                    elif now - t_buy > 2.0:
                        self._log(f"Enhancements: buying {name} had no visible effect; "
                                  "skipping it.")
                        self._save_debug(img, "shop_unconfirmed")
                        shop_skip.add(name)
                        shop_pending = None
                elif now - last_action > 0.4 and now - screen_since > 1.0:
                    shop = enhance.read(img)
                    target = enhance.next_purchase(shop, shop_skip)
                    limit = (enhance.MAX_PURCHASES_BUY_ONCE if self.buy_once
                             else enhance.MAX_PURCHASES_PER_VISIT)
                    if target is None or shop_bought >= limit:
                        self._log(f"Enhancements: done shopping ({shop_bought} rank(s) bought).")
                        self._save_debug(img, "shop_done")
                        shop_done, self.buy_once = True, False
                    elif shop.selected != (target.row, target.col):
                        ctl.shop_select((target.row, target.col), shop.selected,
                                        enhance.center(target.row, target.col))
                        last_action = now
                    else:
                        before = enhance.coins_patch(img).copy()
                        ctl.buy_rank()
                        shop_pending = (target.name, before, now)
                        last_action = now
            elif screen == Screen.ENHANCEMENTS:
                if not s.auto_restart:
                    wait_for_user(f"'{LABELS['auto_restart']}' is off")
                elif menu_ready:
                    # Confirm = "Finish", then confirm the "End Recap" dialog. Never
                    # anything else here (on a controller, Y would refund everything).
                    self._log("Enhancements: finishing.")
                    ctl.confirm()
                    last_action = now
            elif (screen == Screen.MAIN_MENU and s.game_options and not self.options_checked
                    and isinstance(ctl, Controller)):
                # Once per bot start: the game's options that keep the picture clean.
                # The menu ignores input while it animates in: wait (doing nothing,
                # not starting a run) until it settled.
                if menu_ready and now - screen_since > 1.5:
                    self.options_checked = True
                    self._log("Main menu: checking the game options.")
                    ok = game_options.apply(
                        ctl._tap, lambda: capturer.grab(hwnd), self._log,
                        lambda im: vision.screen(im)[0] == Screen.MAIN_MENU)
                    self._log("Game options: done." if ok else "Game options: not all set.")
                    if vision.screen(capturer.grab(hwnd))[0] not in (Screen.MAIN_MENU,
                                                                     Screen.UNIVERSE):
                        ctl._tap("B")  # e.g. a list that was open: Back once more
                    last_action = time.monotonic()
            elif screen == Screen.MAIN_MENU and s.auto_restart:
                if menu_ready:
                    if vision.universe and vision.universe != s.universe:
                        # The main menu's "Universe" button: Menu (controller) / Esc.
                        self._log(f"Main menu: switching to {s.universe}.")
                        ctl.pause()
                    else:
                        self._log("Main menu: starting a new run.")
                        ctl.main_menu_start()
                    last_action = now
            elif screen == Screen.UNIVERSE and s.auto_restart:
                # Never press Back here: on this screen it quits the game.
                if menu_ready and now - screen_since > 0.8:
                    chosen = selected_universe(img)
                    if chosen is not None and chosen != s.universe:
                        ctl.shop_select((UNIVERSE_ROWS[s.universe], 0),
                                        (UNIVERSE_ROWS[chosen], 0), UNIVERSE_CARDS[s.universe])
                    elif chosen is None:
                        wait_for_user("cannot tell which universe is selected")
                    else:
                        self._log(f"Universe select: starting {chosen}.")
                        ctl.universe_start()
                    last_action = now
            elif screen == Screen.CHARACTER_SELECT and s.auto_restart:
                if menu_ready and now - screen_since > 0.8:  # let the screen settle
                    universe = vision.universe or WH40K
                    slot = characters.highlighted(img)
                    self.character = characters.name_at(universe, slot) or ""
                    target = characters.SLOTS[universe].get(s.character)
                    if target is not None and slot is not None and slot != target:
                        ctl.shop_select(target, slot, characters.center(target))
                    else:
                        self._log("Character select: playing "
                                  f"{self.character or 'the selected character'}.")
                        ctl.confirm()
                    last_action = now
            elif screen == Screen.MISSION_SELECT and s.auto_restart:
                if menu_ready and now - screen_since > 0.8:  # let the screen settle
                    universe = vision.universe or WH40K
                    row = missions.highlighted(img, universe)
                    self.mission = missions.name_at(universe, row) or ""
                    target = missions.ROWS[universe].get(s.mission)
                    if target is not None and row is not None and row != target:
                        ctl.shop_select((target, 0), (row, 0), missions.center(target))
                        last_action = now
                    elif row is None or (target is None and not self.mission):
                        wait_for_user("cannot tell which mission is selected")
                    else:
                        self._log(f"Mission select: starting {self.mission}.")
                        ctl.confirm()
                        last_action = now
            elif screen in _MENU_ACTIONS:
                if not s.auto_restart:
                    wait_for_user(f"'{LABELS['auto_restart']}' is off")
                elif menu_ready:
                    method, message = _MENU_ACTIONS[screen]
                    if message:
                        self._log(message)
                    getattr(ctl, method)()
                    last_action = now
            elif screen == Screen.UNKNOWN:
                # Unknown screen: do nothing, keep evidence.
                if unknown_since and not unknown_saved and now - unknown_since > 2.0:
                    self._log("Unknown screen for 2s; not acting.")
                    self._save_debug(img, "unknown")
                    unknown_saved = True

            status.update(mood=mood[0], mood_label=mood[1], risk=round(risk_level * 100))
            last_frame_t = now
            if run_started is not None:
                status["run_time"] = int(now - run_started)
            self._status(status)
            last_status = status
            time.sleep(0.01)
