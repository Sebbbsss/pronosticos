"""Tenis (ATP y WTA) desde ESPN: Elo general + Elo por superficie, solo para mostrar Grand Slams, Masters 1000,
WTA 1000 y Finales (la historia usa todos los torneos del circuito para medir el nivel).

Elo estilo FiveThirtyEight: K = 250 / (partidos + 5)^0.4; probabilidad = Elo general + Elo de superficie (ATP 50%, WTA 30%).
De la probabilidad de partido (al mejor de 3) se despeja la de ganar un set; con ella salen resultado en sets,
total de sets y hándicap de sets, también al mejor de 5 (Grand Slams masculinos).
"""
from __future__ import annotations

import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from scipy.optimize import brentq

from common import DATA, ECUADOR, american_to_decimal, devig, ev, r3

BASE = "https://site.api.espn.com/apis/site/v2/sports/tennis"
DIR = DATA / "tennis"
START = date(2023, 1, 1)
TOURS = {"atp": "Men's Singles", "wta": "Women's Singles"}
CLAY = ["roland garros", "french open", "monte", "madrid", "rome", "internazionali", "italian", "barcelona", "hamburg",
        "rio", "buenos aires", "estoril", "geneva", "lyon", "bastad", "umag", "kitzbuhel", "gstaad", "houston", "marrakech",
        "munich", "bucharest", "santiago", "cordoba", "charleston", "stuttgart open", "rabat", "strasbourg", "palermo",
        "prague", "parma", "bogota", "iasi", "warsaw", "hamburg european"]
GRASS = ["wimbledon", "halle", "queen", "hertogenbosch", "s-hertogenbosch", "libema", "stuttgart", "mallorca", "eastbourne",
         "newport", "berlin", "bad homburg", "nottingham", "birmingham"]
TARGET = ["australian open", "roland garros", "french open", "wimbledon", "us open", "indian wells", "bnp paribas", "miami",
          "monte carlo", "monte-carlo", "madrid", "internazionali", "italian open", "rome", "canadian open", "national bank",
          "omnium banque", "cincinnati", "western & southern", "shanghai", "rolex paris", "paris masters", "atp finals",
          "nitto atp finals", "wta finals", "qatar totalenergies", "dubai duty free", "china open", "wuhan", "doha", "dubai",
          "beijing", "toronto", "montreal"]


def _n(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def surface(name: str) -> str:
    n = _n(name)
    if any(k in n for k in GRASS) and "stuttgart open" not in n:
        return "grass"
    if any(k in n for k in CLAY):
        return "clay"
    return "hard"


def is_target(name: str) -> bool:
    n = _n(name)
    return any(k in n for k in TARGET) and "qualif" not in n


def _get(tour, d):
    for _ in range(3):
        try:
            import requests
            r = requests.get(f"{BASE}/{tour}/scoreboard", params={"dates": d.strftime("%Y%m%d")}, timeout=40)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return None
        except Exception:
            pass
    return None


def _file(tour):
    return DIR / f"{tour}.json"  # formato viejo, se migra solo


def load(tour) -> dict:
    import store
    matches, fetched = store.load(DIR / tour, _file(tour))
    return {"matches": matches, "fetched": fetched}


def _parse(e: dict, tour: str) -> list[dict]:
    out = []
    for g in e.get("groupings") or []:
        if (g.get("grouping") or {}).get("displayName") != TOURS[tour]:
            continue
        for c in g.get("competitions") or []:
            comp = c.get("competitors") or []
            if len(comp) != 2 or any("athlete" not in t for t in comp):
                continue
            st = c["status"]["type"]
            row = {"id": c["id"], "date": c.get("date") or e["date"], "event": e["name"], "major": bool(e.get("major")),
                   "round": (c.get("round") or {}).get("displayName"), "state": st.get("state"), "done": bool(st.get("completed")),
                   "best_of": (c.get("format") or {}).get("regulation", {}).get("periods", 3),
                   "p": [t["athlete"].get("displayName") for t in comp], "pid": [t.get("id") for t in comp],
                   "flag": [(t["athlete"].get("flag") or {}).get("alt") for t in comp]}
            if row["done"]:
                w = [bool(t.get("winner")) for t in comp]
                if sum(w) != 1:
                    continue
                row["winner"] = w.index(True)
                row["sets"] = [[l.get("value") for l in t.get("linescores") or []] for t in comp]
                note = " ".join(x.get("text", "") for x in c.get("notes") or [])
                row["ret"] = bool(re.search(r"ret|w/o|walkover|def\.", note, re.I))
            out.append(row)
    return out


def update(tour: str) -> dict:
    data = load(tour)
    today = datetime.now(ECUADOR).date()
    days, d = [], START
    while d <= today + timedelta(days=2):
        if d >= today - timedelta(days=3) or d.isoformat() not in data["fetched"]:
            days.append(d)
        d += timedelta(days=3)  # cada consulta trae el torneo entero activo ese día
    days += [today + timedelta(days=k) for k in range(-1, 3)]
    with ThreadPoolExecutor(6) as ex:
        for d, j in zip(days, ex.map(lambda x: _get(tour, x), days)):
            if j is None:
                continue
            for e in j.get("events", []):
                for row in _parse(e, tour):
                    data["matches"][row["id"]] = row
            data["fetched"][d.isoformat()] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    import store
    store.save(DIR / tour, data["matches"], data["fetched"], _file(tour))
    print(f"Tenis {tour.upper()}: {sum(m['done'] for m in data['matches'].values())} partidos terminados")
    return data


# ------------------------------------------------------------------ Elo
def elo(matches: list[dict]) -> tuple[dict, dict, dict]:
    R, RS, N = {}, {}, {}
    for m in sorted((m for m in matches if m["done"] and not m.get("ret")), key=lambda m: m["date"]):
        a, b = m["pid"]
        s = surface(m["event"])
        for key in (a, b):
            R.setdefault(key, 1500.0); N.setdefault(key, 0); RS.setdefault((key, s), 1500.0); N.setdefault((key, s), 0)
        pa = 1 / (1 + 10 ** ((R[b] - R[a]) / 400))
        psa = 1 / (1 + 10 ** ((RS[(b, s)] - RS[(a, s)]) / 400))
        ya = 1.0 if m["winner"] == 0 else 0.0
        ka, kb = 250 / (N[a] + 5) ** 0.4, 250 / (N[b] + 5) ** 0.4
        ksa, ksb = 250 / (N[(a, s)] + 5) ** 0.4, 250 / (N[(b, s)] + 5) ** 0.4
        R[a] += ka * (ya - pa); R[b] -= kb * (ya - pa)
        RS[(a, s)] += ksa * (ya - psa); RS[(b, s)] -= ksb * (ya - psa)
        for key in (a, b, (a, s), (b, s)):
            N[key] += 1
    return R, RS, N


FAT_ELO = 0.0  # backtest 2026-12: 0 es lo mejor (ATP 0.6278 vs 0.6290 con 10); se muestra como dato, no ajusta
FAT_HOURS = 72


def sets_recent(hist: dict, pid: str, t: datetime) -> int:
    """Sets jugados por pid en las FAT_HOURS horas antes de t (hist: pid -> [(fecha, sets)])."""
    lo = t - timedelta(hours=FAT_HOURS)
    return sum(n for d, n in hist.get(pid, []) if lo <= d < t - timedelta(hours=2))


def _t(m):
    return datetime.fromisoformat(m["date"].replace("Z", "+00:00"))


def _sets(m):
    try:
        return sum(1 for x in m["sets"][0] if x is not None)
    except (KeyError, IndexError, TypeError):
        return 2


# Peso del Elo de superficie (backtest último año): ATP 0.5 (0.6277), WTA 0.3 (0.6234 vs 0.6253 con 0.5)
SURF_W = {"atp": 0.5, "wta": 0.3}


def p_match_elo(R, RS, a, b, s, fat=(0, 0), k=None, sw=0.5):
    k = FAT_ELO if k is None else k
    ra, rb = R.get(a, 1500) - k * fat[0], R.get(b, 1500) - k * fat[1]
    sa = RS.get((a, s), R.get(a, 1500)) - k * fat[0]
    sb = RS.get((b, s), R.get(b, 1500)) - k * fat[1]
    p1 = 1 / (1 + 10 ** ((rb - ra) / 400))
    p2 = 1 / (1 + 10 ** ((sb - sa) / 400))
    return (1 - sw) * p1 + sw * p2


def bo3(p):
    return p * p * (3 - 2 * p)


def bo5(p):
    return p ** 3 * (1 + 3 * (1 - p) + 6 * (1 - p) ** 2)


def set_markets(pm3: float, best_of: int, actual: bool = False) -> dict:
    """De la prob. de partido -> prob. de set -> mercados. actual=False: pm3 es al mejor de 3 (Elo);
    actual=True: pm3 ya es la prob. del partido en su formato (por ejemplo la del mercado)."""
    pm3 = min(max(pm3, 0.005), 0.995)
    f = bo5 if (actual and best_of == 5) else bo3
    ps = brentq(lambda x: f(x) - pm3, 1e-6, 1 - 1e-6)
    q = 1 - ps
    if best_of == 5:
        sc = {"3-0": ps ** 3, "3-1": 3 * ps ** 3 * q, "3-2": 6 * ps ** 3 * q ** 2,
              "0-3": q ** 3, "1-3": 3 * q ** 3 * ps, "2-3": 6 * q ** 3 * ps ** 2}
        p_win = sc["3-0"] + sc["3-1"] + sc["3-2"]
        tot = {"o3.5": 1 - sc["3-0"] - sc["0-3"], "o4.5": sc["3-2"] + sc["2-3"]}
        hcp = {"-1.5": sc["3-0"] + sc["3-1"], "+1.5": 1 - sc["0-3"] - sc["1-3"], "-2.5": sc["3-0"], "+2.5": 1 - sc["0-3"]}
    else:
        sc = {"2-0": ps ** 2, "2-1": 2 * ps ** 2 * q, "0-2": q ** 2, "1-2": 2 * q ** 2 * ps}
        p_win = sc["2-0"] + sc["2-1"]
        tot = {"o2.5": sc["2-1"] + sc["1-2"]}
        hcp = {"-1.5": sc["2-0"], "+1.5": 1 - sc["0-2"]}
    return {"p1": r3(p_win), "p2": r3(1 - p_win), "p_set": r3(ps), "scores": {k: r3(v) for k, v in sc.items()},
            "sets_total": {k: r3(v) for k, v in tot.items()}, "sets_hcp_p1": {k: r3(v) for k, v in hcp.items()}}


def run() -> dict:
    out = []
    now = datetime.now(timezone.utc)
    lo, hi = now - timedelta(hours=3), now + timedelta(days=2)
    for tour in TOURS:
        data = update(tour)
        ms = list(data["matches"].values())
        R, RS, N = elo(ms)
        hist = {}
        for x in ms:
            if x["done"]:
                for pid in x["pid"]:
                    hist.setdefault(pid, []).append((_t(x), _sets(x)))
        for m in ms:
            if m["state"] != "pre" or not is_target(m["event"]) or not all(m["pid"]):
                continue
            t = datetime.fromisoformat(m["date"].replace("Z", "+00:00"))
            if not (lo <= t <= hi):
                continue
            s = surface(m["event"])
            a, b = m["pid"]
            fat = (sets_recent(hist, a, t), sets_recent(hist, b, t))
            pm = p_match_elo(R, RS, a, b, s, fat, sw=SURF_W.get(tour, 0.5))
            bo = 5 if (tour == "atp" and m["major"]) else 3
            mk = set_markets(pm, bo)
            out.append({"id": m["id"], "tour": tour.upper(), "event": m["event"], "round": m["round"], "date": m["date"],
                        "surface": s, "best_of": bo, "p1": m["p"][0], "p2": m["p"][1], "flags": m["flag"],
                        "elo": [round(R.get(a, 1500)), round(R.get(b, 1500))],
                        "matches": [N.get(a, 0), N.get(b, 0)], "fatigue_sets": list(fat), "model": mk, "mkt": {}, "picks": [],
                        "low_data": min(N.get(a, 0), N.get(b, 0)) < 10})
    out.sort(key=lambda x: x["date"])
    print(f"Tenis: {len(out)} partidos próximos de Slams / 1000 / Finales")
    return {"sport": "tenis", "matches": out}


def backtest(tour="atp", ks=(0.0,), days=365):
    """Log-loss del Elo en el último año (cada partido predicho con el Elo de antes), para varios pesos de fatiga."""
    import math
    ms = sorted((m for m in load(tour)["matches"].values() if m["done"] and not m.get("ret")), key=lambda m: m["date"])
    R, RS, N, hist = {}, {}, {}, {}
    ll = {k: 0.0 for k in ks}
    n = 0
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    for m in ms:
        a, b = m["pid"]
        s = surface(m["event"])
        t = _t(m)
        if m["date"] >= cut and N.get(a, 0) >= 10 and N.get(b, 0) >= 10:
            fat = (sets_recent(hist, a, t), sets_recent(hist, b, t))
            for k in ks:
                p = min(max(p_match_elo(R, RS, a, b, s, fat, k), 1e-3), 1 - 1e-3)
                ll[k] += -math.log(p if m["winner"] == 0 else 1 - p)
            n += 1
        for key in (a, b):
            R.setdefault(key, 1500.0); N.setdefault(key, 0); RS.setdefault((key, s), 1500.0); N.setdefault((key, s), 0)
        pa = 1 / (1 + 10 ** ((R[b] - R[a]) / 400)); psa = 1 / (1 + 10 ** ((RS[(b, s)] - RS[(a, s)]) / 400))
        ya = 1.0 if m["winner"] == 0 else 0.0
        R[a] += 250 / (N[a] + 5) ** 0.4 * (ya - pa); R[b] -= 250 / (N[b] + 5) ** 0.4 * (ya - pa)
        RS[(a, s)] += 250 / (N[(a, s)] + 5) ** 0.4 * (ya - psa); RS[(b, s)] -= 250 / (N[(b, s)] + 5) ** 0.4 * (ya - psa)
        for key in (a, b, (a, s), (b, s)):
            N[key] += 1
        for pid in (a, b):
            hist.setdefault(pid, []).append((t, _sets(m)))
    for k in ks:
        print(f"Elo {tour} fatiga {k:4} Elo/set: log-loss {ll[k] / max(n, 1):.4f} en {n} partidos")
    return {k: ll[k] / max(n, 1) for k in ks}


if __name__ == "__main__":
    r = run()
    for t in TOURS:
        backtest(t, (0.0, 3.0, 6.0, 10.0, 15.0))
    print(json.dumps(r["matches"][:1], ensure_ascii=False)[:600])
