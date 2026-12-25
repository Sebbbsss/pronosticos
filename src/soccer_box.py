"""Lo que hizo cada futbolista en cada partido, según ESPN (gratis, sin clave): si salió de titular, en qué puesto, los minutos
que jugó, sus tiros, goles, asistencias, faltas, tarjetas y atajadas.

Viene en la ficha de cada partido, en casi todas las ligas que salen en la página. Cada partido se pide una sola vez y se guarda
por meses en data/soccer_box, hasta un año: {id: {date, l: liga, t: [equipos], p: [los del local, los del visitante]}}. Cada
jugador es [número, puesto, titular, minutos, lo que hizo], y lo que hizo es una cifra por estadística, en el orden de `STATS`.
También se guarda `b`, quién estuvo en el banquillo sin jugar (solo de los últimos meses), y `g`, los goles que las casas
esperaban de cada equipo. Las ligas de las que ESPN no lleva la cuenta se apuntan con `no`, para no volver a preguntar.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import espn
import espn_soccer as E
import fair
import store
from common import DATA, american_to_decimal, devig, devig_1x2, intact, read_json, safe, when, write_json
from respaldo import is_backup

DIR = DATA / "soccer_box"
NAMES = DIR / "names.json"   # {número: [nombre, dorsal]}
STATS = {"sh": "totalShots", "sot": "shotsOnTarget", "g": "totalGoals", "a": "goalAssists", "fc": "foulsCommitted", "fs": "foulsSuffered",
         "y": "yellowCards", "r": "redCards", "sv": "saves"}
KEEP, BENCH = timedelta(days=370), 3   # lo que se guarda un partido, y meses que se guarda el banquillo: solo dice quién jugará en los próximos
PER_RUN = 200        # partidos por actualización: a quien pregunta demasiado seguido, ESPN deja de contestarle un rato
LIVE = ("59", "2000")   # casas que en la ficha de ESPN ponen las cuotas del final del partido
DIGIT = "0123456789abcdefghijklmnopqrstuvwxyz"
# Puesto: 0 portero, 1 central, 2 lateral, 3 medio, 4 mediapunta, 5 delantero; 6, no se sabe (los que salen del banquillo)
SPOT = {"G": 0, "CD": 1, "SW": 1, "D": 1, "LB": 2, "RB": 2, "WB": 2, "LWB": 2, "RWB": 2, "DM": 3, "CM": 3, "LM": 3, "RM": 3, "M": 3,
        "AM": 4, "F": 5, "CF": 5, "LF": 5, "RF": 5, "LCF": 5, "RCF": 5}


def spot(pos) -> int:
    """Puesto de ESPN («CD-L», «AM») en número."""
    return SPOT.get(str(pos or "").upper().split("-")[0], 6)


def _minute(play: dict) -> int:
    return int(re.match(r"\d+", play["clock"]["displayValue"]).group())   # «45'+2'» es el 45


def _minutes(p: dict, end: int) -> int:
    """Minutos que jugó: desde que salió hasta que lo cambiaron o lo expulsaron."""
    plays = p.get("plays") or []
    subs, red = [_minute(q) for q in plays if q.get("substitution")], [_minute(q) for q in plays if q.get("redCard")]
    since = 0 if p.get("starter") else subs.pop(0) if subs else end - 20   # sin el minuto, lo que suele jugar un suplente
    until = min([end, *(subs[:1] if p.get("subbedOut") else []), *red])
    return max(1, until - min(since, end - 1))


def _goals(j: dict) -> list | None:
    """Goles que las casas esperaban de cada equipo antes de empezar."""
    ml = lambda x: american_to_decimal((x or {}).get("moneyLine"))   # noqa: E731
    for x in [*(j.get("pickcenter") or []), *(j.get("odds") or [])]:
        p = devig_1x2([ml(x.get(k)) for k in ("homeTeamOdds", "drawOdds", "awayTeamOdds")])
        if str((x.get("provider") or {}).get("id")) in LIVE or not p[0]:
            continue
        line, over = x.get("overUnder"), devig([american_to_decimal(x.get("overOdds")), american_to_decimal(x.get("underOdds"))])[0]
        g = fair._implied_lambdas(p[0], p[2], (line, over) if over and line in (0.5, 1.5, 2.5, 3.5, 4.5) else None, (1.5, 1.2))
        return [round(float(v), 2) for v in g] if all(0.1 <= v <= 5 for v in g) else None
    return None


def _parse(j: dict) -> tuple[dict, dict] | None:
    """Lo que se guarda del partido y los nombres de sus jugadores; None si ESPN no llevó la cuenta."""
    end = 120 if j["header"]["competitions"][0]["status"]["type"].get("name") in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN") else 90
    sides, bench, names, total = {}, {}, {}, dict.fromkeys(STATS, 0)
    for t in j.get("rosters") or []:
        rows, sat = sides.setdefault(t["homeAway"], []), bench.setdefault(t["homeAway"], [])
        for p in t.get("roster") or []:
            who = p["athlete"]
            if not p.get("starter") and not p.get("subbedIn"):
                sat.append(int(who["id"]))
                continue
            s = {x["name"]: x.get("value") or 0 for x in p.get("stats") or []}
            did = [int(s.get(k, 0)) for k in STATS.values()]
            rows.append([int(who["id"]), spot((p.get("position") or {}).get("abbreviation")), int(bool(p.get("starter"))), _minutes(p, end),
                         "".join(DIGIT[min(v, 35)] for v in did)])
            shirt = str(p.get("jersey") or "")
            names[str(who["id"])] = [who.get("displayName") or who["fullName"], int(shirt) if shirt.isdigit() else None]
            for k, v in zip(STATS, did):
                total[k] += v
    # donde no lleva la cuenta, ESPN pone ceros: un partido sin tiros ni faltas no existe
    if any(sum(r[2] for r in sides.get(s, [])) != 11 for s in ("home", "away")) or total["sh"] < 5 or total["fc"] < 3:
        return None
    goals = safe(_goals, j)
    return {"p": [sides["home"], sides["away"]], "b": [bench["home"], bench["away"]], **({"g": goals} if goals else {})}, names


def load() -> tuple[dict, dict]:
    """(partidos por id, nombres por número de jugador)."""
    box, _ = store.load(DIR)
    return box, read_json(NAMES, {})


def update() -> None:
    """Pide los partidos terminados que faltan, primero los últimos. Se usan en la siguiente actualización."""
    box, names = load()
    now, had = datetime.now(timezone.utc), len(box)
    fits = lambda b: len(b.get("p") or []) == 2 or safe(when, b.get("no"))   # noqa: E731
    box = {i: b for i, b in box.items() if (at := safe(when, b["date"])) and now - at < KEEP and b.get("l") and fits(b)}
    def again(b, at):   # a veces ESPN pone los datos más tarde; y si se perdió el archivo de los nombres, vuelven con sus partidos
        return when(b["no"]) < at + timedelta(days=1) < now if b.get("no") else any(str(p[0]) not in names for rows in b["p"] for p in rows)
    todo = []
    for f in E.DIR.glob("*.*.json"):
        for i, r in intact(read_json(f, {"events": {}})["events"], "id", "date", "home_id", "away_id").items():
            at = safe(when, r["date"])
            if r.get("done") and at and now - at < KEEP and not is_backup(i) and (i not in box or again(box[i], at)):
                todo.append((at, i, f.stem, r))
    todo.sort(key=lambda x: x[0], reverse=True)

    def one(x):
        j = espn.summary(f"soccer/{x[2]}", x[1])
        return x, j and safe(_parse, j), bool(j)

    done = 0
    with ThreadPoolExecutor(4) as ex:
        for (_, i, slug, r), got, asked in ex.map(one, todo[:PER_RUN]):
            done += asked
            if asked and (got or not box.get(i, {}).get("p")):   # lo que ya se tenía no se cambia por un «no»
                b = {"date": r["date"], "l": slug, "t": [int(r["home_id"]), int(r["away_id"])]}
                box[i] = {**b, **(got[0] if got else {"no": now.isoformat(timespec="minutes")})}
                names.update(got[1] if got else {})
    if todo or len(box) != had:
        save(box, names)
    print(f"Jugadores de fútbol: {done} partidos nuevos" + (f" (faltan {len(todo) - done})" if len(todo) > done else "")
          + f", {sum('p' in b for b in box.values())} guardados y {sum('no' in b for b in box.values())} sin datos en ESPN")


def save(box: dict, names: dict) -> None:
    now = datetime.now(timezone.utc)
    old = f"{now.year - (now.month <= BENCH)}-{(now.month - BENCH - 1) % 12 + 1:02d}"   # por meses enteros: cada archivo cambia una vez
    for b in box.values():
        if b["date"][:7] <= old:
            b.pop("b", None)
    store.save(DIR, box, {})
    seen = {str(p[0]) for b in box.values() for rows in b.get("p") or [] for p in rows}
    write_json(NAMES, {k: names[k] for k in sorted(names, key=int) if k in seen})


if __name__ == "__main__":
    update()
