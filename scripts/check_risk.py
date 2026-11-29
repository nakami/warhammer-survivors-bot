"""Replay recorded telemetry through the risk meter (risk.py) and check it.

For every mood it prints how often it was shown and how often the character
really was hit within the next 2 seconds. A good meter is "relaxed" most of
the time and its levels order the real danger.

    python scripts/check_risk.py [telemetry csv ...]   (default: all with elite data)
"""

from __future__ import annotations

import collections
import csv
import glob
import sys

import numpy as np

from warhammer_survivors_bot import risk
from warhammer_survivors_bot.vision import PLAYER_POS, Objects

HORIZON = 2.0


def replay(path: str):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    if not rows or "nearest_elite" not in rows[0]:
        return []
    t = np.array([float(r["t"]) for r in rows])
    hp = [float(r["hp"]) if r["hp"] else None for r in rows]
    hits, last = [], None
    for i, h in enumerate(hp):
        if h is not None:
            if last is not None and h < last - 0.005:
                hits.append(t[i])
            last = h
    hits = np.array(hits)
    meter, out = risk.RiskMeter(), []
    for i, r in enumerate(rows):
        if i and t[i] - t[i - 1] > 5:   # a new run (menus in between)
            meter.reset()
        px, py = PLAYER_POS
        elites = ([(px + float(r["nearest_elite"]), py, 1.0)] if r["nearest_elite"] else [])
        level = meter.update(t[i], Objects(elites=elites), float(r["encircle"]), hp[i])
        if i + 1 < len(rows) and t[i + 1] - t[i] > 1.0:
            continue  # a pause follows: no clean label
        out.append((level, bool(((hits > t[i]) & (hits <= t[i] + HORIZON)).any())))
    return out


def main() -> None:
    paths = sys.argv[1:] or sorted(glob.glob("screenshots/telemetry/session_*.csv"))
    data = [x for p in paths for x in replay(p)]
    if not data:
        sys.exit("no telemetry with the nearest_elite column")
    by_mood = collections.defaultdict(list)
    for level, hit in data:
        by_mood[risk.mood(level)[1]].append(hit)
    print(f"{len(data)} frames, hit within {HORIZON:g} s: "
          f"{sum(h for _, h in data) / len(data):.1%}")
    for _, _, label in risk.MOODS:
        hits = by_mood.get(label, [])
        if hits:
            print(f"  {label:9} shown {len(hits) / len(data):6.1%}   "
                  f"hit within {HORIZON:g} s: {sum(hits) / len(hits):6.1%}")


if __name__ == "__main__":
    main()
