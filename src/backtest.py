"""Backtest walk-forward del modelo de goles (fútbol).

Para cada liga y cada semana: se ajusta el modelo SOLO con partidos anteriores, se predice esa semana y se compara
con el resultado y con el mercado (Pinnacle sin margen). Mide:
  - log-loss y Brier del modelo, del mercado y de la mezcla con distintos pesos (calibra MODEL_WEIGHT por liga)
  - calibración (prob. predicha vs frecuencia real)
  - estrategia de value: ROI apostando con cuota promedio y con la mejor cuota, y CLV contra el cierre de Pinnacle
Salida: data/backtest/futbol.json y config/model_weights.json (pesos que usa run_all.py).
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import football as F
import net
from common import CONFIG, DATA, SITE_DATA, now_ec, write_json

OUT = DATA / "backtest"
SEASONS = ["2324", "2425", "2526", "2627"]
WEIGHTS = np.round(np.arange(0, 1.0001, 0.05), 2)
MIN_EV = 0.03
BURN_DAYS = 150
STAT_TEST = {"corners": 9.5, "cards": 4.5, "sot": 8.5}


def load(div: str) -> pd.DataFrame | None:
    if div in F.MAIN:
        parts = []
        for s in SEASONS:
            try:
                parts.append(F._csv(net.text(f"{F.FD}/mmz4281/{s}/{div}.csv")))
            except Exception:
                pass
        if not parts:
            return None
        df = pd.concat(parts, ignore_index=True).rename(columns={"HomeTeam": "home", "AwayTeam": "away",
                                                              "FTHG": "hg", "FTAG": "ag"})
        df["HCARDS"] = pd.to_numeric(df.get("HY"), errors="coerce") + pd.to_numeric(df.get("HR"), errors="coerce").fillna(0)
        df["ACARDS"] = pd.to_numeric(df.get("AY"), errors="coerce") + pd.to_numeric(df.get("AR"), errors="coerce").fillna(0)
        open_ = {"1": "PSH", "X": "PSD", "2": "PSA", "o": "P>2.5", "u": "P<2.5"}
        bet_avg = {"1": "AvgH", "X": "AvgD", "2": "AvgA", "o": "Avg>2.5", "u": "Avg<2.5"}
        bet_max = {"1": "MaxH", "X": "MaxD", "2": "MaxA", "o": "Max>2.5", "u": "Max<2.5"}
    else:
        df = F._csv(net.text(f"{F.FD}/new/{div}.csv")).rename(columns={"Home": "home", "Away": "away", "HG": "hg", "AG": "ag"})
        open_ = {"1": "PSCH", "X": "PSCD", "2": "PSCA"}   # sin apertura: se usa el cierre
        bet_avg = {"1": "AvgCH", "X": "AvgCD", "2": "AvgCA"}
        bet_max = {"1": "MaxCH", "X": "MaxCD", "2": "MaxCA"}
    close = {"1": "PSCH", "X": "PSCD", "2": "PSCA", "o": "PC>2.5", "u": "PC<2.5"}
    df = df.dropna(subset=["home", "away", "hg", "ag"]).copy()
    df["dt"] = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["dt"]).sort_values("dt")
    df = df[df["dt"] >= df["dt"].max() - pd.Timedelta(days=365 * 4)].reset_index(drop=True)
    for tag, cols in (("open", open_), ("close", close), ("avg", bet_avg), ("max", bet_max)):
        for k, c in cols.items():
            df[f"{tag}_{k}"] = pd.to_numeric(df[c], errors="coerce") if c in df else np.nan
    # sin Pinnacle: promedio del mercado
    fb = {"open": {"1": "AvgH", "X": "AvgD", "2": "AvgA", "o": "Avg>2.5", "u": "Avg<2.5"},
          "close": {"1": "AvgCH", "X": "AvgCD", "2": "AvgCA", "o": "AvgC>2.5", "u": "AvgC<2.5"}}
    if div not in F.MAIN:
        fb["open"] = fb["close"]
    for tag, cols in fb.items():
        for k, c in cols.items():
            if c in df:
                df[f"{tag}_{k}"] = df[f"{tag}_{k}"].fillna(pd.to_numeric(df[c], errors="coerce"))
    return df


def _devig(a):
    a = np.asarray(a, float)
    a = np.where(a > 1, a, np.nan)
    inv = 1 / a
    return inv / inv.sum(axis=-1, keepdims=True)


def run_league(div: str) -> dict | None:
    df = load(div)
    if df is None or len(df) < 300:
        return None
    start = df["dt"].min() + pd.Timedelta(days=BURN_DAYS)
    rows = []
    test = df[df["dt"] >= start]
    for wk, chunk in test.groupby(test["dt"].dt.to_period("W")):
        t0 = chunk["dt"].min()
        hist = df[(df["dt"] < t0) & (df["dt"] >= t0 - pd.Timedelta(days=730))]
        if len(hist) < 150:
            continue
        gf = F.fit_goals(hist, t0)
        cfits = {k: F.fit_counts(hist, F.MATCH_STATS[k][0], F.MATCH_STATS[k][1], t0) for k in STAT_TEST} \
            if div in F.MAIN else {}
        for _, r in chunk.iterrows():
            if r["home"] not in gf["idx"] or r["away"] not in gf["idx"]:
                continue
            if min(gf["games"][r["home"]], gf["games"][r["away"]]) < 6:
                continue
            i, j = gf["idx"][r["home"]], gf["idx"][r["away"]]
            lh = np.exp(gf["mu"] + gf["home"] + gf["att"][i] + gf["def"][j])
            la = np.exp(gf["mu"] + gf["att"][j] + gf["def"][i])
            gm = F.goal_markets(F.score_matrix(lh, la))
            hg, ag = int(r["hg"]), int(r["ag"])
            extra = {}
            for k, line in STAT_TEST.items():
                fit = cfits.get(k)
                hc, ac = F.MATCH_STATS[k][0], F.MATCH_STATS[k][1]
                if not fit or pd.isna(r.get(hc)) or pd.isna(r.get(ac)):
                    continue
                sm = F.stat_markets(fit, r["home"], r["away"], F.MATCH_STATS[k],
                                    r.get("Referee") if k == "cards" else None, fav=abs(gm["1"] - gm["2"]))
                if not sm:
                    continue
                base_m = fit["Lh"] + fit["La"]
                if k == "cards":
                    s0 = F.stat_markets(fit, r["home"], r["away"], F.MATCH_STATS[k], None, fav=abs(gm["1"] - gm["2"]))
                    extra["cards_mod_noref"] = s0["total_mean"]
                    extra["cards_disp_noref"] = s0["total_disp"]
                extra.update({f"{k}_act": float(r[hc] + r[ac]), f"{k}_mod": sm["total_mean"], f"{k}_base": base_m, f"{k}_disp": sm["total_disp"],
                              f"{k}_pmod": F.nb_over(sm["total_mean"], sm["total_disp"], line),
                              f"{k}_pbase": F.nb_over(base_m, sm["total_disp"], line)})
            rows.append({"dt": r["dt"], **extra, "res": 0 if hg > ag else 1 if hg == ag else 2, "over": int(hg + ag > 2.5),
                         "lh": float(lh), "la": float(la), "hg": hg, "ag": ag,
                         "m1": gm["1"], "mX": gm["X"], "m2": gm["2"], "mo": gm["o2.5"],
                         **{c: r[c] for c in r.index if c.startswith(("open_", "close_", "avg_", "max_"))}})
    if not rows:
        return None
    return {"div": div, "rows": pd.DataFrame(rows)}


def _ll(p, y):
    p = np.clip(p, 1e-6, 1)
    return float(-np.mean(np.log(p[np.arange(len(y)), y])))


def evaluate(div: str, d: pd.DataFrame) -> dict:
    out = {"div": div, "n": int(len(d))}
    # ---- 1X2
    x = d.dropna(subset=["open_1", "open_X", "open_2", "close_1", "close_X", "close_2"])
    y = x["res"].to_numpy()
    pm = x[["m1", "mX", "m2"]].to_numpy()
    pm = pm / pm.sum(1, keepdims=True)
    po = _devig(x[["open_1", "open_X", "open_2"]].to_numpy())
    pc = _devig(x[["close_1", "close_X", "close_2"]].to_numpy())
    out["n_1x2"] = int(len(x))
    out["ll_model"], out["ll_open"], out["ll_close"] = _ll(pm, y), _ll(po, y), _ll(pc, y)
    out["brier_model"] = float(np.mean(np.sum((pm - np.eye(3)[y]) ** 2, 1)))
    out["brier_close"] = float(np.mean(np.sum((pc - np.eye(3)[y]) ** 2, 1)))
    lls = {float(w): _ll(w * pm + (1 - w) * po, y) for w in WEIGHTS}
    out["ll_by_weight"] = lls
    out["best_weight"] = min(lls, key=lls.get)
    # ---- estrategia value con distintos pesos (cuota promedio y mejor cuota)
    strat = {}
    for w in (0.0, 0.2, 0.35, 0.5, out["best_weight"]):
        pb = w * pm + (1 - w) * po
        for book in ("avg", "max"):
            odds = x[[f"{book}_1", f"{book}_X", f"{book}_2"]].to_numpy(float)
            evs = pb * odds - 1
            mask = (evs > MIN_EV) & (pb > 0.25) & np.isfinite(odds)
            won = (np.eye(3)[y] == 1)
            profit = np.where(won, odds - 1, -1.0)
            clv = odds * pc - 1
            n = int(mask.sum())
            strat[f"w{w}_{book}"] = {"bets": n, "roi": float(profit[mask].mean()) if n else None,
                                     "clv": float(clv[mask].mean()) if n else None}
    out["strategy"] = strat
    # ---- calibración del modelo (las tres salidas juntas)
    flat_p, flat_y = pm.ravel(), np.eye(3)[y].ravel()
    bins = np.linspace(0, 1, 11)
    cal = []
    for a, b in zip(bins[:-1], bins[1:]):
        m = (flat_p >= a) & (flat_p < b)
        if m.sum() >= 20:
            cal.append({"bin": f"{a:.1f}-{b:.1f}", "pred": float(flat_p[m].mean()), "real": float(flat_y[m].mean()),
                        "n": int(m.sum())})
    out["calibration"] = cal
    # ---- más/menos 2.5 (solo ligas principales)
    g = d.dropna(subset=["open_o", "open_u", "close_o", "close_u"]) if "open_o" in d else pd.DataFrame()
    if len(g):
        g = g[(g[["open_o", "open_u", "close_o", "close_u"]] > 1).all(axis=1)]
    if len(g) > 100:
        yo = g["over"].to_numpy()
        pmo = np.c_[1 - g["mo"], g["mo"]]
        poo = _devig(g[["open_u", "open_o"]].to_numpy())
        out["ou"] = {"n": int(len(g)), "ll_model": _ll(pmo, yo), "ll_open": _ll(poo, yo),
                     "ll_close": _ll(_devig(g[["close_u", "close_o"]].to_numpy()), yo)}
        lw = {float(w): _ll(w * pmo + (1 - w) * poo, yo) for w in WEIGHTS}
        out["ou"]["best_weight"] = min(lw, key=lw.get)
    # ---- córners / tarjetas / tiros al arco: modelo vs promedio de la liga
    st = {}
    for k, line in STAT_TEST.items():
        if f"{k}_act" not in d:
            continue
        z = d.dropna(subset=[f"{k}_act", f"{k}_pmod"])
        if len(z) < 100:
            continue
        yo = (z[f"{k}_act"] > line).astype(int).to_numpy()
        pm_, pb_ = z[f"{k}_pmod"].clip(1e-4, 1 - 1e-4), z[f"{k}_pbase"].clip(1e-4, 1 - 1e-4)
        ll = lambda p: float(-np.mean(yo * np.log(p) + (1 - yo) * np.log(1 - p)))  # noqa: E731
        cal = []
        for a, b in zip(np.linspace(0, 1, 11)[:-1], np.linspace(0, 1, 11)[1:]):
            m = (pm_ >= a) & (pm_ < b)
            if m.sum() >= 30:
                cal.append({"bin": f"{a:.1f}-{b:.1f}", "pred": float(pm_[m].mean()), "real": float(yo[m].mean()), "n": int(m.sum())})
        grid = {}
        for sh in (0.0, 0.25, 0.5, 0.75, 1.0):
            for dm in (1.0, 1.25, 1.5, 2.0, 2.5):
                mm = z[f"{k}_base"] + sh * (z[f"{k}_mod"] - z[f"{k}_base"])
                dd = np.maximum(z[f"{k}_disp"] * dm, 1.0)
                pp = np.clip([F.nb_over(a, b, line) for a, b in zip(mm, dd)], 1e-4, 1 - 1e-4)
                grid[f"{sh}|{dm}"] = ll(pp)
        best = min(grid, key=grid.get)
        st[k] = {"best_shrink": float(best.split("|")[0]), "best_disp_mult": float(best.split("|")[1]),
                 "ll_best": grid[best], "line": line, "n": int(len(z)), "ll_model": ll(pm_), "ll_base": ll(pb_),
                 "mae_model": float((z[f"{k}_mod"] - z[f"{k}_act"]).abs().mean()),
                 "mae_base": float((z[f"{k}_base"] - z[f"{k}_act"]).abs().mean()),
                 "over_rate": float(yo.mean()), "pred_over": float(pm_.mean()), "calibration": cal}
    out["stats"] = st
    return out


def main(divs=None):
    divs = divs or list(F.MAIN) + list(F.NEW)
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(6) as ex:
        res = [r for r in ex.map(run_league, divs) if r]
    reports, allrows = [], []
    for r in res:
        rep = evaluate(r["div"], r["rows"])
        reports.append(rep)
        allrows.append(r["rows"].assign(div=r["div"]))
        name = " · ".join(F.MAIN.get(r["div"]) or F.NEW.get(r["div"]))
        s = rep["strategy"]
        print(f"{r['div']:4} {name:38} n={rep['n_1x2']:5}  LL modelo {rep['ll_model']:.4f}  apertura {rep['ll_open']:.4f}"
              f"  cierre {rep['ll_close']:.4f}  peso óptimo {rep['best_weight']:.2f}"
              f"  ROI(0.35,prom) {s['w0.35_avg']['roi'] if s['w0.35_avg']['roi'] is not None else float('nan'):+.3f}"
              f" ({s['w0.35_avg']['bets']})")
    allr = pd.concat(allrows)
    total = evaluate("TODAS", allr)
    reports.append(total)
    weights = {r["div"]: {"1x2": r["best_weight"], "ou": (r.get("ou") or {}).get("best_weight")} for r in reports}
    (OUT / "futbol.json").write_text(json.dumps(reports, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    (CONFIG / "model_weights.json").write_text(json.dumps(weights, indent=1), encoding="utf-8")
    names = {**{k: " · ".join(v) for k, v in F.MAIN.items()}, **{k: " · ".join(v) for k, v in F.NEW.items()}}
    s = total["strategy"]
    write_json(SITE_DATA / "backtest.json", {
        "updated": now_ec().isoformat(timespec="minutes"), "n": total["n_1x2"],
        "total": {k: total[k] for k in ("ll_model", "ll_open", "ll_close")},
        "strategy": {"modelo_35_prom": s["w0.35_avg"], "mercado_prom": s["w0.0_avg"], "mercado_mejor": s["w0.0_max"]},
        "calibration": total["calibration"],
        "stats": {k: {x: v[x] for x in ("line", "n", "ll_model", "ll_base", "ll_best", "best_shrink", "over_rate")}
                  for k, v in total.get("stats", {}).items()},
        "leagues": [{"div": r["div"], "name": names.get(r["div"], r["div"]), "n": r["n_1x2"],
                     "ll_model": r["ll_model"], "ll_market": r["ll_open"], "weight": r["best_weight"]}
                    for r in reports if r["div"] != "TODAS"],
    })
    print("\nTOTAL", {k: total[k] for k in ("n_1x2", "ll_model", "ll_open", "ll_close", "best_weight")})
    for k, v in total["strategy"].items():
        print("  ", k, v)
    print("  calibración:", [(c["bin"], round(c["pred"], 3), round(c["real"], 3), c["n"]) for c in total["calibration"]])
    if "ou" in total:
        print("  más/menos 2.5:", total["ou"])
    for k, v in total.get("stats", {}).items():
        print(f"  {k} (línea {v['line']}): n={v['n']} LL modelo {v['ll_model']:.4f} vs promedio liga {v['ll_base']:.4f} | "
              f"mejor: acercar {v['best_shrink']} disp x{v['best_disp_mult']} -> LL {v['ll_best']:.4f} | MAE {v['mae_model']:.2f} vs {v['mae_base']:.2f} | over real {v['over_rate']:.3f} pred {v['pred_over']:.3f}")
        print("     calibración:", [(c["bin"], round(c["pred"], 3), round(c["real"], 3), c["n"]) for c in v["calibration"]])


if __name__ == "__main__":
    main(sys.argv[1:] or None)
