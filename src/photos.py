"""Fotos de los jugadores.

En NBA, NFL, NHL y MLB la página las pide sola: ESPN tiene la de casi todos con el mismo número de jugador que ya usamos. Aquí
se buscan las demás, una vez por jugador, y se apuntan en data/photos.json:
- Fútbol: ESPN dice quién juega, pero casi no tiene sus fotos. Están en API-Football: con una consulta llega la plantilla de un
  equipo, y cada titular se reconoce en ella por el nombre y el dorsal.
- Tenis: ESPN tiene la de los más conocidos; las otras se buscan por el nombre en TheSportsDB.
Ante la duda no se pone ninguna y salen las iniciales: la cara de otro es peor que no tener foto.
"""
from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher

import api_football as A
import net
from common import DATA, now_ec, read_json, safe, when, write_json

FILE = DATA / "photos.json"
# teams: equipo en ESPN -> [su número en API-Football, día en que se pidió la plantilla, [[jugador, nombre, dorsal], …]]
# seen: foto -> "" si existe, o el día en que se miró y no estaba · days: fecha -> cuándo se pidieron sus partidos
# tennis: jugador en ESPN -> [enlace o "", día] · left: [día, consultas que quedaban]
EMPTY = {"teams": {}, "seen": {}, "days": {}, "tennis": {}, "left": []}
URL = {"a": "https://media.api-sports.io/football/players/{}.png", "e": "https://a.espncdn.com/i/headshots/soccer/players/full/{}.png",
       "t": "https://a.espncdn.com/i/headshots/tennis/players/full/{}.png"}
GREY = 5192                  # lo que pesa el dibujo gris que API-Football pone a quien no tiene foto
RESERVE, PER_RUN = 55, 8     # consultas del día que no se tocan (bajas, liquidar, y el calendario si ESPN falla) y plantillas por actualización: deja 10 por minuto
AHEAD = timedelta(hours=36)  # de qué partidos se va pidiendo la plantilla
SQUAD_DAYS, AGAIN = 60, 30   # días que vale una plantilla, y días hasta volver a buscar una foto que no estaba
LOOKS = 400                  # fotos nuevas que se miran de una vez: las de los partidos más lejanos esperan a la siguiente actualización
TENNIS_RUN = 6               # tenistas por actualización: TheSportsDB pide una pausa de 6,5 s entre consultas
LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ı": "i", "æ": "ae", "œ": "oe", "ß": "ss", "þ": "th", "'": "", "’": "", "`": ""})


def words(name) -> list[str]:
    s = unicodedata.normalize("NFKD", str(name).lower().translate(LETTERS)).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+", s)


def pick(name: str, num: int | None, squad: list) -> int | None:
    """Quién es en la plantilla («T. Harwood-Bellis», 4) el jugador que ESPN llama «Taylor Harwood-Bellis», con el 4. None si no
    está claro: con el nombre abreviado, o si solo coincide una palabra, el dorsal no puede decir otra cosa."""
    full, good = words(name), []
    for pid, short, k in squad:
        w = words(short)
        long, first = [x for x in w if len(x) > 1], [x for x in w if len(x) == 1]
        both = [x for x in long if x in full]
        if both:   # «Josh» y «Joshua» son el mismo nombre si además coincide el apellido
            both += [x for x in long if x not in full and any(y not in long and min(len(x), len(y)) > 2 and (x.startswith(y) or y.startswith(x)) for y in full)]
        number = None if num is None or k is None else num == k
        whole = bool(both) and len(both) in (len(long), len(full)) and (not first or any(x[0] in first for x in full if x not in long))
        if whole and (len(both) > 1 or number is not False):
            good.append((2 + (number is True), pid))
        elif number and (any(len(x) > 2 for x in both) or any(SequenceMatcher(None, a, b).ratio() >= 0.8 for a in long for b in full if len(a) > 3)):
            good.append((1, pid))
    top = [pid for level, pid in good if level == max(good)[0]]
    return top[0] if len(top) == 1 else None


def _old(day: str, days: int) -> bool:
    return not day or now_ec().date() - date.fromisoformat(day) > timedelta(days=days)


def _today() -> str:
    return now_ec().date().isoformat()


def _look(st: dict, codes) -> None:
    """Mira cuáles de esas fotos existen, sin descargarlas. Si el servidor de las fotos falla, no se apunta nada."""
    fails = []

    def one(c):
        if len(fails) > 2:
            return
        try:
            n = net.size(URL[c[0]].format(c[1:]))
        except net.Down:
            fails.append(c)
            return
        st["seen"][c] = "" if n and n != GREY else _today()
    todo = [c for c in dict.fromkeys(codes) if c not in st["seen"]]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, todo[:LOOKS]))


def _first(st: dict, codes) -> str | None:
    """La primera que existe."""
    return next((URL[c[0]].format(c[1:]) for c in codes if st["seen"].get(c) == ""), None)


# ------------------------------------------------------------------ fútbol
def _fixture(r: dict, slug: str) -> dict | None:
    """El mismo partido en API-Football: misma competencia, misma hora y nombres parecidos."""
    from odds_api import _sim
    at, good = when(r["date"]), []
    for g in A.day(at.astimezone(timezone.utc).date().isoformat()):
        gap = abs((g["date"] - at).total_seconds())
        if A.LEAGUES.get(g["league"]) != slug or gap > 3 * 3600:
            continue
        h, a = _sim(r["home"], g["home"]), _sim(r["away"], g["away"])
        if min(h, a) >= 0.6 or (gap <= 1200 and max(h, a) >= 0.8):
            good.append((h + a, g["id"], g))
    good.sort(reverse=True, key=lambda x: x[:2])
    return good[0][2] if good and (len(good) < 2 or good[0][0] > good[1][0]) else None


def _squads(st: dict, games: list) -> int:
    """Pide las plantillas que faltan, primero las de los partidos con alineación y luego las de los más próximos."""
    now, n = datetime.now(timezone.utc), 0
    utc = now.date().isoformat()
    soon = sorted((g for g in games if now - timedelta(hours=3) < when(g[2]["date"]) < now + AHEAD),
                  key=lambda g: (not g[0].get("lineups"), g[2]["date"]))
    lack = [g for g in soon if any(str(g[2][f"{s}_id"]) not in st["teams"] for s in ("home", "away"))]
    if st["left"] and st["left"][0] == utc and st["left"][1] <= RESERVE:
        return 0
    for d in sorted({when(r["date"]).astimezone(timezone.utc).date().isoformat() for _, _, r in lack}):
        if d > (now + timedelta(days=1)).date().isoformat() or (st["days"].get(d) and now - when(st["days"][d]) < timedelta(hours=6)):
            continue
        if A.day(d):
            st["days"][d] = now.isoformat(timespec="minutes")
            for _, slug, r in lack:
                g = safe(_fixture, r, slug) if when(r["date"]).astimezone(timezone.utc).date().isoformat() == d else None
                for s in ("home", "away") if g else ():
                    st["teams"].setdefault(str(r[f"{s}_id"]), [g[f"{s}_id"], "", []])
    for _, _, r in soon:
        for s in ("home", "away"):
            t = st["teams"].get(str(r[f"{s}_id"]))
            if not t or not t[0] or not _old(t[1], SQUAD_DAYS):
                continue
            if n >= PER_RUN or (A.left is not None and A.left <= RESERVE):
                return n
            got = A.squad(t[0])
            if got is None:   # sin clave, sin cuota o sin respuesta: otra vez será
                return n
            t[1:], n = [_today(), got or t[2]], n + 1
    return n


def soccer(fut: dict, st: dict) -> str:
    import espn_soccer as E
    from history import DIV_ESPN
    rows: dict[str, dict] = {}

    def game(m):
        slug = m["div"] if m.get("source") == "ESPN" else DIV_ESPN.get(m.get("div"))
        if not slug or not m.get("espn_id"):
            return None
        if slug not in rows:
            rows[slug] = {str(r["id"]): r for r in E.load(slug)}
        r = rows[slug].get(str(m["espn_id"]))
        return (m, slug, r) if r and r.get("home_id") and r.get("away_id") else None
    games = [g for m in fut.get("matches", []) if (g := safe(game, m))]
    new, jobs = _squads(st, games), []
    for m, slug, r in games:
        for s in ("home", "away"):
            tid = str(r[f"{s}_id"])
            t = st["teams"].get(tid) or [0, "", []]
            # la alineación, [nombre, dorsal, línea, número de ESPN, …], y la lista de «Jugadores»: la foto va donde el número y en `ph`
            xi, rows = (((m.get(k) or {}).get(s) or {}).get(w) or [] for k, w in (("lineups", "who"), ("players", "p")))
            who = [(p, 3, p[0], p[1], p[3]) for p in xi] + [(p, "ph", p["n"], p["k"], p["id"]) for p in rows]
            hits = [pick(n, k, t[2]) for _, _, n, k, _ in who]
            first = hits[:11]   # los titulares, o los que más probabilidad tienen de serlo
            if t[2] and who and sum(h is not None for h in first) < len(first) / 2:   # no es la plantilla de este equipo
                hits, st["teams"][tid] = [None] * len(who), [0, _today(), []]
            elif t[2] and first.count(None) > 1 and _old(t[1], 7):   # fichajes: se vuelve a pedir
                t[1] = ""
            for (p, key, _, _, i), h in zip(who, hits):
                own, af = [f"e{i}"], [f"a{h}"] if h else []
                jobs.append((p, key, own + af if slug.startswith("ned.") else af + own))   # las de ESPN son casi todas de la liga holandesa
    # primero la preferida de cada uno; la otra solo se mira si esa no está
    for i in (0, 1):
        _look(st, [c[i] for _, _, c in jobs if len(c) > i and all(st["seen"].get(x) for x in c[:i])])
    for p, k, c in jobs:
        p[k] = _first(st, c)
    return f"{sum(bool(p[k]) for p, k, _ in jobs)} de {len(jobs)} futbolistas, {new} plantillas nuevas ({sum(bool(t[2]) for t in st['teams'].values())} en total" + \
        (f", quedan {A.left} consultas hoy)" if A.left is not None else ")")


# ------------------------------------------------------------------ tenis
def find_tennis(name: str, tour: str) -> str | None:
    """Foto recortada en TheSportsDB del tenista con ese nombre; "" si no la tiene. Lanza `net.Down` si no contesta."""
    import sportsdb
    me, w = set(words(name)), str(name).split()
    for q in dict.fromkeys([name] + ([" ".join(w[-2:])] if len(w) > 2 else [])):   # «Chak Lam Coleman Wong» está como «Coleman Wong»
        for p in sportsdb._get("searchplayers.php", {"p": q}).get("player") or []:
            he = set(words(p.get("strPlayer")))
            if p.get("strSport") == "Tennis" and (he == me or (len(he & me) > 1 and (he <= me or me <= he))) \
                    and (p.get("strGender") or "") in ("", {"ATP": "Male", "WTA": "Female"}.get(tour.upper(), "")) and p.get("strCutout"):
                return p["strCutout"]
    return ""


def of(pids, st: dict | None = None) -> list:
    """Las fotos ya encontradas de esos tenistas; None donde no hay."""
    st = st or load()
    return [_first(st, [f"t{i}"]) or (st["tennis"].get(str(i)) or [""])[0] or None for i in pids]


def tennis(ten: dict, st: dict) -> str:
    games, asked = sorted(ten.get("matches", []), key=lambda m: m["date"]), 0
    _look(st, [f"t{i}" for m in games for i in m.get("pid") or []])
    n = 0
    for m in games:
        for i, name in zip(m.get("pid") or [], (m["p1"], m["p2"])):
            if not of([i], st)[0] and str(i) not in st["tennis"] and 0 <= asked < TENNIS_RUN:
                try:
                    st["tennis"][str(i)] = [find_tennis(name, m["tour"]), _today()]
                    asked += 1
                except net.Down:
                    asked = -1   # no contesta: en la próxima
        m["ph"] = of(m.get("pid") or [None, None], st)
        n += sum(map(bool, m["ph"]))
    return f"{n} de {2 * len(games)} tenistas"


def load() -> dict:
    """Lo guardado, sin lo que no tenga su forma (un dato roto no puede dejar la página sin fotos) ni lo que toca volver a mirar."""
    day = lambda d: d == "" or date.fromisoformat(d)  # noqa: E731
    fits = {"teams": lambda t: len(t) == 3 and day(t[1]) and not (t[1] and _old(t[1], 2 * SQUAD_DAYS)) and all(len(p) == 3 for p in t[2]),
            "seen": lambda d: day(d) and not (d and _old(d, AGAIN)),
            "tennis": lambda t: len(t) == 2 and date.fromisoformat(t[1]) and isinstance(t[0], str) and (t[0] or not _old(t[1], AGAIN)),
            "days": lambda d: datetime.now(timezone.utc) - when(d) < timedelta(days=2)}
    got = read_json(FILE, EMPTY)
    return {**{k: {i: v for i, v in got[k].items() if safe(ok, v)} for k, ok in fits.items()},
            "left": got["left"] if [type(x) for x in got["left"]] == [str, int] else []}


def run(fut: dict | None, ten: dict | None) -> None:
    st, said = load(), []
    try:
        for fn, data in ((soccer, fut), (tennis, ten)):
            if data and data.get("matches"):
                said.append(fn(data, st))
    finally:
        if A.left is not None:
            st["left"] = [datetime.now(timezone.utc).date().isoformat(), A.left]
        write_json(FILE, st)
    print("Fotos:", "; ".join(said) or "sin partidos")
