"""Escudos de fútbol: los partidos de football-data no traen logo; se buscan por nombre en el caché de ESPN
(misma liga primero, luego todas). Resultado cacheado en data/logos.json para no repetir la búsqueda."""
from __future__ import annotations

import json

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
         "PSV Eindhoven": "PSV Eindhoven", "Celta B": "Celta Vigo B"}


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


def attach(fut: dict | None) -> int:
    if not fut:
        return 0
    cache = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    idx, n = None, 0
    for m in fut.get("matches", []):
        for s in ("home", "away"):
            if m.get(f"{s}_logo"):
                continue
            name, key = ALIAS.get(m[s], m[s]), f"{m.get('div')}|{m[s]}"
            if key not in cache:
                idx = idx if idx is not None else _index()
                pools = [idx.get(DIV_ESPN.get(m.get("div"), ""), {})] + list(idx.values())
                best, sc = None, 0.0
                for pool in pools:
                    for t, url in pool.items():
                        v = _sim(name, t)
                        if v > sc:
                            best, sc = url, v
                    if sc >= 0.85:
                        break
                cache[key] = best if sc >= 0.75 else None
            m[f"{s}_logo"] = cache[key]
            n += bool(cache[key])
    FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return n
