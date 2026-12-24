"""Modelo NBA.

Equipos: regresión ridge ponderada por recencia
    puntos = media + localía + ataque[equipo] + defensa[rival] + efecto back-to-back
para el partido completo y para la primera mitad. La diferencia y el total se tratan como
normales con la desviación de los residuos del propio modelo.

Jugadores: minutos proyectados x producción por minuto (ponderada por recencia), ajustada por lo
que concede el rival en esa estadística. Distribución binomial negativa con la dispersión del
propio jugador, encogida hacia la de la liga.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from scipy.stats import norm, nbinom

from common import ECUADOR, ev, devig, fair_odds, r3, safe

HALF_LIFE_DAYS = 35
RIDGE = 6.0
STATS = ["pts", "reb", "ast", "fg3m", "pra", "pr", "pa", "ra", "stl", "blk"]
STAT_LABEL = {"pts": "Puntos", "reb": "Rebotes", "ast": "Asistencias", "fg3m": "Triples", "pra": "P+R+A",
              "pr": "P+R", "pa": "P+A", "ra": "R+A", "stl": "Robos", "blk": "Tapones"}


# ---------------------------------------------------------------- equipos
def _b2b(games: pd.DataFrame) -> pd.DataFrame:
    long = pd.concat([games[["date", "home"]].rename(columns={"home": "team"}),
                      games[["date", "away"]].rename(columns={"away": "team"})])
    played = set(zip(long["team"], long["date"]))
    prev = lambda t, d: (t, (date.fromisoformat(d) - timedelta(days=1)).isoformat()) in played  # noqa: E731
    games = games.copy()
    games["home_b2b"] = [int(prev(t, d)) for t, d in zip(games["home"], games["date"])]
    games["away_b2b"] = [int(prev(t, d)) for t, d in zip(games["away"], games["date"])]
    return games


def fit_team(games: pd.DataFrame, col_home: str, col_away: str, today: date) -> dict:
    g = games.dropna(subset=[col_home, col_away])
    teams = sorted(set(g["home"]) | set(g["away"]))
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    # columnas: media, localía, b2b del que anota, b2b del rival, ataque[n], defensa[n]
    rows, y, w = [], [], []
    for r in g.itertuples():
        age = (today - date.fromisoformat(r.date)).days
        wt = 0.5 ** (age / HALF_LIFE_DAYS)
        for att, dfn, home, b_att, b_def, pts in (
            (r.home, r.away, 1, r.home_b2b, r.away_b2b, getattr(r, col_home)),
            (r.away, r.home, 0, r.away_b2b, r.home_b2b, getattr(r, col_away)),
        ):
            x = np.zeros(4 + 2 * n)
            x[0], x[1], x[2], x[3] = 1, home, b_att, b_def
            x[4 + idx[att]] = 1
            x[4 + n + idx[dfn]] = 1
            rows.append(x); y.append(pts); w.append(wt)
    X, y, w = np.array(rows), np.array(y), np.sqrt(np.array(w))
    reg = np.zeros((2 * n, X.shape[1]))
    for i in range(2 * n):
        reg[i, 4 + i] = np.sqrt(RIDGE)
    A = np.vstack([X * w[:, None], reg])
    b = np.concatenate([y * w, np.zeros(2 * n)])
    beta, *_ = np.linalg.lstsq(A, b, rcond=None)
    # desviación de la diferencia y del total a partir de residuos
    pred = X @ beta
    res = y - pred
    res_h, res_a = res[0::2], res[1::2]
    sd_margin = float(np.std(res_h - res_a)) * 1.03  # leve inflado por incertidumbre de parámetros
    sd_total = float(np.std(res_h + res_a)) * 1.03
    return {"beta": beta, "idx": idx, "n": n, "sd_margin": sd_margin, "sd_total": sd_total}


def predict_team(m: dict, home: str, away: str, home_b2b=0, away_b2b=0) -> tuple[float, float] | None:
    if home not in m["idx"] or away not in m["idx"]:
        return None
    b, n, i = m["beta"], m["n"], m["idx"]
    ph = b[0] + b[1] + b[2] * home_b2b + b[3] * away_b2b + b[4 + i[home]] + b[4 + n + i[away]]
    pa = b[0] + b[2] * away_b2b + b[3] * home_b2b + b[4 + i[away]] + b[4 + n + i[home]]
    return float(ph), float(pa)


# Lesiones: un jugador de rotación Out cuesta ~0.11 puntos de diferencia por cada punto+rebote+asistencia que
# produce (estrella de 35 PRA ≈ 4 puntos, en línea con lo que suele moverse el mercado). 60% en ataque propio,
# 40% en la defensa (más puntos del rival). Doubtful cuenta 75%.
INJ_COEF, INJ_MIN = 0.11, 18
INJ_W = {"out": 1.0, "doubtful": 0.75}


def injury_impact(players: pd.DataFrame, team: str, inj: dict) -> tuple[float, list]:
    p = players[players["team"] == team].sort_values("date")
    if p.empty:
        return 0.0, []
    recent = set(sorted(p["date"].unique())[-10:])
    lost, names = 0.0, []
    for _, x in p[p["date"].isin(recent)].groupby("player_id"):
        name = x["player"].iloc[-1]
        w = INJ_W.get(inj.get(name, "").lower())
        if not w or x["min"].mean() < INJ_MIN:
            continue
        v = w * INJ_COEF * float((x["pts"] + x["reb"] + x["ast"]).mean())
        lost += v
        names.append({"player": name, "status": inj.get(name), "pts": round(v, 1)})
    return lost, names


def team_markets(full: dict, half: dict, g: dict, b2b: tuple[int, int], inj_pts: tuple[float, float] = (0.0, 0.0)) -> dict | None:
    p = predict_team(full, g["home"], g["away"], *b2b)
    if not p:
        return None
    ph = p[0] - 0.6 * inj_pts[0] + 0.4 * inj_pts[1]
    pa = p[1] - 0.6 * inj_pts[1] + 0.4 * inj_pts[0]
    mm, tt = ph - pa, ph + pa
    sdm, sdt = full["sd_margin"], full["sd_total"]
    p_home = 1 - norm.cdf(0, mm, sdm)
    out = {
        "pts_home": round(ph, 1), "pts_away": round(pa, 1), "margin": round(mm, 1), "total": round(tt, 1),
        "sd_margin": round(sdm, 1), "sd_total": round(sdt, 1),
        "p_home": r3(p_home), "p_away": r3(1 - p_home),
        "fair_home": fair_odds(p_home), "fair_away": fair_odds(1 - p_home),
        "b2b_home": b2b[0], "b2b_away": b2b[1],
    }
    h = predict_team(half, g["home"], g["away"], *b2b)
    if h:
        hm = h[0] - h[1]
        sdh = half["sd_margin"]
        p_tie = norm.cdf(0.5, hm, sdh) - norm.cdf(-0.5, hm, sdh)
        p_h = 1 - norm.cdf(0.5, hm, sdh)
        out["h1"] = {"pts_home": round(h[0], 1), "pts_away": round(h[1], 1), "total": round(h[0] + h[1], 1),
                     "sd_margin": round(sdh, 1), "sd_total": round(half["sd_total"], 1),
                     "p_home": r3(p_h), "p_tie": r3(p_tie), "p_away": r3(1 - p_h - p_tie)}
    # comparación con mercado (cuota de referencia ESPN)
    mk = g.get("mkt", {})
    picks = []
    ph_mkt, pa_mkt = devig([mk.get("home_ml"), mk.get("away_ml")])
    if ph_mkt is not None:
        out["mkt_p_home"] = r3(ph_mkt)
        for side, pm, odd, pmk in (("home", p_home, mk["home_ml"], ph_mkt), ("away", 1 - p_home, mk["away_ml"], pa_mkt)):
            picks.append({"market": "Ganador", "pick": g[f"{side}"], "prob": r3(pm), "odds": odd,
                          "mkt_prob": r3(pmk), "ev": r3(ev(pm, odd))})
    if mk.get("home_line") is not None:
        line = mk["home_line"]
        p_cov = 1 - norm.cdf(-line, mm, sdm)  # local cubre si margen + línea > 0
        out["p_home_cover"] = r3(p_cov)
        sgn = lambda x: f"{x:+g}"  # noqa: E731
        oh, oa = mk.get("home_line_odds") or 1.91, mk.get("away_line_odds") or 1.91
        mh, ma = devig([oh, oa])
        picks.append({"market": "Hándicap", "pick": f"{g['home']} {sgn(line)}", "prob": r3(p_cov), "odds": oh,
                      "mkt_prob": r3(mh), "ev": r3(ev(p_cov, oh))})
        picks.append({"market": "Hándicap", "pick": f"{g['away']} {sgn(-line)}", "prob": r3(1 - p_cov), "odds": oa,
                      "mkt_prob": r3(ma), "ev": r3(ev(1 - p_cov, oa))})
    if mk.get("total"):
        line = mk["total"]
        p_over = 1 - norm.cdf(line, tt, sdt)
        out["p_over_mkt"] = r3(p_over)
        oo, ou = mk.get("over_odds") or 1.91, mk.get("under_odds") or 1.91
        mo, mu = devig([oo, ou])
        picks.append({"market": "Total", "pick": f"Más de {line}", "prob": r3(p_over), "odds": oo, "mkt_prob": r3(mo),
                      "ev": r3(ev(p_over, oo))})
        picks.append({"market": "Total", "pick": f"Menos de {line}", "prob": r3(1 - p_over), "odds": ou, "mkt_prob": r3(mu),
                      "ev": r3(ev(1 - p_over, ou))})
    out["picks"] = picks
    return out


# ---------------------------------------------------------------- jugadores
def _add_combos(p: pd.DataFrame) -> pd.DataFrame:
    p = p.copy()
    p["pra"] = p["pts"] + p["reb"] + p["ast"]
    p["pr"] = p["pts"] + p["reb"]
    p["pa"] = p["pts"] + p["ast"]
    p["ra"] = p["reb"] + p["ast"]
    return p


def opponent_factors(p: pd.DataFrame, today: date) -> dict[str, dict[str, float]]:
    """Cuánto concede cada equipo por estadística, relativo a la media de la liga (ponderado por recencia)."""
    g = p.groupby(["event_id", "date", "opp"])[STATS].sum().reset_index()
    g["w"] = [0.5 ** ((today - date.fromisoformat(d)).days / HALF_LIFE_DAYS) for d in g["date"]]
    league = {s: np.average(g[s], weights=g["w"]) for s in STATS}
    out = {}
    for opp, x in g.groupby("opp"):
        k = len(x)
        out[opp] = {}
        for s in STATS:
            f = np.average(x[s], weights=x["w"]) / league[s]
            out[opp][s] = float(1 + (f - 1) * k / (k + 8))  # encoge hacia 1 con pocos partidos
    return out


def league_dispersion(p: pd.DataFrame) -> dict[str, float]:
    out = {}
    for s in STATS:
        q = p[p["min"] >= 20].groupby("player_id")[s].agg(["mean", "var", "count"])
        q = q[(q["count"] >= 8) & (q["mean"] > 0.5)]
        out[s] = float(np.clip((q["var"] / q["mean"]).median(), 1.0, 6.0)) if len(q) else 1.5
    return out


def prob_over(mean: float, disp: float, line: float) -> float:
    k = int(np.floor(line))
    if disp <= 1.02:
        from scipy.stats import poisson
        return float(1 - poisson.cdf(k, mean))
    r = mean / (disp - 1)
    return float(1 - nbinom.cdf(k, r, r / (r + mean)))


def alt_line(mean: float, disp: float, target: float) -> float | None:
    """Línea .5 más alta con P(más de) >= target."""
    best = None
    for k in range(0, int(mean * 2) + 2):
        line = k + 0.5
        if prob_over(mean, disp, line) >= target:
            best = line
        else:
            break
    return best


STALE_DAYS = 14   # sin estadísticas del equipo en este tiempo (temporada nueva, fuente caída) ya no se sabe quién juega


def player_projections(players: pd.DataFrame, team: str, opp: str, is_home: int, opp_f: dict, disp_l: dict,
                       inj: dict, today: date) -> list[dict]:
    p = players[players["team"] == team].sort_values("date")
    if p.empty:
        return []
    team_dates = sorted(p["date"].unique())
    if (today - date.fromisoformat(team_dates[-1])).days > STALE_DAYS:
        return []
    recent = set(team_dates[-10:])
    last3 = set(team_dates[-3:])
    out = []
    for pid, x in p.groupby("player_id"):
        name = x["player"].iloc[-1]
        xr = x[x["date"].isin(recent)]
        if not (set(x["date"]) & last3) and len(xr) < 3:
            continue  # no juega últimamente (o fue traspasado)
        status = inj.get(name, "")
        if status.lower() == "out":
            continue
        x = x.tail(25)
        n = len(x)
        w = 0.5 ** (np.arange(n)[::-1] / 8)  # vida media 8 partidos
        wm = 0.5 ** (np.arange(min(n, 10))[::-1] / 4)
        mins = float(np.average(x["min"].tail(10), weights=wm))
        if mins < 12 or n < 3:
            continue
        row = {"player_id": pid, "player": name, "team": team, "opp": opp, "home": is_home, "status": status,
               "games": n, "min": round(mins, 1), "stats": {}}
        for s in STATS:
            rate = np.average(x[s] / x["min"], weights=w)
            mean = rate * mins * opp_f.get(opp, {}).get(s, 1.0)
            # dispersión del jugador (var/media de su producción ajustada a minutos), encogida a la liga
            exp_g = rate * x["min"]
            resid_var = np.average((x[s] - exp_g) ** 2, weights=w) + np.var(x["min"]) * rate ** 2 * 0.5
            d_pl = resid_var / max(mean, 0.3)
            disp = float(np.clip((d_pl * n + disp_l[s] * 10) / (n + 10), 1.0, 8.0))
            if mean < 0.2:
                continue
            row["stats"][s] = {
                "mean": round(float(mean), 2), "disp": round(disp, 2),
                "l10": [int(v) for v in x[s].tail(10).tolist()],
                "l85": alt_line(mean, disp, 0.85), "l75": alt_line(mean, disp, 0.75),
                "l50": alt_line(mean, disp, 0.5),
            }
        out.append(row)
    out.sort(key=lambda r: -r["min"])
    return out


# ---------------------------------------------------------------- orquestación
def run(games: pd.DataFrame, players: pd.DataFrame, upcoming: list[dict], inj: dict, today: date) -> dict:
    games = _b2b(games)
    players = _add_combos(players.dropna(subset=["pts", "reb", "ast"]))
    full = fit_team(games, "home_pts", "away_pts", today)
    half = fit_team(games, "home_h1", "away_h1", today)
    opp_f = opponent_factors(players, today)
    disp_l = league_dispersion(players)
    played = set(zip(pd.concat([games["home"], games["away"]]), pd.concat([games["date"], games["date"]])))

    def one(g: dict) -> dict | None:
        # ESPN fecha los partidos en hora del Este de EE.UU. (igual que Ecuador en invierno: UTC-5)
        gd = datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(ECUADOR).date()
        yday = (gd - timedelta(days=1)).isoformat()
        b2b = (int((g["home"], yday) in played), int((g["away"], yday) in played))
        lh, nh = injury_impact(players, g["home"], inj)
        la, na = injury_impact(players, g["away"], inj)
        tm = team_markets(full, half, g, b2b, (lh, la))
        if not tm:
            return None
        if nh or na:
            tm["injuries"] = {"home": nh, "away": na, "home_pts": round(lh, 1), "away_pts": round(la, 1)}
        return {
            **{k: g[k] for k in ("event_id", "date", "home", "away", "home_name", "away_name", "mkt")},
            "model": tm,
            "players": {
                "home": player_projections(players, g["home"], g["away"], 1, opp_f, disp_l, inj, today),
                "away": player_projections(players, g["away"], g["home"], 0, opp_f, disp_l, inj, today),
            },
        }
    out_games = [x for g in upcoming if (x := safe(one, g))]
    return {"sport": "nba", "stat_labels": STAT_LABEL, "games": out_games,
            "model_info": {"games_used": int(len(games)), "sd_margin": round(full["sd_margin"], 1),
                           "sd_total": round(full["sd_total"], 1), "home_adv": round(float(full["beta"][1]), 2),
                           "b2b_effect": round(float(full["beta"][2]), 2)}}
