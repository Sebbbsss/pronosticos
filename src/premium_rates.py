"""Usa data/derived/team_rates.json (de TheStatsAPI) como modelo de córners/tarjetas/tiros cuando la liga no
tiene suficientes estadísticas propias. Devuelve el mismo formato que football.fit_counts()."""
from __future__ import annotations

import json

from common import DATA

# código football-data o slug de ESPN -> competición de TheStatsAPI
COMP = {"BRA": "comp_4795", "ARG": "comp_4540", "MEX": "comp_298265",
        "ecu.1": "comp_1917", "conmebol.libertadores": "comp_0499"}
_KEYS = {"corners": ["corners"], "cards": ["yellow", "red"], "sot": ["sot"], "shots": ["shots"], "fouls": ["fouls"]}
_rates = None


def _load():
    global _rates
    if _rates is None:
        f = DATA / "derived" / "team_rates.json"
        _rates = json.loads(f.read_text(encoding="utf-8"))["competitions"] if f.exists() else {}
    return _rates


def fit(league_key, stat: str, team_names: list[str]) -> dict | None:
    """Fit estilo fit_counts con nombres de equipo traducidos a los de la fuente que pide."""
    from player_shots import match_team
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
