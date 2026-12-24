"""NFL, NHL y MLB desde ESPN (gratis, sin clave): resultados, calendario y cuotas DraftKings + modelos.

Modelo de equipo (los tres): regresión ridge ponderada por recencia de los puntos/goles/carreras anotados
(promedio + localía + ataque del equipo − defensa del rival).
  NFL: diferencia y total con distribución normal (desviaciones sacadas de los residuos).
  NHL: goles Poisson por equipo; si empatan en el tiempo regular hay prórroga/penales (gana local 52%, +1 gol al total).
  MLB: carreras binomial negativa; si empatan hay entradas extra (gana local 52%, +1 carrera). No tiene en cuenta al
       lanzador abridor, que es lo que más mueve una línea de MLB: tómalo como referencia general.
Salida con la misma forma que nba.json para que la página lo muestre igual.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np
import requests
from scipy.stats import nbinom, norm, poisson

import store
from common import DATA, ECUADOR, american_to_decimal, devig, espn_ended, ev, r3

BASE = "https://site.api.espn.com/apis/site/v2/sports"
SPORTS = {
    "nfl": {"path": "football/nfl", "start": date(2025, 9, 1), "half_life": 150, "ridge": 3.0, "unit": "puntos",
            "kind": "normal", "label": "NFL", "country": "Estados Unidos", "logo": "nfl"},
    "nhl": {"path": "hockey/nhl", "start": date(2025, 10, 1), "half_life": 365, "ridge": 8.0, "unit": "goles",
            "kind": "poisson", "label": "NHL", "country": "Estados Unidos / Canadá", "logo": "nhl"},
    "mlb": {"path": "baseball/mlb", "start": date(2025, 3, 20), "half_life": 365, "ridge": 100.0, "unit": "carreras",
            "kind": "nbinom", "disp": 1.9, "label": "MLB", "country": "Estados Unidos", "logo": "mlb"},
}
OT_HOME = 0.52


# ------------------------------------------------------------------ datos
def _get(path, params):
    for _ in range(3):
        try:
            r = requests.get(f"{BASE}/{path}/scoreboard", params=params, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return None
        except requests.RequestException:
            pass
    return None


def _odds(c: dict) -> dict:
    o = (c.get("odds") or [None])[0]
    if not o:
        return {}

    def dig(*path):
        x = o
        for k in path:
            x = x.get(k) if isinstance(x, dict) else None
        return x

    def am(*path):
        v = dig(*path)
        try:
            return american_to_decimal(float(str(v).replace("EVEN", "100"))) if v not in (None, "", "OFF") else None
        except (TypeError, ValueError):
            return None

    def num(v):
        try:
            return float(str(v).lstrip("ou+"))
        except (TypeError, ValueError):
            return None

    line = num(dig("pointSpread", "home", "close", "line"))
    total = num(dig("total", "over", "close", "line")) or num(o.get("overUnder"))
    return {"book": (o.get("provider") or {}).get("name"),
            "home_ml": am("moneyline", "home", "close", "odds"), "away_ml": am("moneyline", "away", "close", "odds"),
            "home_line": line, "home_line_odds": am("pointSpread", "home", "close", "odds"),
            "away_line_odds": am("pointSpread", "away", "close", "odds"),
            "total": total, "over_odds": am("total", "over", "close", "odds"), "under_odds": am("total", "under", "close", "odds")}


def _compact(e: dict) -> dict | None:
    c = e["competitions"][0]
    side = {t["homeAway"]: t for t in c["competitors"]}
    if "home" not in side or "away" not in side:
        return None
    st = e["status"]["type"]
    if (c.get("type") or {}).get("abbreviation") in ("ALLSTAR", "PRO"):
        return None
    h, a = side["home"]["team"], side["away"]["team"]
    row = {"id": e["id"], "date": e["date"], "state": st.get("state"), "done": espn_ended(st),
           "season_type": (e.get("season") or {}).get("type"),
           "home": h.get("abbreviation"), "away": a.get("abbreviation"),
           "home_name": h.get("displayName"), "away_name": a.get("displayName"),
           "home_logo": h.get("logo"), "away_logo": a.get("logo"), "neutral": bool(c.get("neutralSite"))}
    if row["done"]:
        try:
            row["hs"], row["as"] = int(side["home"]["score"]), int(side["away"]["score"])
        except (KeyError, TypeError, ValueError):
            return None
        row["periods"] = len(side["home"].get("linescores") or [])
    else:
        row["mkt"] = _odds(c)
        prob = {}
        for k, t in side.items():
            pr = [x for x in t.get("probables") or [] if x.get("name") in ("probableStartingPitcher", "probableStartingGoalie")]
            if pr and pr[0].get("athlete"):
                prob["h" if k == "home" else "a"] = {"id": str(pr[0]["athlete"]["id"]), "name": pr[0]["athlete"].get("displayName")}
        if prob:
            row["probables"] = prob
    return row


def _file(sport):
    return DATA / sport / "games.json"  # formato viejo, se migra solo


def load(sport) -> dict:
    import store
    games, fetched = store.load(DATA / sport, _file(sport))
    return {"games": games, "fetched": fetched}


def update(sport: str) -> dict:
    cfg = SPORTS[sport]
    data = load(sport)
    today = datetime.now(ECUADOR).date()
    days = []
    d = cfg["start"]
    while d <= today + timedelta(days=3):
        key = d.isoformat()
        recent = d >= today - timedelta(days=2)
        if recent or key not in data["fetched"]:
            days.append(d)
        d += timedelta(days=1)

    def one(d):
        return d, _get(cfg["path"], {"dates": d.strftime("%Y%m%d"), "limit": 100})

    with ThreadPoolExecutor(8) as ex:
        for d, j in ex.map(one, days):
            if j is None:
                continue
            for e in j.get("events", []):
                row = _compact(e)
                if row:
                    data["games"][row["id"]] = row
            data["fetched"][d.isoformat()] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    import store
    store.save(DATA / sport, data["games"], data["fetched"], _file(sport))
    print(f"{cfg['label']}: {len(days)} días consultados, {sum(g['done'] for g in data['games'].values())} partidos terminados")
    return data


# ------------------------------------------------------------------ modelo
def fit(games: list[dict], cfg: dict, today: date) -> dict | None:
    done = [g for g in games if g["done"] and g.get("season_type") != 1]  # sin pretemporada
    if len(done) < 40:
        return None
    teams = sorted({g["home"] for g in done} | {g["away"] for g in done})
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    rows, y, w = [], [], []
    for g in done:
        age = (today - datetime.fromisoformat(g["date"].replace("Z", "+00:00")).date()).days
        wt = 0.5 ** (age / cfg["half_life"])
        for att, dfn, pts, home in ((g["home"], g["away"], g["hs"], 0 if g["neutral"] else 1),
                                     (g["away"], g["home"], g["as"], 0)):
            x = np.zeros(2 * n + 2)
            x[0] = 1; x[1] = home; x[2 + idx[att]] = 1; x[2 + n + idx[dfn]] = -1
            rows.append(x); y.append(pts); w.append(wt)
    X, Y, W = np.array(rows), np.array(y, float), np.array(w)
    lam = np.full(2 * n + 2, cfg["ridge"]); lam[:2] = 0
    A = X.T @ (X * W[:, None]) + np.diag(lam)
    beta = np.linalg.solve(A, X.T @ (W * Y))
    pred = X @ beta
    res = Y - pred
    # residuos de diferencia y total por partido (pares consecutivos)
    rh, ra = res[0::2], res[1::2]
    ww = W[0::2]
    sd_m = float(np.sqrt(np.average((rh - ra) ** 2, weights=ww)) * 1.03)
    sd_t = float(np.sqrt(np.average((rh + ra) ** 2, weights=ww)) * 1.03)
    games_n = {t: sum(1 for g in done if t in (g["home"], g["away"])) for t in teams}
    return {"idx": idx, "n": n, "beta": beta, "sd_margin": sd_m, "sd_total": sd_t, "games": games_n,
            "home_adv": float(beta[1]), "mean": float(beta[0])}


def predict(f: dict, home: str, away: str, neutral=False) -> tuple[float, float] | None:
    if home not in f["idx"] or away not in f["idx"]:
        return None
    b, n, i, j = f["beta"], f["n"], f["idx"][home], f["idx"][away]
    ph = b[0] + (0 if neutral else b[1]) + b[2 + i] - b[2 + n + j]
    pa = b[0] + b[2 + j] - b[2 + n + i]
    return max(ph, 0.3), max(pa, 0.3)


def _discrete(cfg, lh, la, nmax):
    k = np.arange(nmax + 1)
    if cfg["kind"] == "poisson":
        ph, pa = poisson.pmf(k, lh), poisson.pmf(k, la)
    else:
        d = cfg["disp"]
        ph = nbinom.pmf(k, lh / (d - 1), 1 / d)
        pa = nbinom.pmf(k, la / (d - 1), 1 / d)
    M = np.outer(ph, pa)
    M /= M.sum()
    mar, tot = {}, {}
    for i in range(nmax + 1):
        for j in range(nmax + 1):
            p = M[i, j]
            if i == j:  # prórroga / entradas extra: +1 al ganador
                for dm, q in ((1, OT_HOME), (-1, 1 - OT_HOME)):
                    mar[dm] = mar.get(dm, 0) + p * q
                tot[i + j + 1] = tot.get(i + j + 1, 0) + p
            else:
                mar[i - j] = mar.get(i - j, 0) + p
                tot[i + j] = tot.get(i + j, 0) + p
    p_tie = float(np.trace(M))
    return mar, tot, p_tie, M


def markets(cfg, f, g, adj=(1.0, 1.0)) -> dict | None:
    """adj = (factor sobre lo que anota el local, factor sobre lo que anota el visitante): titular rival."""
    pr = predict(f, g["home"], g["away"], g.get("neutral"))
    if not pr:
        return None
    ph_, pa_ = pr[0] * adj[0], pr[1] * adj[1]
    out = {"pts_home": round(ph_, 1), "pts_away": round(pa_, 1), "margin": round(ph_ - pa_, 1), "total": round(ph_ + pa_, 1),
           "sd_margin": round(f["sd_margin"], 1), "sd_total": round(f["sd_total"], 1), "kind": cfg["kind"],
           "unit": cfg["unit"]}
    mk = g.get("mkt") or {}
    if cfg["kind"] == "normal":
        mm, sm, tt, st = ph_ - pa_, f["sd_margin"], ph_ + pa_, f["sd_total"]
        p_home = float(1 - norm.cdf(0, mm, sm))
        cover = (lambda L: float(1 - norm.cdf(-L, mm, sm)))
        over = (lambda L: float(1 - norm.cdf(L, tt, st)))
    else:
        mar, tot, p_tie, M = _discrete(cfg, ph_, pa_, 15 if cfg["kind"] == "poisson" else 30)
        if cfg["kind"] == "poisson":  # hockey en tiempo reglamentario (60 min), como liquidan muchas casas
            n = M.shape[0]
            I, J = np.indices(M.shape)
            out["reg"] = {"1": r3(M[I > J].sum()), "X": r3(p_tie), "2": r3(M[I < J].sum()),
                          "over": {str(L): r3(M[I + J > L].sum()) for L in (4.5, 5.5, 6.5, 7.5)}}
        out["dist"] = {"margin": {str(k): round(v, 5) for k, v in sorted(mar.items()) if v > 1e-5},
                       "total": {str(k): round(v, 5) for k, v in sorted(tot.items()) if v > 1e-5}}
        out["p_tie_reg"] = r3(p_tie)
        p_home = sum(v for k, v in mar.items() if k > 0)
        cover = (lambda L: sum(v for k, v in mar.items() if k + L > 0))
        over = (lambda L: sum(v for k, v in tot.items() if k > L))
    out["p_home"], out["p_away"] = r3(p_home), r3(1 - p_home)
    picks = []
    pm_h, pm_a = devig([mk.get("home_ml"), mk.get("away_ml")])
    if pm_h is not None:
        for side, pm, odd, pmk in (("home", p_home, mk["home_ml"], pm_h), ("away", 1 - p_home, mk["away_ml"], pm_a)):
            picks.append({"market": "Ganador", "pick": g[side], "prob": r3(pm), "odds": odd, "mkt_prob": r3(pmk),
                          "ev": r3(ev(pm, odd))})
    if mk.get("home_line") is not None:
        L = mk["home_line"]
        pc = cover(L)
        out["p_home_cover"] = r3(pc)
        oh, oa = mk.get("home_line_odds") or 1.91, mk.get("away_line_odds") or 1.91
        mh, ma = devig([oh, oa])
        sg = lambda x: f"{x:+g}"  # noqa: E731
        picks += [{"market": "Hándicap", "pick": f"{g['home']} {sg(L)}", "prob": r3(pc), "odds": oh, "mkt_prob": r3(mh), "ev": r3(ev(pc, oh))},
                  {"market": "Hándicap", "pick": f"{g['away']} {sg(-L)}", "prob": r3(1 - pc), "odds": oa, "mkt_prob": r3(ma), "ev": r3(ev(1 - pc, oa))}]
    if mk.get("total"):
        L = mk["total"]
        po = over(L)
        out["p_over_mkt"] = r3(po)
        oo, ou = mk.get("over_odds") or 1.91, mk.get("under_odds") or 1.91
        mo, mu = devig([oo, ou])
        picks += [{"market": "Total", "pick": f"Más de {L}", "prob": r3(po), "odds": oo, "mkt_prob": r3(mo), "ev": r3(ev(po, oo))},
                  {"market": "Total", "pick": f"Menos de {L}", "prob": r3(1 - po), "odds": ou, "mkt_prob": r3(mu), "ev": r3(ev(1 - po, ou))}]
    out["picks"] = picks
    return out


QB_OWN, QB_OPP = 3.0, 1.0
QB_OUT = ("out", "injured reserve", "doubtful", "suspension", "ir")


def qb_status() -> dict:
    """QB titular de cada equipo (más intentos de pase en su último partido) y si figura fuera."""
    import props
    box, _ = store.load(DATA / "nfl_box")
    inj = props.injuries("nfl")
    last = {}
    for b in sorted(box.values(), key=lambda b: b["date"]):
        for t in (b["home"], b["away"]):
            last[t] = b
    out = {}
    for t, b in last.items():
        qbs = [(s.get("pass_att", 0), name) for pid, name, team, grp, s in b["p"] if team == t and grp == "QB"]
        if qbs:
            name = max(qbs)[1]
            st = inj.get(name, "")
            out[t] = {"name": name, "status": "" if st.lower() == "active" else st, "out": st.lower().startswith(QB_OUT)}
    return out


def starter_ratings(sport: str, cutoff: str) -> dict | None:
    """Ratings de abridores (MLB) o porteros (NHL) con datos anteriores a cutoff."""
    import starters
    try:
        if sport == "mlb":
            hist, _ = store.load(DATA / "mlb_hist")
            return starters.mlb_ratings(hist, cutoff) if hist else None
        if sport == "nhl":
            box, _ = store.load(DATA / "nhl_box")
            return starters.nhl_ratings(box, load("nhl")["games"], cutoff) if box else None
    except Exception as e:  # no es crítico
        print("Aviso titulares:", e)
    return None


# Backtests 2026-12-21 contra DraftKings al cierre: estadio MLB (totales 0.7049 -> 0.7037 con exponente 0.5;
# exponente 1 empeora) y back-to-back NHL (ganador 0.6703 -> 0.6694 con ±4.5%).
PARK_EXP, PARK_K, B2B_NHL = 0.5, 60, 0.045


def park_factors(games, today) -> dict:
    """Carreras por partido en el estadio de cada equipo (local) frente a la liga, encogido con PARK_K partidos."""
    cut = today - timedelta(days=730)
    done = [g for g in games if g.get("done") and g.get("season_type") != 1
            and datetime.fromisoformat(g["date"].replace("Z", "+00:00")).date() >= cut]
    if not done:
        return {}
    lg = sum(g["hs"] + g["as"] for g in done) / len(done)
    tot = {}
    for g in done:
        tot.setdefault(g["home"], []).append(g["hs"] + g["as"])
    return {t: (sum(v) + PARK_K * lg) / (len(v) + PARK_K) / lg for t, v in tot.items()}


def _played_on(games, team, day) -> bool:
    for g in games:
        if team in (g["home"], g["away"]) and datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(ECUADOR).date() == day:
            return True
    return False


def starter_adj(sport, R, g):
    """Lo que anota el local depende del titular visitante y viceversa."""
    import starters
    if not R or not g.get("probables"):
        return (1.0, 1.0), None
    pb = g["probables"]
    fa, ia = starters.adjust(sport, R, g["away"], (pb.get("a") or {}).get("id"))  # titular visitante -> goles del local
    fh, ih = starters.adjust(sport, R, g["home"], (pb.get("h") or {}).get("id"))
    info = {"home": ih or ({"name": pb["h"]["name"], "new": True} if pb.get("h") else None),
            "away": ia or ({"name": pb["a"]["name"], "new": True} if pb.get("a") else None)}
    return (fa, fh), info


def run(sport: str) -> dict:
    cfg = SPORTS[sport]
    data = update(sport)
    games = list(data["games"].values())
    today = datetime.now(ECUADOR).date()
    f = fit(games, cfg, today)
    now = datetime.now(timezone.utc)
    lo, hi = now - timedelta(hours=3), now + timedelta(days=2)
    up = sorted([g for g in games if g["state"] == "pre"
                 and lo <= datetime.fromisoformat(g["date"].replace("Z", "+00:00")) <= hi], key=lambda g: g["date"])
    R = starter_ratings(sport, today.isoformat() + "T23:59Z")
    qb = qb_status() if sport == "nfl" else {}
    pf = park_factors(games, today) if sport == "mlb" else {}
    out = []
    for g in up:
        adj, info = starter_adj(sport, R, g)
        ctx = {}
        if sport == "mlb" and g["home"] in pf:  # estadio: medio factor (los ratings ya traen la otra mitad)
            k = pf[g["home"]] ** PARK_EXP
            adj = (adj[0] * k, adj[1] * k)
            ctx["park"] = round(pf[g["home"]], 3)
        if sport == "nhl":  # jugó anoche: anota 4.5% menos y recibe 4.5% más
            gd = datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(ECUADOR).date()
            bh, ba = (int(_played_on(games, g[t], gd - timedelta(days=1))) for t in ("home", "away"))
            adj = (adj[0] * (1 - B2B_NHL * bh) * (1 + B2B_NHL * ba), adj[1] * (1 - B2B_NHL * ba) * (1 + B2B_NHL * bh))
            if bh or ba:
                ctx["b2b"] = [bh, ba]
        if sport == "nfl":  # QB titular fuera: ~-3 puntos propios, +1 del rival
            base = f["mean"] if f else 22.0
            fh = fa = 1.0
            for team, key in ((g["home"], "home"), (g["away"], "away")):
                q = qb.get(team)
                if q and q["out"]:
                    if key == "home":
                        fh *= 1 - QB_OWN / base; fa *= 1 + QB_OPP / base
                    else:
                        fa *= 1 - QB_OWN / base; fh *= 1 + QB_OPP / base
            adj = (adj[0] * fh, adj[1] * fa)
            info = {"qb": {k: qb.get(g[k]) for k in ("home", "away")}}
        m = markets(cfg, f, g, adj) if f else None
        if not m:
            continue
        if info:
            m["starters"] = info
        if ctx:
            m["context"] = ctx
        low = min(f["games"].get(g["home"], 0), f["games"].get(g["away"], 0)) < 4
        out.append({"event_id": g["id"], "date": g["date"], "home": g["home"], "away": g["away"],
                    "home_name": g["home_name"], "away_name": g["away_name"], "home_logo": g.get("home_logo"),
                    "away_logo": g.get("away_logo"), "mkt": g.get("mkt") or {}, "model": m, "low_data": low})
    info = {"home_adv": round(f["home_adv"], 2), "sd_margin": round(f["sd_margin"], 1), "sd_total": round(f["sd_total"], 1),
            "mean": round(f["mean"], 2)} if f else None
    print(f"{cfg['label']}: {len(out)} partidos próximos modelados", info or "(sin datos suficientes)")
    return {"sport": sport, "label": cfg["label"], "country": cfg["country"], "unit": cfg["unit"], "games": out, "model_info": info}


if __name__ == "__main__":
    import sys
    for s in sys.argv[1:] or SPORTS:
        r = run(s)
        if r["games"]:
            print(json.dumps(r["games"][0], ensure_ascii=False)[:700])
