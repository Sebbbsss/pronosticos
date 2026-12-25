"""Quarterback de la NFL: quién sale en el próximo partido y qué pierde su equipo si no es el de siempre.

Quién: el primero sano de la lista de titulares de ESPN. En los 986 equipo-partido de 2025 y 2026 acertó el 96%, y el 84%
cuando el titular cambiaba. Lo de antes, el que más lanzó en el último partido, acertaba el 89% y el 18%. Uno «en duda»
sale el 57% de las veces (196 casos desde 2016), así que se cuentan las dos posibilidades.

Cuánto: el nivel del equipo sale de los partidos que jugó el de siempre. Lo que falta es la parte de los pases de esta
temporada que lanzó él de más que el que sale: 0 si es él, 1 si los lanzó todos y sale un nuevo. Cada equipo pierde eso
multiplicado por OWN puntos, más si ataca bien, y el rival gana OPP. En 7.220 partidos desde 2000 el log-loss del ganador
baja de 0.6310 sin ajuste, y 0.6277 con el -3 y +1 de antes, a 0.6236 (cada temporada, con lo medido en las demás).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import espn
import net
from common import DATA, intact, read_json, safe, when, write_json

FILE = DATA / "nfl_qb.json"
OWN, ATT, OPP = 5.0, 0.6, 1.5      # puntos: los que pierde, los de más por cada punto de ataque sobre la media, los que gana el rival
DOUBT = 0.6                        # probabilidad de que juegue uno en duda
MIN_GAMES = 3                      # con menos partidos en la temporada no se sabe quién es el de siempre
# Lo que baja cada estadística de sus compañeros cuando falta del todo (2009-2026); los acarreos no cambian
MATES = {"rec": 0.05, "rec_yds": 0.085, "rr_yds": 0.07, "td": 0.25}


def _parse(j: dict) -> list:
    """[[id, nombre, estado]], del primero al último de la lista."""
    qb = next((p["qb"] for f in j["depthchart"] if (p := f.get("positions") or {}).get("qb")), None)
    return [[str(a["id"]), a["displayName"], ((a.get("injuries") or [None])[0] or {}).get("status") or ""] for a in qb["athletes"]]


def chart(teams: list[str]) -> dict[str, list]:
    """La lista de cada equipo. Si ESPN no responde vale la última guardada, hasta una semana (un partido)."""
    now = datetime.now(timezone.utc)

    def one(t: str):
        j = net.try_fetch(f"{espn.BASE}/football/nfl/teams/{t.lower()}/depthcharts")
        return t, safe(_parse, j) if j else None
    with ThreadPoolExecutor(4) as ex:
        got = {t: {"at": now.isoformat(timespec="minutes"), "qb": q} for t, q in ex.map(one, teams) if q}
    kept = {**intact(read_json(FILE, {}), "at", "qb"), **got}
    if got:
        write_json(FILE, kept)
    good = lambda e: now - when(e["at"]) < timedelta(days=7) and [[str(i), str(n), str(s)] for i, n, s in e["qb"]]  # noqa: E731
    return {t: q for t in teams if t in kept and (q := safe(good, kept[t]))}


def season(box: dict, day: date) -> dict[str, dict]:
    """{equipo: partidos de esta temporada antes de `day`, parte de los pases de cada uno y cuándo lanzó por última vez}."""
    start, out = f"{day.year - (day.month < 8)}-08-01", {}
    for b in sorted(box.values(), key=lambda b: b["date"]):
        if not start <= b["date"][:10] < day.isoformat():
            continue
        for t in (b["home"], b["away"]):
            att = {pid: (s["pass_att"], name) for pid, name, team, _, s in b["p"] if team == t and s.get("pass_att")}
            if not att:
                continue
            e, tot = out.setdefault(t, {"n": 0, "sum": {}, "names": {}, "seen": {}}), sum(v for v, _ in att.values())
            e["n"] += 1
            for pid, (v, name) in att.items():
                e["sum"][pid], e["names"][pid], e["seen"][pid] = e["sum"].get(pid, 0) + v / tot, name, (b["date"], v)
    for e in out.values():
        e["part"] = {pid: v / e["n"] for pid, v in e["sum"].items()}
    return out


def order(rows: list, inj: dict[str, str]) -> list[tuple]:
    """[(probabilidad de salir, id, nombre, estado)] de los que pueden jugar. El parte no trae a los lesionados de hace
    tiempo; la lista, sí."""
    out, left = [], 1.0
    for pid, name, st in rows:
        st = inj.get(name) or st
        st = "" if st.lower() == "active" else st
        p = 0.0 if st.lower().startswith(espn.OUT) else DOUBT if st else 1.0
        if p and left:
            out.append((left * p, pid, name, st))
            left *= 1 - p
    return [(p / (1 - left), *r) for p, *r in out]


def lost(e: dict | None, pid: str | None) -> float:
    """Lo que falta (0 a 1) si sale `pid`."""
    return max(0.0, max(e["part"].values()) - e["part"].get(pid, 0)) if e and e["n"] >= MIN_GAMES else 0.0


def points(attack: float, gone: float) -> float:
    """Puntos que deja de anotar un equipo; `attack`: su ataque frente a la media de la liga."""
    return max(0.0, OWN + ATT * attack) * gone


def starter(e: dict | None, rows: list | None, inj: dict[str, str]) -> dict | None:
    """Quién sale: {id, name, status, lost, instead}. Sin la lista de ESPN, el último que jugó y no está de baja."""
    if not rows and e:
        rows = [[p, e["names"][p], ""] for p in sorted(e["seen"], key=e["seen"].get, reverse=True)]
    can = order(rows or [], inj)
    if not can:
        return None
    _, pid, name, st = max(can, key=lambda x: x[0])
    x = {"id": pid, "name": name, "status": st, "lost": round(sum(p * lost(e, i) for p, i, *_ in can), 3)}
    if lost(e, pid):
        x["instead"] = e["names"][max(e["part"], key=e["part"].get)]
    return x


def status(teams: list[str], box: dict, day: date) -> dict[str, dict]:
    """{equipo: quién sale y qué falta} en su próximo partido."""
    ses, rows, inj = season(box, day), chart(teams), espn.injuries("football/nfl")
    return {t: x for t in teams if (x := safe(starter, ses.get(t), rows.get(t), inj))}
