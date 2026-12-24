"""Escudos de fútbol: los partidos de football-data no traen logo. Los que tienen id de ESPN dicen cuál es el suyo; los demás se
buscan por nombre en el caché de ESPN (misma liga primero, luego todas) o, en las ligas que ESPN no tiene, en TheSportsDB. Quedan
en data/logos.json para no repetir la búsqueda."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

import espn
import net
from common import DATA, intact, now_ec, read_json, safe, write_json
from history import DIV_ESPN
from odds_api import _n, _sim

FILE = DATA / "logos.json"
ALIAS = {"Ath Bilbao": "Athletic Club", "Ath Madrid": "Atlético Madrid", "Sociedad": "Real Sociedad", "Vallecano": "Rayo Vallecano",
         "Espanol": "Espanyol", "Celta": "Celta Vigo", "Betis": "Real Betis", "Man United": "Manchester United",
         "Man City": "Manchester City", "Nott'm Forest": "Nottingham Forest", "Wolves": "Wolverhampton Wanderers",
         "Sheffield Weds": "Sheffield Wednesday", "Sheffield United": "Sheffield United", "QPR": "Queens Park Rangers",
         "M'gladbach": "Borussia Mönchengladbach", "Ein Frankfurt": "Eintracht Frankfurt", "Leverkusen": "Bayer Leverkusen",
         "FC Koln": "FC Cologne", "Paris SG": "Paris Saint-Germain", "Inter": "Internazionale", "Milan": "AC Milan",
         "Sp Lisbon": "Sporting CP", "Sp Braga": "Braga", "Univ. Craiova": "Universitatea Craiova", "Otelul": "Otelul Galati",
         "PSV Eindhoven": "PSV Eindhoven", "Celta B": "RC Celta Fortuna",
         "Hearts": "Heart of Midlothian", "Buyuksehyr": "Istanbul Basaksehir", "La Coruna": "Deportivo", "Rennes": "Stade Rennais",
         "UNAM Pumas": "Pumas UNAM", "Los Angeles FC": "LAFC", "New York Red Bulls": "Red Bull New York",
         "Oud-Heverlee Leuven": "OH Leuven", "SK Rapid": "Rapid Vienna", "Aarhus": "AGF", "FC Copenhagen": "F.C. København", "HamKam": "Hamarkameratene",
         "Sociedad B": "Real Sociedad II", "Sp Gijon": "Sporting Gijón", "Amedspor": "Amed SFK", "Erzurumspor": "Erzurum BB",
         "Dep. Riestra": "Deportivo Riestra", "Gimnasia L.P.": "Gimnasia La Plata", "Ind. Rivadavia": "Independiente Rivadavia",
         "Wisla": "Wisła Kraków", "Zaglebie": "Zagłębie Lubin", "Sepsi Sf. Gheorghe": "Sepsi OSK", "U. Cluj": "Universitatea Cluj",
         "Urawa Reds": "Urawa Red Diamonds", "Sonderjyske": "Sønderjyske Fodbold"}

# Equipos que no están en ESPN ni en TheSportsDB: escudo de Wikipedia, comprobado a mano ("div|equipo")
MANUAL = {
    "wiki.isr|Hapoel Akko": "https://thumb.wikimedia.org/wikipedia/commons/thumb/d/d9/Acrefc.png/120px-Acrefc.png",
    "wiki.isr|Maccabi Akhi Nazareth": "https://thumb.wikimedia.org/wikipedia/en/thumb/9/97/Akhi_Nazareth_FC_AnanMaalouf.png/120px-Akhi_Nazareth_FC_AnanMaalouf.png",
    "wiki.isr|Maccabi Kiryat Gat": "https://thumb.wikimedia.org/wikipedia/en/thumb/7/71/Maccabi_Kiryat_Gat_F.C.jpg/120px-Maccabi_Kiryat_Gat_F.C.jpg",
}


def _index():
    import espn_soccer as E
    idx = {}
    for f in (DATA / "espn_soccer").glob("*.json"):
        slug = f.name.split(".json")[0]
        if slug.count(".") != 1 or "fetched" in slug:
            continue
        try:
            rows = E.load(slug)
        except Exception:
            continue
        for r in rows[-400:]:
            for s in ("home", "away"):
                if r.get(f"{s}_logo"):
                    idx.setdefault(slug, {})[r[s]] = r[f"{s}_logo"]
    return idx


TEAMS = DATA / "logos_teams.json"
# Ligas que no están en ESPN: su número en TheSportsDB y si la temporada va por año natural
SDB = {"pol.1": ("4422", False), "sui.1": ("4675", False), "rou.1": ("4691", False), "irl.1": ("4643", True), "fin.1": ("4636", True)}
INTL = ("uefa.", "fifa.", "conmebol.", "concacaf.", "club.friendly")
RESERVE = re.compile(r"\b(B|II|U-?\d{2}|Sub-?\d{2}|W|Women|Femenil|Reserves?)\b", re.I)


def _teams(j: dict) -> dict:
    return {t["team"]["displayName"]: (t["team"].get("logos") or [{}])[0].get("href")
            for t in j["sports"][0]["leagues"][0]["teams"] if t["team"].get("logos")}


def _league_teams(slug, cache) -> dict | None:
    """Lista oficial de equipos de la liga en ESPN (con escudo); se guarda para no repetir. Si ESPN no responde, o responde
    mal, es None y no se guarda: antes una sola consulta fallida dejaba la liga sin escudos para siempre."""
    if slug in SDB:
        return _sdb_teams(slug, cache)
    if slug not in cache:
        try:
            j = net.fetch(f"{espn.BASE}/soccer/{slug}/teams")
        except net.Down:
            return None
        got = {} if j is None else safe(_teams, j)   # None: ESPN no lleva esa liga
        if j is not None and not got:
            return None
        cache[slug] = got
    return cache[slug]


def _sdb_teams(slug, cache) -> dict | None:
    """Lo mismo con TheSportsDB: en una sola jornada de la temporada están todos los equipos."""
    import sportsdb
    lid, natural = SDB[slug]
    y = now_ec().year - (now_ec().month < 7 and not natural)
    season = str(y) if natural else f"{y}-{y + 1}"
    key = f"{slug}/{season}"
    if not cache.get(key):
        try:
            ev = sportsdb._get("eventsround.php", {"id": lid, "r": 1, "s": season}).get("events") or []
        except net.Down:
            return None
        cache[key] = {e[f"str{s}Team"]: e[f"str{s}TeamBadge"] for e in ev for s in ("Home", "Away") if e.get(f"str{s}Team") and e.get(f"str{s}TeamBadge")}
    return cache[key] or None


def _cup_teams(cup):
    """Escudos de los equipos de las ligas en las que se apoya una copa de Wikipedia. En algunas jornadas TheSportsDB
    los trae cambiados de equipo: vale el que más se repite."""
    import sportsdb
    import wikicups
    seen: dict[str, Counter] = {}
    for x in wikicups.CUPS[cup][4]:
        for r in sportsdb.load(x):
            for s in ("home", "away"):
                if r.get(f"{s}_logo"):
                    seen.setdefault(r[s], Counter())[r[f"{s}_logo"]] += 1
    return {t: c.most_common(1)[0][0] for t, c in seen.items()}


def _ok_suffix(a, b):
    """Un equipo B / sub-21 / femenino solo toma el escudo de otro igual (y al revés)."""
    return {x.upper() for x in RESERVE.findall(a)} == {x.upper() for x in RESERVE.findall(b)}


def _sure(matches: list) -> dict:
    """Escudos que no hay que buscar: los de los partidos con id de ESPN, que dice qué equipo es cada uno."""
    import espn_soccer as E
    out, rows = {}, {}
    for m in matches:
        if m.get("espn_id") and (slug := DIV_ESPN.get(m.get("div"))):
            if slug not in rows:
                rows[slug] = {str(r["id"]): r for r in E.load(slug)}
            r = rows[slug].get(str(m["espn_id"])) or {}
            out.update({f"{m['div']}|{m[s]}": r[f"{s}_logo"] for s in ("home", "away") if r.get(f"{s}_logo")})
    return out


def _pools(div: str, idx: dict, teams: dict) -> list:
    """Dónde buscar los escudos de una liga, por orden, y cuánto tiene que parecerse el nombre en cada sitio."""
    slug = DIV_ESPN.get(div, div)
    if slug.startswith("wiki."):   # copas de Wikipedia: escudos de su liga (TheSportsDB) y de ESPN del mismo país
        own, slug = _cup_teams(slug[5:]), slug[5:].split("_")[0] + ".1"
        mine = _league_teams(slug, teams)
        pools = [(own, 0.85), (mine or {}, 0.85)]
    else:
        mine = _league_teams(slug, teams)
        pools = [(mine or {}, 0.8), (idx.get(slug, {}), 0.8)]
    if mine is None:   # sin la lista de la liga no se prueba con las demás: el de un nombre parecido se quedaría para siempre
        return pools
    country = slug.split(".")[0]
    return pools + [(pool, 0.85) for sl, pool in idx.items() if sl.split(".")[0] == country and sl != slug] + [(pool, 0.92) for sl, pool in idx.items() if sl.startswith(INTL)]


def _near(a: str, b: str) -> tuple:
    """Cuánto se parecen dos nombres. Si uno contiene al otro cuenta más que sean palabras enteras (Rakow está en «Raków
    Częstochowa», no en «Wisła Kraków»), y después lo que sobra (Dundee / Dundee United)."""
    words = lambda s: {_n(w) for w in re.split(r"[^\w]+", s)} - {""}  # noqa: E731
    x, y, p, q = _n(a), _n(b), words(a), words(b)
    return _sim(a, b), x == y or p <= q or q <= p, SequenceMatcher(None, x, y).ratio()


def _best(name: str, pools: list, taken=()) -> tuple:
    """El escudo del equipo que más se parece, en el primer sitio en que alguno se parezca lo bastante. Fuera de su liga no
    vale un trozo de palabra: Lillestrøm no es el Lille."""
    for pool, thr in pools:
        sc, url = max(((_near(name, t), u) for t, u in pool.items() if u not in taken and _ok_suffix(name, t)), default=((0,), None))
        if sc[0] >= thr and (thr <= 0.8 or sc[1] or sc[2] >= 0.8):
            return sc, url
    return (0,), ""


def attach(fut: dict | None) -> int:
    if not fut:
        return 0
    cache, teams = read_json(FILE, {}), intact(read_json(TEAMS, {}))
    miss = [(m, s, f"{m.get('div')}|{m[s]}") for m in fut.get("matches", []) for s in ("home", "away") if not m.get(f"{s}_logo")]
    sure = _sure(fut.get("matches", []))
    cache |= sure
    # dos equipos de una liga con el mismo escudo: uno lleva el del otro, y se buscan otra vez los dos
    div = lambda k: k.split("|")[0]  # noqa: E731
    same = Counter((div(k), u) for k, u in cache.items() if u)
    twins = {k for k, u in cache.items() if u and k not in sure and same[div(k), u] > 1}
    cache |= dict.fromkeys(twins)
    ask = twins | {k for _, _, k in miss if k not in MANUAL and not cache.get(k)}   # los que no se encontraron se vuelven a buscar
    todo = {k: ALIAS.get(n, n) for k in sorted(ask) for n in [k.split("|", 1)[1]]}
    if todo:
        idx = _index()
        pools = {d: _pools(d, idx, teams) for d in {div(k) for k in todo}}
        found = {k: _best(name, pools[div(k)]) for k, name in todo.items()}
        for k in sorted(found, key=lambda k: found[k][0], reverse=True):   # elige primero el que más se parece
            taken = {u for x, u in cache.items() if u and div(x) == div(k)}
            url = found[k][1]
            cache[k] = (_best(todo[k], pools[div(k)], taken)[1] if url in taken else url) or None
    for m, s, k in miss:
        m[f"{s}_logo"] = MANUAL.get(k) or cache.get(k)
    write_json(FILE, cache)
    write_json(TEAMS, teams)
    return sum(bool(m[f"{s}_logo"]) for m, s, _ in miss)
