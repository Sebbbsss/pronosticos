"""Tabla de posiciones de cada liga, para la pestaña «Posiciones» de la página.

La oficial la da ESPN, con las sanciones, los desempates y las zonas de cada liga (Champions, descenso...). Las de las ligas que
ESPN no tiene se calculan con los resultados guardados. Con esos mismos resultados se separa lo que hizo cada equipo en casa y
fuera, y solo se enseña si suma lo que dice la tabla oficial. En data/standings.json queda la última oficial de cada liga, por si
ESPN no responde.

En site/data/tables.json, `g` son las tablas y `m` los partidos: la tabla y la fila del local (h) y del visitante (a), y `o` si es una
copa y la tabla es la de su liga. Una fila de fútbol es [equipo, escudo, zona, puntos, jugados, ganados, empatados, perdidos, goles a
favor, en contra] y esos seis números en casa (más los de fuera, si no son el resto). Una de EE. UU.: [equipo, logo, zona, 1 si ya está
en los playoffs o 2 si ya no puede, ganados, perdidos, empatados (NFL) o perdidos en la prórroga (NHL), puntos (NHL), partidos de
distancia con el mejor de la tabla (NBA y MLB), racha, últimos 10, diferencia, y ganados, perdidos y empatados en casa y fuera].
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import espn
import form
import net
from common import DATA, SITE_DATA, now_ec, read_json, safe, write_json
from history import DIV_ESPN, US_PATH, _ek

URL = espn.BASE.replace("/site/v2/", "/v2/")
FILE = DATA / "standings.json"
KEEP = 4                          # días que se sigue enseñando la última oficial si ESPN deja de darla
# Ligas de football-data que ESPN no tiene: mes en que empieza la temporada. En Rumanía, pasada la jornada 30, los puntos se
# parten por la mitad: desde ahí ya no se puede calcular
CALC = {"POL": 7, "ROU": 7, "SWZ": 7, "FIN": 1, "IRL": 1}
LAST = {"ROU": 30}
# Ligas de TheSportsDB que sí están en ESPN, y las que juegan dos torneos por temporada (sumarlos no es la tabla de ninguno)
SDB_ESPN = {"4336": "gre.1", "4338": "bel.1", "4339": "tur.1", "4344": "por.1", "4347": "swe.1", "4350": "mex.1", "4355": "rus.1", "4358": "nor.1",
            "4359": "chn.1", "4432": "uru.1", "4621": "aut.1", "4627": "chi.1", "4633": "jpn.1", "4668": "ksa.1", "4686": "ecu.1", "4687": "par.1"}
TWO = {"4806", "4900", "4951", "4957", "5072"}
# Lo que dice ESPN de cada puesto -> lo que se enseña y su tono: x baja, y puede bajar; los demás (None), de la a a la d según salen
ZONES = [(re.compile(p), t, k) for p, t, k in (
    (r"relegat.*play-?offs?", "Repechaje por no descender", "y"), (r"relegat", "Descenso", "x"), (r"eliminated", "Eliminado", "x"),
    (r"third-placed|3rd placed|best 8", "Pasan los mejores terceros", None), (r"runners-up", "Repechaje para los mejores segundos", None),
    (r"promotion play-?offs?", "Repechaje de ascenso", None), (r"promot", "Ascenso", None),
    (r"championship play-?offs?", "Fase por el título", None), (r"european play-?offs?", "Fase por un cupo europeo", None),
    (r"champions league qualif", "Previa de la Champions", None), (r"champions league", "Champions League", None),
    (r"europa league qualif", "Previa de la Europa League", None), (r"europa league", "Europa League", None),
    (r"conference league qualif", "Previa de la Conference", None), (r"conference league", "Conference League", None),
    (r"playoffs - seeded", "Repechaje como cabeza de serie", None), (r"sudamericana ko play-?offs?", "Repechaje de la Sudamericana", None),
    (r"knockout phase play-?offs?|\bko play-?offs?|world cup play-?offs?|confederation play-?offs?|afc play-?off", "Repechaje", None),
    (r"round of 32", "Dieciseisavos de final", None), (r"round of 16", "Octavos de final", None), (r"quarter-?final", "Cuartos de final", None),
    (r"world cup", "Mundial", None), (r"round one", "Playoffs, primera ronda", None), (r"wild card", "Playoffs, partido previo", None),
    (r"play-?offs?", "Playoffs", None))]
GROUPS = {"eastern conference": "Conferencia Este", "western conference": "Conferencia Oeste", "east region": "Zona Este", "west region": "Zona Oeste",
          "american football conference": "Conferencia AFC", "national football conference": "Conferencia NFC", "american league": "Liga Americana", "national league": "Liga Nacional",
          "league phase": "Fase de liga", "group championship": "Grupo por el título", "group relegation": "Grupo por no descender"}
# Quién entra en los playoffs de EE. UU.: (hasta qué puesto de la conferencia, texto). En la NHL depende de la división (_nhl)
SEEDS = {"NBA": ((6, "Playoffs"), (10, "Play-in")), "NFL": ((4, "Playoffs, líder de su división"), (7, "Playoffs, comodín")),
         "MLB": ((3, "Playoffs, líder de su división"), (6, "Playoffs, comodín")),
         "NHL": ((0, "Playoffs, entre los 3 primeros de su división"), (0, "Playoffs, comodín"))}
# Los nombres de más de 14 letras no caben en el celular y salen con el corto de ESPN, menos estos, que están mal o no se entienden
BRIEF = {"Spurs": "Tottenham", "Sanfreece": "Sanfrecce", "S Bratislava": "Slovan", "Macccabi PT": "Maccabi PT", "Deportivo": "", "Queens": "", "ENP": ""}
CLINCH = {"e": 2, "x": 1, "y": 1, "z": 1, "*": 1}   # 1: ya está en los playoffs; 2: ya no puede entrar


# ------------------------------------------------------------------ las oficiales, de ESPN
def _groups(j: dict, path: tuple = ()) -> list:
    """Cada tabla de la respuesta con el nombre de los grupos en los que está (liga, conferencia, división)."""
    path, st = (*path, j.get("name") or ""), j.get("standings") or {}
    return ([(path, st)] if st.get("entries") else []) + [g for c in j.get("children") or [] for g in _groups(c, path)]


def _title(name: str, alone: bool) -> str:
    """Nombre del grupo, en español. El de una liga con una sola tabla es el de la propia liga y no se repite."""
    low = re.sub(r"[^\w\s,.-]+|\s+", " ", name.lower()).strip()
    if t := next((v for k, v in GROUPS.items() if low.endswith(k)), None):
        return t
    if m := re.search(r"(?:lea\w+ ([a-d]), |(northern|southern) )?group (\w{1,2})$", low):
        return (f"Liga {m[1].upper()}, grupo " if m[1] else {"northern": "Norte, grupo ", "southern": "Sur, grupo "}.get(m[2], "Grupo ")) + m[3].upper()
    if m := re.search(r"apertura|clausura", low):
        return m[0].capitalize()
    return "" if alone else name.strip()


def _zones(notes: list) -> tuple[list, list]:
    """Las zonas de una tabla ([texto, tono]) y la de cada puesto, a partir de los avisos de ESPN en el orden de la tabla."""
    zones, of = [], []
    for d in notes:
        low = (d or "").lower()
        z = None if not low or re.match(r"[a-d]\b[^:]*:", low) else next(((t, k) for p, t, k in ZONES if p.search(low)), None)   # «A: ...; B: ...» depende del grupo
        if low and not z:
            print(f"Posiciones: zona sin traducir, no se enseña: {d}")
        if z and z[0] not in [t for t, _ in zones]:
            zones.append([z[0], z[1] or "abcd"[min(sum(k in "abcd" for _, k in zones), 3)]])
        of.append([t for t, _ in zones].index(z[0]) if z else None)
    return zones, of


def _brief(t: dict) -> str:
    """Nombre que cabe en la tabla. Los que ESPN corta a mitad de palabra («Deportes San» por Santa Cruz) se quedan enteros."""
    full, s = t["displayName"].strip(), (t.get("shortDisplayName") or "").strip()
    s = "" if re.search(re.escape(s) + r"\w", full) else BRIEF.get(s, s)
    return s if s and len(full) > 14 else full


def _soccer(e: dict) -> tuple:
    x = {s["name"]: s.get("value") for s in e["stats"]}
    t, n = e["team"], [int(x[k]) for k in ("gamesPlayed", "wins", "ties", "losses", "pointsFor", "pointsAgainst")]
    return x["rank"], (e.get("note") or {}).get("description"), [str(t["id"]), t["displayName"].strip(), form.short((t.get("logos") or [{}])[0].get("href")), None, int(x["points"]), *n]


def _us(e: dict, sport: str) -> dict:
    x = {s["name"]: s for s in e["stats"]}
    val, t = lambda k: x.get(k, {}).get("value"), e["team"]  # noqa: E731
    rec = lambda k: [int(i) for i in x[k]["displayValue"].split(",")[0].split("-")]   # «13-2-2» o «7-3-0, 0 PTS»  # noqa: E731
    s = re.fullmatch(r"(W|L|T|OTL?|SOL?)(\d+)", (x.get("streak") or {}).get("displayValue") or "")
    hockey, ties = sport == "NHL", val("otLosses") if sport == "NHL" else val("ties") if sport == "NFL" else None
    return {"seed": val("playoffSeed"), "pts": val("points"), "gp": val("gamesPlayed"), "rw": val("regWins"), "row": [
        t["abbreviation"], t["shortDisplayName"].strip(), (t.get("logos") or [{}])[0].get("href"), None, CLINCH.get((x.get("clincher") or {}).get("displayValue"), 0),
        int(val("wins")), int(val("losses")), None if ties is None else int(ties), int(val("points")) if hockey else None, None,
        {"W": "G", "L": "P", "T": "E"}.get(s[1], "PP") + s[2] if s else None, "-".join(map(str, rec("Last Ten Games"))) if "Last Ten Games" in x else None,
        round(val("differential"), 1) if sport == "NBA" else int(val("pointDifferential")), rec("Home"), rec("Road")]}


def _nhl(rows: list) -> dict:
    """Quién entra en los playoffs de la NHL: los tres primeros de cada división y los dos mejores de los demás de la conferencia."""
    order, by, best, rest = lambda r: (-r["pts"], r["gp"], -r["rw"]), defaultdict(list), {}, []  # noqa: E731
    for r in rows:
        by[r["div"]].append(r)
    for d in by.values():
        d.sort(key=order)
        best |= {r["row"][0]: 0 for r in d[:3]}
        rest += d[3:]
    return best | {r["row"][0]: 1 for r in sorted(rest, key=order)[:2]}


def _official(path: str, j: dict) -> dict | None:
    """Las tablas de una liga, ya limpias. None si no hay, si están a cero o si son de una temporada que ya acabó."""
    gs, sport = _groups(j), next((k for k, v in US_PATH.items() if v == path), None)
    if not gs:
        return None
    st, today = gs[0][1], now_ec().date()
    season = next(s for s in j["seasons"] if s["year"] == st["season"])
    phase = next((t for t in season.get("types") or [] if str(t.get("id")) == str(st.get("seasonType"))), season)
    if date.fromisoformat(season["endDate"][:10]) < today - timedelta(days=7) or (sport and str(st.get("seasonType")) == "1"):   # 1: pretemporada
        return None
    out = []
    if sport:
        conf = defaultdict(list)
        for p, g in gs:
            conf[p[1]] += [{**_us(e, sport), "div": p[-1]} for e in g["entries"]]
        for name, rows in conf.items():
            rows.sort(key=lambda r: r["seed"])
            of = _nhl(rows) if sport == "NHL" else {r["row"][0]: next((i for i, (n, _) in enumerate(SEEDS[sport]) if r["seed"] <= n), None) for r in rows}
            diff = lambda r: r["row"][5] - r["row"][6]  # noqa: E731
            top = max(map(diff, rows))
            for r in rows:
                r["row"][3] = of.get(r["row"][0])
                if sport in ("NBA", "MLB"):   # partidos de distancia: ESPN los da con el primero de la división
                    r["row"][9] = (top - diff(r)) / 2
            out.append({"n": _title(name, False), "z": [[t, "ab"[i]] for i, (_, t) in enumerate(SEEDS[sport])], "r": [r["row"] for r in rows]})
        played = sum(r[5] + r[6] for t in out for r in t["r"])
    else:
        for p, g in gs:
            rows = sorted((_soccer(e) for e in g["entries"]), key=lambda r: r[0])
            zones, of = _zones([d for _, d, _ in rows])
            for (_, _, r), z in zip(rows, of):
                r[3] = z
            brief = {str(e["team"]["id"]): _brief(e["team"]) for e in g["entries"]}
            twice = Counter(brief.values())
            out.append({"n": _title(p[-1], len(gs) == 1), "z": zones, "r": [r for _, _, r in rows], "s": {i: s for i, s in brief.items() if twice[s] == 1}})
        played = sum(r[5] for t in out for r in t["r"])
    return {"at": now_ec().isoformat(timespec="minutes"), "from": phase["startDate"][:10], "to": phase["endDate"][:10], "g": out} if played else None


def _ask(paths: list) -> dict:
    """Tablas oficiales de esas ligas: las de ahora o, si ESPN no responde, las últimas que dio."""
    saved = read_json(FILE, {})
    with ThreadPoolExecutor(4) as ex:   # con level=3 vienen también las divisiones
        got = list(ex.map(lambda p: net.try_fetch(f"{URL}/{p}/standings", None if p.startswith("soccer/") else {"level": 3}), paths))
    for p, j in zip(paths, got):
        if j and (t := safe(_official, p, j)):
            saved[p] = t
    old = (now_ec() - timedelta(days=KEEP)).isoformat()
    saved = {p: t for p, t in saved.items() if isinstance(t, dict) and isinstance(t.get("g"), list) and str(t.get("at")) > old}
    write_json(FILE, saved)
    return {p: saved[p] for p in paths if p in saved}


# ------------------------------------------------------------------ con los resultados guardados
def _tally(games: list) -> tuple[dict, dict]:
    """Lo que hizo cada equipo en casa y lo que hizo fuera: [jugados, ganados, empatados, perdidos, goles a favor, en contra]."""
    out = defaultdict(lambda: [0] * 6), defaultdict(lambda: [0] * 6)
    for g in games:
        for x, me, f, c in ((out[0], g["h"], g["hg"], g["ag"]), (out[1], g["a"], g["ag"], g["hg"])):
            x[me] = [p + q for p, q in zip(x[me], (1, f > c, f == c, f < c, f, c))]
    return out


def _played(slug: str, t: dict) -> list:
    """Los partidos guardados de esa fase, con los equipos por su id de ESPN: los de ESPN y los que solo tenga football-data."""
    import espn_soccer as E
    from football import namer
    out = [{"day": form._day(r["date"]), "h": str(r["home_id"]), "a": str(r["away_id"]), "hg": r["hg"], "ag": r["ag"]}
           for r in E.load(slug) if r.get("done") and r.get("hg") is not None and r.get("ag") is not None]
    div = next((d for d, s in DIV_ESPN.items() if s == slug), None)
    if fd := form._fd_games(div) if div else []:
        days, name = defaultdict(list), namer(sorted({g[s] for g in fd for s in "ha"}))
        ids = {name(r[1]): r[0] for g in t["g"] for r in g["r"]}
        for g in out:
            days[g["h"], g["a"]].append(date.fromisoformat(g["day"]))
        for g in fd:
            h, a = ids.get(g["h"]), ids.get(g["a"])
            if h and a and not any(abs((date.fromisoformat(g["day"]) - d).days) <= 3 for d in days[h, a]):
                out.append({**g, "h": h, "a": a})
    return [g for g in out if t["from"] <= g["day"] <= t["to"]]


def _split(slug: str, t: dict) -> None:
    """Añade a cada fila sus números en casa; los de fuera son el resto. A quien le falte un partido (acaba de terminar) se le
    ponen también los de fuera. Si no cuadran con la tabla oficial, no se añade nada."""
    home, away = _tally(_played(slug, t))
    rows, new = [r for g in t["g"] for r in g["r"]], []
    for r in rows:
        h, a = home[r[0]], away[r[0]]
        same = [x + y for x, y in zip(h, a)] == r[5:11]
        if abs(h[0] + a[0] - r[5]) > 1:
            return
        new.append((same, h if same else h + a))
    if sum(not s for s, _ in new) <= len(rows) / 4:
        for r, (_, x) in zip(rows, new):
            r += x


def _calc(key: str) -> list:
    """Tabla de una liga que ESPN no tiene. Puntos, diferencia de goles y goles: sin sanciones ni otros desempates."""
    import logos
    import sportsdb
    crest = defaultdict(Counter)
    if key in CALC:
        now = now_ec().date()
        start = date(now.year - (now.month < CALC[key]), CALC[key], 1).isoformat()
        games = [g for g in form._fd_games(key) if g["day"] >= start]
        ask = [{"div": key, "home": t, "away": "", "away_logo": "-"} for t in sorted({g[s] for g in games for s in "ha"})]
        logos.attach({"matches": ask})
        for x in ask:
            crest[x["home"]][x.get("home_logo")] += 1
    else:
        rows = [r for r in sportsdb.load(key[4:]) if r.get("done") and r.get("hg") is not None and r.get("ag") is not None]
        season = max((r["q"].split("/")[2] for r in rows), key=sportsdb._end, default="")
        rows = [r for r in rows if r["q"].endswith(f"/{season}")]
        games = [{"day": form._day(r["date"]), "h": r["home"], "a": r["away"], "hg": r["hg"], "ag": r["ag"]} for r in rows]
        for r in rows:
            for s in ("home", "away"):   # en algunas jornadas TheSportsDB los trae cambiados de equipo: vale el que más se repite
                crest[r[s]][r.get(f"{s}_logo")] += 1
    home, away = _tally(games)
    out = []
    for t in home.keys() | away.keys():
        n = [x + y for x, y in zip(home[t], away[t])]
        out.append([t, t, form.short(next(iter(crest[t].most_common(1)), [None])[0]), None, 3 * n[1] + n[2], *n, *home[t]])
    out.sort(key=lambda r: (-r[4], r[10] - r[9], -r[9], r[1]))
    n = [r[5] for r in out]
    if len(out) < 6 or max(n) - min(n) > 4 or max(n) > LAST.get(key, 99):   # faltan resultados o ya no vale sumar
        return []
    return [{"n": "", "z": [], "r": out, "to": max(g["day"] for g in games)}]


# ------------------------------------------------------------------ la tabla de cada partido
def _where(div: str) -> tuple[list, list]:
    """Dónde está la tabla de un partido: la de su competición y, si es una copa, las ligas en las que pueden estar sus equipos."""
    import espn_soccer as E
    import sportsdb
    import wikicups
    kind, _, k = div.partition(".")
    if kind in ("sdb", "wiki"):
        up = sportsdb.TARGETS.get(k, (0, 0, []))[2] if kind == "sdb" else wikicups.CUPS[k][4]
        if up and kind == "sdb":   # y las que use otra copa del mismo país: en la de Catar también juegan equipos de segunda
            up = dict.fromkeys(up + [x for c, _, xs in sportsdb.TARGETS.values() if c == sportsdb.TARGETS[k][0] for x in xs])
        leagues = [SDB_ESPN.get(x) or f"sdb.{x}" for x in up if x not in TWO]
        return ([] if up or k in TWO else [div]), leagues
    if div in CALC:
        return [div], []
    slug, known = DIV_ESPN.get(div, div), {*DIV_ESPN.values(), *E.SLUGS.values(), *form.NAMES}
    return [slug], [] if re.fullmatch(r"[a-z]{3}\.\d", slug) else sorted(s for s in known if re.fullmatch(slug.split(".")[0] + r"\.\d", s) and s not in {DIV_ESPN[d] for d in CALC})


def _name(key: str) -> str:
    """Nombre de una liga en la página."""
    import espn_soccer as E
    import sportsdb
    import wikicups
    from football import MAIN, NEW
    if key.startswith("sdb."):
        ups = [v[2] for v in sportsdb.TARGETS.values()] + [v[4] for v in wikicups.CUPS.values()]
        level = next((u.index(key[4:]) for u in ups if key[4:] in u), 0)
        return sportsdb.TARGETS.get(key[4:], (0, ("Primera división", "Segunda división")[min(level, 1)]))[1]
    names = {DIV_ESPN.get(d, d): v[1] for d, v in {**MAIN, **NEW}.items()} | {d: NEW[d][1] for d in CALC} | {s: k[1] for k, s in E.SLUGS.items()} | form.NAMES
    return names.get(key, "")


def _seek(tables: list, ids: tuple, name: str, cup: bool) -> tuple | None:
    """En qué tabla y en qué fila está un equipo: por su id o por el número de su escudo y, si no, por su nombre."""
    from football import namer
    rows = [(i, j, r) for i, t in enumerate(tables) for j, r in enumerate(t["r"])]
    for who in filter(None, (*ids, name)):
        if hit := next(((i, j) for i, j, r in rows if who == r[0] or (who.isdigit() and who == r[2])), None):
            return hit
    hit = namer([r[1] for _, _, r in rows], 0.9 if cup else 0.6)(name)
    return next(((i, j) for i, j, r in rows if r[1] == hit), None)


def football(data: dict, page: dict) -> str:
    import espn_soccer as E
    ms = [m for m in data.get("matches") or [] if isinstance(m, dict) and m.get("home") and m.get("away")]
    got, events, used, lost = {}, {}, {}, Counter()

    def fetch(keys: list) -> None:
        """Deja en `got` las tablas de esas ligas."""
        new = [k for k in dict.fromkeys(keys) if k not in got]
        off = _ask([f"soccer/{k}" for k in new if k not in CALC and not k.startswith("sdb.")])
        for k in new:
            t = off.get(f"soccer/{k}")
            if t:
                safe(_split, k, t)
            got[k] = [{**g, "at": t["at"]} for g in t["g"]] if t else (safe(_calc, k) or []) if k in CALC or k.startswith("sdb.") else []

    def ids(m: dict, s: str) -> tuple:
        slug = DIV_ESPN.get(m["div"], m["div"])
        if m.get("espn_id") and slug not in events:
            events[slug] = {str(r["id"]): r for r in E.load(slug)}
        return str((events.get(slug, {}).get(str(m.get("espn_id"))) or {}).get(f"{s}_id") or ""), form.short(m.get(f"{s}_logo"))

    def put(k: str, i: int) -> int:
        """Número que tiene en la página la tabla `i` de la liga `k`."""
        if (k, i) not in used:
            used[k, i] = len(page["g"])
            t = got[k][i]
            s = t.get("s") or {}
            page["g"].append({**{x: v for x, v in t.items() if x != "s"}, "n": " · ".join(filter(None, (_name(k), t["n"]))), "r": [[s.get(r[0], r[1]), *r[2:]] for r in t["r"]]})
        return used[k, i]

    def one(m: dict, keys: list, cup: bool) -> bool:
        hit = {}
        for k in keys:
            for s in ("home", "away"):
                if s not in hit and (x := _seek(got[k], ids(m, s), m[s], cup)):
                    hit[s] = [put(k, x[0]), x[1]]
        if hit:
            page["m"][_ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"])] = {**{s[0]: x for s, x in hit.items()}, **({"o": 1} if cup else {})}
        return bool(hit)
    where = [safe(_where, str(m.get("div"))) or ([], []) for m in ms]
    fetch([k for w, _ in where for k in w])
    left = [(m, w[1]) for m, w in zip(ms, where) if not safe(one, m, w[0], False)]
    fetch([k for _, w in left for k in w])
    for m, w in left:
        if not safe(one, m, w, True):
            lost[m.get("league")] += 1
    return f"{len(ms) - sum(lost.values())} de {len(ms)} partidos de fútbol con tabla" + (f" (sin ella: {', '.join(f'{k} {n}' for k, n in lost.items())})" if lost else "")


def us(sport: str, data: dict, page: dict) -> str:
    games = [g for g in data.get("games") or [] if isinstance(g, dict)]
    t = _ask([US_PATH[sport]]).get(US_PATH[sport]) if games else None
    if not t:
        return ""
    base, at = len(page["g"]), {r[0]: [i, j] for i, g in enumerate(t["g"]) for j, r in enumerate(g["r"])}
    page["g"] += [{**g, "at": t["at"], "r": [r[1:] for r in g["r"]]} for g in t["g"]]
    for g in games:
        hit = {s[0]: [base + at[g[s]][0], at[g[s]][1]] for s in ("home", "away") if g.get(s) in at}
        if hit:
            page["m"][_ek(f"{sport if sport == 'NBA' else data['label']}|{g['away']} @ {g['home']}", g["date"])] = hit
    return sport


def run() -> None:
    """Lee los partidos que ya están en la página, como form.py."""
    page, fails, said = {"g": [], "m": {}}, [], []
    for name in ("futbol", "nba", "nfl", "nhl", "mlb"):
        data = read_json(SITE_DATA / f"{name}.json", {})
        try:
            said.append(football(data, page) if name == "futbol" else us(name.upper(), data, page))
        except Exception as e:   # el fallo de un deporte no deja sin esto a los demás
            fails.append(f"{name}: {type(e).__name__}: {e}")
    write_json(SITE_DATA / "tables.json", page)
    print(f"Posiciones: {len(page['g'])} tablas; {', '.join(filter(None, said))}")
    if fails:
        raise RuntimeError("; ".join(fails))


if __name__ == "__main__":
    run()
