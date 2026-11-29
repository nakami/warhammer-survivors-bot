"""Fit the risk model (risk.py) to recorded telemetry.

Label: was the character hit (health dropped) within the next second?
Features: what the bot sees each frame (see risk.features). Prints the fitted
coefficients and compares the ranking quality (ROC AUC) of the old hand-made
formula and the fitted model on sessions held out from fitting.

    python scripts/fit_risk.py [telemetry csv ...]
"""

from __future__ import annotations

import csv
import glob
import math
import sys

import numpy as np

from warhammer_survivors_bot.risk import features

HORIZON = 1.0  # s


def load(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    if not rows or "nearest_elite" not in rows[0]:
        return np.empty((0, 0)), np.empty(0), np.empty(0)
    t = np.array([float(r["t"]) for r in rows])
    hp = np.array([float(r["hp"]) if r["hp"] else np.nan for r in rows])
    # A hit = health drop of more than half a percent between frames.
    hit_at = []
    last = np.nan
    for i, h in enumerate(hp):
        if not np.isnan(h):
            if not np.isnan(last) and h < last - 0.005:
                hit_at.append(t[i])
            last = h
    hit_at = np.array(hit_at)
    X, y, old = [], [], []
    for i, r in enumerate(rows):
        if i + 1 < len(rows) and t[i + 1] - t[i] > 1.0:
            continue  # a pause (level-up, chest) follows: no clean label
        nearest = float(r["nearest"]) if r["nearest"] else math.inf
        elite = float(r["nearest_elite"]) if r["nearest_elite"] else math.inf
        X.append(features(nearest, float(r["encircle"]), int(r["enemies"]), elite))
        y.append(bool(((hit_at > t[i]) & (hit_at <= t[i] + HORIZON)).any()))
        old.append(_old_formula(nearest, float(r["encircle"]), hp[i]))
    return np.array(X), np.array(y, float), np.array(old)


def _old_formula(nearest: float, encircle: float, hp: float) -> float:
    contact = min(1.0, max(0.0, (168.0 - nearest) / 88.0))
    hurt = 0.0 if np.isnan(hp) else min(1.0, max(0.0, (0.7 - hp) / 0.6))
    return 0.3 * contact + 0.3 * encircle + 0.25 * hurt + 0.25 * contact * encircle


def fit(X: np.ndarray, y: np.ndarray, l2: float = 1e-3) -> np.ndarray:
    """Logistic regression (Newton's method); returns [bias, weights...]."""
    A = np.hstack([np.ones((len(X), 1)), X])
    w = np.zeros(A.shape[1])
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-A @ w))
        grad = A.T @ (p - y) + l2 * w
        hess = (A * (p * (1 - p))[:, None]).T @ A + l2 * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def auc(score: np.ndarray, y: np.ndarray) -> float:
    order = np.argsort(score)
    ranks = np.empty(len(score))
    ranks[order] = np.arange(1, len(score) + 1)
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else math.nan


def main() -> None:
    paths = sys.argv[1:] or sorted(glob.glob("screenshots/telemetry/session_*.csv"))
    sessions = [d for d in (load(p) for p in paths) if len(d[1])]
    if len(sessions) < 2:
        sys.exit("need telemetry with the nearest_elite column from at least two sessions")
    test = sessions[-1:] if len(sessions) < 4 else sessions[-2:]
    train = sessions[: len(sessions) - len(test)]
    Xtr, ytr = np.vstack([s[0] for s in train]), np.concatenate([s[1] for s in train])
    Xte, yte = np.vstack([s[0] for s in test]), np.concatenate([s[1] for s in test])
    old = np.concatenate([s[2] for s in test])
    w = fit(Xtr, ytr)
    p = 1.0 / (1.0 + np.exp(-np.hstack([np.ones((len(Xte), 1)), Xte]) @ w))
    print(f"train {len(ytr)} frames ({ytr.mean():.1%} hit within {HORIZON:g} s), "
          f"test {len(yte)} frames ({yte.mean():.1%})")
    print(f"AUC on held-out sessions: old formula {auc(old, yte):.3f}, fitted {auc(p, yte):.3f}")
    print(f"mean predicted {p.mean():.1%} vs observed {yte.mean():.1%}")
    for lo, hi in [(0, .05), (.05, .1), (.1, .2), (.2, .4), (.4, 1.01)]:
        m = (p >= lo) & (p < hi)
        if m.any():
            print(f"  predicted {lo:.0%}-{hi:.0%}: {m.sum():6d} frames, observed {yte[m].mean():.1%}")
    w_all = fit(np.vstack([Xtr, Xte]), np.concatenate([ytr, yte]))
    print("COEFFICIENTS =", [round(float(v), 3) for v in w_all])


if __name__ == "__main__":
    main()
