"""Idea 1: ¿el modelo predice hacia dónde se mueve la cuota de Pinnacle entre la toma temprana y el cierre?

football-data guarda Pinnacle temprana (PSH.., tomada 1-3 días antes) y de cierre (PSCH..). Con las predicciones
walk-forward del modelo (backtest.run_league):
  movimiento = p_cierre − p_temprana   vs   señal = p_modelo − p_temprana
Se ajusta β en el 70% más antiguo y se prueba en el 30% más reciente:
  - R² del movimiento y correlación,
  - estrategia: apostar a la cuota temprana (Pinnacle o promedio de casas) cuando la prob. de cierre predicha
    da EV > umbral; se mide CLV (cuota tomada × p_cierre − 1, la medida justa) y ROI con resultados.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

import backtest as B
import football as F
from common import CONFIG, DATA, SITE_DATA, now_ec

CACHE = DATA / "backtest" / "moves.csv.gz"


def collect() -> pd.DataFrame:
    parts = []
    for div in F.MAIN:
        r = B.run_league(div)
        if r is None:
            continue
        d = r["rows"]
        d["div"] = div
        parts.append(d)
        print(div, len(d), flush=True)
    df = pd.concat(parts, ignore_index=True)
    df.to_csv(CACHE, index=False)
    return df


def stack(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila por resultado (1, X, 2 y más/menos de 2.5) con p temprana, cierre, modelo y cuotas."""
    out = []
    po = B._devig(df[["open_1", "open_X", "open_2"]].to_numpy())
    pc = B._devig(df[["close_1", "close_X", "close_2"]].to_numpy())
    pm = df[["m1", "mX", "m2"]].to_numpy()
    for j, k in enumerate(("1", "X", "2")):
        out.append(pd.DataFrame({"dt": df["dt"], "div": df["div"], "mk": "1x2", "o": k, "po": po[:, j], "pc": pc[:, j], "pm": pm[:, j],
                                 "odd_ps": df[f"open_{k}"], "odd_avg": df[f"avg_{k}"], "odd_max": df[f"max_{k}"],
                                 "win": (df["res"] == j).astype(int)}))
    if "open_o" in df:
        po = B._devig(df[["open_o", "open_u"]].to_numpy())
        pc = B._devig(df[["close_o", "close_u"]].to_numpy())
        for j, k in enumerate(("o", "u")):
            pmv = df["mo"] if k == "o" else 1 - df["mo"]
            out.append(pd.DataFrame({"dt": df["dt"], "div": df["div"], "mk": "ou", "o": k, "po": po[:, j], "pc": pc[:, j], "pm": pmv,
                                     "odd_ps": df[f"open_{k}"], "odd_avg": df[f"avg_{k}"], "odd_max": df[f"max_{k}"],
                                     "win": (df["over"] == (1 if k == "o" else 0)).astype(int)}))
    s = pd.concat(out, ignore_index=True).dropna(subset=["po", "pc", "pm"])
    s["dt"] = pd.to_datetime(s["dt"])
    s["x"], s["y"] = s["pm"] - s["po"], s["pc"] - s["po"]
    return s


def analyze(s: pd.DataFrame) -> dict:
    s = s.sort_values("dt")
    cut = s["dt"].quantile(0.7)
    tr, te = s[s["dt"] <= cut], s[s["dt"] > cut]
    res = {"n_train": int(len(tr)), "n_test": int(len(te)), "markets": {}}
    for mk in ("1x2", "ou"):
        a, b = tr[tr["mk"] == mk], te[te["mk"] == mk]
        if len(a) < 500 or len(b) < 200:
            continue
        beta = float((a["x"] * a["y"]).sum() / (a["x"] ** 2).sum())
        pred = b["po"] + beta * b["x"]
        mse0 = float(((b["pc"] - b["po"]) ** 2).mean())
        mse1 = float(((b["pc"] - pred) ** 2).mean())
        r = {"beta": round(beta, 4), "corr_test": round(float(np.corrcoef(b["x"], b["y"])[0, 1]), 4),
             "r2_move_test": round(1 - mse1 / mse0, 4), "mean_abs_move": round(float(b["y"].abs().mean()), 4), "strategy": {}}
        for odd_col in ("odd_ps", "odd_avg", "odd_max"):
            for thr in (0.0, 0.02, 0.04):
                bb = b.dropna(subset=[odd_col])
                pp = bb["po"] + beta * bb["x"]
                sel = bb[pp * bb[odd_col] - 1 > thr]
                if len(sel) < 30:
                    continue
                clv = sel[odd_col] * sel["pc"] - 1
                pnl = np.where(sel["win"] == 1, sel[odd_col] - 1, -1)
                r["strategy"][f"{odd_col}>{thr}"] = {"bets": int(len(sel)), "clv": round(float(clv.mean()), 4),
                                                     "clv_pos": round(float((clv > 0).mean()), 3), "roi": round(float(pnl.mean()), 4)}
        res["markets"][mk] = r
    return res


def main(refresh=False):
    df = collect() if refresh or not CACHE.exists() else pd.read_csv(CACHE)
    s = stack(df)
    res = analyze(s)
    res["updated"] = now_ec().isoformat(timespec="minutes")
    print(json.dumps(res, indent=1, ensure_ascii=False))
    (SITE_DATA / "line_move.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    betas = {mk: v["beta"] for mk, v in res["markets"].items()}
    (CONFIG / "line_move.json").write_text(json.dumps(betas), encoding="utf-8")
    return res


if __name__ == "__main__":
    main(refresh="--refresh" in sys.argv)
