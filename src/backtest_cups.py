"""¿Sumar las ligas locales mejora las copas? Log-loss 1X2 de partidos de copa / torneos continentales de los
últimos DAYS días, ajustando cada 3 semanas solo con datos anteriores, con y sin ligas de apoyo."""
from __future__ import annotations

import math
from datetime import timedelta

import pandas as pd

import espn_soccer as E
from espn_model import _frame
from football import fit_goals, goal_markets, score_matrix

DAYS, STEP = 120, 21


def run():
    groups = {}
    for name in list(E.SUPPORT):
        base = E.POOLS.get(name, [name])
        groups[name] = (base, E.pool_of(base[0], support=True))
    res = {"sin": [0.0, 0], "con": [0.0, 0]}
    for name, (base, full) in groups.items():
        target = _frame(base)
        if target.empty:
            continue
        end = target["dt"].max()
        test = target[target["dt"] > end - pd.Timedelta(days=DAYS)]
        if len(test) < 10:
            continue
        per = {}
        for key, slugs in (("sin", base), ("con", full)):
            hist_all = _frame(slugs)
            t0 = end - pd.Timedelta(days=DAYS)
            ll = n = 0
            while t0 < end:
                t1 = t0 + pd.Timedelta(days=STEP)
                hist = hist_all[hist_all["dt"] < t0]
                chunk = test[(test["dt"] >= t0) & (test["dt"] < t1)]
                t0 = t1
                if len(hist) < 30 or chunk.empty:
                    continue
                gf = fit_goals(hist, t0)
                for _, r in chunk.iterrows():
                    if r["home"] not in gf["idx"] or r["away"] not in gf["idx"]:
                        continue
                    i, j = gf["idx"][r["home"]], gf["idx"][r["away"]]
                    lh = math.exp(gf["mu"] + gf["home"] + gf["att"][i] + gf["def"][j])
                    la = math.exp(gf["mu"] + gf["att"][j] + gf["def"][i])
                    g = goal_markets(score_matrix(lh, la))
                    y = "1" if r["hg"] > r["ag"] else "X" if r["hg"] == r["ag"] else "2"
                    ll += -math.log(max(g[y], 1e-4)); n += 1
            per[key] = (ll, n)
        # comparar solo si ambos predijeron (el "con" suele predecir más partidos: equipos sin historial en la copa)
        if per["sin"][1] and per["con"][1]:
            print(f"{name:22} sin apoyo {per['sin'][0] / per['sin'][1]:.4f} (n={per['sin'][1]})   con apoyo {per['con'][0] / per['con'][1]:.4f} (n={per['con'][1]})")
            for k in res:
                res[k][0] += per[k][0]; res[k][1] += per[k][1]
    print(f"TOTAL sin {res['sin'][0] / res['sin'][1]:.4f} (n={res['sin'][1]})  con {res['con'][0] / res['con'][1]:.4f} (n={res['con'][1]})")


if __name__ == "__main__":
    run()
