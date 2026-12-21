"""Jugador titular que más pesa: lanzador abridor (MLB) y portero (NHL).

Rating = lo que permite por unidad (carreras por entrada / goles por tiro), con más peso en lo reciente y acercado
al promedio de la liga cuando tiene poca muestra. El ajuste es relativo al titular habitual de su equipo (el
modelo de equipo ya incluye a sus titulares promedio) y proporcional a cuánto del partido juega.
"""
from __future__ import annotations

from datetime import datetime

HL_DAYS = 200
K = {"mlb": 45.0, "nhl": 900.0}  # entradas / tiros ficticios con el promedio de la liga
MAX_ADJ = 0.25


def _age(d, ref):
    a = datetime.fromisoformat(str(d)[:10])
    return max((ref - a).days, 0)


def mlb_ratings(hist: dict, cutoff: str) -> dict:
    """hist: data/mlb_hist (con 'sp' por equipo). Solo partidos antes de cutoff."""
    ref = datetime.fromisoformat(cutoff[:10])
    P, T = {}, {}
    tot_r = tot_ip = 0.0
    for h in hist.values():
        if h["date"] >= cutoff:
            continue
        w = 0.5 ** (_age(h["date"], ref) / HL_DAYS)
        for team, s in (h.get("sp") or {}).items():
            if s["ip"] <= 0:
                continue
            p = P.setdefault(s["id"], {"r": 0.0, "ip": 0.0, "n": 0.0, "name": s["name"]})
            p["r"] += w * s["r"]; p["ip"] += w * s["ip"]; p["n"] += w
            T.setdefault(team, []).append((w, s["id"]))
            tot_r += w * s["r"]; tot_ip += w * s["ip"]
    lg = tot_r / tot_ip if tot_ip else 0.5
    rate = {pid: (p["r"] + K["mlb"] * lg) / (p["ip"] + K["mlb"]) for pid, p in P.items()}
    ipg = {pid: p["ip"] / p["n"] for pid, p in P.items() if p["n"]}
    team = {}
    for t, lst in T.items():
        W = sum(w for w, _ in lst)
        team[t] = sum(w * rate[pid] for w, pid in lst) / W
    return {"rate": rate, "ipg": ipg, "team": team, "lg": lg, "names": {k: v["name"] for k, v in P.items()}}


def nhl_ratings(box: dict, games: dict, cutoff: str) -> dict:
    """Porteros: goles permitidos por tiro (atajadas del boxscore + goles del rival). Titular = más minutos."""
    ref = datetime.fromisoformat(cutoff[:10])
    P, T = {}, {}
    tot_ga = tot_sa = 0.0
    for gid, b in box.items():
        if b["date"] >= cutoff or gid not in games:
            continue
        g = games[gid]
        w = 0.5 ** (_age(b["date"], ref) / HL_DAYS)
        goalies = {}
        for pid, name, team, grp, s in b["p"]:
            if grp == "G" and s.get("toi", 0) > goalies.get(team, (None, 0))[1]:
                goalies[team] = ((pid, name, s.get("saves", 0)), s.get("toi", 0))
        for team, ((pid, name, sv), toi) in goalies.items():
            ga = g["as"] if team == g["home"] else g["hs"]
            share = min(toi / 60, 1.0)
            sa = sv + ga * share
            p = P.setdefault(pid, {"ga": 0.0, "sa": 0.0, "name": name})
            p["ga"] += w * ga * share; p["sa"] += w * sa
            T.setdefault(team, []).append((w, pid))
            tot_ga += w * ga * share; tot_sa += w * sa
    lg = tot_ga / tot_sa if tot_sa else 0.1
    rate = {pid: (p["ga"] + K["nhl"] * lg) / (p["sa"] + K["nhl"]) for pid, p in P.items()}
    team = {}
    for t, lst in T.items():
        W = sum(w for w, _ in lst)
        team[t] = sum(w * rate[pid] for w, pid in lst) / W
    return {"rate": rate, "team": team, "lg": lg, "names": {k: v["name"] for k, v in P.items()}}


def adjust(sport: str, R: dict, team: str, pid: str | None) -> tuple[float, dict | None]:
    """Factor sobre lo que ANOTA el rival de `team` cuando `pid` es su titular."""
    if not R or not pid or pid not in R["rate"] or team not in R["team"]:
        return 1.0, None
    rate, base = R["rate"][pid], R["team"][team]
    share = min(R["ipg"].get(pid, 5.3) / 9, 0.75) if sport == "mlb" else 0.95
    f = 1 + share * (rate - base) / R["lg"]
    f = min(max(f, 1 - MAX_ADJ), 1 + MAX_ADJ)
    return f, {"id": pid, "name": R["names"].get(pid), "rating": round(rate / R["lg"], 3), "team_avg": round(base / R["lg"], 3),
               "factor": round(f, 3)}
