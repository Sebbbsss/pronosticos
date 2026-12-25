"""Las líneas de los jugadores en el Historial: si lo que decía la página antes de empezar se cumple.

De cada jugador se sigue, en cada estadística, la línea más alta de la página a la que daba al menos un 75%. Lo que casi nunca llega
a tanto, como marcar o anotar un touchdown, cuenta con la probabilidad de todos. Solo vale quien jugó y, en el fútbol, quien salió de
titular; de quien tenía allí al menos un 75% de serlo antes de saberse la alineación, también si lo fue. No suman dinero: las fuentes
gratis no dan su cuota.

Vale lo último que se publicó antes de empezar: `keep` lo saca de lo que hay en la página justo antes de cambiarlo por lo nuevo.
`settle` lo cierra con lo que hizo cada uno, en la primera actualización después del final. De los partidos más viejos que `SHOWN`
solo queda la suma. En el fútbol, con prórroga o penales no cuenta: ESPN no separa lo que se hizo en los 90 minutos."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone

import espn
import soccer_box as B
from common import DATA, SITE_DATA, read_json, read_own, safe, when, write_json, write_own
from history import _n, results
from props import _over, prob
from respaldo import is_backup

SPORTS = {"futbol": "Fútbol", "nba": "NBA", "nfl": "NFL", "nhl": "NHL"}   # y su nombre en el Historial
SURE = 0.75
RARE = {"futbol": ("g", "a", "y"), "nfl": ("td",), "nhl": ("goals", "ast", "pts")}   # lo que se cuenta con todos
ALIKE = ("pra", "pr", "pa", "ra", "rr_yds")   # sumas de otras: van en la tabla, pero no en la lista de cada partido
LINES = {"sh": (0.5, 1.5, 2.5), "sot": (0.5, 1.5, 2.5), "fc": (0.5, 1.5, 2.5), "fs": (0.5, 1.5, 2.5), "sv": (1.5, 2.5, 3.5, 4.5)}   # fútbol: las de la página
SHOWN = {"futbol": 100, "nba": 40, "nfl": 32, "nhl": 40}   # partidos que se pueden mirar uno por uno en la página
GIVE_UP = timedelta(days=4)


def _file(sport: str):
    """sum: {estadística: [casos, lo que decía sumado, los que pasaron]}, de `n` partidos; games: {número de ESPN: partido}."""
    return DATA / "history" / f"players_{sport}.json"


def _games(sport: str, page: dict) -> dict:
    """Los partidos de la página: {número de ESPN: {g: nombre, at: hora, t: [equipo, equipo]}}, los equipos en el orden del nombre."""
    if sport == "futbol":   # los publicados antes del 26-12-2026 no llevaban ni la hora ni los números
        return {m["e"]: {"g": k.split("|")[1], "at": m["w"], "t": [m.get("home") or {}, m.get("away") or {}]}
                for k, m in (page.get("m") or {}).items() if m and m.get("w")}
    out = {}
    for g in page.get("games") or []:
        if g and g.get("players") and not is_backup(g["event_id"]):
            pic = [g.get(f"{s}_logo") or f"https://a.espncdn.com/i/teamlogos/{sport}/500/{g[s].lower()}.png" for s in ("away", "home")]
            out[g["event_id"]] = {"g": f"{g['away_name']} @ {g['home_name']}", "at": g["date"], "logo": pic,
                                  "t": [{"p": g["players"].get(s) or []} for s in ("away", "home")]}
    return out


def _said(sport: str, r: dict, d: dict) -> list:
    """[número, nombre, {estadística: [línea, probabilidad]}, foto] de un jugador de la página."""
    rare, out = RARE.get(sport, ()), {}
    if sport == "futbol":
        for st, m in r["x"].items():
            ps = [(ln, _over(m, d.get(st, 1), ln)) for ln in LINES.get(st, (0.5,))]
            if best := ps if st in rare else [q for q in ps if q[1] >= SURE]:
                out[st] = [best[-1][0], round(best[-1][1], 3)]
        return [r["id"], r["n"], out, r.get("ph")]
    for st, v in r["stats"].items():
        if (ln := 0.5 if st in rare else v.get("l75")) is not None:
            out[st] = [ln, round(prob(v, ln), 3)]
    return [r["player_id"], r["player"], out, r["player_id"]]


def keep(sport: str, old: dict, new: dict | None = None) -> None:
    """Guarda lo que decía la página, `old`, de los partidos que ya empezaron. En el fútbol, `new` es lo que se acaba de publicar:
    donde ya trae la alineación, se guarda a quién daba `old` por titular."""
    now, h = datetime.now(timezone.utc), read_own(_file(sport))
    games, fresh = h.setdefault("games", {}), _games(sport, new or {})

    def one(k: str, m: dict) -> None:
        start, g, at = when(m["at"]), games.get(k) or {}, when(old["at"])
        if at >= start or "sum" in g or ("p" in g and g["at"] == m["at"]):
            return   # ya había empezado cuando se publicó, o ya está guardado
        sure = dict(g.get("s") or {}) if g and _near(g["at"], m["at"]) else {}
        if g.get("at") != m["at"]:   # nuevo, o le cambiaron la hora: vale lo último que se dijo
            g = {x: m[x] for x in ("g", "at", "logo") if x in m}
        for i, t in enumerate(m["t"]) if sport == "futbol" else ():
            if str(i) not in sure and not t.get("xi") and (start <= now or (k in fresh and fresh[k]["t"][i].get("xi"))):
                sure[str(i)] = [[r["id"], r["s"]] for r in t.get("p", []) if r["s"] >= SURE]
        if start <= now:
            g = {**g, "p": [[i, *_said(sport, r, old.get("d") or {})] for i, t in enumerate(m["t"]) for r in t.get("p", [])]}
        if sure or g.get("p"):
            games[k] = {**g, **({"s": sure} if sure else {})}
    for k, m in _games(sport, old).items():
        safe(one, k, m)
    write_own(_file(sport), h)


def _near(a: str, b: str) -> bool:
    return abs(when(a) - when(b)) <= timedelta(hours=12)


def _nba() -> dict:
    """{partido: {jugador: lo que hizo}}."""
    out: dict = {}
    with (DATA / "nba" / "players.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            v = {st: float(r[st] or 0) for st in ("pts", "reb", "ast", "fg3m", "stl", "blk")}
            p, b, a = v["pts"], v["reb"], v["ast"]
            out.setdefault(r["event_id"], {})[r["player_id"]] = {**v, "pra": p + b + a, "pr": p + b, "pa": p + a, "ra": b + a}
    return out


def _did(sport: str, k: str, g: dict) -> dict | None:
    """El partido terminado: `date`, cuándo se jugó, y `did`, lo que hizo cada uno; None si todavía no se sabe."""
    R = results()
    if sport == "futbol":
        b = R._get("soccer_box", lambda: B.load()[0]).get(k) or {}
        if not b.get("p"):
            return None
        rows = [r for t in b["p"] for r in t]
        did = {r[0]: dict(zip(B.STATS, (int(c, 36) for c in r[4]))) for r in rows if r[2]} if all(r[3] <= 90 for r in rows) else {}
        for x in did.values():
            x["y"] = int(x["y"] + x["r"] > 0)
        r = R.espn_row({"div": b["l"], "eid": k, "home": "", "away": "", "when": g["at"]}) or {}
        return {"date": b["date"], "did": did, "logo": [r.get("home_logo"), r.get("away_logo")], "score": [r.get("hg"), r.get("ag")]}
    r = R.games(SPORTS[sport]).get(k) or {}
    b = {"date": r.get("date"), "did": R._get("nba_players", _nba).get(k)} if sport == "nba" else R.box(SPORTS[sport], k)
    if not b or not r.get("done"):
        return None
    did = b["did"] if sport == "nba" else {p[0]: p[4] for p in b["p"]}
    if sport == "nfl" and (gone := {p[1] for p in g["p"]} - did.keys()):   # pudo jugar sin tocar el balón: hizo 0
        if (who := R.lineup(k)) is None:
            return None
        did = {**did, **{p: {} for p in gone & who}}
    return did and {"date": b["date"], "did": did, "score": [_n(r["as"]), _n(r["hs"])]}


def _close(sport: str, g: dict, b: dict) -> dict | None:
    """El partido ya cerrado; None si no cuenta, porque se jugó otro día o hubo prórroga."""
    did, total, who = b["did"], {}, []
    if not did or not _near(b["date"], g["at"]):
        return None

    def add(st: str, p: float, ok: bool) -> None:
        n, said, hit = total.get(st, (0, 0, 0))
        total[st] = [n + 1, round(said + p, 3), hit + ok]
    for pid, p in (q for t in g.get("s", {}).values() for q in t):
        add("xi", p, pid in did)
    for side, pid, name, lines, pic in g["p"]:
        if (x := did.get(pid)) is None:
            continue
        rows = []
        for st, (ln, p) in lines.items():
            v = x.get(st) or 0
            add(st, p, v > ln)
            if st not in RARE.get(sport, ()) and st not in ALIKE:
                rows.append([st, ln, p, _n(v)])
        if rows:
            who.append([side, name, pic, sorted(rows, key=lambda r: -r[2])])
    who.sort(key=lambda w: (w[0], -len(w[3]), -w[3][0][2]))   # por equipos; en cada uno, primero de quien más se decía
    return {"g": g["g"], "at": g["at"], "logo": g.get("logo") or b["logo"], "score": b["score"], "who": who, "sum": total} if total else None


def _add(a: dict, b: dict) -> dict:
    return {st: [round(v, 3) for v in map(sum, zip(a.get(st, (0, 0, 0)), b.get(st, (0, 0, 0))))] for st in {**a, **b}}


def settle(sport: str) -> None:
    """Cierra los partidos terminados y escribe lo que enseña la página: las sumas en players_log.json y, aparte, los partidos."""
    now, h = datetime.now(timezone.utc), read_own(_file(sport))
    games, done = h.setdefault("games", {}), 0

    def one(k: str, g: dict) -> bool:
        if "p" in g and (b := _did(sport, k, g)):
            del games[k]
            if got := _close(sport, g, b):
                games[k] = got
                return True
        return False
    for k, g in list(games.items()):
        if "sum" not in g:
            done += bool(safe(one, k, g))
            if k in games and "sum" not in games[k] and when(g["at"]) + GIVE_UP < now:   # no se jugó, o su ficha no llega o no se entiende
                del games[k]
    closed = sorted((k for k, g in games.items() if "sum" in g), key=lambda k: when(games[k]["at"]), reverse=True)
    if closed:
        h.setdefault("since", games[closed[-1]]["at"])
    for k in closed[SHOWN[sport]:]:
        h["sum"], h["n"] = _add(h.get("sum", {}), games.pop(k)["sum"]), h.get("n", 0) + 1
    shown, total = [games[k] for k in closed[:SHOWN[sport]]], h.get("sum", {})
    for g in shown:
        total = _add(total, g["sum"])
    write_own(_file(sport), h)
    n, wait, log = h.get("n", 0) + len(shown), sum("p" in g for g in games.values()), SITE_DATA / "players_log.json"
    rest = {s: v for s, v in read_json(log, {}).items() if s in SPORTS}
    write_json(log, {**rest, sport: {"since": h.get("since"), "n": n, "wait": wait, "sum": total}})
    write_json(SITE_DATA / f"players_log_{sport}.json", {"games": [{a: v for a, v in g.items() if a != "sum"} for g in shown]})
    print(f"Historial de jugadores, {SPORTS[sport]}: {done} partidos cerrados ahora, {n} en total, {wait} por cerrar")
