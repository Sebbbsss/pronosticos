"""Las líneas de los futbolistas en el Historial: si lo que decía la página antes de empezar se cumple.

De cada titular se sigue, en cada estadística, la línea más alta de la página a la que daba al menos un 75%. En marcar, asistir y ver
tarjeta, que casi nunca llegan a tanto, cuenta la probabilidad de todos los titulares. Y de quien tenía al menos un 75% de salir de
titular antes de saberse la alineación, si salió. No suman dinero: ninguna fuente gratis da su cuota.

Vale lo último que se publicó antes de empezar: `keep` lo saca del players.json anterior justo antes de cambiarlo por el nuevo.
`settle` lo cierra con lo que hizo cada uno (soccer_box), en la primera actualización después del final. De los partidos más viejos
que `SHOWN` solo queda la suma. Con prórroga o penales no cuenta: ESPN no separa lo que se hizo en los 90 minutos."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import espn_soccer as E
import soccer_box as B
from common import DATA, SITE_DATA, read_json, read_own, safe, when, write_json, write_own
from props import _over

FILE = DATA / "history" / "players.json"   # sum: {estadística: [casos, lo que decía sumado, los que pasaron]}; games: {número de ESPN: partido}
SURE = 0.75
LINES = {"sh": (0.5, 1.5, 2.5), "sot": (0.5, 1.5, 2.5), "fc": (0.5, 1.5, 2.5), "fs": (0.5, 1.5, 2.5), "sv": (1.5, 2.5, 3.5, 4.5)}   # las de la página
RARE = ("g", "a", "y")
SHOWN = 100                     # partidos que se pueden mirar uno por uno en la página
GIVE_UP = timedelta(days=4)
SIDES = ("home", "away")


def _lines(x: dict, d: dict) -> dict:
    """{estadística: [línea, probabilidad]} de un jugador."""
    out = {}
    for st, m in x.items():
        sure = [(ln, p) for ln in LINES.get(st, ()) if (p := _over(m, d.get(st, 1), ln)) >= SURE]
        if sure or st in RARE:
            ln, p = sure[-1] if sure else (0.5, _over(m, d.get(st, 1), 0.5))
            out[st] = [ln, round(float(p), 3)]
    return out


def keep(old: dict, new: dict) -> None:
    """Guarda lo que decía `old` de los partidos que ya empezaron y, donde `new` trae ya la alineación, a quién daba por titular."""
    now, h = datetime.now(timezone.utc), read_own(FILE)
    games = h.setdefault("games", {})
    fresh = {m.get("e"): m for m in (new.get("m") or {}).values() if m}

    def one(k: str, m: dict) -> None:
        if not m.get("w"):
            return   # los publicados antes del 26-12-2026 no llevaban ni la hora ni los números
        start, g = when(m["w"]), games.get(m["e"]) or {}
        if when(old["at"]) >= start or "sum" in g or ("p" in g and g["at"] == m["w"]):
            return   # ya había empezado cuando se publicó, o ya está guardado
        sure = dict(g["s"]) if g and _near(g["at"], m["w"]) else {}
        if g.get("at") != m["w"]:   # nuevo, o le cambiaron la hora: vale lo último que se dijo
            g = {"g": k.split("|")[1], "at": m["w"]}
        for s in SIDES:
            t, then = m.get(s) or {}, (fresh.get(m["e"]) or {}).get(s) or {}
            if s not in sure and not t.get("xi") and (start <= now or then.get("xi")):
                sure[s] = [[r["id"], r["s"]] for r in t.get("p", []) if r["s"] >= SURE]
        if start <= now:
            g["p"] = [[r["id"], r["n"], i, _lines(r["x"], old["d"]), *([r["ph"]] if r.get("ph") else [])]
                      for i, s in enumerate(SIDES) for r in (m.get(s) or {}).get("p", [])]
        if sure or "p" in g:
            games[m["e"]] = {**g, "s": sure}
    for k, m in (old.get("m") or {}).items():
        safe(one, k, m)
    write_own(FILE, h)


def _near(a: str, b: str) -> bool:
    return abs(when(a) - when(b)) <= timedelta(hours=12)


def _close(g: dict, b: dict) -> dict | None:
    """El partido ya cerrado; None si no cuenta."""
    if not _near(b["date"], g["at"]) or any(r[3] > 90 for rows in b["p"] for r in rows):
        return None   # se jugó otro día o hubo prórroga
    did, total, rows = {r[0]: r for t in b["p"] for r in t}, {}, []

    def add(st: str, p: float, ok: bool) -> None:
        n, said, hit = total.get(st, (0, 0, 0))
        total[st] = [n + 1, round(said + p, 3), hit + ok]
    for pid, p in (q for t in g["s"].values() for q in t):
        add("xi", p, bool(did.get(pid, [0] * 5)[2]))
    for pid, name, side, lines, *ph in g["p"]:
        r = did.get(pid)
        if not r or not r[2]:
            continue
        x = dict(zip(B.STATS, (int(c, 36) for c in r[4])))
        x["y"] = int(x["y"] + x["r"] > 0)
        for st, (ln, p) in lines.items():
            add(st, p, x[st] > ln)
            if st not in RARE:
                rows.append([name, side, st, ln, p, x[st], *ph])
    return {"g": g["g"], "at": g["at"], "rows": sorted(rows, key=lambda r: -r[4]), "sum": total} if total else None


def _add(a: dict, b: dict) -> dict:
    return {st: [round(v, 3) for v in map(sum, zip(a.get(st, (0, 0, 0)), b.get(st, (0, 0, 0))))] for st in {**a, **b}}


def settle() -> None:
    """Cierra los partidos terminados y escribe lo que enseña la página."""
    now, h, box = datetime.now(timezone.utc), read_own(FILE), B.load()[0]
    games, played, done = h.setdefault("games", {}), {}, 0

    def one(k: str, g: dict) -> bool:
        b = box.get(k) or {}
        if "p" in g and b.get("p"):
            del games[k]
            if got := _close(g, b):
                if b["l"] not in played:
                    played[b["l"]] = {r["id"]: r for r in E.load(b["l"])}
                r = played[b["l"]].get(k, {})
                games[k] = {**got, "logo": [r.get("home_logo"), r.get("away_logo")], "score": [r.get("hg"), r.get("ag")]}
                return True
        elif when(g["at"]) + GIVE_UP < now:
            del games[k]
        return False
    for k, g in list(games.items()):
        done += bool("sum" not in g and safe(one, k, g))
    closed = sorted((k for k, g in games.items() if "sum" in g), key=lambda k: when(games[k]["at"]), reverse=True)
    if closed:
        h.setdefault("since", games[closed[-1]]["at"])
    for k in closed[SHOWN:]:
        h["sum"], h["n"] = _add(h.get("sum", {}), games.pop(k)["sum"]), h.get("n", 0) + 1
    shown, total = [games[k] for k in closed[:SHOWN]], h.get("sum", {})
    for g in shown:
        total = _add(total, g["sum"])
    write_own(FILE, h)
    n, wait = h.get("n", 0) + len(shown), sum("p" in g for g in games.values())
    write_json(SITE_DATA / "players_log.json", {"since": h.get("since"), "n": n, "wait": wait, "sum": total,
                                                "games": [{a: v for a, v in g.items() if a != "sum"} for g in shown]})
    print(f"Historial de jugadores: {done} partidos cerrados ahora, {n} en total, {wait} por cerrar")
