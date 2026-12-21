"""Probabilidad final por mercado (la que se usa para la cuota mínima).

Fútbol: del 1X2 sin margen (y el más/menos si hay) se despejan los goles esperados que implica el mercado; con ellos
se arma la matriz de marcadores del mercado y de ahí TODOS los mercados de goles. Luego se mezcla con el modelo
según el peso calibrado por backtest para esa liga.
NBA: mezcla modelo/mercado en ganador, hándicap y total.
Córners, tarjetas, tiros y jugadores: solo modelo (calibrado), porque no hay mercado de referencia.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from common import devig, r3
from football import goal_markets, score_matrix

MIN_EV = 0.03


def _implied_lambdas(p1: float, p2: float, pover: float | None, guess: tuple[float, float]):
    def loss(x):
        lh, la = np.exp(x)
        g = goal_markets(score_matrix(lh, la))
        e = (g["1"] - p1) ** 2 + (g["2"] - p2) ** 2
        if pover is not None:
            e += (g["o2.5"] - pover) ** 2
        else:  # sin cuota de goles: el total lo ancla el modelo
            e += 0.05 * (np.log(lh + la) - np.log(sum(guess))) ** 2
        return e
    res = minimize(loss, np.log(guess), method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-9, "maxiter": 400})
    return tuple(np.exp(res.x))


def _blend(a, b, w):
    """Mezcla recursiva de dos estructuras de probabilidades con la misma forma."""
    if isinstance(a, dict):
        return {k: _blend(a[k], b[k], w) for k in a if k in b}
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return r3(w * a + (1 - w) * b)
    return a


MAT_N = 9  # marcadores 0..8 por equipo para el Bet Builder


def _mat(M) -> list:
    return [[round(float(v), 5) for v in row[:MAT_N]] for row in M[:MAT_N]]


def football(fut: dict | None, weight_of) -> None:
    for m in (fut or {}).get("matches", []):
        model_M = score_matrix(m["xg_home"], m["xg_away"])
        m["matrix"] = _mat(model_M)
        p = (m.get("mkt") or {}).get("p")
        if not p or not all(p):
            m["fair_src"] = "modelo"
            continue
        pover = next((x.get("mkt_prob") for x in m.get("picks", [])
                      if x["market"] == "Goles" and x["pick"] == "Más de 2.5" and x.get("mkt_prob")), None)
        lh, la = _implied_lambdas(p[0], p[2], pover, (max(m["xg_home"], 0.2), max(m["xg_away"], 0.2)))
        if not (0.1 <= lh <= 4.5 and 0.1 <= la <= 4.5):
            m["fair_src"] = "modelo"
            continue
        mk_M = score_matrix(lh, la)
        gm = goal_markets(mk_M)
        w = weight_of({"sport": "Fútbol", "div": m.get("div"), "market": "1X2"})
        final = _blend(m["goals"], gm, w)
        final["top_scores"] = m["goals"]["top_scores"]
        m["goals_final"] = final
        m["matrix"] = _mat(w * model_M + (1 - w) * mk_M)
        m["xg_market"] = [round(lh, 2), round(la, 2)]
        m["fair_src"] = f"mercado {m['mkt'].get('ref', '')} + modelo {round(w * 100)}%"


def nba(nba: dict | None, weight: float, weight_total: float | None = None) -> None:
    wt = weight if weight_total is None else weight_total
    for g in (nba or {}).get("games", []):
        mdl, mk = g.get("model") or {}, g.get("mkt") or {}
        if not mdl:
            continue
        out = {}
        best = mdl.get("best_ml")
        ph, _ = devig([mk.get("home_ml"), mk.get("away_ml")])
        for pk in mdl.get("picks", []):  # mkt_prob de Pinnacle si The Odds API lo trajo
            if pk["market"] == "Ganador" and pk.get("mkt_prob") is not None and best:
                if pk["pick"] in (g["home"], g.get("home_name")):
                    ph = pk["mkt_prob"]
        if ph is not None and mdl.get("p_home") is not None:
            out["p_home"] = r3(weight * mdl["p_home"] + (1 - weight) * ph)
        for pk in mdl.get("picks", []):
            if pk.get("mkt_prob") is None:
                continue
            if pk["market"] == "Hándicap" and pk["pick"].startswith(g["home"] + " ") and mdl.get("p_home_cover") is not None:
                out["p_home_cover"] = r3(weight * mdl["p_home_cover"] + (1 - weight) * pk["mkt_prob"])
            if pk["market"] == "Total" and pk["pick"].startswith("Más") and mdl.get("p_over_mkt") is not None:
                out["p_over_mkt"] = r3(wt * mdl["p_over_mkt"] + (1 - wt) * pk["mkt_prob"])
        mdl["final"] = out


def tennis(ten: dict | None, weight: float) -> None:
    import tennis as T
    for m in (ten or {}).get("matches", []):
        mp = (m.get("mkt") or {}).get("p")
        if mp:
            p1 = weight * m["model"]["p1"] + (1 - weight) * mp[0]
            m["final"] = {**T.set_markets(p1, m["best_of"], actual=True), "src": f"{round(weight * 100)}% modelo + mercado sin margen ({m['mkt']['ref']})"}
        else:
            m["final"] = {**m["model"], "src": "solo modelo (Elo)"}


def parlays(value: list[dict], max_legs: int = 3, top: int = 6) -> list[dict]:
    """Combinadas cortas (2-3 partidos distintos) con picks de value. Partidos distintos ~ independientes.
    Si todas las patas son de la misma casa, la cuota combinada es real; si no, se da la cuota mínima para buscarla."""
    from itertools import combinations
    legs = [p for p in value if not p.get("warning") and p.get("prob") and p.get("odds")][:14]
    out = []
    for k in range(2, max_legs + 1):
        for combo in combinations(legs, k):
            if len({c["event"] for c in combo}) < k:
                continue
            prob = float(np.prod([c["prob"] for c in combo]))
            if prob < 0.12:
                continue
            odds = float(np.prod([c["odds"] for c in combo]))
            books = {c.get("book") for c in combo}
            out.append({"legs": [{k2: c.get(k2) for k2 in ("sport", "event", "pick", "market", "odds", "book", "prob", "when", "spec", "ids")}
                                 for c in combo],
                        "prob": r3(prob), "odds": round(odds, 2), "same_book": len(books) == 1 and None not in books,
                        "ev": r3(prob * odds - 1), "min_odds": round((1 + MIN_EV) / prob, 2)})
    out.sort(key=lambda x: -x["ev"])
    seen, res = set(), []
    for x in out:  # no repetir la misma pata en todas
        key = tuple(sorted(l["event"] + l["pick"] for l in x["legs"]))
        if key in seen:
            continue
        seen.add(key)
        res.append(x)
        if len(res) >= top:
            break
    return res
