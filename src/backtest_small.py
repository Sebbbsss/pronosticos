"""Calibración de las competencias sin cuotas de referencia (ESPN, TheSportsDB, copas).

Walk-forward: cada STEP días se ajusta el modelo de goles solo con partidos anteriores y se predicen los siguientes.
Después se busca cuánto encoger las probabilidades hacia la frecuencia base de la liga (local/empate/visita y
más/menos de 2.5) según cuántos partidos tienen los equipos. Guarda config/small_calib.json.
"""
from __future__ import annotations

import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

import espn_soccer as E
import sportsdb as SDB
from common import CONFIG
from espn_model import _frame, base_markets, margins, split_margins
from football import fit_goals, goal_markets, score_matrix

DAYS, STEP = 400, 14
# Mercados de goles que se corrigen en la página (espn_model.calibrate), con su resultado real
GOALS = {"o0.5": lambda h, a: h + a > 0.5, "o1.5": lambda h, a: h + a > 1.5, "o2.5": lambda h, a: h + a > 2.5,
         "o3.5": lambda h, a: h + a > 3.5, "o4.5": lambda h, a: h + a > 4.5, "btts": lambda h, a: h > 0 and a > 0,
         "home_scores": lambda h, a: h > 0, "away_scores": lambda h, a: a > 0,
         "home_o15": lambda h, a: h > 1.5, "away_o15": lambda h, a: a > 1.5}
TEAM = ("home_scores", "away_scores", "home_o15", "away_o15")   # goles de un equipo: peso propio (a_team)
BUCKETS = [(0, 8), (8, 20), (20, 10 ** 6)]


def _sdb_frame(ids):
    rows = [r for x in ids for r in SDB.load(x) if r["done"] and r.get("hg") is not None]
    if not rows:
        return pd.DataFrame()
    d = pd.DataFrame(rows).drop_duplicates("id")
    d["dt"] = pd.to_datetime(d["date"], utc=True, format="ISO8601").dt.tz_localize(None)
    return d[["home", "away", "hg", "ag", "dt"]]


def groups():
    seen = set()
    for (_, _), slug in E.SLUGS.items():
        pool = tuple(E.pool_of(slug))
        if pool in seen:
            continue
        seen.add(pool)
        base = E.POOLS.get(next((k for k, m in E.POOLS.items() if slug in m), ""), [slug])
        yield "espn:" + slug, (lambda b=base: _frame(b)), (lambda p=pool: _frame(list(p)))
    for lid, (pais, nombre, sup) in SDB.TARGETS.items():
        yield f"sdb:{pais} {nombre}", (lambda l=lid: _sdb_frame([l])), (lambda l=lid, s=sup: _sdb_frame([l] + s))


def _collect_one(ix):
    out = []
    for name, tgt_f, hist_f in list(groups())[ix:ix + 1]:
        tgt = tgt_f()
        if tgt.empty:
            continue
        hist_all = hist_f()
        end = tgt["dt"].max()
        t0 = end - pd.Timedelta(days=DAYS)
        n0 = len(out)
        while t0 < end:
            t1 = t0 + pd.Timedelta(days=STEP)
            hist = hist_all[hist_all["dt"] < t0]
            chunk = tgt[(tgt["dt"] >= t0) & (tgt["dt"] < t1)]
            t0 = t1
            if len(hist) < 30 or chunk.empty:
                continue
            gf = fit_goals(hist, t1 - pd.Timedelta(days=STEP))
            res = np.sign(hist["hg"] - hist["ag"])
            base = [float((res == 1).mean()), float((res == 0).mean()), float((res == -1).mean()),
                    float(((hist["hg"] + hist["ag"]) > 2.5).mean())]
            bm = base_markets(hist)
            for _, r in chunk.iterrows():
                if r["home"] not in gf["idx"] or r["away"] not in gf["idx"]:
                    continue
                i, j = gf["idx"][r["home"]], gf["idx"][r["away"]]
                lh = math.exp(gf["mu"] + gf["home"] + gf["att"][i] + gf["def"][j])
                la = math.exp(gf["mu"] + gf["att"][j] + gf["def"][i])
                g = goal_markets(score_matrix(lh, la))
                y = 0 if r["hg"] > r["ag"] else 1 if r["hg"] == r["ag"] else 2
                out.append({"comp": name, "p1": g["1"], "pX": g["X"], "p2": g["2"], "po": g["o2.5"],
                            "b1": base[0], "bX": base[1], "b2": base[2], "bo": base[3], "y": y,
                            "over": int(r["hg"] + r["ag"] > 2.5),
                            **{f"m_{k}": g[k] for k in GOALS}, **{f"b_{k}": bm[k] for k in GOALS},
                            **{f"y_{k}": int(f(r["hg"], r["ag"])) for k, f in GOALS.items()},
                            **{f"m_d{k}": v for k, v in enumerate(margins(g["ah_home"], g["1"], g["2"]))},
                            **{f"b_d{k}": v for k, v in enumerate(margins(bm["ah"], bm["1"], bm["2"]))},
                            "d": int(np.clip(r["hg"] - r["ag"], -3, 3)) + 3,
                            "games": min(gf["games"].get(r["home"], 0), gf["games"].get(r["away"], 0))})
        print(f"{name:40} {len(out) - n0:5} predicciones", flush=True)
    return out


def collect():
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # un hilo por proceso: el paralelo va por competencia
    with ProcessPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as ex:
        return pd.DataFrame([r for rows in ex.map(_collect_one, range(len(list(groups())))) for r in rows])


def ll_margin(d, a, rows=False):
    """Diferencia de goles (7 casos), sin tocar el 1/X/2: solo mide el reparto de las victorias."""
    q = split_margins(d["p1"].to_numpy(), d["p2"].to_numpy(), d[[f"m_d{k}" for k in range(7)]].to_numpy(),
                      d[[f"b_d{k}" for k in range(7)]].to_numpy(), a)
    v = -np.log(np.clip(q[np.arange(len(d)), d["d"].to_numpy()], 1e-4, 1))
    return v if rows else float(v.mean())


def ll_1x2(d, a, rows=False):
    P = (1 - a) * d[["p1", "pX", "p2"]].to_numpy() + a * d[["b1", "bX", "b2"]].to_numpy()
    v = -np.log(np.clip(P[np.arange(len(d)), d["y"].to_numpy()], 1e-4, 1))
    return v if rows else float(v.mean())


def ll_ou(d, a, rows=False):
    p = (1 - a) * d["po"].to_numpy() + a * d["bo"].to_numpy()
    o = d["over"].to_numpy()
    v = -(o * np.log(np.clip(p, 1e-4, 1)) + (1 - o) * np.log(np.clip(1 - p, 1e-4, 1)))
    return v if rows else float(v.mean())


def ll_team(d, a, rows=False):
    """Media de los cuatro mercados de goles por equipo."""
    v = np.zeros(len(d))
    for k in TEAM:
        p = np.clip((1 - a) * d["m_" + k].to_numpy() + a * d["b_" + k].to_numpy(), 1e-4, 1 - 1e-4)
        v -= np.where(d["y_" + k].to_numpy() == 1, np.log(p), np.log(1 - p)) / len(TEAM)
    return v if rows else float(v.mean())


def fit(d):
    res = {"buckets": []}
    for lo, hi in BUCKETS:
        s = d[(d["games"] >= lo) & (d["games"] < hi)]
        if len(s) < 100:
            res["buckets"].append({"min": lo, "max": hi, "a_1x2": 0.3, "a_ou": 0.3, "a_team": 0.3, "n": len(s)})
            continue
        a1 = minimize_scalar(lambda a: ll_1x2(s, a), bounds=(0, 1), method="bounded").x
        a2 = minimize_scalar(lambda a: ll_ou(s, a), bounds=(0, 1), method="bounded").x
        a3 = minimize_scalar(lambda a: ll_team(s, a), bounds=(0, 1), method="bounded").x
        res["buckets"].append({"min": lo, "max": hi, "a_1x2": round(a1, 3), "a_ou": round(a2, 3),
                               "a_team": round(a3, 3), "n": len(s),
                               "ll_model": round(ll_1x2(s, 0), 4), "ll_cal": round(ll_1x2(s, a1), 4),
                               "ll_base": round(ll_1x2(s, 1), 4),
                               "ou_model": round(ll_ou(s, 0), 4), "ou_cal": round(ll_ou(s, a2), 4)})
    return res


def cv_gain(s, ll, key_n=5):
    """Mejora fuera de muestra (competencias no usadas en el ajuste): media e intervalo del 95%."""
    comps = np.array(sorted(s["comp"].unique()))
    np.random.default_rng(0).shuffle(comps)
    gains = []
    for k in range(key_n):
        t = s["comp"].isin(comps[k::key_n])
        tr, te = s[~t], s[t]
        if tr.empty or te.empty:
            continue
        a = minimize_scalar(lambda a: ll(tr, a), bounds=(0, 1), method="bounded").x
        gains += list(ll(te, 0, rows=True) - ll(te, a, rows=True))
    g = np.array(gains)
    se = g.std() / np.sqrt(len(g))
    return float(g.mean()), float(g.mean() - 1.96 * se)


def keep_useful(res, d):
    """La corrección solo se usa donde mejora con claridad fuera de muestra; si no, a = 0."""
    for b in res["buckets"]:
        s = d[(d["games"] >= b["min"]) & (d["games"] < b["max"])]
        if len(s) < 100:
            continue
        for key, ll in (("a_1x2", ll_1x2), ("a_ou", ll_ou), ("a_team", ll_team)):
            m, lo = cv_gain(s, ll)
            b[key + "_cv"] = [round(m, 5), round(lo, 5)]
            if lo <= 0:
                b[key] = 0.0
        b["ou_base"] = round(ll_ou(s, 1), 4)
    return res


def reliability(d, a_of):
    """Probabilidad prometida vs frecuencia real (todas las selecciones 1/X/2), antes y después de calibrar."""
    rows = []
    for cal in (False, True):
        P, Y = [], []
        for _, r in d.iterrows():
            a = a_of(r["games"]) if cal else 0
            for k, c in enumerate(("1", "X", "2")):
                P.append((1 - a) * r["p" + c] + a * r["b" + c]); Y.append(int(r["y"] == k))
        P, Y = np.array(P), np.array(Y)
        for lo in np.arange(0, 1, 0.1):
            m = (P >= lo) & (P < lo + 0.1)
            if m.sum() >= 30:
                rows.append((cal, f"{lo:.1f}-{lo + 0.1:.1f}", int(m.sum()), round(P[m].mean(), 3), round(Y[m].mean(), 3)))
    return rows


if __name__ == "__main__":
    f = CONFIG.parent / "data" / "backtest_small.csv"
    if "--cached" in sys.argv and f.exists():
        d = pd.read_csv(f)
    else:
        d = collect(); d.to_csv(f, index=False)
    # mitad para ajustar, mitad para comprobar (por competencia, para no mezclar)
    comps = sorted(d["comp"].unique())
    rng = np.random.default_rng(0); rng.shuffle(comps)
    A, B = d[d["comp"].isin(comps[::2])], d[d["comp"].isin(comps[1::2])]
    fa = fit(A)
    print("Ajuste en mitad A:", json.dumps(fa["buckets"], indent=1))
    for b in fa["buckets"]:
        s = B[(B["games"] >= b["min"]) & (B["games"] < b["max"])]
        if len(s):
            print(f"Mitad B {b['min']}-{b['max']}: modelo {ll_1x2(s, 0):.4f} → calibrado {ll_1x2(s, b['a_1x2']):.4f}  "
                  f"O/U {ll_ou(s, 0):.4f} → {ll_ou(s, b['a_ou']):.4f} (n={len(s)})")
    full = keep_useful(fit(d), d)
    a_of = lambda g: next(b["a_1x2"] for b in full["buckets"] if b["min"] <= g < b["max"])  # noqa: E731
    for row in reliability(d, a_of):
        print(row)
    a = minimize_scalar(lambda a: ll_margin(d, a), bounds=(0, 1), method="bounded").x
    m, lo = cv_gain(d, ll_margin)
    full["a_margin"], full["a_margin_cv"] = round(a, 3) if lo > 0 else 0.0, [round(m, 5), round(lo, 5)]
    full["n"] = len(d)
    (CONFIG / "small_calib.json").write_text(json.dumps(full, indent=1), encoding="utf-8")
    print(json.dumps(full, indent=1))
