"""Regla de liquidación de cada selección (lo que se compara con el resultado), a partir de su mercado y texto."""
from __future__ import annotations

import re


def _ou(pick: str):
    m = re.match(r"(Más|Menos) de ([\d.]+)", pick)
    return (m.group(1) == "Más", float(m.group(2))) if m else (None, None)


def spec_of(p: dict) -> dict | None:
    sport, market, pick = p.get("sport"), p.get("market"), str(p.get("pick", ""))
    if sport == "Fútbol":
        if market == "1X2":
            k = pick.split(" ")[0]
            return {"t": "res", "k": k} if k in ("1", "X", "2") else None
        if market == "Goles":
            over, line = _ou(pick)
            return {"t": "ou", "stat": "goals", "side": "total", "line": line, "over": over} if line is not None else None
        return None
    if sport == "Tenis" and market == "Ganador":
        return {"t": "tml", "p": 0 if pick == p.get("p1") else 1}
    if market == "Ganador":
        return {"t": "ml", "side": "home" if pick in (p.get("home"), p.get("home_name")) else "away"}
    if market == "Hándicap":
        team, line = pick.rsplit(" ", 1)
        return {"t": "spread", "side": "home" if team == p.get("home") else "away", "line": float(line)}
    if market == "Total":
        over, line = _ou(pick)
        return {"t": "ou", "stat": "points", "side": "total", "line": line, "over": over} if line is not None else None
    return None


def ids_of(p: dict) -> dict:
    """Lo necesario para encontrar el resultado del partido."""
    keys = ("sport", "eid", "div", "home", "away", "home_name", "away_name", "tour", "p1", "p2", "when")
    return {k: p[k] for k in keys if p.get(k) is not None}
