"""Jugadores de cada partido de fútbol para la pestaña «Jugadores»: quién será titular, lo que se espera de él y las bajas.

Las cuentas están en soccer_lines.py y salen de los partidos guardados por soccer_box.py. Mientras no hay alineación salen los
que pueden ser titulares; cuando se confirma, solo los once. Las bajas las publica API-Football (plan gratis: hoy y mañana, y solo
en algunas ligas); quien es baja no sale en la lista, y quien está en duda sale marcado.
La página los pide aparte, al abrir la pestaña: site/data/players.json.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

import api_football as A
import espn_soccer as E
import photos
import soccer_box as B
import soccer_lines as L
from common import DATA, SITE_DATA, now_ec, read_json, safe, when, write_json
from history import DIV_ESPN, _ek

OUT = DATA / "soccer_out.json"   # bajas por fecha (UTC): {fecha: [cuándo se pidieron, {equipo: [[jugador, nombre, motivo, en duda], …]}]}
FRESH = timedelta(hours=4)       # cada cuánto las renueva API-Football
KEEP = 15                        # consultas del día que se dejan para liquidar
LIKELY = 0.2                     # con menos probabilidad de ser titular no sale en la lista
ENOUGH = 8                       # con menos jugadores conocidos la lista engañaría: se espera a la alineación
SHOW = 5                         # partidos de «Últimos 5»
# Motivo de la baja: por lo que contiene el texto en inglés, en este orden
WHY = (("red card", "expulsado"), ("yellow card", "sancionado por tarjetas"), ("suspen", "sancionado"), ("acl", "ligamento cruzado"), ("cruciate", "ligamento cruzado"),
       ("achilles", "tendón de Aquiles"), ("hamstring", "isquiotibiales"), ("knee", "rodilla"), ("ankle", "tobillo"), ("calf", "gemelo"), ("groin", "ingle"),
       ("adductor", "aductor"), ("thigh", "muslo"), ("muscle", "lesión muscular"), ("hip", "cadera"), ("foot", "pie"), ("toe", "pie"), ("heel", "talón"), ("metatars", "pie"),
       ("back", "espalda"), ("shoulder", "hombro"), ("rib", "costillas"), ("head", "golpe en la cabeza"), ("concussion", "golpe en la cabeza"), ("arm", "brazo"),
       ("wrist", "muñeca"), ("hand", "mano"), ("finger", "mano"), ("leg", "pierna"), ("shin", "pierna"), ("fibula", "pierna"), ("ill", "enfermo"), ("virus", "enfermo"),
       ("flu", "enfermo"), ("international", "con su selección"), ("national", "con su selección"), ("personal", "motivos personales"), ("rest", "descanso"),
       ("loan", "no puede jugar contra su club"), ("coach", "decisión del técnico"), ("inactive", "no disponible"), ("fitness", "falta de ritmo"))


def why(text) -> str:
    t = str(text or "").lower()
    return next((es for en, es in WHY if en in t), "lesionado")


def _missing(j: dict) -> tuple:
    p = j["player"]
    return str(j["team"]["id"]), [p["id"], p["name"], why(p.get("reason")), int("question" in str(p.get("type")).lower())]


def missing(dates: list) -> dict:
    """Bajas y dudas de esas fechas UTC: {fecha: {equipo en API-Football: [[jugador, nombre, motivo, en duda], …]}}. Solo pregunta por
    hoy y mañana, y si lo guardado tiene más de cuatro horas; si no contesta, vale lo guardado."""
    now = datetime.now(timezone.utc)
    ask = {(now + timedelta(days=i)).date().isoformat() for i in (0, 1)}
    fits = lambda r: isinstance(r[1], dict) and when(r[0]) and all(len(x) == 4 for t in r[1].values() for x in t)   # noqa: E731
    have = {d: r for d, r in read_json(OUT, {}).items() if d >= now.date().isoformat() and safe(fits, r)}
    for d in sorted(ask & set(dates)):
        if (d in have and now - when(have[d][0]) < FRESH) or (A.left is not None and A.left <= KEEP):
            continue
        got = A.injuries(d)
        if got is None:
            break
        by: dict[str, list] = {}
        for t, x in filter(None, (safe(_missing, j) for j in got)):
            if x[0] not in [y[0] for y in by.setdefault(t, [])]:
                by[t].append(x)
        have[d] = [now.isoformat(timespec="minutes"), by]
    write_json(OUT, have)
    return {d: r[1] for d, r in have.items()}


def _row(p: L.Past, pid: int, name: list, upto: int, usual: np.ndarray, what: tuple, spot: int | None = None) -> dict | None:
    """Un jugador de la lista; None si ha jugado poco para decir algo de él."""
    old = p.player(pid, upto)
    if len(old) < L.SEEN:
        return None
    u, last = L.use(p, old, usual), old[-SHOW:]
    goalie = spot == 0 if spot is not None and spot < 6 else u["mix"][0] > 0.5
    mine = ("sv",) if goalie else L.STATS[:-1]
    return {"id": pid, "n": name[0], "k": name[1], "m": round(u["mins"]), "x": {st: L.mean(st, u, *what, spot) for st in mine},
            "l": {st: "".join(B.DIGIT[int(p.x[r, L.STATS.index(st)])] for r in last) for st in mine},
            "t": [int(p.mins[r] if p.first[r] else -p.mins[r]) for r in last]}


def _likely(p: L.Past, names: dict, row, team: int, rival: int, league: str, date: str, upto: int, out: list, squad: list) -> dict:
    """Los que pueden ser titulares de un equipo, del más al menos probable, y sus bajas."""
    rows, (ids, X) = [], L.known(p, team, rival, league, date, upto)
    for pid, x in zip(ids, X):
        name, chance = names.get(str(pid)), 1 / (1 + math.exp(-float(x @ np.array(L.START))))
        if not name or chance < LIKELY:
            continue
        # con la plantilla se sabe quién es por el nombre y el dorsal; sin ella, por el nombre
        is_him = photos.pick(name[0], name[1], squad) or photos.pick(name[0], None, [[o[0], o[1], None] for o in out])
        no = next((o for o in out if o[0] == is_him), None)
        if (not no or no[3]) and (r := row(pid, name)):
            rows.append({**r, "s": round(chance, 2), **({"d": no[2]} if no else {})})
    return {"p": sorted(rows, key=lambda r: -r["s"]) if len(rows) >= ENOUGH else [], **({"o": [[o[1], o[2]] for o in out if not o[3]]} if out else {})}


def attach(fut: dict) -> int:
    """Pone en cada partido `players`: {home/away: {xi: si ya son los titulares, p: jugadores, o: bajas}}."""
    box, names = B.load()
    p, events, n = L.Past(box), {}, 0
    games = []
    for m in fut.get("matches", []):
        slug = m["div"] if m.get("source") == "ESPN" else DIV_ESPN.get(m.get("div"))
        if slug and m.get("espn_id"):
            if slug not in events:
                events[slug] = {str(r["id"]): r for r in E.load(slug)}
            if (r := events[slug].get(str(m["espn_id"]))) and r.get("home_id") and r.get("away_id"):
                games.append((m, slug, r))
    day = lambda r: when(r["date"]).astimezone(timezone.utc).date().isoformat()   # noqa: E731
    out = missing([day(r) for _, _, r in games])
    squads = photos.load()["teams"]

    def one(m: dict, slug: str, r: dict) -> dict:
        upto, now = p.before(r["date"]), {}
        usual, goals = p.usual(slug, upto), m.get("xg_market") or (m["xg_home"], m["xg_away"])
        goals = [min(max(g, 0.2), 5) for g in goals]
        for i, s in enumerate(("home", "away")):
            me, rival = int(r[f"{s}_id"]), int(r[f"{('away', 'home')[i]}_id"])
            what = (p.concedes(rival, usual, upto), 0.0 if m.get("neutral") else 0.5 - i, (goals[i], goals[1 - i]))
            row = lambda pid, name, spot=None: _row(p, pid, name, upto, usual, what, spot)   # noqa: E731
            who = ((m.get("lineups") or {}).get(s) or {}).get("who") or []
            if who:
                now[s] = {"xi": 1, "p": [x for w in who if (x := row(int(w[3]), w[:2], w[4]))]}
            else:
                af, _, squad = squads.get(str(me)) or (0, "", [])
                now[s] = _likely(p, names, row, me, rival, slug, r["date"], upto, out.get(day(r), {}).get(str(af), []), squad)
        return now
    for g in games:
        got = safe(one, *g)
        if got and any(t["p"] for t in got.values()):
            g[0]["players"], n = got, n + sum(len(t["p"]) for t in got.values())
    print(f"Jugadores de fútbol: {n} en {sum('players' in m for m, _, _ in games)} de {len(fut.get('matches', []))} partidos,",
          sum(len(t) for by in out.values() for t in by.values()), "bajas y dudas en API-Football")
    return n


def publish(fut: dict) -> dict:
    """Lo saca de futbol.json y lo escribe aparte. `d`: la dispersión de cada estadística; `e` y `w`, el número del partido en ESPN y
    su hora, para seguirlo después en el Historial (soccer_track). Devuelve lo que había."""
    games, old = {}, read_json(SITE_DATA / "players.json", {})
    for m in fut.get("matches", []):
        got = m.pop("players", None)
        if got:
            for r in (r for t in got.values() for r in t["p"]):   # lo que solo servía para la foto
                r.pop("k", None), r.get("ph") or r.pop("ph", None)
            games[_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"])] = {"e": str(m["espn_id"]), "w": m["kickoff"], **got}
    if games:   # si no se pudieron calcular, siguen los de antes
        write_json(SITE_DATA / "players.json", {"at": now_ec().isoformat(timespec="minutes"), "d": {st: t[-1] for st, t in L.LINES.items()}, "m": games})
    return old
