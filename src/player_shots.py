"""Tiros y tiros al arco por jugador (fútbol) a partir de data/derived/player_rates.json.

Proyección = tiros por 90 (ponderado por recencia) x minutos recientes / 90 x lo que concede el rival en tiros.
Las tasas son una foto de una prueba gratuita que caduca: la página dice de cuándo son y, pasados `MAX_AGE` días desde el
último partido del equipo, ya no se muestran.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date, timedelta

from common import DATA, now_ec, read_json

DIV_TO_COMP = {"E0": "comp_3039", "SP1": "comp_8814", "I1": "comp_5840", "D1": "comp_4643", "F1": "comp_0256"}
MAX_AGE = timedelta(days=45)
DISP = {"shots": 1.3, "sot": 1.12}
LINES = {"shots": [0.5, 1.5, 2.5, 3.5], "sot": [0.5, 1.5, 2.5]}
# football-data -> TheStatsAPI cuando el parecido de texto no basta
ALIASES = {
    "man united": "manchester united", "man city": "manchester city", "nott'm forest": "nottingham forest",
    "wolves": "wolverhampton", "spurs": "tottenham", "ath bilbao": "athletic", "ath madrid": "atletico madrid",
    "betis": "real betis", "sociedad": "real sociedad", "vallecano": "rayo vallecano", "espanol": "espanyol",
    "celta": "celta vigo", "milan": "ac milan", "inter": "inter", "roma": "roma", "verona": "hellas verona",
    "bayern munich": "bayern", "dortmund": "borussia dortmund", "m'gladbach": "monchengladbach",
    "leverkusen": "leverkusen", "ein frankfurt": "eintracht frankfurt", "fc koln": "koln", "paris sg": "paris saint",
    "st etienne": "saint-etienne", "st pauli": "st. pauli", "hamburg": "hamburger",
}

_rates = None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\b(fc|cf|afc|sc|ac|ssc|as|us|1\.|sv|vfb|vfl|tsg|rc|ogc|stade|club|de)\b", " ", s).strip()


def _load():
    global _rates
    if _rates is None:
        _rates = read_json(DATA / "derived" / "player_rates.json", {"competitions": {}})["competitions"]
    return _rates


def match_team(fd_name: str, names: list[str]) -> str | None:
    key = ALIASES.get(fd_name.lower(), fd_name.lower())
    nk = _norm(key)
    for n in names:  # contención directa
        if nk and nk in _norm(n):
            return n
    best = difflib.get_close_matches(nk, [_norm(n) for n in names], n=1, cutoff=0.6)
    if best:
        return names[[_norm(n) for n in names].index(best[0])]
    return None


def project(div: str, home: str, away: str, shots_fit: dict | None, sot_fit: dict | None) -> dict | None:
    comp = DIV_TO_COMP.get(div)
    teams = (_load().get(comp) or {}).get("teams") or {}
    if not teams:
        return None
    names = list(teams)
    th, ta = match_team(home, names), match_team(away, names)
    out = {}
    for side, t, opp_side in (("home", th, "away"), ("away", ta, "home")):
        if not t:
            continue
        players = teams[t]
        last_team = max((p["last_date"] for p in players), default="2000-01-01")
        if now_ec().date() - date.fromisoformat(last_team) > MAX_AGE:
            continue
        cutoff = (date.fromisoformat(last_team) - timedelta(days=21)).isoformat()
        opp = away if side == "home" else home
        rows = []
        for p in players:
            if p["min_recent"] < 40 or p["last_date"] < cutoff or p["pos"] == "G":
                continue
            r = {"name": p["name"], "pos": p["pos"], "min": p["min_recent"], "games": p["games"],
                 "l5_shots": p["l5_shots"], "l5_sot": p["l5_sot"]}
            for k, fit, base in (("shots", shots_fit, p["shots90"]), ("sot", sot_fit, p["sot90"])):
                f = 1.0
                if fit and opp in fit["f"]:
                    f = fit["f"][opp]["ag_a" if side == "home" else "ag_h"]
                r[k] = {"mean": round(base * p["min_recent"] / 90 * f, 2), "disp": DISP[k]}
            rows.append(r)
        rows.sort(key=lambda r: -r["shots"]["mean"])
        out[side] = {"team": t, "until": last_team, "players": rows[:8]}
    return out or None
