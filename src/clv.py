"""Valor de cierre (CLV) de los picks publicados.

Cuando un pick aparece se guarda su cuota. En cada actualización, mientras el partido no empieza, se apunta la
probabilidad sin margen del mercado (la última antes del inicio = cierre). CLV = cuota tomada × prob. de cierre − 1.
Ganarle de forma sostenida a la cuota de cierre es la mejor señal de que un método tiene value real;
el resultado de unas pocas apuestas es casi solo suerte.
Límite: las cuotas de The Odds API se piden como mucho una vez cada ~20 h por deporte, así que el "cierre"
puede ser de horas antes; las de ESPN (DraftKings) se renuevan en cada actualización.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from common import DATA, SITE_DATA

FILE = DATA / "clv" / "picks.json"


def _key(p):
    return f"{p['sport']}|{p['event']}|{str(p['when'])[:10]}|{p['market']}|{p['pick']}"  # con fecha: vale otro cruce de los mismos


def _t(s):
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _unique(rs) -> list[dict]:
    """Una sola apuesta por partido y equipo, la primera publicada (misma regla que el Historial)."""
    import specs
    from history import _same_bet
    out = []
    for r in sorted(rs, key=lambda r: r["seen"]):
        b = r
        if not r.get("spec"):  # registros antiguos: se deduce del partido y del texto del pick
            us = " @ " in r["event"]
            x, y = r["event"].split(" @ " if us else " vs ", 1)
            b = {**r, "spec": specs.spec_of({**r, "home": y if us else x, "away": x if us else y, "p1": x})}
        if b["spec"] and any(o["spec"] and _same_bet(o, b) for o, _ in out):
            continue
        out.append((b, r))
    return [r for _, r in out]


def update(value: list[dict], allp: list[dict]) -> dict:
    st = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    st = {_key(r): r for r in st.values()}  # claves antiguas, sin fecha
    now = datetime.now(timezone.utc)
    iso = now.isoformat(timespec="minutes")
    for p in value:
        k = _key(p)
        if k not in st and _t(p["when"]) > now:
            st[k] = {"sport": p["sport"], "event": p["event"], "market": p["market"], "pick": p["pick"],
                     "when": str(p["when"]), "seen": iso, "odds": p["odds"], "book": p.get("book"),
                     "prob": p["prob"], "mkt_open": p.get("mkt_prob"), "spec": p.get("spec"), "ids": p.get("ids")}
    cur = {_key(p): p for p in allp}
    for k, r in st.items():
        if r.get("closed"):
            continue
        if _t(r["when"]) <= now:
            r["closed"] = True
            continue
        p = cur.get(k)
        if p and p.get("mkt_prob") is not None:
            r["mkt_close"], r["close_seen"], r["odds_close"] = p["mkt_prob"], iso, p.get("odds")
    for r in st.values():
        if r.get("mkt_close") is not None:
            r["clv"] = round(r["odds"] * r["mkt_close"] - 1, 4)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(st, ensure_ascii=False, indent=0), encoding="utf-8")
    uniq = _unique(st.values())
    done = [r for r in uniq if r.get("closed") and r.get("clv") is not None]
    by = {}
    for r in done:
        b = by.setdefault(r["sport"], [])
        b.append(r["clv"])
    summary = {"n": len(done), "mean": round(sum(r["clv"] for r in done) / len(done), 4) if done else None,
               "pos": round(sum(r["clv"] > 0 for r in done) / len(done), 3) if done else None,
               "by_sport": {k: {"n": len(v), "mean": round(sum(v) / len(v), 4), "pos": round(sum(x > 0 for x in v) / len(v), 3)}
                            for k, v in by.items()},
               "pending": sum(1 for r in uniq if not r.get("closed")),
               "last": sorted(done, key=lambda r: r["when"], reverse=True)[:25],
               "updated": iso}
    (SITE_DATA / "clv.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    return summary
