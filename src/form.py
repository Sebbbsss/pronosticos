"""Últimos partidos de cada equipo y sus enfrentamientos anteriores, para la pestaña «Últimos 5» de la página.

Sale de los resultados que ya se guardan para los modelos. Solo en fútbol se le pregunta algo más a ESPN, una vez por partido:
los enfrentamientos de otros años (data/h2h.json). Si no responde, salen los que haya guardados.
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import espn
from common import DATA, ECUADOR, SITE_DATA, intact, now_ec, read_json, safe, when, write_json
from history import DIV_ESPN, _ek

FILE = DATA / "h2h.json"
N = 5                             # partidos por equipo y enfrentamientos que se enseñan
YEARS = 5                         # más viejo que esto ya no dice nada de los equipos de hoy
ASK = 40                          # consultas a ESPN por actualización; los demás partidos esperan a la siguiente
NAMES = {"eng.4": "League Two", "sco.2": "Championship"}   # ligas que solo se guardan por sus equipos
OTHER = {"Club Friendly": "Amistoso", "International Friendly": "Amistoso", "Scottish League Cup": "League Cup"}
EXTRA = {"STATUS_FINAL_AET": 1, "STATUS_FINAL_PEN": 2}
SOCCER = "https://a.espncdn.com/i/teamlogos/soccer/500/"


class Page:
    """Lo que lee la página. Equipos y competiciones van una sola vez; cada partido dice el número de los suyos."""

    def __init__(self):
        self.teams, self.comps, self.matches, self._n = [], [], {}, {}

    def _index(self, kind: list, x) -> int:
        k = (id(kind), str(x))
        if k not in self._n:
            self._n[k] = len(kind)
            kind.append(x)
        return self._n[k]

    def team(self, name: str, logo: str | None) -> int:
        return self._index(self.teams, [name, short(logo)])

    def row(self, g: dict, me) -> list:
        """Un partido visto por el equipo `me`: día, competición, si jugó de local, rival, lo que marcó y lo que recibió.
        Detrás, si se sabe: si hubo prórroga (1) o penales (2), los córners y las tarjetas, primero los suyos y luego los del
        rival. Con prórroga el marcador es el de los 90 minutos si se conoce; si no, el final."""
        i, j = ("h", "a") if g["h"] == me else ("a", "h")
        x = [g["day"], self._index(self.comps, g["comp"]), int(i == "h"), self.team(g[j + "n"], g.get(j + "l")), g[i + "g"], g[j + "g"],
             g.get("et") or 0, g.get(i + "c"), g.get(j + "c"), g.get(i + "t"), g.get(j + "t")]
        while x[-1] is None:
            x.pop()
        return x[:6] if x[6:] == [0] else x

    def add(self, key: str, at: str, home, away, games_h: list, games_a: list, pair: list, since: str) -> None:
        """Solo lo anterior al partido (`at`), que sigue en la página unas horas después de acabar. `pair`: enfrentamientos,
        siempre vistos por el local de hoy. `since`: desde cuándo se conocen."""
        new = lambda gs: sorted((g for g in gs if g["day"] < _day(at)), key=lambda g: g["day"], reverse=True)[:N]  # noqa: E731
        m = {"h": [self.row(g, home) for g in new(games_h)], "a": [self.row(g, away) for g in new(games_a)],
             "v": [self.row(g, home) for g in new(pair)]}
        if any(m.values()):
            self.matches[key] = m if m["v"] else {**m, "s": since}


def short(logo: str | None) -> str:
    """Casi todos los escudos están en la misma carpeta de ESPN: de esos basta el número."""
    logo = logo or ""
    return logo[len(SOCCER):-4] if logo.startswith(SOCCER) and logo.endswith(".png") else logo


def _day(d) -> str:
    return when(d).astimezone(ECUADOR).date().isoformat()


def _between(games: list, a, b) -> list:
    return [g for g in games if {g["h"], g["a"]} == {a, b}]


def _first(games: list) -> str:
    return min((g["day"] for g in games), default="")[:7]


# ------------------------------------------------------------------ fútbol
def _espn_games() -> tuple[dict, dict, dict]:
    """Lo guardado de ESPN: cada partido por su id, los terminados de cada equipo y el nombre de cada competición."""
    import espn_soccer as E
    from football import MAIN, NEW
    name = {DIV_ESPN[d]: v[1] for d, v in {**MAIN, **NEW}.items() if d in DIV_ESPN} | {s: k[1] for k, s in E.SLUGS.items()} | NAMES
    lists = read_json(E.DIR / "leagues.json", [])
    comps = {x["name"]: name[x["slug"]] for x in lists if isinstance(x, dict) and x.get("name") and x.get("slug") in name} | OTHER
    byid, team = {}, defaultdict(list)

    def one(slug: str, r: dict) -> None:
        byid[r["id"]] = (slug, r)
        hg, ag = (r["hg"], r["ag"]) if r.get("hg") is not None else r.get("final") or (None, None)
        if not r.get("done") or hg is None or ag is None:
            return
        g = {"id": r["id"], "day": _day(r["date"]), "comp": name.get(slug, slug), "h": r["home_id"], "a": r["away_id"], "hg": hg, "ag": ag,
             "hn": r["home"], "an": r["away"], "hl": r.get("home_logo"), "al": r.get("away_logo"),
             "et": EXTRA.get(r.get("detail"), 0)}
        if not g["et"]:   # con prórroga, los córners y las tarjetas la incluyen
            for s in "ha":
                y = r.get(f"{s}_yellow")
                g[s + "c"], g[s + "t"] = _int(r.get(f"{s}_corners")), None if y is None else y + (r.get(f"{s}_red") or 0)
        for k in ("h", "a"):
            team[g[k]].append(g)
    for f in sorted(E.DIR.glob("*.json")):
        if f.stem != "leagues":
            for r in E.load(f.stem):
                safe(one, f.stem, r)
    return byid, team, comps


def _int(x) -> int | None:
    return None if x is None else int(x)


def _series(slug: str, eid: str) -> list | None:
    """Enfrentamientos que da ESPN: [fecha, competición, id del local, goles, goles, prórroga]. None si no respondió."""
    j = espn.summary(f"soccer/{slug}", eid)
    if not j or not isinstance(j.get("header"), dict):
        return None

    def one(x: dict) -> list | None:
        if not x["statusType"]["completed"]:
            return None
        side = {c["homeAway"]: c for c in x["competitors"]}
        return [when(x["date"]).isoformat(timespec="minutes"), re.sub(r"^\d{4}(?:[-/]\d{2,4})?\s+", "", x.get("competitionName") or ""), str(side["home"]["team"]["id"]),
                int(side["home"]["score"]), int(side["away"]["score"]), EXTRA.get(x["statusType"].get("name"), 0)]
    return [y for s in j.get("seasonseries") or [] if s.get("type") == "head-to-head" for x in s.get("events") or [] if (y := safe(one, x))]


def _meetings(matches: list, byid: dict) -> dict:
    """Los enfrentamientos de cada partido con id de ESPN; se preguntan una vez y se guardan hasta que se juega."""
    old, now = intact(read_json(FILE, {}), "k"), datetime.now(timezone.utc)
    have = {i: x for i, x in old.items() if isinstance(x.get("r"), list) and (t := safe(when, x["k"])) and t > now - timedelta(days=3)}
    todo = [(byid[str(m["espn_id"])][0], str(m["espn_id"]), m["kickoff"]) for m in matches
            if str(m.get("espn_id")) in byid and str(m["espn_id"]) not in have][:ASK]
    with ThreadPoolExecutor(4) as ex:
        for (_, eid, k), r in zip(todo, ex.map(lambda t: safe(_series, t[0], t[1]), todo)):
            if r is not None:
                have[eid] = {"k": k, "r": r}
    if have != old:
        write_json(FILE, have)
    return {i: x["r"] for i, x in have.items()}


def _met(x: list, a: str, b: str) -> dict:
    """Un enfrentamiento guardado, con la forma de los demás partidos."""
    d, comp, home, hg, ag, et = x
    return {"day": _day(d), "comp": comp, "h": home, "a": b if home == a else a, "hg": int(hg), "ag": int(ag), "et": et}


def _fd_games(div: str) -> list:
    """Resultados de una liga de football-data, con sus nombres de equipo (solo la liga, sin copas)."""
    num = lambda x: int(float(x)) if x not in (None, "") else None  # noqa: E731
    out = []

    def one(r: dict) -> None:
        if r["hg"] and r["ag"]:
            cards = [None if r.get(k + "Y") in (None, "") else num(r[k + "Y"]) + (num(r.get(k + "R")) or 0) for k in "HA"]
            out.append({"day": datetime.strptime(r["Date"], "%d/%m/%Y").date().isoformat(), "comp": "", "h": r["home"], "a": r["away"], "hg": num(r["hg"]), "ag": num(r["ag"]),
                        "hn": r["home"], "an": r["away"], "hc": num(r.get("HC")), "ac": num(r.get("AC")), "ht": cards[0], "at": cards[1]})
    if (p := DATA / "football" / f"{div}.csv").exists():
        with p.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                safe(one, r)
    return out


def _own_games(m: dict) -> list:
    """Ligas de TheSportsDB (y las demás del mismo país) y copas de Wikipedia, que usan los nombres de esa fuente."""
    import sportsdb
    from odds_api import _sim
    kind, k = m["div"].split(".", 1)
    out = []

    def add(r: dict, comp: str, name=lambda x: x) -> None:
        if r.get("done") and r.get("hg") is not None and r.get("ag") is not None:
            h, a = name(r["home"]), name(r["away"])
            out.append({"day": _day(r["date"]), "comp": comp, "h": h, "a": a, "hg": r["hg"], "ag": r["ag"], "hn": h, "an": a,
                        "hl": r.get("home_logo"), "al": r.get("away_logo")})
    if kind == "sdb":
        ids = {i: v[1] for i, v in sportsdb.TARGETS.items() if v[0] == m["country"]}
    else:
        import wikicups
        ids = {i: sportsdb.TARGETS.get(i, (0, "Liga"))[1] for i in wikicups.CUPS[k][4]}
    for i, comp in ids.items():
        for r in {x["id"]: x for x in sportsdb.load(i)}.values():
            safe(add, r, comp)
    if kind == "wiki":
        teams = {g[x] for g in out for x in "ha"}
        same = lambda n: n if n in teams else next((t for t in (m["home"], m["away"]) if _sim(t, n) >= 0.9), n)  # noqa: E731
        for r in wikicups.update([k])[k]:
            safe(add, r, m["league"], same)
    seen = defaultdict(Counter)   # en algunas jornadas TheSportsDB trae los escudos cambiados: vale el que más se repite
    for g in out:
        for s in "ha":
            seen[g[s]].update([g[s + "l"]] if g[s + "l"] else [])
    for g in out:
        for s in "ha":
            g[s + "l"] = next((x for x, _ in seen[g[s]].most_common(1)), None)
    return out


def _crests(page: Page, div: dict) -> None:
    """Busca los escudos que faltan de los rivales que no vienen de ESPN. `div`: equipo -> liga."""
    import logos
    miss = [t for t in page.teams if not t[1] and t[0] in div]
    ask = [{"div": div[t[0]], "home": t[0], "away": "", "away_logo": "-"} for t in miss]
    logos.attach({"matches": ask})
    for t, x in zip(miss, ask):
        t[1] = short(x.get("home_logo"))


def football(data: dict, page: Page) -> None:
    ms = [m for m in data.get("matches") or [] if isinstance(m, dict)]
    byid, team, comps = _espn_games()
    met = _meetings(ms, byid)
    cache, other = {}, {}
    limit = (now_ec() - timedelta(days=365 * YEARS)).date().isoformat()

    def one(m: dict) -> None:
        key, eid, today = _ek(f"Fútbol|{m['home']} vs {m['away']}", m["kickoff"]), str(m.get("espn_id")), m["league"]
        if eid in byid:
            r = byid[eid][1]
            H, A = r["home_id"], r["away_id"]
            pair, since = {g["day"]: g for g in _between(team[H], H, A)}, max(_first(team[H]), _first(team[A]))
            for x in met.get(eid, []):
                since, g = limit[:7], safe(_met, x, H, A)
                if g and g["day"] >= limit and g["h"] in (H, A):
                    pair.setdefault(g["day"], {**g, "comp": comps.get(g["comp"], g["comp"])})
            games = {H: team[H], A: team[A]}
        else:
            div = str(m.get("div"))
            if div not in cache:   # con punto y sin ser de estas dos, es una liga de ESPN: no hay nada más que mirar
                cache[div] = _own_games(m) if div.startswith(("sdb.", "wiki.")) else [] if "." in div else _fd_games(div)
                other.update({g[s]: div for g in cache[div] for s in "ha"})
            H, A, rows = m["home"], m["away"], [{**g, "comp": g["comp"] or today} for g in cache[div]]
            games = {t: [g for g in rows if t in (g["h"], g["a"])] for t in (H, A)}
            pair, since = {g["day"]: g for g in _between(rows, H, A)}, _first(rows)
        # el rival de los enfrentamientos es siempre el de hoy: con su nombre y escudo no se repite en la lista de equipos
        for g in pair.values():
            for s in "ha":
                me = "home" if g[s] == H else "away"
                pair[g["day"]] = {**pair[g["day"]], s + "n": m[me], s + "l": m.get(f"{me}_logo")}
        page.add(key, m["kickoff"], H, A, games[H], games[A], list(pair.values()), since)
    for m in ms:
        safe(one, m)
    _crests(page, other)


# ------------------------------------------------------------------ NBA, NFL, NHL y MLB
def us(sport: str, data: dict, page: Page) -> None:
    games = []
    if sport == "nba":
        from respaldo import NBA
        names = {v: k for k, v in NBA.items()}
        logo = lambda t: f"https://a.espncdn.com/i/teamlogos/nba/500/{t.lower()}.png"  # noqa: E731

        def one(r: dict) -> None:
            h, a = r["home"], r["away"]
            if h in names and a in names:   # fuera los partidos de exhibición
                games.append({"day": r["date"][:10], "comp": "", "h": h, "a": a, "hg": int(float(r["home_pts"])), "ag": int(float(r["away_pts"])),
                              "hn": names[h], "an": names[a], "hl": logo(h), "al": logo(a)})
        for f in ("games_prev", "games"):
            if (p := DATA / "nba" / f"{f}.csv").exists():
                with p.open(encoding="utf-8", newline="") as x:
                    for r in csv.DictReader(x):
                        safe(one, r)
    else:
        import us_sports

        def one(r: dict) -> None:
            if r.get("done") and r.get("season_type") != 1 and r.get("hs") is not None and r.get("as") is not None:   # 1: pretemporada
                games.append({"day": _day(r["date"]), "comp": "Playoffs" if r.get("season_type") == 3 else "", "h": r["home"], "a": r["away"],
                              "hg": r["hs"], "ag": r["as"], "hn": r["home_name"], "an": r["away_name"], "hl": r.get("home_logo"), "al": r.get("away_logo")})
        for r in us_sports.load(sport)["games"].values():
            safe(one, r)
    team = defaultdict(list)
    for g in games:
        team[g["h"]].append(g)
        team[g["a"]].append(g)

    def match(m: dict) -> None:
        H, A = m["home"], m["away"]
        page.add(_ek(f"{'NBA' if sport == 'nba' else data['label']}|{A} @ {H}", m["date"]), m["date"], H, A, team[H], team[A], _between(team[H], H, A), _first(games))
    for m in data.get("games") or []:
        safe(match, m)


# ------------------------------------------------------------------ tenis
def tennis(data: dict, page: Page) -> None:
    import tennis as T
    tours = {}

    def one(m: dict) -> None:
        tour = m["tour"].lower()
        if tour not in tours:
            by, rows = defaultdict(list), T.load(tour)["matches"]
            for r in rows.values():
                if r.get("done") and r.get("winner") in (0, 1) and all(r.get("pid") or [None]):
                    for p in r["pid"]:
                        by[p].append(r)
            tours[tour] = (rows, by)
        rows, by = tours[tour]
        a, b = rows[m["id"]]["pid"]

        def view(r: dict, me) -> list:   # día, torneo, si ganó, rival, sets
            i = r["pid"].index(me)
            sets = " ".join(f"{int(x)}-{int(y)}" for x, y in zip(r["sets"][i], r["sets"][1 - i]))
            return [_day(r["date"]), page._index(page.comps, r["event"]), int(r["winner"] == i), page.team(r["p"][1 - i], None), sets + (" ret." if r.get("ret") else "")]
        new = lambda rs: sorted((r for r in rs if _day(r["date"]) < _day(m["date"])), key=lambda r: r["date"], reverse=True)[:N]  # noqa: E731
        both = new(r for r in by[a] if b in r["pid"])
        page.matches[_ek(f"Tenis|{m['p1']} vs {m['p2']}", m["date"])] = {
            "h": [view(r, a) for r in new(by[a])], "a": [view(r, b) for r in new(by[b])], "v": [view(r, a) for r in both],
            **({} if both else {"s": min(r["date"] for r in rows.values())[:7]})}
    for m in data.get("matches") or []:
        safe(one, m)


def run() -> None:
    """Lee los partidos que ya están en la página: así entran también los de un deporte que hoy no se pudo actualizar."""
    page, fails = Page(), []
    for name in ("futbol", "nba", "nfl", "nhl", "mlb", "tenis"):
        data = read_json(SITE_DATA / f"{name}.json", {})
        try:
            football(data, page) if name == "futbol" else tennis(data, page) if name == "tenis" else us(name, data, page)
        except Exception as e:   # el fallo de un deporte no deja sin esto a los demás
            fails.append(f"{name}: {type(e).__name__}: {e}")
    write_json(SITE_DATA / "form.json", {"t": page.teams, "c": page.comps, "m": page.matches})
    print(f"Últimos partidos: {len(page.matches)} partidos, {sum(bool(m['v']) for m in page.matches.values())} con enfrentamientos anteriores")
    if fails:
        raise RuntimeError("; ".join(fails))


if __name__ == "__main__":
    run()
