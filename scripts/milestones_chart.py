"""Draw docs/milestones.svg: survival time of every finished run, the running
record, and numbered markers where milestones took effect.

Reads the local run history (runs.json, not in the repository) and writes a
self-contained SVG (no plotting library needed). Milestone numbers match the
table in docs/milestones.md; add new ones to MILESTONES below.

    python scripts/milestones_chart.py
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from warhammer_survivors_bot.runlog import RunHistory

OUT = Path("docs/milestones.svg")

# (number, first moment it was active, short label) - see docs/milestones.md
MILESTONES = [
    (1, "2026-11-27 20:29", "Risk-aware steering, run history"),
    (2, "2026-11-27 22:42", "Learning mode"),
    (3, "2026-11-29 19:05", "Elite avoidance, XP fix"),
    (4, "2026-11-29 19:25", "Enhancements bought, chest seeking"),
    (5, "2026-11-29 19:45", "Boss detection"),
    (6, "2026-11-29 21:16", "Strength active + maxed"),
    (7, "2026-11-29 21:40", "Gun no longer an enemy, elite ring"),
    (8, "2026-11-30 01:30", "Damage focus, escape routes"),
    (9, "2026-11-30 09:27", "Elite lunges, boss berth, faster vision"),
    (10, "2026-11-30 11:57", "Maxed enhancements, clean game options"),
    (11, "2026-11-30 16:00", "Age of Sigmar: Lorai on The Great Parch"),
]

# Reference palette (validated earlier for the control window's charts).
BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID, SURFACE = "#1f2328", "#59636e", "#d8dee4", "#ffffff"
W, H = 960, 420
LEFT, RIGHT, TOP, BOTTOM = 64, 24, 84, 48


def main() -> None:
    runs = [r for r in RunHistory().load() if r.end == "game over" and r.play_seconds > 30]
    runs.sort(key=lambda r: r.started)
    minutes = [r.play_seconds / 60 for r in runs]
    n = len(runs)
    y_max = max(20.0, (int(max(minutes, default=0) / 5) + 1) * 5)
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def x(i: float) -> float:  # run index (0-based) -> px
        return LEFT + (i + 0.5) / max(n, 1) * pw

    def y(m: float) -> float:
        return TOP + ph - m / y_max * ph

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
           f'width="{W}" height="{H}" font-family="Segoe UI, Helvetica, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>']
    # grid + y axis labels
    for m in range(0, int(y_max) + 1, 5):
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(m):.1f}" y2="{y(m):.1f}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text x="{LEFT - 8}" y="{y(m) + 4:.1f}" font-size="12" fill="{MUTED}" '
                   f'text-anchor="end">{m}</text>')
    out.append(f'<text x="16" y="{TOP + ph / 2:.1f}" font-size="12" fill="{MUTED}" '
               f'text-anchor="middle" transform="rotate(-90 16 {TOP + ph / 2:.1f})">'
               f'minutes survived</text>')
    # x axis: run numbers
    for i in range(0, n, 10):
        out.append(f'<text x="{x(i):.1f}" y="{H - BOTTOM + 18}" font-size="12" fill="{MUTED}" '
                   f'text-anchor="middle">{i + 1}</text>')
    out.append(f'<text x="{LEFT + pw / 2:.1f}" y="{H - 10}" font-size="12" fill="{MUTED}" '
               f'text-anchor="middle">run number</text>')

    # milestones: dashed line + numbered badge at the first run they affected
    starts = [r.started for r in runs]
    placed: list[tuple[float, int]] = []  # (x, row) of badges, to stagger close ones
    for number, when, _label in MILESTONES:
        t = dt.datetime.strptime(when, "%Y-%m-%d %H:%M").timestamp()
        idx = next((i for i, s in enumerate(starts) if s >= t - 60), None)
        if idx is None:
            continue
        xm = x(idx) - pw / max(n, 1) / 2
        row = 0
        while any(abs(xm - px) < 24 and r == row for px, r in placed):
            row += 1
        placed.append((xm, row))
        by = TOP - 18 - 24 * (row % 3)
        out.append(f'<line x1="{xm:.1f}" x2="{xm:.1f}" y1="{by + 10}" y2="{TOP + ph}" '
                   f'stroke="{MUTED}" stroke-width="1" stroke-dasharray="3 4"/>')
        out.append(f'<circle cx="{xm:.1f}" cy="{by}" r="10" fill="{SURFACE}" '
                   f'stroke="{MUTED}" stroke-width="1.5"/>')
        out.append(f'<text x="{xm:.1f}" y="{by + 4}" font-size="11" fill="{INK}" '
                   f'text-anchor="middle" font-weight="600">{number}</text>')

    # record: running maximum as a step line
    best, path = 0.0, []
    for i, m in enumerate(minutes):
        best = max(best, m)
        x0, x1 = x(i) - pw / n / 2, x(i) + pw / n / 2
        path.append(f"{'M' if i == 0 else 'L'}{x0:.1f},{y(best):.1f} L{x1:.1f},{y(best):.1f}")
    out.append(f'<path d="{" ".join(path)}" fill="none" stroke="{ORANGE}" stroke-width="2"/>')
    out.append(f'<text x="{x(n - 1) - 30:.1f}" y="{y(best) - 8:.1f}" font-size="12" '
               f'fill="{INK}" text-anchor="end">record {best:.1f} min</text>')

    # runs: dots with a surface ring so overlapping ones stay readable
    for i, m in enumerate(minutes):
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(m):.1f}" r="4" fill="{BLUE}" '
                   f'stroke="{SURFACE}" stroke-width="1.5"><title>run {i + 1}: '
                   f'{m:.1f} min, level {runs[i].level}</title></circle>')

    # legend (top left, inside the plot: no run reaches that high early on)
    lx, ly = LEFT + 16, TOP + 12
    out.append(f'<circle cx="{lx}" cy="{ly}" r="4" fill="{BLUE}"/>')
    out.append(f'<text x="{lx + 10}" y="{ly + 4}" font-size="12" fill="{INK}">one run</text>')
    out.append(f'<line x1="{lx + 80}" x2="{lx + 100}" y1="{ly}" y2="{ly}" stroke="{ORANGE}" '
               f'stroke-width="2"/>')
    out.append(f'<text x="{lx + 106}" y="{ly + 4}" font-size="12" fill="{INK}">record</text>')
    out.append(f'<circle cx="{lx + 170}" cy="{ly}" r="8" fill="{SURFACE}" stroke="{MUTED}"/>')
    out.append(f'<text x="{lx + 182}" y="{ly + 4}" font-size="12" fill="{INK}">milestone</text>')
    out.append("</svg>")
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{OUT}: {n} runs, record {best:.1f} min")


if __name__ == "__main__":
    main()
