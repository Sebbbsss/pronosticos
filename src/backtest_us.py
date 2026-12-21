"""Backtest walk-forward NFL/NHL/MLB: ajusta vida media y ridge con log-loss del ganador y error de la diferencia."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta

import numpy as np

import us_sports as U


def run(sport, grid):
    cfg0 = U.SPORTS[sport]
    games = [g for g in U.load(sport)["games"].values() if g["done"] and g.get("season_type") != 1]
    for g in games:
        g["_d"] = datetime.fromisoformat(g["date"].replace("Z", "+00:00")).date()
    games.sort(key=lambda g: g["_d"])
    start = games[0]["_d"] + timedelta(days=120)
    test = [g for g in games if g["_d"] >= start]
    steps = sorted({g["_d"] - timedelta(days=g["_d"].weekday()) for g in test})
    res = []
    for hl, rd in grid:
        cfg = {**cfg0, "half_life": hl, "ridge": rd}
        ll, err, base_ll, n = 0.0, 0.0, 0.0, 0
        for wk in steps:
            hist = [g for g in games if g["_d"] < wk]
            f = U.fit(hist, cfg, wk)
            if not f:
                continue
            for g in test:
                if not (wk <= g["_d"] < wk + timedelta(days=7)) or g["hs"] == g["as"]:
                    continue
                m = U.markets(cfg, f, {**g, "mkt": {}})
                if not m:
                    continue
                p = min(max(m["p_home"], 1e-3), 1 - 1e-3)
                y = 1 if g["hs"] > g["as"] else 0
                ll += -(y * np.log(p) + (1 - y) * np.log(1 - p))
                base_ll += -(y * np.log(0.55) + (1 - y) * np.log(0.45))
                err += abs(m["margin"] - (g["hs"] - g["as"]))
                n += 1
        res.append((ll / n, hl, rd, err / n, base_ll / n, n))
        print(f"{sport} vida media {hl:4} ridge {rd:5}: log-loss {ll/n:.4f} (local 55% fijo {base_ll/n:.4f})  error dif. {err/n:.2f}  n={n}")
    best = min(res)
    print(f"MEJOR {sport}: vida media {best[1]} ridge {best[2]} log-loss {best[0]:.4f}")
    return best


GRIDS = {"nfl": [(hl, rd) for hl in (90, 150, 300) for rd in (1.0, 3.0, 10.0)],
         "nhl": [(hl, rd) for hl in (60, 150, 365) for rd in (8.0, 30.0, 100.0)],
         "mlb": [(hl, rd) for hl in (60, 150, 365) for rd in (8.0, 30.0, 100.0)]}

if __name__ == "__main__":
    for s in sys.argv[1:] or GRIDS:
        run(s, GRIDS[s])
