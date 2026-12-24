"""Combinada del día: dos selecciones de cuota máxima 1.25 (≈1.50 combinada) respaldadas por los datos.

Una pata entra solo si:
  - tiene cuota real entre 1.13 y 1.25 y referencia de mercado sin margen (Pinnacle o promedio de casas),
  - el modelo y el mercado coinciden (ambos ≥ 76% y a menos de 6 puntos entre sí),
  - no tiene avisos (pocos datos, discrepancia, cuota fuera de mercado) y se juega hoy (hora Ecuador) y aún no empieza.
Entre los pares de partidos distintos con cuota combinada 1.35-1.57 se elige el de mayor valor esperado.
Ojo (Monte Carlo): si las patas no tienen value, la combinada pierde más rápido que una simple.
"""
from __future__ import annotations

import heapq
import math
from datetime import datetime, timedelta, timezone
from itertools import combinations

from common import safe
from respaldo import is_backup

MIN_ODD, MAX_ODD = 1.13, 1.25
MIN_PROB, MAX_DIFF = 0.76, 0.06
MIN_COMBO, MAX_COMBO = 1.35, 1.57


def _when(p):
    t = datetime.fromisoformat(str(p["when"]).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def reason(p, now) -> str | None:
    """Por qué una selección NO califica (None = califica)."""
    o = p.get("odds") or 0
    if not _in_window(p["when"], now):
        return "no es de hoy (hora Ecuador)" if _when(p) > now else "ya empezó"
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
            "ev": round(p["prob"] * p["odds"] - 1, 3), "tier": p.get("tier"), "spec": p.get("spec"), "ids": p.get("ids")}


# ------------------------------------------------------------------ todos los mercados del modelo
P_LO, P_HI = 0.78, 0.885   # cuota justa 1.13 - 1.28 (en la casa, con margen, ~1.10 - 1.25)
FAIR_LO, FAIR_HI = 1.45, 1.62
GOAL_PICKS = {"1X": "1X (local o empate)", "X2": "X2 (visitante o empate)", "12": "12 (no empate)", "1": "Gana local",
              "2": "Gana visitante", "home_scores": "Marca el local", "away_scores": "Marca el visitante",
              "o0.5": "Más de 0.5 goles", "o1.5": "Más de 1.5 goles", "u2.5": "Menos de 2.5 goles",
              "u3.5": "Menos de 3.5 goles", "u4.5": "Menos de 4.5 goles", "nbtts": "No marcan ambos"}
STAT_OK = ("corners", "cards", "sot")  # validadas en el backtest


EC = timezone(timedelta(hours=-5))


def _in_window(when, now, days=0):
    """Partidos que aún no empiezan (15 min de margen) entre hoy y hoy + days (fechas en hora de Ecuador).
    days=0: solo hoy (combinada del día); days=2: hoy, mañana y pasado (combinada de varios días)."""
    t = _when({"when": when})
    d = (t.astimezone(EC).date() - now.astimezone(EC).date()).days
    return t >= now + timedelta(minutes=15) and 0 <= d <= days


def _cand(sport, event, when, market, pick, p, src, tier, spec=None, ids=None):
    return {"sport": sport, "event": event, "when": str(when), "market": market, "pick": pick, "prob": round(p, 3),
            "fair": round(1 / p, 2), "min_odds": round(1.03 / p, 2), "src": src, "tier": tier, "spec": spec,
            "ids": {"sport": sport, "when": str(when), **(ids or {})}}


def all_legs(nba, fut, extra, days=0, lo=P_LO, hi=P_HI) -> list[dict]:
    """Todas las selecciones con probabilidad entre `lo` y `hi`."""
    now = datetime.now(timezone.utc)
    out = []
    for m in (fut or {}).get("matches", []):
        out += safe(_football_legs, m, now, days, lo, hi) or []
    for lab, data in [("NBA", nba)] + [(k.upper(), v) for k, v in (extra or {}).items()]:
        for g in (data or {}).get("games", []):
            out += safe(_us_legs, lab, data, g, now, days, lo, hi) or []
    return out


def _football_legs(m: dict, now, days: int, lo: float, hi: float) -> list[dict]:
    from props import _over
    out = []
    if m.get("low_data") or m.get("time_tbd") or not _in_window(m["kickoff"], now, days):   # sin hora confirmada podría haber empezado ya
        return []
    g = m.get("goals_final") or m.get("goals")
    ev_ = f"{m['home']} vs {m['away']}"
    mk = str(m.get("fair_src") or "")
    tier = 1 if mk.startswith("mercado") else 2
    src = "mercado + modelo" if tier == 1 else "solo modelo"
    vals = {k: g.get(k) for k in ("1X", "X2", "12", "1", "2", "home_scores", "away_scores", "o0.5", "o1.5")}
    vals.update({"u2.5": 1 - g["o2.5"], "u3.5": 1 - g["o3.5"], "u4.5": 1 - g["o4.5"], "nbtts": 1 - g["btts"]})
    fids = {"div": m.get("div"), "home": m["home"], "away": m["away"]}
    for k, p in vals.items():
        if p is not None and lo <= p <= hi:
            lab = GOAL_PICKS[k].replace("local", m["home"]).replace("visitante", m["away"])
            if k in ("1X", "X2", "12", "1", "2"):
                sp = {"t": "res", "k": k}
            elif k in ("home_scores", "away_scores", "nbtts"):
                sp = {"t": "score", "k": k}
            else:
                sp = {"t": "ou", "stat": "goals", "side": "total", "line": float(k[1:]), "over": k[0] == "o"}
            out.append(_cand("Fútbol", ev_, m["kickoff"], "Goles / resultado", lab, p, src, tier, sp, fids))
    for k in STAT_OK:
        s = (m.get("stats") or {}).get(k)
        if not s or s.get("verif") is False:   # si luego no se puede comprobar, no entra
            continue
        best = None
        for side, who in (("total", "total"), ("home", m["home"]), ("away", m["away"])):
            mean, disp = s[f"{side}_mean"], s[f"{side}_disp"]
            for L in [x + 0.5 for x in range(0, int(mean * 2) + 3)]:
                for over in (True, False):
                    p = _over(mean, disp, L) if over else 1 - _over(mean, disp, L)
                    if lo <= p <= hi and (best is None or abs(p - 0.84) < abs(best[0] - 0.84)):
                        best = (p, f"{s['label']} {'' if side == 'total' else who + ' '}{'más' if over else 'menos'} de {L}",
                                {"t": "ou", "stat": k, "side": side, "line": L, "over": over})
        if best:
            out.append(_cand("Fútbol", ev_, m["kickoff"], s["label"], best[1], best[0], "modelo (backtest)", 2, best[2], fids))
    return out


def _us_legs(lab: str, data: dict, g: dict, now, days: int, lo: float, hi: float) -> list[dict]:
    from props import _over
    out = []
    if g.get("low_data") or not _in_window(g["date"], now, days):
        return []
    ev_ = f"{g['away']} @ {g['home']}"
    mdl = g.get("model") or {}
    ph = (mdl.get("final") or {}).get("p_home")
    if ph is not None:
        for side, team, p in (("home", g["home"], ph), ("away", g["away"], 1 - ph)):
            if lo <= p <= hi:
                out.append(_cand(lab, ev_, g["date"], "Ganador", f"Gana {team}", p, "mercado + modelo", 1,
                                 {"t": "ml", "side": side}, {"eid": g["event_id"]}))
    if lab in ("NFL", "NHL") and not is_backup(g["event_id"]):   # sin el id de ESPN no hay cómo comprobar lo que hizo el jugador
        labels = data.get("stat_labels", {})
        for side in ("home", "away"):
            for pl in (g.get("players") or {}).get(side, []):
                if pl.get("status"):
                    continue
                for st, v in pl["stats"].items():
                    if st == "saves":
                        continue
                    for L in {v.get("l85"), v.get("l75")} - {None}:
                        p = _over(v["mean"], v["disp"], L)
                        if lo <= p <= hi:
                            out.append(_cand(lab, ev_, g["date"], "Jugador",
                                             f"{pl['player']} más de {L} {labels.get(st, st).lower()}", p, "props calibrados", 2,
                                             {"t": "prop", "pid": pl["player_id"], "stat": st, "line": L, "over": True},
                                             {"eid": g["event_id"]}))
    return out


# De nada sirve una selección que la casa no ofrece: goles y ganador los tienen todas; las líneas tan bajas de un jugador
# («más de 2.5 yardas»), casi ninguna, así que solo entran si no hay otro par
EXTRA = {"Goles / resultado": 0.01, "Ganador": 0.01, "Jugador": -0.2}


def _score(a: dict, b: dict) -> float:
    """Lo más probable primero, con ventaja para lo que respalda el mercado."""
    return a["prob"] * b["prob"] + sum(0.03 * (l["tier"] == 1) + EXTRA.get(l["market"], 0) for l in (a, b))


def _combo(legs: list[dict], house=None) -> dict:
    pr = math.prod(l["prob"] for l in legs)
    c = {"legs": legs, "prob": round(pr, 3), "fair": round(1 / pr, 2), "min_odds": round(1.03 / pr, 2)}
    if house:
        house.put(c)
    return c


def all_markets(nba, fut, extra, days=0, skip: dict | None = None, house=None) -> dict:
    """El mejor par de partidos distintos con cuota justa entre FAIR_LO y FAIR_HI, y otros tres con partidos que no se repiten.
    `skip`: otra combinada cuyos partidos no se usan, para que las dos no salgan iguales.
    `house`: lo que paga 1xBet (onexbet.Prices). Los pares con precio van delante, del que más devuelve por cada unidad apostada
    al que menos, redondeado al punto; a igualdad y entre los que no tienen precio, el más probable.
    Se comparan todas las selecciones: quedarse antes con la más probable de cada partido dejaba sin combinada los días de
    muchos partidos (y los de muy pocos), porque dos muy probables juntas pagan menos de lo que se busca."""
    no = {l["event"] for l in (skip or {}).get("legs", [])}
    legs_ = [l for l in all_legs(nba, fut, extra, days) if l["event"] not in no]
    # lo que devuelve de media cada unidad. Sin el mercado detrás, un precio que parece muy bueno es un fallo del modelo
    back = {id(l): p[0] * l["prob"] for l in legs_ if l["tier"] == 1 and (p := house.of(l))} if house else {}
    ok = [(round(back.get(id(a), 0) * back.get(id(b), 0), 2), _score(a, b), a, b) for a, b in combinations(legs_, 2)
          if a["event"] != b["event"] and FAIR_LO <= 1 / (a["prob"] * b["prob"]) <= FAIR_HI]
    pairs, used = [], set()
    for _, _, a, b in heapq.nlargest(3000, ok, key=lambda x: x[:2]):
        if used.isdisjoint((a["event"], b["event"])):
            used |= {a["event"], b["event"]}
            pairs.append(_combo([a, b], house))
    if house:
        n, top = sum(x[0] > 0 for x in ok), max(ok, key=lambda x: x[:2], default=(0,))[0]
        print(f"1xBet: precio para {len(back)} de {len(legs_)} selecciones y {n} de {len(ok)} pares" + (f"; el mejor devuelve {top:.2f}" if n else ""))
    return {"best": pairs[0] if pairs else None, "alternatives": pairs[1:4], "candidates": len(legs_), "priced": len(back),
            "days": days, "rules": {"p_lo": P_LO, "p_hi": P_HI, "fair_lo": FAIR_LO, "fair_hi": FAIR_HI}}


def single(nba, fut, extra, house) -> dict | None:
    """La apuesta simple del día en 1xBet, que solo va al Historial para compararla con la combinada: gana un equipo, con una
    cuota justa como la de las dos juntas, y de todas la que más devuelve por cada unidad (a igualdad, la más probable).
    Solo el ganador y con probabilidad de mercado: es lo que se midió, y buscando la mejor pagada, un fallo del modelo saldría
    siempre elegido. En 2024-25 (17 ligas, 151 días), jugada al publicarse devolvía 1.023 según las cuotas de cierre [1.013,
    1.033]; esperando al cierre, 1.004: 1xBet corrige esos precios, y por eso se cuenta el de la publicación. El resultado de
    aquellos días fue 0.93 [0.81, 1.05]: muy pocos para saber, y por eso se sigue sin dinero."""
    got = [(round(p[0] * l["prob"], 2), l["prob"], l) for l in all_legs(nba, fut, extra, lo=1 / FAIR_HI, hi=1 / FAIR_LO)
           if l["tier"] == 1 and (l["spec"]["t"] == "ml" or l["spec"].get("k") in ("1", "2")) and (p := house.of(l))] if house else []
    if not got:
        return None
    c = _combo([max(got, key=lambda x: x[:2])[2]], house)
    print(f"Simple del día: {c['legs'][0]['pick']} ({c['legs'][0]['event']}) a {c['house']['odds']}, entre {len(got)} con precio de 1xBet")
    return {**c, "odds": c["house"]["odds"]}


def refresh(c: dict, nba, fut, extra, house=None) -> dict:
    """Una combinada ya publicada con la probabilidad, la mínima y el precio de ahora. La mínima no puede quedarse en la de la
    mañana: si el mercado deja de confiar en un equipo, su cuota sube y parecería que la casa paga de más."""
    cur = all_legs(nba, fut, extra, lo=0.02, hi=0.98)
    legs = []
    for l in c["legs"]:
        same = [x for x in cur if (x["event"], x["spec"], x["tier"]) == (l["event"], l["spec"], l["tier"])]
        x = min(same, key=lambda x: x["when"] != l["when"], default=l)
        legs.append({**l, "house": None, **{k: x[k] for k in ("prob", "fair", "min_odds")}})
    return _combo(legs, house)
