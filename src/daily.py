"""Combinada del día: dos selecciones de cuota máxima 1.25 (≈1.50 combinada) respaldadas por los datos.

Una pata entra solo si:
  - tiene cuota real entre 1.13 y 1.25 y referencia de mercado sin margen (Pinnacle o promedio de casas),
  - el modelo y el mercado coinciden (ambos ≥ 76% y a menos de 6 puntos entre sí),
  - no tiene avisos (pocos datos, discrepancia, cuota fuera de mercado) y empieza en las próximas 36 horas.
Entre los pares de partidos distintos con cuota combinada 1.35-1.57 se elige el de mayor valor esperado.
Ojo (Monte Carlo): si las patas no tienen value, la combinada pierde más rápido que una simple.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import combinations

MIN_ODD, MAX_ODD = 1.13, 1.25
MIN_PROB, MAX_DIFF = 0.76, 0.06
MIN_COMBO, MAX_COMBO = 1.35, 1.57


def _when(p):
    t = datetime.fromisoformat(str(p["when"]).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def reason(p, now) -> str | None:
    """Por qué una selección NO califica (None = califica)."""
    o = p.get("odds") or 0
    if not (now + timedelta(minutes=15) <= _when(p) <= now + timedelta(hours=36)):
        return "fuera de horario"
    if o > MAX_ODD:
        return f"cuota {o} mayor a {MAX_ODD}"
    if o < MIN_ODD:
        return f"cuota {o} demasiado baja"
    if p.get("mkt_prob") is None:
        return "sin referencia de mercado"
    if p.get("low_data"):
        return "pocos datos del equipo"
    if p.get("outlier"):
        return "cuota fuera de mercado"
    pm, pk = p.get("prob_model", p["prob"]), p["mkt_prob"]
    if abs(pm - pk) > MAX_DIFF:
        return f"modelo {pm:.0%} y mercado {pk:.0%} no coinciden"
    if min(pm, pk) < MIN_PROB:
        return f"probabilidad {min(pm, pk):.0%} menor a {MIN_PROB:.0%}"
    return None


def legs(picks: list[dict]) -> list[dict]:
    now = datetime.now(timezone.utc)
    return [p for p in picks if reason(p, now) is None]


def double(picks: list[dict]) -> dict:
    cand = legs(picks)
    pairs = []
    for a, b in combinations(cand, 2):
        if a["event"] == b["event"]:
            continue
        o = a["odds"] * b["odds"]
        if not (MIN_COMBO <= o <= MAX_COMBO):
            continue
        pr = a["prob"] * b["prob"]
        pairs.append({"legs": [_leg(a), _leg(b)], "odds": round(o, 3), "prob": round(pr, 3), "ev": round(pr * o - 1, 3),
                      "fair": round(1 / pr, 2), "min_odds": round(1.03 / pr, 2),
                      "same_book": a.get("book") is not None and a.get("book") == b.get("book")})
    pairs.sort(key=lambda x: (-x["ev"], -x["prob"]))
    best = pairs[0] if pairs else None
    now = datetime.now(timezone.utc)
    near = []
    for p in sorted(picks, key=lambda p: -p["prob"]):
        if 1.08 <= (p.get("odds") or 0) <= 1.32 and p not in cand:
            r = reason(p, now)
            if r != "fuera de horario":
                near.append({**_leg(p), "why": r})
    return {"best": best, "alternatives": pairs[1:4], "candidates": len(cand), "legs": [_leg(p) for p in cand][:6],
            "near": near[:5],
            "rules": {"max_odd": MAX_ODD, "min_odd": MIN_ODD, "min_prob": MIN_PROB, "max_diff": MAX_DIFF}}


def _leg(p):
    return {"sport": p["sport"], "event": p["event"], "league": p.get("league"), "when": p["when"], "market": p["market"],
            "pick": p["pick"], "odds": p["odds"], "book": p.get("book"), "prob": p["prob"],
            "prob_model": p.get("prob_model"), "mkt_prob": p["mkt_prob"], "fair": round(1 / p["prob"], 2),
            "ev": round(p["prob"] * p["odds"] - 1, 3)}
