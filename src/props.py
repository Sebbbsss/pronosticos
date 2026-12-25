"""Props de jugadores NFL y NHL desde los boxscores de ESPN (gratis, sin clave).

Por jugador y estadística: promedio con más peso en los partidos recientes (vida media en partidos jugados),
dispersión binomial negativa sacada de su propia varianza (acercada a la de la liga), y factor del rival
(lo que concede a ese tipo de jugador frente al promedio, a medias). Juegan los que estuvieron en el último
partido de su equipo y no están Out / IR en el parte de lesiones; de los quarterbacks, solo el que sale (quarterbacks.py),
medido por los partidos que jugó de titular: con los ratos de suplente su media se quedaba un 27% corta (2.429 casos).
Salida en el mismo formato que los props de la NBA: mean, disp, l10, l85/l75/l50.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from scipy.stats import nbinom, poisson

import espn
import quarterbacks
import respaldo
import store
from common import DATA, safe, when

PATH = {"nfl": "football/nfl", "nhl": "hockey/nhl"}
HALF_LIFE = {"nfl": 6, "nhl": 15}  # en partidos del jugador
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
# Grupo de jugadores para el factor del rival
GROUP = {"pass_yds": "QB", "pass_td": "QB", "cmp": "QB", "pass_att": "QB", "rush_yds": "ALL", "rush_att": "ALL",
         "rec": "ALL", "rec_yds": "ALL", "rr_yds": "ALL", "td": "ALL", "sog": "SK", "goals": "SK", "ast": "SK",
         "pts": "SK", "blk": "SK", "hits": "SK", "saves": "G"}
# Calibración (backtest): eventos raros se acercan al promedio de la liga (partidos ficticios) y las yardas
# llevan algo más de dispersión. Sin esto el modelo decía 44% en goles / TD y pasaba 33-36%.
SHRINK_K = {"goals": 14, "ast": 9, "pts": 6, "td": 6, "pass_td": 4, "blk": 4}
DISP_MULT = {"blk": 1.2, "rec_yds": 1.15, "rush_yds": 1.1, "rr_yds": 1.1}
# Los quarterbacks, aparte: en 7.113 partidos de titular (2012-2026) sus líneas por tierra del 87% solo pasaban el 80%
DISP_QB = {"pass_yds": 1.25, "cmp": 1.1, "pass_att": 1.15, "rush_yds": 1.6, "rr_yds": 1.6, "rush_att": 1.2}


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
                        r["g"] = "SK"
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
    todo = [g for g in games if g["done"] and g["id"] not in box and g.get("season_type") != 1 and not respaldo.is_backup(g["id"])]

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
def _lines(mean, disp):
    """Líneas .5 más altas que supera con 85% / 75% / 50%."""
    out = {}
    for q, key in ((0.85, "l85"), (0.75, "l75"), (0.5, "l50")):
        best = None
        for k in range(0, int(mean * 3 + 10)):
            if _over(mean, disp, k + 0.5) >= q:
                best = k + 0.5
            else:
                break
        out[key] = best
    return out


def _over(mean, disp, line):
    k = math.floor(line)
    if mean <= 0:
        return 0.0
    if disp <= 1.0001:
        return float(poisson.sf(k, mean))
    n = mean / (disp - 1)
    return float(nbinom.sf(k, n, 1 / disp))


def build(sport: str, box: dict, cutoff: str | None = None) -> tuple[dict, dict, dict]:
    """Historial por jugador (antes de cutoff), factor del rival por estadística y dispersión de la liga."""
    games = sorted((b for b in box.values() if cutoff is None or b["date"] < cutoff), key=lambda b: b["date"])
    hist: dict[str, dict] = {}
    allowed: dict[tuple, list] = {}  # (equipo_defensor, grupo, stat) -> valores por partido
    for b in games:
        tot: dict[tuple, float] = {}
        att: dict[str, float] = {}   # pases que lanzó cada equipo
        for _, _, team, _, s in b["p"]:
            att[team] = att.get(team, 0) + s.get("pass_att", 0)
        for pid, name, team, grp, s in b["p"]:
            h = hist.setdefault(pid, {"name": name, "team": team, "g": grp, "rows": [], "led": [], "qb": 0})
            h["team"], h["name"] = team, name
            h["rows"].append((b["date"], s))
            h["qb"] += s.get("pass_att", 0) - s.get("rush_att", 0) - s.get("tgt", 0)
            if s.get("pass_att", 0) * 2 >= att[team] > 0:
                h["led"].append((b["date"], s))
            opp = b["away"] if team == b["home"] else b["home"]
            for st, v in s.items():
                if st in GROUP:
                    for g in {GROUP[st], "ALL"} if GROUP[st] == "ALL" else {GROUP[st]}:
                        if grp == g or g == "ALL":
                            tot[(opp, g, st)] = tot.get((opp, g, st), 0) + v
        for k, v in tot.items():
            allowed.setdefault(k, []).append(v)
    for h in hist.values():
        h["qb"] = h["qb"] > 0   # lanza más de lo que corre o recibe: es quarterback, y no otro con un pase suelto
        if h["qb"]:
            h["rows"] = h["led"]
    # factor del rival: últimos ~10 partidos (NFL 8), relativo a la liga, a medias
    n_last = 8 if sport == "nfl" else 12
    league: dict[tuple, list] = {}
    for (team, g, st), vals in allowed.items():
        league.setdefault((g, st), []).extend(vals[-n_last:])
    lg_mean = {k: sum(v) / len(v) for k, v in league.items() if v}
    factor = {}
    for (team, g, st), vals in allowed.items():
        v = vals[-n_last:]
        m = lg_mean.get((g, st))
        if m and len(v) >= 3:
            factor[(team, st)] = min(1.2, max(0.8, 1 + 0.5 * (sum(v) / len(v) / m - 1)))
    # dispersión típica de la liga por estadística
    disp_lg: dict[str, list] = {}
    means_lg: dict[str, list] = {}
    for h in hist.values():
        if len(h["rows"]) >= 6:
            for st in LABELS[sport]:
                xs = [s.get(st, 0) for _, s in h["rows"][-20:]]
                m = sum(xs) / len(xs)
                if m >= MIN_MEAN[st]:
                    means_lg.setdefault(st, []).append(m)
                    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
                    disp_lg.setdefault(st, []).append(max(1.0, var / m))
    dl = {st: sorted(v)[len(v) // 2] for st, v in disp_lg.items() if v}
    for st, v in means_lg.items():
        dl["_mean_" + st] = sum(v) / len(v)
    return hist, factor, dl


def project(sport, h, st, opp, factor, dl, gone=0.0):
    """`gone`: lo que falta de su quarterback de siempre (quarterbacks.lost)."""
    rows = h["rows"][-25:]
    if len(rows) < 3:
        return None
    hl = HALF_LIFE[sport]
    n = len(rows)
    w = [0.5 ** ((n - 1 - i) / hl) for i in range(n)]
    xs = [s.get(st, 0.0) for _, s in rows]
    W = sum(w)
    m = sum(wi * x for wi, x in zip(w, xs)) / W
    if m < MIN_MEAN[st] * 0.8:
        return None
    var = sum(wi * (x - m) ** 2 for wi, x in zip(w, xs)) / W * n / max(n - 1, 1)
    d_own = max(1.0, var / m) if m > 0 else 1.0
    neff = W ** 2 / sum(wi * wi for wi in w)
    d = (neff * d_own + 6 * dl.get(st, d_own)) / (neff + 6) * (DISP_QB if h["qb"] else DISP_MULT).get(st, 1.0)
    k = SHRINK_K.get(st, 0)
    if k:
        m = (neff * m + k * dl.get("_mean_" + st, m)) / (neff + k)
    mean = m * factor.get((opp, st), 1.0) * (1 if h["qb"] else 1 - quarterbacks.MATES.get(st, 0) * gone)
    return mean, d, [int(x) if float(x).is_integer() else x for x in xs[-10:]][::-1], len(rows)


STALE = timedelta(days=21)


def attach(sport: str, data: dict, box: dict) -> int:
    hist, factor, dl = build(sport, box)
    inj = injuries(sport)
    # último partido de cada equipo -> quién juega
    last: dict[str, dict] = {}
    for b in sorted(box.values(), key=lambda b: b["date"]):
        for t in (b["home"], b["away"]):
            last[t] = b
    n = 0
    for g in data.get("games", []):
        players = {"home": [], "away": []}
        for side, team, opp in (("home", g["home"], g["away"]), ("away", g["away"], g["home"])):
            b = last.get(team)
            if not b or datetime.now(timezone.utc) - when(b["date"]) > STALE:   # temporada nueva o fuente caída: ya no se sabe quién juega
                continue
            who = [(pid, name, grp) for pid, name, tm, grp, _ in b["p"] if tm == team and pid in hist]
            qb = (((g.get("model") or {}).get("starters") or {}).get("qb") or {}).get(side) or {}
            if sport == "nfl":
                who = [x for x in who if not hist[x[0]]["qb"] and x[0] != qb.get("id")]
                if qb.get("id") in hist:
                    who.insert(0, (qb["id"], qb["name"], "QB"))
            for pid, name, grp in who:
                status = qb["status"] if pid == qb.get("id") else inj.get(name, "")
                status = "" if status.lower() in ("active", "") else status
                if status.lower().startswith(espn.OUT):
                    continue
                h = hist[pid]
                stats = {}
                for st in LABELS[sport]:
                    if (st == "saves") != (grp == "G"):
                        continue
                    pr = project(sport, h, st, opp, factor, dl, qb.get("lost") or 0)
                    if not pr:
                        continue
                    mean, d, l10, ng = pr
                    stats[st] = {"mean": round(mean, 2), "disp": round(d, 2), "l10": l10, **_lines(mean, d)}
                if stats:
                    toi = [s.get("toi") for _, s in h["rows"][-10:] if s.get("toi")]
                    players[side].append({"player_id": pid, "player": name, "team": team, "opp": opp, "home": int(side == "home"),
                                          "status": status + (" · si es titular" if grp == "G" else ""), "games": len(h["rows"]),
                                          "min": round(sum(toi) / len(toi), 1) if toi else None, "stats": stats})
        g["players"] = players
        n += sum(len(v) for v in players.values())
    data["stat_labels"] = LABELS[sport]
    return n


def backtest(sport: str, box: dict, days: int = 45) -> None:
    """Calibración: con datos anteriores a cada semana, ¿cuántas veces se supera L75 / L50 y log-loss de L50?"""
    from datetime import timedelta
    dates = sorted(b["date"] for b in box.values())
    end = datetime.fromisoformat(dates[-1].replace("Z", "+00:00"))
    start = end - timedelta(days=days)
    res = {}
    wk = start
    while wk < end:
        cut = wk.strftime("%Y-%m-%dT%H:%MZ")
        nxt = (wk + timedelta(days=7)).strftime("%Y-%m-%dT%H:%MZ")
        hist, factor, dl = build(sport, box, cut)
        ses = quarterbacks.season(box, wk.date()) if sport == "nfl" else {}
        for b in box.values():
            if not (cut <= b["date"] < nxt):
                continue
            att = {t: max((s.get("pass_att", 0), pid) for pid, _, tm, _, s in b["p"] if tm == t) for t in {x[2] for x in b["p"]}}
            for pid, name, team, grp, s in b["p"]:
                if pid not in hist or (hist[pid]["qb"] and pid != att[team][1]):   # de los quarterbacks, el que jugó de titular
                    continue
                opp = b["away"] if team == b["home"] else b["home"]
                for st in LABELS[sport]:
                    if (st == "saves") != (grp == "G"):
                        continue
                    pr = project(sport, hist[pid], st, opp, factor, dl, quarterbacks.lost(ses.get(team), att[team][1]))
                    if not pr:
                        continue
                    mean, d = pr[0], pr[1]
                    L = _lines(mean, d)
                    y = s.get(st, 0)
                    r = res.setdefault(st, {"n": 0, "bins": {}})
                    r["n"] += 1
                    for line in {L["l75"], L["l50"], math.floor(mean) + 0.5} - {None}:
                        p = _over(mean, d, line)
                        bn = r["bins"].setdefault(min(int(p * 10), 9), [0, 0.0, 0])
                        bn[0] += 1; bn[1] += p; bn[2] += y > line
        wk += timedelta(days=7)
    print(f"Calibración props {sport.upper()} (últimos {days} días): prob. del modelo -> % real que pasó la línea")
    for st, r in res.items():
        cells = [f"{b[1] / b[0]:.0%}->{b[2] / b[0]:.0%}" for k, b in sorted(r["bins"].items()) if b[0] >= 40]
        print(f"  {LABELS[sport][st]:26} " + "  ".join(cells))


if __name__ == "__main__":
    import sys
    import us_sports
    for sp in sys.argv[1:] or ("nfl", "nhl"):
        games = list(us_sports.load(sp)["games"].values())
        box = update(sp, games)
        backtest(sp, box)
