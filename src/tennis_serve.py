"""Saque y resto 2026 por superficie (DataSportsAPI, prueba gratuita: 90 mejores de ATP y WTA).

El crudo queda en data/premium/datasports (no se publica); aquí solo tasas derivadas -> data/derived/tennis_serve.json.
Solo es una temporada agregada (no hay historial partido a partido), así que no se puede validar con backtest:
se muestra como contexto en cada partido y NO cambia la probabilidad del modelo (Elo).
"""
from __future__ import annotations

import json

from common import DATA

RAW = DATA / "premium" / "datasports"
OUT = DATA / "derived" / "tennis_serve.json"
SURF = {"hard": "hard", "clay": "clay", "grass": "grass"}


def _rates(rows):
    t = {}
    for r in rows:
        for k, v in r.items():
            if isinstance(v, (int, float)) and v is not None:
                t[k] = t.get(k, 0) + v
    sp, m = t.get("servicePoints") or 0, t.get("matches") or 0
    if sp < 150 or not m:
        return None
    fs = t.get("firstServesIn", 0)
    ss = t.get("secondServes") or max(sp - fs, 1)
    return {"matches": int(m),
            "first_in": round(fs / sp, 3),
            "first_won": round(t.get("firstServePointsWon", 0) / max(fs, 1), 3),
            "second_won": round(t.get("secondServePointsWon", 0) / max(ss, 1), 3),
            "serve_won": round((t.get("firstServePointsWon", 0) + t.get("secondServePointsWon", 0)) / sp, 3),
            "aces_pm": round(t.get("aces", 0) / m, 1), "df_pm": round(t.get("doubleFaults", 0) / m, 1),
            "bp_saved": round(1 - t.get("breakPointsLost", 0) / max(t.get("breakPointsFaced", 0), 1), 3),
            "bp_conv": round(t.get("breakPointsConverted", 0) / max(t.get("breakPointChances", 0), 1), 3)}


def build() -> dict:
    out = {}
    for f in RAW.glob("year_*_2026.json"):
        j = json.loads(f.read_text(encoding="utf-8"))
        pl = j.get("player") or {}
        rows = j.get("data") or []
        name = pl.get("name") or f.stem
        d = {"tour": pl.get("tour"), "all": _rates(rows)}
        for s in SURF:
            d[s] = _rates([r for r in rows if (r.get("surface") or {}).get("type") == s])
        out[name] = d
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def attach(ten: dict | None) -> int:
    if not ten or not OUT.exists():
        return 0
    from odds_api import _sim
    db = json.loads(OUT.read_text(encoding="utf-8"))
    n = 0
    for m in ten.get("matches", []):
        sv = []
        for p in (m["p1"], m["p2"]):
            best, sc = None, 0.0
            for name in db:
                v = _sim(p, name)
                if v > sc:
                    best, sc = name, v
            d = db[best] if best and sc >= 0.9 else None
            sv.append(None if not d else {"surface": m.get("surface") if d.get(m.get("surface")) else "all",
                                          **(d.get(m.get("surface")) or d["all"] or {})})
        if any(sv):
            m["serve"] = sv
            n += 1
    return n


if __name__ == "__main__":
    db = build()
    print(len(db), "jugadores")
    k = next(iter(db)); print(k, db[k]["all"])
