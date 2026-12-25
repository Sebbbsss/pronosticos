"""Props de jugadores NFL y NHL desde los boxscores de ESPN (gratis, sin clave).

Las cuentas de cada liga están en nfl_lines.py y nhl_lines.py. Juegan los que estuvieron en el último partido de su equipo y no
están Out / IR en el parte de lesiones; de los quarterbacks, solo el que sale (quarterbacks.py), medido por los partidos que jugó
de titular: con los ratos de suplente su media se quedaba un 27% corta (2.429 casos). De los porteros, el que ESPN espera de
titular: acertó 29 de 30 a menos de tres horas del partido, y el que jugó el último, 14.
Salida en el mismo formato que los props de la NBA: mean, disp, l10, l85/l75/l50 y, a veces, z y half (_over).
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.stats import nbinom, poisson

import espn
import nfl_lines
import nhl_lines
import quarterbacks
import respaldo
import store
from common import DATA, safe, when

PATH = {"nfl": "football/nfl", "nhl": "hockey/nhl"}
LABELS = {
    "nfl": {"pass_yds": "Yardas de pase", "pass_td": "TD de pase", "cmp": "Pases completos", "pass_att": "Intentos de pase",
            "rush_yds": "Yardas por tierra", "rush_att": "Acarreos", "rec": "Recepciones", "rec_yds": "Yardas por recepción",
            "rr_yds": "Yardas tierra + recepción", "td": "Anota TD"},
    "nhl": {"sog": "Tiros a puerta", "goals": "Goles", "ast": "Asistencias", "pts": "Puntos", "blk": "Tiros bloqueados",
            "hits": "Golpes (hits)", "saves": "Atajadas (portero)"},
}
# Mínimo promedio para mostrar a un jugador en esa estadística (evita listas de suplentes)
MIN_MEAN = {"pass_yds": 120, "pass_td": 0.5, "cmp": 10, "pass_att": 15, "rush_yds": 12, "rush_att": 4, "rec": 1.2,
            "rec_yds": 12, "rr_yds": 20, "td": 0.12, "sog": 0.8, "goals": 0.08, "ast": 0.12, "pts": 0.2, "blk": 0.4,
            "hits": 0.5, "saves": 15}
PASS = ("pass_yds", "pass_td", "cmp", "pass_att")   # NFL: el rival se mide por lo que concede a los quarterbacks


# ------------------------------------------------------------------ descarga de boxscores
def _num(x):
    try:
        return float(str(x).split("-")[0])
    except ValueError:
        return 0.0


def _toi(x):
    try:
        m, s = str(x).split(":")
        return int(m) + int(s) / 60
    except ValueError:
        return 0.0


def _parse(sport: str, j: dict) -> list:
    rows = {}
    for t in (j.get("boxscore") or {}).get("players", []):
        team = t["team"]["abbreviation"]
        for st in t.get("statistics", []):
            keys, cat = st.get("keys") or [], st.get("name")
            for a in st.get("athletes", []):
                if not a.get("stats"):
                    continue
                v = dict(zip(keys, a["stats"]))
                aid = a["athlete"]["id"]
                r = rows.setdefault(aid, {"id": aid, "name": a["athlete"]["displayName"], "team": team, "g": "", "s": {}})
                s = r["s"]
                if sport == "nfl":
                    if cat == "passing":
                        c, att = (v.get("completions/passingAttempts") or "0/0").split("/")
                        s.update(pass_yds=_num(v.get("passingYards")), pass_td=_num(v.get("passingTouchdowns")),
                                 cmp=_num(c), pass_att=_num(att))
                        r["g"] = "QB"
                    elif cat == "rushing":
                        s.update(rush_yds=_num(v.get("rushingYards")), rush_att=_num(v.get("rushingAttempts")),
                                 rush_td=_num(v.get("rushingTouchdowns")))
                    elif cat == "receiving":
                        s.update(rec=_num(v.get("receptions")), rec_yds=_num(v.get("receivingYards")),
                                 rec_td=_num(v.get("receivingTouchdowns")), tgt=_num(v.get("receivingTargets")))
                else:
                    if cat == "goalies":
                        s.update(saves=_num(v.get("saves")), toi=_toi(v.get("timeOnIce")))
                        r["g"] = "G"
                    else:
                        g, ast = _num(v.get("goals")), _num(v.get("assists"))
                        s.update(goals=g, ast=ast, pts=g + ast, sog=_num(v.get("shotsTotal")), blk=_num(v.get("blockedShots")),
                                 hits=_num(v.get("hits")), toi=_toi(v.get("timeOnIce")))
                        r["g"] = {"forwards": "F", "defenses": "D"}.get(cat, "SK")
    out = []
    for r in rows.values():
        s = r["s"]
        if sport == "nfl":
            if not any(s.get(k) for k in ("pass_att", "rush_att", "tgt", "rec")):
                continue
            s["rr_yds"] = s.get("rush_yds", 0) + s.get("rec_yds", 0)
            s["td"] = s.get("rush_td", 0) + s.get("rec_td", 0)
            r["g"] = r["g"] or "SK"
        elif s.get("toi", 0) <= 0:
            continue
        out.append([r["id"], r["name"], r["team"], r["g"], {k: round(v, 2) for k, v in s.items()}])
    return out


def update(sport: str, games: list[dict]) -> dict:
    folder = DATA / f"{sport}_box"
    box, fetched = store.load(folder)
    # NHL: el último partido de cada equipo se vuelve a pedir si no dice el puesto de sus jugadores (antes no se guardaba)
    last = {t: i for i, b in sorted(box.items(), key=lambda x: x[1]["date"]) for t in (b["home"], b["away"])} if sport == "nhl" else {}
    blank = {i for i in last.values() if any(p[3] == "SK" for p in box[i]["p"])}
    todo = [g for g in games if g["done"] and (g["id"] not in box or g["id"] in blank) and g.get("season_type") != 1 and not respaldo.is_backup(g["id"])]

    def one(g):
        j = espn.summary(PATH[sport], g["id"])
        return g, safe(_parse, sport, j) if j else None

    with ThreadPoolExecutor(8) as ex:
        for g, pl in ex.map(one, todo):
            if pl:
                box[g["id"]] = {"date": g["date"], "home": g["home"], "away": g["away"], "p": pl}
    if todo:
        store.save(folder, box, fetched)
    print(f"Props {sport.upper()}: {len(todo)} boxscores nuevos, {len(box)} en caché")
    return box


def injuries(sport: str) -> dict:
    return espn.injuries(PATH[sport])


# ------------------------------------------------------------------ modelo
def _lines(v):
    """Líneas .5 más altas que supera con 85% / 75% / 50%."""
    out, k, p = {}, 0, prob(v, 0.5)
    for q, key in ((0.85, "l85"), (0.75, "l75"), (0.5, "l50")):
        while p >= q:
            k += 1
            p = prob(v, k + 0.5)
        out[key] = k - 0.5 if k else None
    return out


def _over(mean, disp, line, z=0.0, half=0):
    """P(superar la línea): binomial negativa, menos una parte `z` de partidos en blanco o, con `half`, a medias: 1 = repartidos
    por igual entre 0 y lo normal, 2 = más cerca del 0. Las mismas cuentas que nbOver en la página."""
    k = math.floor(line)
    if mean <= 0:
        return 0.0
    m = mean / (1 - z * (half / (half + 1) if half else 1))
    p = poisson.sf(k, m) if disp <= 1.0001 else nbinom.sf(k, m / (disp - 1), 1 / disp)
    return float((1 - z) * p + (z * max(0.0, 1 - (k + 1) / (math.floor(m) + 1)) ** half if half else 0))


def prob(v, line):
    """P(superar la línea) de una estadística ya proyectada."""
    return _over(v["mean"], v["disp"], line, v.get("z", 0), v.get("half"))


def build(sport: str, box: dict, cutoff: str | None = None) -> tuple[dict, dict]:
    """Historial por jugador (antes de cutoff) y lo que se sabe de la liga: `usual`, lo normal, y `rival`, lo que concede cada
    equipo; en la NHL, además, `rink` (nhl_lines.league)."""
    games = sorted((b for b in box.values() if cutoff is None or b["date"] < cutoff), key=lambda b: b["date"])
    hist: dict[str, dict] = {}
    allowed: dict[tuple, list] = {}  # NFL: (equipo_defensor, stat) -> valores por partido
    for b in games:
        tot: dict[tuple, float] = {}
        att: dict[str, float] = {}   # pases que lanzó cada equipo
        for _, _, team, _, s in b["p"]:
            att[team] = att.get(team, 0) + s.get("pass_att", 0)
        for pid, name, team, grp, s in b["p"]:
            h = hist.setdefault(pid, {"g": grp, "rows": [], "led": [], "qb": 0})
            h.update(team=team, name=name, g=h["g"] if grp == "SK" else grp)
            h["rows"].append((b["date"], s))
            h["qb"] += s.get("pass_att", 0) - s.get("rush_att", 0) - s.get("tgt", 0)
            if s.get("pass_att", 0) * 2 >= att[team] > 0:
                h["led"].append((b["date"], s))
            opp = b["away"] if team == b["home"] else b["home"]
            for st, v in s.items() if sport == "nfl" else ():
                if st in LABELS["nfl"] and (grp == "QB" or st not in PASS):
                    tot[(opp, st)] = tot.get((opp, st), 0) + v
        for k, v in tot.items():
            allowed.setdefault(k, []).append(v)
    if sport == "nhl":
        return hist, nhl_lines.league([(b["home"], b["away"]) for b in games], np.stack([nhl_lines.totals(b) for b in games]))
    for h in hist.values():
        h["qb"] = h["qb"] > 0   # lanza más de lo que corre o recibe: es quarterback, y no otro con un pase suelto
        if h["qb"]:
            h["rows"] = h["led"]
    # factor del rival: últimos 8 partidos, relativo a la liga, a medias
    league: dict[str, list] = {}
    for (_, st), vals in allowed.items():
        league.setdefault(st, []).extend(vals[-8:])
    lg_mean = {k: sum(v) / len(v) for k, v in league.items() if v}
    rival = {}
    for (team, st), vals in allowed.items():
        v, m = vals[-8:], lg_mean.get(st)
        if m and len(v) >= 3:
            rival[(team, st)] = min(1.2, max(0.8, 1 + 0.5 * (sum(v) / len(v) / m - 1)))
    means: dict[str, list] = {}
    for h in hist.values():
        if len(h["rows"]) >= 6:
            for st in LABELS["nfl"]:
                xs = [s.get(st, 0) for _, s in h["rows"][-20:]]
                if (m := sum(xs) / len(xs)) >= MIN_MEAN[st]:
                    means.setdefault(st, []).append(m)
    return hist, {"rival": rival, "usual": {st: sum(v) / len(v) for st, v in means.items()}}


def project_nfl(h: dict, opp: str, lg: dict, gone: float = 0.0) -> dict:
    """Lo que se espera de un jugador en cada estadística: mean, disp, z y half. `gone`: lo que falta de su quarterback de siempre."""
    if len(h["rows"]) < 3:
        return {}
    seen, table, out = nfl_lines.use(h["rows"], h["qb"]), nfl_lines.QB if h["qb"] else nfl_lines.SK, {}
    for st in table:
        if seen[0][st] >= MIN_MEAN[st] * 0.8:
            keep = 1 if h["qb"] else 1 - quarterbacks.MATES.get(st, 0) * gone
            mean, d, z = nfl_lines.curve(st, seen, lg["usual"].get(st) or max(seen[0][st], 0.01), lg["rival"].get((opp, st), 1.0), len(h["rows"]), h["qb"], keep)
            out[st] = {"mean": round(mean, 2), "disp": round(d, 2), "z": round(z, 3), **({"half": 1} if h["qb"] and st in nfl_lines.HALF else {})}
    return out


def project_nhl(h: dict, g: dict, side: str, lg: dict) -> dict:
    """Lo mismo para la NHL. `g`: el partido; `side`: con quién juega, "home" o "away"."""
    if len(h["rows"]) < 3:
        return {}
    goalie, usual = h["g"] == "G", lg["usual"] * nhl_lines.SPOT.get(h["g"], 1)
    rate, mins = nhl_lines.use(np.array([[s.get(k, 0) for k in nhl_lines.STATS] for _, s in h["rows"]], float), np.array([s["toi"] for _, s in h["rows"]]), usual)
    mins = 60 if goalie else mins
    team, opp = (g[k] for k in (("home", "away") if side == "home" else ("away", "home")))
    around = nhl_lines.around(lg, team, opp, None if g.get("neutral") else g["home"])
    home = 0 if g.get("neutral") else 0.5 if side == "home" else -0.5
    return {st: nhl_lines.curve(st, rate[j], mins, usual[j], *(x[j] for x in around), home, bool(g.get("post")))
            for j, st in enumerate(nhl_lines.STATS) if (st == "saves") == goalie and rate[j] * mins >= MIN_MEAN[st] * 0.8}


STALE = timedelta(days=21)


def attach(sport: str, data: dict, box: dict) -> int:
    hist, lg = build(sport, box)
    inj = injuries(sport)
    # último partido de cada equipo -> quién juega
    last: dict[str, dict] = {}
    for b in sorted(box.values(), key=lambda b: b["date"]):
        for t in (b["home"], b["away"]):
            last[t] = b
    n = 0
    for g in data.get("games", []):
        players = {"home": [], "away": []}
        starters = (g.get("model") or {}).get("starters") or {}
        for side, team, opp in (("home", g["home"], g["away"]), ("away", g["away"], g["home"])):
            b = last.get(team)
            if not b or datetime.now(timezone.utc) - when(b["date"]) > STALE:   # temporada nueva o fuente caída: ya no se sabe quién juega
                continue
            who = [(pid, name, grp) for pid, name, tm, grp, _ in b["p"] if tm == team and pid in hist]
            first = (starters if sport == "nhl" else starters.get("qb") or {}).get(side) or {}   # portero o quarterback que sale
            if sport == "nfl":
                who = [x for x in who if not hist[x[0]]["qb"] and x[0] != first.get("id")]
                if first.get("id") in hist:
                    who.insert(0, (first["id"], first["name"], "QB"))
            elif first.get("id"):
                who = [x for x in who if x[2] != "G"] + [(first["id"], first["name"], "G")] * (first["id"] in hist)
            for pid, name, grp in who:
                status = first["status"] if sport == "nfl" and pid == first.get("id") else inj.get(name, "")
                status = "" if status.lower() in ("active", "") else status
                if status.lower().startswith(espn.OUT):
                    continue
                h = hist[pid]
                made = project_nhl(h, g, side, lg) if sport == "nhl" else project_nfl(h, opp, lg, first.get("lost") or 0)
                stats = {}
                for st in LABELS[sport]:
                    if v := made.get(st):
                        xs = [s.get(st, 0) for _, s in h["rows"][-10:]][::-1]
                        stats[st] = {**v, "l10": [int(x) if float(x).is_integer() else x for x in xs], **_lines(v)}
                if stats:
                    toi = [s.get("toi") for _, s in h["rows"][-10:] if s.get("toi")]
                    players[side].append({"player_id": pid, "player": name, "team": team, "opp": opp, "home": int(side == "home"),
                                          "status": status or ("si es titular" if grp == "G" and pid != first.get("id") else ""), "games": len(h["rows"]),
                                          **({"starter": True} if grp == "G" and pid == first.get("id") else {}),
                                          "min": round(sum(toi) / len(toi), 1) if toi else None, "stats": stats})
        g["players"] = players
        n += sum(len(v) for v in players.values())
    data["stat_labels"] = LABELS[sport]
    return n
