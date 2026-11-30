"""A transparent, click-through window over the game showing what the bot sees
and intends: elites/bosses with the ring it keeps them in, chests, the XP and
engage targets, the chosen direction and a short plan ("get chest", ...).

The window is *owned* by the game window, so Windows keeps it directly above
the game and below every other window: it never covers other applications.
The bot captures the game window itself, so the overlay does not disturb what
the bot sees.
"""

from __future__ import annotations

import collections
import ctypes
import math
import time
import tkinter as tk

from warhammer_survivors_bot import window
from warhammer_survivors_bot.steering import DIRECTIONS
from warhammer_survivors_bot.vision import PLAYER_POS, REFERENCE_SIZE

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
_user32.GetWindow.restype = ctypes.c_void_p
_user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
_user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_uint]

GWL_EXSTYLE = -20
SW_SHOWNOACTIVATE = 4
GW_HWNDPREV = 3                  # the window directly above in the z-order
HWND_TOP = 0
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
GWLP_HWNDPARENT = -8
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020   # mouse clicks pass through
WS_EX_TOOLWINDOW = 0x00000080    # no taskbar button
WS_EX_NOACTIVATE = 0x08000000    # never takes focus

KEY = "#ff00fe"  # transparent colour (never drawn otherwise)
# Colours: bright and distinct on the brown/pink ground.
ROUTE = "#b8ff3c"
WALL, FOLLOWER = "#9a7cff", "#7cd7ff"
ELITE, RING, CHEST, XP, ENGAGE, ARROW, TEXT = (
    "#ff3030", "#ff9a3c", "#3cff6a", "#ffe23c", "#ff7ad9", "#40e0ff", "#ffffff")


class GameOverlay:
    def __init__(self, root: tk.Tk) -> None:
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        # Its own title: tools looking for the control window by title must not
        # find (and close) the overlay instead.
        self.top.title("Warhammer Survivors Bot overlay")
        self.top.configure(bg=KEY)
        self.top.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.top, bg=KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.top.withdraw()
        self._styled = False
        self._shown = False   # mapped once, then kept mapped (see hide())
        self._owner: int | None = None
        self._geometry = ""
        # Recent decisions, to show a calm arrow and label (display only).
        self._recent: collections.deque = collections.deque(maxlen=40)
        self._last_view_id = 0

    def _hwnd(self) -> int:
        self.top.update_idletasks()
        return int(self.top.wm_frame(), 16)

    def _attach(self, game: int) -> None:
        hwnd = self._hwnd()
        if not self._styled:
            ex = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT
                                      | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
            self._styled = True
        if self._owner != game:
            _user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, game)
            self._owner = game
        # Sit directly above the game in the z-order: whatever covers the game
        # (an editor, a browser) then covers the overlay too.
        above = _user32.GetWindow(game, GW_HWNDPREV)
        if above != hwnd:
            _user32.SetWindowPos(hwnd, above or HWND_TOP, 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def hide(self) -> None:
        """Only clear the drawing. Hiding and showing the window again would
        activate it, and activating a window owned by the game brings the game
        to the front (it "grabbed focus" after every level-up)."""
        if self._shown:
            self.canvas.delete("all")

    def show(self, view: dict | None) -> None:
        """Draw ``view`` (from Bot.view) over the game, or hide when there is none."""
        game = window.find_window() if view else None
        if not view or game is None or _user32.IsIconic(game):
            self.hide()
            return
        rect = window.client_rect(game)
        geometry = f"{rect.width}x{rect.height}+{rect.left}+{rect.top}"
        if geometry != self._geometry:
            self.top.geometry(geometry)
            self._geometry = geometry
        self._attach(game)  # styles (never activate) before the window is first shown
        if not self._shown:
            _user32.ShowWindow(self._hwnd(), SW_SHOWNOACTIVATE)
            self._shown = True
        if id(view) != self._last_view_id:  # a new frame from the bot
            self._last_view_id = id(view)
            self._recent.append((time.monotonic(), view.get("direction", "stay"),
                                 view.get("plan", "")))
        self._draw(view, rect.width / REFERENCE_SIZE[0], rect.height / REFERENCE_SIZE[1])

    def _smoothed(self) -> tuple[tuple[float, float], str]:
        """Average direction of the last 0.3 s and the most frequent plan of the
        last 0.6 s: the bot decides ~10x per second, which looks hectic."""
        now = time.monotonic()
        dirs = [DIRECTIONS.get(d, (0.0, 0.0)) for t, d, _ in self._recent if now - t < 0.3]
        dx = sum(d[0] for d in dirs) / len(dirs) if dirs else 0.0
        dy = sum(d[1] for d in dirs) / len(dirs) if dirs else 0.0
        plans = collections.Counter(p for t, _, p in self._recent if now - t < 0.6 and p)
        return (dx, dy), (plans.most_common(1)[0][0] if plans else "")

    def _draw(self, v: dict, sx: float, sy: float) -> None:
        c = self.canvas
        c.delete("all")
        # Objects were seen at captured_at; since then the view kept scrolling with
        # the player. Shift them by that, so boxes stay on what they mark.
        age = min(0.3, max(0.0, time.monotonic() - v.get("captured_at", time.monotonic())))
        cvx, cvy = v.get("camera_v", (0.0, 0.0))
        ox, oy = -cvx * age, -cvy * age
        P = lambda x, y: ((x + ox) * sx, (y + oy) * sy)  # noqa: E731  game px -> window px
        px, py = PLAYER_POS[0] * sx, PLAYER_POS[1] * sy  # the player stays centred

        for poly in v.get("walls", []):
            pts = [coord for x, y in poly for coord in P(x, y)]
            if len(pts) >= 6:
                c.create_polygon(*pts, outline=WALL, fill=WALL, stipple="gray12", width=2)
        for ey in v.get("edges", []):
            _, sy_ = P(0, ey)
            c.create_line(0, sy_, c.winfo_width(), sy_, fill=WALL, width=3, dash=(14, 8))
        for x0, y0, x1, y1 in v.get("followers", []):
            a, b = P(x0, y0)
            c2, d = P(x1, y1)
            c.create_rectangle(a, b, c2, d, outline=FOLLOWER, width=2, dash=(4, 4))
            c.create_text(a + 4, b - 10, text="follower", fill=FOLLOWER, anchor="w",
                          font=("Segoe UI", 9, "bold"))
        for x, y in v.get("enemies", []):
            ex, ey = P(x, y)
            c.create_oval(ex - 3, ey - 3, ex + 3, ey + 3, outline=ENGAGE, width=1)
        ring = v.get("ring")
        if ring:
            (rx, ry), dist = ring
            rx, ry = P(rx, ry)
            r = dist * sx
            c.create_oval(rx - r, ry - r, rx + r, ry + r, outline=RING, width=2, dash=(6, 6))
        for x, y, size in v.get("elites", []):
            ex, ey = P(x, y)
            r = 55 * size * sx
            c.create_oval(ex - r, ey - r, ex + r, ey + r, outline=ELITE, width=3)
            speed = ""
            for (ax, ay), approach in v.get("elite_speed", []):
                if (ax, ay) == (x, y) and approach > 60:
                    speed = f"  {approach:.0f} px/s"
            c.create_text(ex, ey - r - 12, text=("BOSS" if size >= 1.8 else "ELITE") + speed,
                          fill=ELITE, font=("Segoe UI", 11, "bold"))
        for x, y in v.get("chests", []):
            cx, cy = P(x, y)
            chosen = v.get("chest") == (x, y)
            c.create_rectangle(cx - 34, cy - 28, cx + 34, cy + 28, outline=CHEST,
                               width=4 if chosen else 2)
        target = v.get("xp_target")
        if target:
            tx, ty = P(*target)
            c.create_line(px, py, tx, ty, fill=XP, dash=(4, 6))
            c.create_oval(tx - 14, ty - 14, tx + 14, ty + 14, outline=XP, width=2)
        if v.get("chest"):
            cx, cy = P(*v["chest"])
            c.create_line(px, py, cx, cy, fill=CHEST, width=2, dash=(8, 4))
        engage = v.get("engage")
        if engage:
            ex, ey = P(*engage)
            c.create_oval(ex - 18, ey - 18, ex + 18, ey + 18, outline=ENGAGE, width=2)

        route = v.get("route")
        if route:
            a, clearance = route
            rx, ry = px + math.cos(a) * 330 * sx, py + math.sin(a) * 330 * sy
            c.create_line(px, py, rx, ry, fill=ROUTE, width=3, dash=(10, 6))
            c.create_text(rx, ry - 14, text=f"escape ({clearance:.0f} px)", fill=ROUTE,
                          font=("Segoe UI", 10, "bold"))
        (dx, dy), plan = self._smoothed()
        if math.hypot(dx, dy) > 0.25:
            c.create_line(px, py, px + dx * 110 * sx, py + dy * 110 * sy, fill=ARROW,
                          width=5, arrow="last", arrowshape=(18, 22, 8))
        else:
            c.create_oval(px - 10, py - 10, px + 10, py + 10, outline=ARROW, width=3)
        label = plan or v.get("plan") or ""
        _shadow_text(c, px, py + 75 * sy, label, ARROW, 14)
        risk = v.get("risk")
        if risk is not None:
            _shadow_text(c, 24, 130 * sy, f"{v.get('mood_label', '')}: risk {risk:.0%}"
                         + (f"   surrounded {v['encircle']:.0%}" if v.get("encircle") else ""),
                         TEXT, 12, anchor="w")


def _shadow_text(c: tk.Canvas, x: float, y: float, text: str, fill: str, size: int,
                 anchor: str = "center") -> None:
    """Text with a dark outline, readable on any ground."""
    font = ("Segoe UI", size, "bold")
    for ox, oy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2)):
        c.create_text(x + ox, y + oy, text=text, fill="#101010", font=font, anchor=anchor)
    c.create_text(x, y, text=text, fill=fill, font=font, anchor=anchor)


def visible_enemies(enemies, radius: float = 320.0) -> list[tuple[int, int]]:
    """Enemy blobs worth marking (the near ones; the screen has up to ~150)."""
    px, py = PLAYER_POS
    return [(x, y) for x, y, _ in enemies if math.hypot(x - px, y - py) < radius]
