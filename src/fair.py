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
from scipy.stats import norm

from common import devig, r3
from football import goal_markets, score_matrix

MIN_EV = 0.03
# Ligas grandes: cuánto se acerca el reparto «gana por 1 / por 2 / por 3+» al real de la liga. Sin cuotas / con cuotas.
# 26.016 partidos (14.563 con cuotas), ajustado en el 60% antiguo y probado en el 40% reciente: marcador exacto
# 2.9600 -> 2.9533 y 2.9210 -> 2.9195. Al favorito claro le salían demasiadas victorias por 2 o más.
A_MARGIN_MODEL, A_MARGIN_MARKET = 0.137, 0.17


def _implied_lambdas(p1: float, p2: float, tot: tuple[float, float] | None, guess: tuple[float, float]):
    """Goles esperados de cada equipo según el mercado. `tot`: (línea, probabilidad del «más de»)."""
    def loss(x):
        lh, la = np.exp(x)
        g = goal_markets(score_matrix(lh, la))
        e = (g["1"] - p1) ** 2 + (g["2"] - p2) ** 2
        if tot:
            e += (g[f"o{tot[0]}"] - tot[1]) ** 2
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


def _apply(M: np.ndarray, parts: list, iters: int) -> np.ndarray:
    M = M / M.sum()
    for _ in range(iters):
        for part in parts:
            tot = sum(max(t, 1e-6) for _, t in part)
            for mask, t in part:
                s = M[mask].sum()
                if s > 0:
                    M[mask] *= max(t, 1e-6) / tot / s
    return M


def fit_margins(M: np.ndarray, p1: float, p2: float, base: list, a: float, tot: tuple[float, float] | None = None) -> np.ndarray:
    """Matriz con el 1/X/2 pedido y las victorias repartidas por margen (y el «más de» de una línea, si se da)."""
    from espn_model import split_margins
    n = np.arange(M.shape[0])
    H, A = np.meshgrid(n, n, indexing="ij")
    D = np.clip(H - A, -3, 3)
    mg = split_margins(p1, p2, [M[D == k].sum() for k in range(-3, 4)], base, a)[0]
    parts = [[(D == k, mg[k + 3]) for k in range(-3, 4)]]
    if not tot:
        return _apply(M, parts, 1)
    line, pover = tot
    return _apply(M, [[(H + A < line, 1 - pover), (H + A > line, pover)]] + parts, 5)


def _total(m: dict) -> tuple[float, float] | None:
    """La línea de goles que cotiza el mercado y su «más de», sin margen: la de 2.5 si está. En uno de cada cuatro partidos
    la principal es 3.5, 1.5 o 4.5."""
    got = {}
    for x in m.get("picks", []):
        if x["market"] == "Goles" and x["pick"].startswith("Más de ") and x.get("mkt_prob"):
            line = float(x["pick"].split()[-1])
            if f"o{line}" in m["goals"]:
                got[line] = x["mkt_prob"]
    return min(got.items(), key=lambda t: abs(t[0] - 2.5)) if got else None


def rake(M: np.ndarray, g: dict, iters: int = 60) -> np.ndarray:
    """Ajusta la matriz de marcadores para que dé las mismas probabilidades que se publican en Mercados (1X2, totales,
    ambos marcan, goles por equipo). Sin esto el Bet Builder usaba el modelo sin calibrar y contradecía a Mercados."""
    n = np.arange(M.shape[0])
    H, A = np.meshgrid(n, n, indexing="ij")
    T, o = H + A, [g[f"o{x}"] for x in (0.5, 1.5, 2.5, 3.5, 4.5)]
    parts = [[(T == 0, 1 - o[0])] + [(T == k, o[k - 1] - o[k]) for k in range(1, 5)] + [(T > 4, o[4])],
             [(H == 0, 1 - g["home_scores"]), (H == 1, g["home_scores"] - g["home_o15"]), (H > 1, g["home_o15"])],
             [(A == 0, 1 - g["away_scores"]), (A == 1, g["away_scores"] - g["away_o15"]), (A > 1, g["away_o15"])],
             [((H > 0) & (A > 0), g["btts"]), (~((H > 0) & (A > 0)), 1 - g["btts"])],
             [(H > A, g["1"]), (H == A, g["X"]), (H < A, g["2"])]]
    if g.get("margins"):
        # Ligas sin cuotas: solo ambos marcan, goles totales y diferencia de goles (espn_model.split_margins), en ese
        # orden y pocas vueltas. Exigir además los goles por equipo deformaba la matriz (condiciones que chocan): en 7.468 partidos el marcador exacto
        # pasa de 3.063 a 3.017 de log-loss, también mejoran hándicaps, totales y ambos marcan, y el resto queda igual
        D = np.clip(H - A, -3, 3)
        parts, iters = [parts[3], parts[0], [(D == k, g["margins"][k + 3]) for k in range(-3, 4)]], 3
    return _apply(M, parts, iters)


def football(fut: dict | None, weight_of) -> None:
    for m in (fut or {}).get("matches", []):
        base = m["goals"].pop("base_margins", None)
        model_M = score_matrix(m["xg_home"], m["xg_away"])
        if base:
            model_M = fit_margins(model_M, m["goals"]["1"], m["goals"]["2"], base, A_MARGIN_MODEL)
        else:
            model_M = rake(model_M, m["goals"])
        # todos los mercados salen de la misma matriz: en 7.468 partidos los goles por equipo mejoran 0.001-0.002 de
        # log-loss y los totales quedan igual (0.0004 peor en más de 2.5), y nada se contradice entre pestañas
        m["goals"].update(goal_markets(model_M))
        m["goals"].pop("margins", None)
        m["matrix"] = _mat(model_M)
        p = (m.get("mkt") or {}).get("p")
        if not p or not all(p):
            m["fair_src"] = "modelo"
            continue
        tot = _total(m)
        lh, la = _implied_lambdas(p[0], p[2], tot, (max(m["xg_home"], 0.2), max(m["xg_away"], 0.2)))
        if not (0.1 <= lh <= 4.5 and 0.1 <= la <= 4.5):
            m["fair_src"] = "modelo"
            continue
        mk_M = score_matrix(lh, la)
        if base:
            mk_M = fit_margins(mk_M, p[0] / sum(p), p[2] / sum(p), base, A_MARGIN_MARKET, tot or (2.5, goal_markets(mk_M)["o2.5"]))
        gm = goal_markets(mk_M)
        w = weight_of({"sport": "Fútbol", "div": m.get("div"), "market": "1X2"})
        final = _blend(m["goals"], gm, w)
        M = w * model_M + (1 - w) * mk_M
        final["top_scores"] = goal_markets(M)["top_scores"]
        m["goals_final"] = final
        m["matrix"] = _mat(M)
        m["xg_market"] = [round(lh, 2), round(la, 2)]
        m["fair_src"] = f"mercado {m['mkt'].get('ref', '')} + modelo {round(w * 100)}%"


# Primera mitad de la NBA sacada de la línea del partido completo. Medido en 1.442 partidos (2025-26 y 2026-27), con los
# parámetros de la primera mitad de la muestra y probado en la segunda: log-loss 0.622 contra 0.656 del modelo propio
# (diferencia -0.048 a -0.020 al 95%); también mejor en los totales. Mezclar con el modelo no ayuda.
H1_MARGIN, H1_TOTAL, H1_SD_MARGIN, H1_SD_TOTAL = 0.53, 0.502, 11.1, 12.2


def _projection(mdl: dict, mk: dict, w: float, wt: float, out: dict) -> None:
    """Marcador proyectado coherente con la probabilidad final: misma mezcla modelo/mercado, sobre línea y total."""
    if mk.get("home_line") is None or not mk.get("total") or mdl.get("sd_margin") is None:
        return
    mm, tt = w * mdl["margin"] - (1 - w) * mk["home_line"], wt * mdl["total"] + (1 - wt) * mk["total"]
    out.update(margin=round(mm, 1), total=round(tt, 1), pts_home=round((tt + mm) / 2, 1), pts_away=round((tt - mm) / 2, 1))
    if mdl.get("h1"):
        hm, ht = H1_MARGIN * mm, H1_TOTAL * tt
        ph, pa = 1 - norm.cdf(0.5, hm, H1_SD_MARGIN), norm.cdf(-0.5, hm, H1_SD_MARGIN)
        out["h1"] = {"pts_home": round((ht + hm) / 2, 1), "pts_away": round((ht - hm) / 2, 1), "total": round(ht, 1),
                     "sd_margin": H1_SD_MARGIN, "sd_total": H1_SD_TOTAL,
                     "p_home": r3(ph), "p_tie": r3(1 - ph - pa), "p_away": r3(pa)}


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
        if mdl.get("kind", "normal") == "normal" and out.get("p_home") is not None:
            _projection(mdl, mk, weight, wt, out)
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
            out.append({"legs": [{k2: c.get(k2) for k2 in ("sport", "event", "pick", "market", "odds", "book", "prob", "when", "spec", "ids", "tier")}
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
