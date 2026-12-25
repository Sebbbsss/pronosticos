"""Usa data/derived/team_rates.json (de TheStatsAPI) como modelo de córners/tarjetas/tiros cuando la liga no
tiene suficientes estadísticas propias. Devuelve el mismo formato que football.fit_counts().

Son una foto del 21/12/2026, de una prueba gratuita que caduca: pasados `MAX_AGE` días ya no dicen cómo está un equipo y se
dejan de usar (entonces las estadísticas salen de ESPN)."""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from common import DATA, read_json, when

MAX_AGE = timedelta(days=60)

# código football-data o slug de ESPN -> competición de TheStatsAPI
COMP = {"BRA": "comp_4795", "ARG": "comp_4540", "MEX": "comp_298265",
        "ecu.1": "comp_1917", "conmebol.libertadores": "comp_0499"}
_KEYS = {"corners": ["corners"], "cards": ["yellow", "red"], "sot": ["sot"], "shots": ["shots"], "fouls": ["fouls"]}
# nombre en football-data -> en TheStatsAPI cuando el parecido de texto no basta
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


def match_team(fd_name: str, names: list[str]) -> str | None:
    nk = _norm(ALIASES.get(fd_name.lower(), fd_name.lower()))
    for n in names:  # contención directa
        if nk and nk in _norm(n):
            return n
    best = difflib.get_close_matches(nk, [_norm(n) for n in names], n=1, cutoff=0.6)
    return names[[_norm(n) for n in names].index(best[0])] if best else None


def _load():
    global _rates
    if _rates is None:
        j = read_json(DATA / "derived" / "team_rates.json", {"built": "", "competitions": {}})
        _rates = j["competitions"] if j["built"] and datetime.now(timezone.utc) - when(j["built"]) < MAX_AGE else {}
    return _rates


def fit(league_key, stat: str, team_names: list[str]) -> dict | None:
    """Fit estilo fit_counts con nombres de equipo traducidos a los de la fuente que pide."""
    comp = (_load().get(COMP.get(league_key)) or {}).get("stats") or {}
    parts = [comp.get(k) for k in _KEYS[stat]]
    if not parts or any(p is None for p in parts):
        return None
    base = parts[0]
    Lh = sum(p["Lh"] for p in parts)
    La = sum(p["La"] for p in parts)
    names = list(base["teams"])
    f = {}
    for t in team_names:
        m = match_team(t, names)
        if m:
            f[t] = {k: base["teams"][m][k] for k in ("for_h", "ag_h", "for_a", "ag_a")}
    if not f:
        return None
    return {"Lh": Lh, "La": La, "f": f, "disp_h": base["disp_h"], "disp_a": base["disp_a"], "ref": {},
            "source": "TheStatsAPI"}
