"""Backtest NBA / NFL / NHL / MLB contra la cuota de cierre de DraftKings (sin margen), walk-forward semanal.

Para cada partido: modelo ajustado solo con partidos anteriores vs mercado. Se busca el peso del modelo que
minimiza el log-loss de la mezcla (ganador y total), y en MLB / NHL se compara con y sin titular.
Salida: config/sport_weights.json (lo usa run_all) y site/data/backtest_us.json (pestaña Rendimiento).
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import store
import us_sports as U
from common import CONFIG, DATA, SITE_DATA, devig, now_ec

WEIGHTS = [round(x * 0.05, 2) for x in range(21)]
BURN_DAYS = 45


def _ll(p, y):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return -math.log(p if y else 1 - p)


def _d(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")[:10]).date()


def predictions(sport: str) -> list[dict]:
    hist, _ = store.load(DATA / f"{sport}_hist")
    rows = [h | {"id": k, "_d": _d(h["date"])} for k, h in hist.items() if h.get("ml_h") and h.get("ml_a")]
    rows.sort(key=lambda r: r["_d"])
    if not rows:
        return []
    start = rows[0]["_d"] + timedelta(days=BURN_DAYS)
    weeks = sorted({r["_d"] - timedelta(days=r["_d"].weekday()) for r in rows if r["_d"] >= start})
    out = []
    if sport == "nba":
        import nba_model as N
        games = pd.read_csv(DATA / "nba" / "games.csv")
        prev = DATA / "nba" / "games_prev.csv"   # temporada anterior (src/nba_prev.py), solo para el backtest
        if prev.exists():
            games = pd.concat([pd.read_csv(prev), games]).drop_duplicates("event_id")
        games["date"] = games["date"].astype(str)
        games = N._b2b(games)
        played = set(zip(pd.concat([games["home"], games["away"]]), pd.concat([games["date"], games["date"]])))
    else:
        cfg = U.SPORTS[sport]
        allg = [g for g in U.load(sport)["games"].values() if g["done"] and g.get("season_type") != 1]
        for g in allg:
            g["_d"] = _d(g["date"])
        box = None
        if sport == "nhl":
            box, _ = store.load(DATA / "nhl_box")
            gmap = U.load("nhl")["games"]
    import starters
    for wk in weeks:
        cut = wk.isoformat()
        if sport == "nba":
            past = games[games["date"] < cut]
            if len(past) < 100:
                continue
            full = N.fit_team(past, "home_pts", "away_pts", wk)
            half = N.fit_team(past, "home_h1", "away_h1", wk)
        else:
            f = U.fit([g for g in allg if g["_d"] < wk], cfg, wk)
            if not f:
                continue
            R = None
            if sport == "mlb":
                R = starters.mlb_ratings(hist, cut)
            elif sport == "nhl" and box:
                R = starters.nhl_ratings(box, gmap, cut)
        for r in rows:
            if not (wk <= r["_d"] < wk + timedelta(days=7)) or r["hs"] == r["as"]:
                continue
            mk = {"total": r.get("total"), "home_line": r.get("spread")}
            g = {"home": r["home"], "away": r["away"], "mkt": mk, "neutral": False}
            if sport == "nba":
                yday = (r["_d"] - timedelta(days=1)).isoformat()
                tm = N.team_markets(full, half, g, (int((r["home"], yday) in played), int((r["away"], yday) in played)))
                if not tm:
                    continue
                m0 = m1 = tm
            else:
                m0 = U.markets(cfg, f, g)
                if not m0:
                    continue
                m1 = m0
                if R:
                    if sport == "mlb":
                        sp = r.get("sp") or {}
                        ida, idh = (sp.get(r["away"]) or {}).get("id"), (sp.get(r["home"]) or {}).get("id")
                    else:
                        gl = {}
                        for pid, name, team, grp, s in (box.get(r["id"]) or {}).get("p", []):
                            if grp == "G" and s.get("toi", 0) > gl.get(team, (None, 0))[1]:
                                gl[team] = (pid, s.get("toi", 0))
                        ida, idh = (gl.get(r["away"]) or (None,))[0], (gl.get(r["home"]) or (None,))[0]
                    fa, _ = starters.adjust(sport, R, r["away"], ida)
                    fh, _ = starters.adjust(sport, R, r["home"], idh)
                    m1 = U.markets(cfg, f, g, (fa, fh)) or m0
            pm, _ = devig([r["ml_h"], r["ml_a"]])
            row = {"sport": sport, "date": r["date"], "y": int(r["hs"] > r["as"]), "p0": m0["p_home"], "p1": m1["p_home"],
                   "pm": pm, "ml_h": r["ml_h"], "ml_a": r["ml_a"]}
            tot = r.get("total")
            if tot and r.get("ov") and r.get("un") and (r["hs"] + r["as"]) != tot and m1.get("p_over_mkt") is not None:
                row.update(ty=int(r["hs"] + r["as"] > tot), tp=m1["p_over_mkt"], tm=devig([r["ov"], r["un"]])[0])
            out.append(row)
    return out


def evaluate(rows: list[dict]) -> dict:
    n = len(rows)
    res = {"n": n}
    if not n:
        return res
    res["ll_model_base"] = sum(_ll(r["p0"], r["y"]) for r in rows) / n
    res["ll_model"] = sum(_ll(r["p1"], r["y"]) for r in rows) / n
    res["ll_market"] = sum(_ll(r["pm"], r["y"]) for r in rows) / n
    byw = {w: sum(_ll(w * r["p1"] + (1 - w) * r["pm"], r["y"]) for r in rows) / n for w in WEIGHTS}
    res["ll_by_weight"] = byw
    res["weight_ml"] = min(byw, key=byw.get)
    # apostar cuando la mezcla con el mejor peso da EV > 3% a la cuota de cierre (referencia, cuotas de cierre)
    w = res["weight_ml"]
    bets = pnl = 0.0
    for r in rows:
        p = w * r["p1"] + (1 - w) * r["pm"]
        for pp, o, win in ((p, r["ml_h"], r["y"] == 1), (1 - p, r["ml_a"], r["y"] == 0)):
            if pp * o - 1 > 0.03:
                bets += 1; pnl += (o - 1) if win else -1
    res["roi_close"] = {"bets": int(bets), "roi": round(pnl / bets, 4) if bets else None}
    t = [r for r in rows if "ty" in r]
    if t:
        res["n_tot"] = len(t)
        byt = {w: sum(_ll(w * r["tp"] + (1 - w) * r["tm"], r["ty"]) for r in t) / len(t) for w in WEIGHTS}
        res["ll_tot_model"], res["ll_tot_market"] = byt[1.0], byt[0.0]
        res["weight_total"] = min(byt, key=byt.get)
    return res


def main(sports=("nba", "nfl", "nhl", "mlb")):
    out, weights = {}, {}
    for sp in sports:
        rows = predictions(sp)
        ev = evaluate(rows)
        out[sp] = {k: v for k, v in ev.items() if k != "ll_by_weight"}
        if ev.get("n", 0) >= 150:
            weights[sp.upper()] = {"ml": ev["weight_ml"], "total": ev.get("weight_total", ev["weight_ml"])}
        f = lambda x: "—" if x is None else f"{x:.4f}"  # noqa: E731
        print(f"{sp.upper()}: n={ev.get('n')} log-loss modelo {f(ev.get('ll_model'))} (sin titular {f(ev.get('ll_model_base'))}) "
              f"mercado {f(ev.get('ll_market'))} -> peso modelo {ev.get('weight_ml')} | totales modelo {f(ev.get('ll_tot_model'))} "
              f"mercado {f(ev.get('ll_tot_market'))} peso {ev.get('weight_total')} | ROI {ev.get('roi_close')}")
    CONFIG.mkdir(exist_ok=True)
    (CONFIG / "sport_weights.json").write_text(json.dumps(weights, indent=1), encoding="utf-8")
    (SITE_DATA / "backtest_us.json").write_text(json.dumps({"updated": now_ec().isoformat(timespec="minutes"), "sports": out},
                                                           ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    import sys
    main(tuple(sys.argv[1:]) or ("nba", "nfl", "nhl", "mlb"))
