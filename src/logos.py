"""Escudos de fútbol: los partidos de football-data no traen logo; se buscan por nombre en el caché de ESPN
(misma liga primero, luego todas). Resultado cacheado en data/logos.json para no repetir la búsqueda."""
from __future__ import annotations

import json
import re
from collections import Counter

import requests

from common import DATA
from history import DIV_ESPN
from odds_api import _sim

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
         "Oud-Heverlee Leuven": "OH Leuven", "SK Rapid": "Rapid Vienna", "Aarhus": "AGF", "FC Copenhagen": "F.C. København", "HamKam": "Hamarkameratene"}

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
INTL = ("uefa.", "fifa.", "conmebol.", "concacaf.", "club.friendly")
RESERVE = re.compile(r"\b(B|II|U-?\d{2}|Sub-?\d{2}|W|Women|Femenil|Reserves?)\b", re.I)


def _league_teams(slug, cache):
    """Lista oficial de equipos de la liga en ESPN (con escudo); se guarda para no repetir."""
    if slug not in cache:
        try:
            j = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/teams", timeout=30).json()
            cache[slug] = {t["team"]["displayName"]: (t["team"].get("logos") or [{}])[0].get("href")
                           for t in j["sports"][0]["leagues"][0]["teams"] if t["team"].get("logos")}
        except Exception:
            cache[slug] = {}
    return cache[slug]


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


def attach(fut: dict | None) -> int:
    if not fut:
        return 0
    cache = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    teams = json.loads(TEAMS.read_text(encoding="utf-8")) if TEAMS.exists() else {}
    idx, n = None, 0
    for m in fut.get("matches", []):
        for s in ("home", "away"):
            if m.get(f"{s}_logo"):
                continue
            name, key = ALIAS.get(m[s], m[s]), f"{m.get('div')}|{m[s]}"
            if key in MANUAL:
                m[f"{s}_logo"] = MANUAL[key]
                n += 1
                continue
            if not cache.get(key):   # los que no se encontraron se vuelven a buscar
                idx = idx if idx is not None else _index()
                slug = DIV_ESPN.get(m.get("div"), m.get("div") or "")
                if slug.startswith("wiki."):   # copas de Wikipedia: escudos de su liga (TheSportsDB) y de ESPN del mismo país
                    own, slug = _cup_teams(slug[5:]), slug[5:].split("_")[0] + ".1"
                    pools = [(own, 0.85), (_league_teams(slug, teams), 0.85)]
                else:
                    pools = [(_league_teams(slug, teams), 0.8), (idx.get(slug, {}), 0.8)]
                country = slug.split(".")[0]
                pools += [(pool, 0.85) for sl, pool in idx.items() if sl.split(".")[0] == country and sl != slug]
                pools += [(pool, 0.92) for sl, pool in idx.items() if sl.startswith(INTL)]
                best = None
                for pool, thr in pools:
                    sc, url = max(((_sim(name, t), u) for t, u in pool.items() if _ok_suffix(name, t)), default=(0, None))
                    if sc >= thr:
                        best = url
                        break
                cache[key] = best
            m[f"{s}_logo"] = cache[key]
            n += bool(cache[key])
    FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    TEAMS.write_text(json.dumps(teams, ensure_ascii=False), encoding="utf-8")
    return n
