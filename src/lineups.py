"""Alineaciones de fútbol (ESPN): titulares confirmados ~1 h antes y «rotación» = titulares habituales que no salen.

Titulares habituales = los 11 con más titularidades en los últimos 5 partidos del equipo (cualquier competición
cubierta por ESPN). Caché de alineaciones en data/lineups/{slug}.json: {event_id: {team: [ids titulares]}}.
El efecto de la rotación sobre los goles se mide con backtest() y se guarda en config/lineup_effect.json.
"""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import espn
from common import CONFIG, DATA, intact, read_json, safe, write_json

DIR = DATA / "lineups"
USUAL_N = 5
EFFECT = CONFIG / "lineup_effect.json"


def line(pos) -> str:
    """Puesto de ESPN («CD-L», «AM») -> P portero, D defensa, M medio o F delantero."""
    p = str(pos or "").upper().split("-")[0]
    return "P" if p == "G" else "D" if p in ("D", "SW", "WB", "LWB", "RWB") or p.endswith("B") or p == "CD" else "M" if p.endswith("M") else "F" if p else ""


def _rosters(j: dict) -> dict:
    out = {}
    for t in j.get("rosters") or []:
        first = [p for p in t.get("roster") or [] if p.get("starter")]
        st = [p["athlete"]["id"] for p in first]
        names = {p["athlete"]["id"]: p["athlete"].get("displayName") or p["athlete"].get("fullName") for p in first}
        if len(st) >= 11:
            who = [[names[p["athlete"]["id"]], int(k) if (k := str(p.get("jersey") or "")).isdigit() else None,
                    line((p.get("position") or {}).get("abbreviation")), str(p["athlete"]["id"])] for p in first]
            who.sort(key=lambda w: "PDMF".find(w[2]) if w[2] else 9)
            out[t["team"]["displayName"]] = {"xi": st, "names": names, "formation": t.get("formation"), "side": t.get("homeAway"), "who": who}
    return out


def _get_roster(slug, eid):
    j = espn.summary(f"soccer/{slug}", eid)
    return eid, (safe(_rosters, j) if j else None) or None


def _load(slug):
    return intact(read_json(DIR / f"{slug}.json", {}))


def _save(slug, d):
    write_json(DIR / f"{slug}.json", d)


def fetch(slug, eids, workers=8):
    d = _load(slug)
    todo = [e for e in eids if e not in d]
    if todo:
        with ThreadPoolExecutor(workers) as ex:
            for eid, r in ex.map(lambda e: _get_roster(slug, e), todo):
                if r:
                    d[eid] = {t: {"xi": v["xi"]} for t, v in r.items()}
        _save(slug, d)
    return d


def team_history(all_rows):
    """Por equipo: lista ordenada de (fecha, set de titulares)."""
    hist = {}
    for date, team, xi in sorted(all_rows):
        hist.setdefault(team, []).append((date, set(xi)))
    return hist


def rotation(hist, team, date, xi):
    prev = [s for d, s in hist.get(team, []) if d < date][-USUAL_N:]
    if len(prev) < 3:
        return None
    usual = {p for p, _ in Counter(p for s in prev for p in s).most_common(11)}
    return len(usual - set(xi))


# ------------------------------------------------------------------ backtest
BT_SLUGS = ["eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "eng.2", "ned.1", "por.1", "eng.fa", "eng.league_cup",
            "esp.copa_del_rey", "ita.coppa_italia", "ger.dfb_pokal", "fra.coupe_de_france", "uefa.champions", "uefa.europa"]


def backtest(slugs=BT_SLUGS, days=500):
    import numpy as np
    import espn_soccer as E
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    games, rows = [], []
    for slug in slugs:
        try:
            ms = [m for m in E.load(slug) if m.get("done") and m["date"] >= cut]
        except Exception:
            continue
        d = fetch(slug, [m["id"] for m in ms])
        for m in ms:
            r = d.get(m["id"])
            if not r or m["home"] not in r or m["away"] not in r:
                continue
            games.append((slug, m))
            rows += [(m["date"], m["home"], r[m["home"]]["xi"]), (m["date"], m["away"], r[m["away"]]["xi"])]
        print(slug, len(ms), "partidos,", len(d), "alineaciones", flush=True)
    hist = team_history(rows)
    # goles a favor de cada equipo vs su media reciente (10 partidos) y la media en contra del rival
    gf, ga = {}, {}
    for slug, m in sorted(games, key=lambda x: x[1]["date"]):
        for t, o, g in ((m["home"], m["away"], m["hg"]), (m["away"], m["home"], m["ag"])):
            gf.setdefault(t, []).append((m["date"], g)); ga.setdefault(o, []).append((m["date"], g))
    X, Y, C = [], [], []
    lineups = {}
    for slug, m in games:
        lineups.setdefault(slug, _load(slug))
    for slug, m in games:
        r = lineups[slug][m["id"]]
        for t, o, g, home in ((m["home"], m["away"], m["hg"], 1), (m["away"], m["home"], m["ag"], 0)):
            rt, ro = rotation(hist, t, m["date"], r[t]["xi"]), rotation(hist, o, m["date"], r[o]["xi"])
            a = [x for d, x in gf.get(t, []) if d < m["date"]][-10:]
            b = [x for d, x in ga.get(o, []) if d < m["date"]][-10:]
            if rt is None or ro is None or len(a) < 5 or len(b) < 5:
                continue
            X.append((rt, ro)); Y.append(g); C.append((np.mean(a) + np.mean(b)) / 2 * (1.08 if home else 0.93))
    X, Y, C = np.array(X, float), np.array(Y, float), np.array(C, float)
    from scipy.optimize import minimize
    def nll(b):  # Poisson: lambda = base · exp(b0·rot propia + b1·rot rival)
        lam = C * np.exp(b[0] * X[:, 0] + b[1] * X[:, 1] + b[2])
        return -(Y * np.log(lam) - lam).mean()
    n = len(Y); tr = np.arange(n) < int(n * 0.7)
    res = minimize(lambda b: nll(b) if True else 0, [0, 0, 0], method="Nelder-Mead")
    b = res.x
    base_te = -(Y[~tr] * np.log(C[~tr] * np.exp(b[2])) - C[~tr] * np.exp(b[2])).mean()
    lam = C * np.exp(b[0] * X[:, 0] + b[1] * X[:, 1] + b[2])
    full_te = -(Y[~tr] * np.log(lam[~tr]) - lam[~tr]).mean()
    out = {"n": int(n), "per_own_missing": round(float(b[0]), 4), "per_opp_missing": round(float(b[1]), 4),
           "ll_test_without": round(float(base_te), 5), "ll_test_with": round(float(full_te), 5),
           "mean_rotation": round(float(X[:, 0].mean()), 2),
           "by_rotation": {int(k): [int((X[:, 0] == k).sum()), round(float(Y[X[:, 0] == k].mean() / C[X[:, 0] == k].mean()), 3)]
                           for k in range(0, 9) if (X[:, 0] == k).sum() >= 30}}
    print(json.dumps(out, ensure_ascii=False))
    return out


if __name__ == "__main__":
    import sys
    r = backtest()
    if "--save" in sys.argv:
        EFFECT.write_text(json.dumps(r), encoding="utf-8")


# ------------------------------------------------------------------ en vivo
def _espn_event(slug, m):
    """Id de ESPN de un partido de football-data (por fecha y nombres)."""
    from espn_soccer import find, upcoming
    r = find(upcoming(slug), m["home"], m["away"], datetime.fromisoformat(m["kickoff"]), 6)
    return r["id"] if r else None


def attach(fut) -> int:
    """Titulares confirmados de los partidos que empiezan en las próximas 3 h (ESPN los publica ~1 h antes).
    En el modelo de goles la rotación NO se usa (backtest: efecto ~0). Sí se usa en los props de tiros:
    los jugadores que no son titulares se marcan como suplentes."""
    from history import DIV_ESPN
    from odds_api import _sim
    now = datetime.now(timezone.utc)
    n = 0
    for m in (fut or {}).get("matches", []):
        t = datetime.fromisoformat(m["kickoff"])
        if not (now - timedelta(minutes=20) <= t <= now + timedelta(hours=3)):
            continue
        slug = m["div"] if m.get("source") == "ESPN" else DIV_ESPN.get(m.get("div"))
        if not slug:
            continue
        eid = m.get("espn_id") or _espn_event(slug, m)
        ro = {x["side"]: x for x in (_get_roster(slug, eid)[1] or {}).values()} if eid else {}
        if "home" not in ro or "away" not in ro:   # por el lado y no por el nombre: «Man United» en ESPN es «Manchester United»
            continue
        n += 1
        # «who»: [nombre, dorsal, puesto, número de ESPN]; photos.py cambia el número por la foto
        m["lineups"] = {s: {"formation": ro[s]["formation"], "xi": [w[0] for w in ro[s]["who"]], "who": ro[s]["who"]} for s in ("home", "away")}
        ps = m.get("player_shots") or {}
        for side in ("home", "away"):
            xi = m["lineups"][side]["xi"]
            for pl in (ps.get(side) or {}).get("players", []):
                pl["starter"] = any(_sim(pl["name"], x) >= 0.85 for x in xi)
    print(f"Alineaciones confirmadas: {n} partidos")
    return n
