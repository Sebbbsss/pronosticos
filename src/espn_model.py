"""Modelos para las competencias que vienen de ESPN (las que football-data no cubre).

Mismo formato que football.run()["matches"]; las copas y torneos de selecciones se ajustan en grupo (POOLS).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import espn_soccer as E
import premium_rates
from common import CONFIG, ECUADOR, devig, ev, fair_odds, r3, devig_1x2, safe
from football import MATCH_STATS, fit_counts, fit_goals, goal_markets, score_matrix, stat_markets
from respaldo import is_backup

MIN_GAMES = 30
MIN_COVER = 0.6   # parte de los partidos de la liga con estadísticas en ESPN para poder comprobar una apuesta
CALIB = json.loads((CONFIG / "small_calib.json").read_text(encoding="utf-8"))
FAM_1X2 = ("1", "X", "2", "1X", "X2", "12")
FAM_TEAM = ("home_scores", "away_scores", "home_o15", "away_o15")   # goles de un equipo: corrección más suave


def base_markets(hist: pd.DataFrame) -> dict:
    """Frecuencias reales de la competencia (últimos 2 años) para los mismos mercados que goal_markets."""
    h = hist[hist["dt"] > hist["dt"].max() - pd.Timedelta(days=730)]
    H, A = h["hg"].to_numpy(float), h["ag"].to_numpy(float)
    T, D = H + A, H - A
    b = {"1": (D > 0).mean(), "X": (D == 0).mean(), "2": (D < 0).mean(), "home_scores": (H >= 1).mean(),
         "away_scores": (A >= 1).mean(), "btts": ((H >= 1) & (A >= 1)).mean(), "home_o15": (H >= 2).mean(),
         "away_o15": (A >= 2).mean()}
    b.update({"1X": b["1"] + b["X"], "X2": b["X"] + b["2"], "12": b["1"] + b["2"]})
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        b[f"o{line}"] = (T > line).mean()
    b["ah"] = {k: {"win": ((D + float(k)) > 0).mean(), "push": ((D + float(k)) == 0).mean(),
                   "lose": ((D + float(k)) < 0).mean()} for k in ("-2.5", "-1.5", "-1", "-0.5", "+0", "+0.5", "+1", "+1.5", "+2.5")}
    return {k: (float(v) if not isinstance(v, dict) else v) for k, v in b.items()}


def margins(ah: dict, p1: float, p2: float) -> list[float]:
    """P(diferencia de goles <= -3, -2, -1, 0, 1, 2, >= 3) a partir de los hándicaps y del 1/X/2."""
    h2, h3, a2, a3 = ah["-1.5"]["win"], ah["-2.5"]["win"], ah["+1.5"]["lose"], ah["+2.5"]["lose"]
    v = [a3, a2 - a3, p2 - a2, 1 - p1 - p2, p1 - h2, h2 - h3, h3]
    return [max(float(x), 1e-6) for x in v]


def split_margins(p1, p2, pure, base, a: float) -> np.ndarray:
    """Conserva el 1/X/2 y reparte cada victoria entre «por 1», «por 2» y «por 3 o más»: modelo puro acercado en `a`
    al reparto real de la competencia. Sin esto, al cuadrar los goles con el 1/X/2 al favorito claro le salían pocas
    victorias amplias (58% prometido, 66% real) y al no favorito demasiadas (47% contra 34%)."""
    q, b = np.atleast_2d(np.asarray(pure, float)), np.atleast_2d(np.asarray(base, float))
    out = np.zeros_like(q)
    p1, p2 = np.atleast_1d(p1), np.atleast_1d(p2)
    out[:, 3] = 1 - p1 - p2
    for cols, p in (([4, 5, 6], p1), ([0, 1, 2], p2)):
        sh = (1 - a) * q[:, cols] / q[:, cols].sum(1, keepdims=True) + a * b[:, cols] / b[:, cols].sum(1, keepdims=True)
        out[:, cols] = p[:, None] * sh
    return out


def calibrate(gm: dict, base: dict, games: int) -> dict:
    """Encoge las probabilidades hacia la frecuencia real de la competencia (backtest_small.py): sin cuotas de
    referencia el modelo de goles se pasa de seguro, sobre todo en goles totales y con equipos de pocos partidos."""
    b = next(x for x in CALIB["buckets"] if x["min"] <= games < x["max"])
    a1, a2, a3 = b["a_1x2"], b["a_ou"], b["a_team"]
    out = dict(gm)
    for k, v in gm.items():
        if k in base and not isinstance(v, (dict, list)):
            a = a1 if k in FAM_1X2 else a3 if k in FAM_TEAM else a2
            out[k] = r3((1 - a) * v + a * base[k])
    out["ah_home"] = {k: {s: r3((1 - a1) * v[s] + a1 * base["ah"][k][s]) for s in v} if k in base["ah"] else v
                      for k, v in gm["ah_home"].items()}
    # pesos distintos: que nada quede imposible (p. ej. ambos marcan más probable que marque uno de los dos)
    out["o0.5"] = max(out["o0.5"], out["home_scores"], out["away_scores"])
    out["o1.5"] = max(out["o1.5"], out["home_o15"], out["away_o15"])
    out["btts"] = min(out["btts"], out["home_scores"], out["away_scores"])
    out["margins"] = split_margins(out["1"], out["2"], margins(gm["ah_home"], gm["1"], gm["2"]),
                                   margins(base["ah"], base["1"], base["2"]), CALIB.get("a_margin", 0.0))[0].tolist()
    out["calibrated"] = True
    return out


def _frame(slugs: list[str]) -> pd.DataFrame:
    rows = [r for s in slugs for r in E.load(s) if r.get("done") and r.get("hg") is not None]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).drop_duplicates("id")
    df["dt"] = pd.to_datetime(df["date"], utc=True).dt.tz_localize(None)
    df["Referee"] = ""
    ren = {"h_corners": "HC", "a_corners": "AC", "h_sot": "HST", "a_sot": "AST", "h_shots": "HS", "a_shots": "AS",
           "h_fouls": "HF", "a_fouls": "AF"}
    for a, b in ren.items():
        df[b] = pd.to_numeric(df[a], errors="coerce") if a in df else np.nan
    if "h_yellow" in df:
        df["HCARDS"] = pd.to_numeric(df["h_yellow"], errors="coerce") + pd.to_numeric(df["h_red"], errors="coerce")
        df["ACARDS"] = pd.to_numeric(df["a_yellow"], errors="coerce") + pd.to_numeric(df["a_red"], errors="coerce")
    else:
        df["HCARDS"] = df["ACARDS"] = np.nan
    return df


def _picks(gm: dict, odds: dict, home: str, away: str) -> tuple[list, dict]:
    """Mismo formato que football.market_picks (cuotas DraftKings vía ESPN)."""
    mkt, picks = {}, []
    book = odds.get("book", "DraftKings")
    trio = [odds.get("1"), odds.get("X"), odds.get("2")]
    if all(trio):
        mkt["ref"] = book
        mkt["p"] = [r3(x) for x in devig_1x2(trio)]
        mkt["best_1x2"] = trio
        for lab, key, odd, mp in zip(("1 " + home, "X", "2 " + away), ("1", "X", "2"), trio, mkt["p"]):
            picks.append({"market": "1X2", "pick": lab, "prob": gm[key], "odds": odd, "mkt_prob": mp,
                          "ev": r3(ev(gm[key], odd)), "book": book})
    line, ov, un = odds.get("line"), odds.get("over"), odds.get("under")
    key = f"o{line}"
    if line and ov and un and key in gm:
        mp = devig([ov, un])
        for lab, p, o, m in ((f"Más de {line}", gm[key], ov, mp[0]), (f"Menos de {line}", 1 - gm[key], un, mp[1])):
            picks.append({"market": "Goles", "pick": lab, "prob": r3(p), "odds": o, "mkt_prob": r3(m),
                          "ev": r3(ev(p, o)), "book": book})
    return picks, mkt


def run() -> list[dict]:
    now = datetime.now(timezone.utc)
    today = pd.Timestamp(now.date())
    lo = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    hi = (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    by_slug = {}
    for (pais, nombre), slug in E.SLUGS.items():
        by_slug.setdefault(slug, (pais, nombre))
    fits_cache: dict[tuple, dict] = {}

    def league(slug: str, pais: str, nombre: str) -> list[dict]:
        upcoming = [r for r in E.load(slug) if r.get("state") == "pre" and lo <= r["date"][:16] <= hi]
        if not upcoming:
            return []
        pool = tuple(E.pool_of(slug))
        if pool not in fits_cache:
            hist = _frame(list(pool))
            if len(hist) < MIN_GAMES:
                fits_cache[pool] = None
            else:
                teams = sorted(set(hist["home"]) | set(hist["away"]))
                stat = {}
                for k, spec in MATCH_STATS.items():
                    sub = hist.dropna(subset=[spec[0], spec[1]])
                    f = fit_counts(sub, spec[0], spec[1], today) if len(sub) >= MIN_GAMES else None
                    stat[k] = f or premium_rates.fit(slug, k, teams)
                fits_cache[pool] = {"goals": fit_goals(hist, today), "stats": stat, "base": base_markets(hist)}
        fits = fits_cache[pool]
        if not fits:
            return []
        gf, cov = fits["goals"], E.coverage(slug)

        def one(r: dict) -> dict | None:
            home, away = r["home"], r["away"]
            if home not in gf["idx"] or away not in gf["idx"]:
                return None
            i, j = gf["idx"][home], gf["idx"][away]
            neutral = slug in ("fifa.world", "uefa.euro", "conmebol.america", "concacaf.gold", "caf.nations",
                               "fifa.cwc", "uefa.super_cup", "fifa.intercontinental_cup", "esp.super_cup", "ita.super_cup")
            ha = 0.0 if neutral else gf["home"]
            lh = float(np.exp(gf["mu"] + ha + gf["att"][i] + gf["def"][j]))
            la = float(np.exp(gf["mu"] + gf["att"][j] + gf["def"][i]))
            games = min(gf["games"].get(home, 0), gf["games"].get(away, 0))
            gm = calibrate(goal_markets(score_matrix(lh, la)), fits["base"], games)
            stats = {}
            for k, spec in MATCH_STATS.items():
                f = fits["stats"].get(k)
                if f:
                    s = stat_markets(f, home, away, spec, None, fav=abs(gm["1"] - gm["2"]))
                    if s:
                        if cov[k] < MIN_COVER:   # se calcula con otros partidos, pero de este quizá no se sepa el dato final
                            s["verif"] = False
                        stats[k] = s
            picks, mkt = _picks(gm, E.odds(slug, r), home, away)
            return {
                "div": slug, "country": pais, "league": nombre,
                "kickoff": datetime.fromisoformat(r["date"].replace("Z", "+00:00")).astimezone(ECUADOR).isoformat(),
                "home": home, "away": away, "home_logo": r.get("home_logo"), "away_logo": r.get("away_logo"),
                "referee": None, "xg_home": round(lh, 2), "xg_away": round(la, 2), "goals": gm, "stats": stats,
                "fair": {"1": fair_odds(gm["1"]), "X": fair_odds(gm["X"]), "2": fair_odds(gm["2"])},
                "mkt": mkt, "picks": picks, "player_shots": None, "source": "ESPN", "espn_id": None if is_backup(r["id"]) else r["id"],
                "low_data": games < 8,
            }
        return [x for r in upcoming if (x := safe(one, r))]
    out = _each(league, ((slug, *v) for slug, v in by_slug.items()))
    print(f"ESPN fútbol: {len(out)} partidos próximos modelados")
    return out


def _each(league, jobs) -> list[dict]:
    """Los partidos de cada competencia; una que falle no puede llevarse por delante a las demás."""
    out = []
    for job in jobs:
        try:
            out += league(*job)
        except Exception as e:
            print(f"Aviso {job[0]}: no se pudo calcular ({type(e).__name__}: {e})")
    return out


# ------------------------------------------------------------------ TheSportsDB (ligas sin ESPN ni football-data)
def run_sportsdb(active: list[str]) -> list[dict]:
    """Poisson con Dixon-Coles sobre los resultados de TheSportsDB. Solo goles: esta fuente no trae córners ni tiros.
    Las copas se ajustan junto con su liga local (TARGETS[id][2])."""
    import sportsdb as SDB
    now = datetime.now(timezone.utc)
    today = pd.Timestamp(now.date())
    lo, hi = now - timedelta(hours=2), now + timedelta(days=3)

    def league(lid: str) -> list[dict]:
        pais, nombre, sup = SDB.TARGETS[lid]
        rows = [r for x in [lid] + sup for r in SDB.load(x)]
        up = [r for r in SDB.load(lid) if not r["done"] and lo <= datetime.fromisoformat(r["date"]) <= hi]
        if not up:
            return []
        hist = pd.DataFrame([r for r in rows if r["done"]]).drop_duplicates("id") if rows else pd.DataFrame()
        if len(hist) < MIN_GAMES:
            print(f"TheSportsDB {pais} {nombre}: solo {len(hist)} partidos, no se modela")
            return []
        hist["dt"] = pd.to_datetime(hist["date"], utc=True, format="ISO8601").dt.tz_localize(None)
        gf = fit_goals(hist, today)
        base = base_markets(hist)

        def one(r: dict) -> dict | None:
            home, away = r["home"], r["away"]
            if home not in gf["idx"] or away not in gf["idx"]:
                return None
            i, j = gf["idx"][home], gf["idx"][away]
            ha = 0.0 if "Supercopa" in nombre else gf["home"]
            lh = float(np.exp(gf["mu"] + ha + gf["att"][i] + gf["def"][j]))
            la = float(np.exp(gf["mu"] + gf["att"][j] + gf["def"][i]))
            games = min(gf["games"].get(home, 0), gf["games"].get(away, 0))
            gm = calibrate(goal_markets(score_matrix(lh, la)), base, games)
            return {
                "div": f"sdb.{lid}", "country": pais, "league": nombre,
                "kickoff": datetime.fromisoformat(r["date"]).astimezone(ECUADOR).isoformat(),
                "home": home, "away": away, "home_logo": r.get("home_logo"), "away_logo": r.get("away_logo"),
                "referee": None, "xg_home": round(lh, 2), "xg_away": round(la, 2), "goals": gm, "stats": {},
                "fair": {"1": fair_odds(gm["1"]), "X": fair_odds(gm["X"]), "2": fair_odds(gm["2"])},
                "mkt": {}, "picks": [], "player_shots": None, "source": "TheSportsDB", "low_data": games < 8,
            }
        return [x for r in up if (x := safe(one, r))]
    out = _each(league, ((lid,) for lid in active))
    print(f"TheSportsDB: {len(out)} partidos próximos modelados")
    return out


# ------------------------------------------------------------------ copas desde Wikipedia
def wiki_active(cups: dict) -> list[str]:
    now = datetime.now(timezone.utc)
    return [k for k, rows in cups.items() if any(not r["done"] and now - timedelta(hours=2) <= datetime.fromisoformat(r["date"])
                                                  <= now + timedelta(days=10) for r in rows)]


def run_wikicups(cups: dict) -> list[dict]:
    """Copas de Wikipedia: los nombres de Wikipedia se pasan a los de TheSportsDB (ligas de apoyo) y se ajusta Poisson
    con Dixon-Coles sobre liga + copa. Un equipo sin partidos suficientes (p. ej. de 3.ª división) no se modela."""
    import sportsdb as SDB
    import wikicups as W
    from odds_api import _sim
    now = datetime.now(timezone.utc)
    today = pd.Timestamp(now.date())
    lo, hi = now - timedelta(hours=2), now + timedelta(days=3)

    def league(k: str, rows: list) -> list[dict]:
        pais, nombre, _, _, sup = W.CUPS[k]
        up = [r for r in rows if not r["done"] and lo <= datetime.fromisoformat(r["date"]) <= hi]
        if not up:
            return []
        local = [r for x in sup for r in SDB.load(x) if r["done"]]
        names = sorted({r["home"] for r in local} | {r["away"] for r in local})
        cache = {}

        def canon(n):
            if n not in cache:
                strip = lambda t: re.sub(r"\b(FC|F\.C\.|FK|NK|HNK|GNK|SK|AC|CF|CD|SC|Club|A\.F\.C\.)\b", "", t).strip()  # noqa: E731
                sc = sorted(((max(_sim(n, t), _sim(strip(n), strip(t))), t) for t in names), reverse=True)
                cache[n] = sc[0][1] if sc and sc[0][0] >= 0.8 else n
            return cache[n]
        cup = [{**r, "home": canon(r["home"]), "away": canon(r["away"])} for r in rows if r["done"]]
        hist = pd.DataFrame(local + cup)
        if len(hist) < MIN_GAMES:
            print(f"Wikipedia {pais} {nombre}: pocos partidos de liga ({len(local)}), no se modela")
            return []
        hist["dt"] = pd.to_datetime(hist["date"], utc=True, format="ISO8601").dt.tz_localize(None)
        gf = fit_goals(hist[["home", "away", "hg", "ag", "dt"]], today)
        base = base_markets(hist)

        def one(r: dict) -> dict | None:
            home, away = canon(r["home"]), canon(r["away"])
            if gf["games"].get(home, 0) < 5 or gf["games"].get(away, 0) < 5:
                return None
            i, j = gf["idx"][home], gf["idx"][away]
            lh = float(np.exp(gf["mu"] + gf["home"] + gf["att"][i] + gf["def"][j]))
            la = float(np.exp(gf["mu"] + gf["att"][j] + gf["def"][i]))
            games = min(gf["games"].get(home, 0), gf["games"].get(away, 0))
            gm = calibrate(goal_markets(score_matrix(lh, la)), base, games)
            return {
                "div": f"wiki.{k}", "country": pais, "league": nombre,
                "kickoff": datetime.fromisoformat(r["date"]).astimezone(ECUADOR).isoformat(), "time_tbd": r["time_tbd"],
                "home": r["home"], "away": r["away"], "home_logo": None, "away_logo": None,
                "referee": None, "xg_home": round(lh, 2), "xg_away": round(la, 2), "goals": gm, "stats": {},
                "fair": {"1": fair_odds(gm["1"]), "X": fair_odds(gm["X"]), "2": fair_odds(gm["2"])},
                "mkt": {}, "picks": [], "player_shots": None, "source": "Wikipedia", "low_data": games < 8,
            }
        return [x for r in up if (x := safe(one, r))]
    out = _each(league, cups.items())
    print(f"Copas de Wikipedia: {len(out)} partidos próximos modelados")
    return out
