"""Fútbol: datos de football-data.co.uk (gratis, sin clave) + modelos.

Goles: Poisson con fuerzas de ataque/defensa por equipo (ponderadas por recencia, mezclando goles y xG
cuando existe) + corrección Dixon-Coles para marcadores bajos. De la matriz de marcadores salen 1X2,
doble oportunidad, marca local/visita, más/menos, ambos marcan, hándicap y goles por equipo.

Córners, tarjetas, tiros y tiros a puerta: modelo multiplicativo por equipo según localía
(lo que genera de local/visita x lo que concede el rival de visita/local), tarjetas ajustadas por lo desparejo del partido y por el árbitro a media fuerza,
distribución binomial negativa.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson

import json
from common import CONFIG
from common import ECUADOR, get, ev, devig, fair_odds, r3, devig_1x2

FD = "https://www.football-data.co.uk"
SEASONS = ["2526", "2627"]
XI = 0.003           # decaimiento por día (vida media ~8 meses; backtest 1X2 1.00673 -> 1.00655 vs 0.0019)
RHO = -0.08          # corrección Dixon-Coles típica
XG_WEIGHT = 0.5      # peso del xG frente a goles reales (backtest 16.6k: 1X2 1.0105 -> 1.0067, O/U 0.6887 -> 0.6821)
XG_PER_SOT = 0.333   # xG aproximado = 0.333 por tiro al arco (regresión en 41k actuaciones; los desviados ~0)
MAX_G = 10
# Calibrado con backtest walk-forward (src/backtest.py, ~16.600 partidos): sin esto el modelo de córners/tarjetas
# era demasiado confiado y perdía contra el simple promedio de la liga.
STAT_SHRINK = {"corners": 0.25, "cards": 0.5, "sot": 0.5, "shots": 0.5, "fouls": 0.5}
STAT_DISP_MULT = {"cards": 1.25}

# División football-data -> (país, nombre como en tus ligas fijadas)
MAIN = {
    "E0": ("Inglaterra", "Premier League"), "E1": ("Inglaterra", "Championship"), "E2": ("Inglaterra", "League One"),
    "SC0": ("Escocia", "Premiership"), "D1": ("Alemania", "Bundesliga"), "D2": ("Alemania", "2. Bundesliga"),
    "I1": ("Italia", "Serie A"), "I2": ("Italia", "Serie B"), "SP1": ("España", "LaLiga EA Sports"),
    "SP2": ("España", "LaLiga Hypermotion"), "F1": ("Francia", "Ligue 1"), "F2": ("Francia", "Ligue 2"),
    "N1": ("Países Bajos", "Eredivisie"), "B1": ("Bélgica", "Jupiler Pro League"), "P1": ("Portugal", "Liga Portugal"),
    "T1": ("Turquía", "Süper Lig"), "G1": ("Grecia", "Superliga"),
}
NEW = {
    "ARG": ("Argentina", "Liga Profesional"), "AUT": ("Austria", "Bundesliga"), "BRA": ("Brasil", "Serie A"),
    "CHN": ("China", "Superliga"), "DNK": ("Dinamarca", "Superliga"), "FIN": ("Finlandia", "Jalkapalloliiga"),
    "IRL": ("Irlanda", "Premier Division"), "JPN": ("Japón", "J1 League"), "MEX": ("México", "Liga MX"),
    "NOR": ("Noruega", "Eliteserien"), "POL": ("Polonia", "Ekstraklasa"), "ROU": ("Rumanía", "Superliga"),
    "RUS": ("Rusia", "Premier League"), "SWE": ("Suecia", "Allsvenskan"), "SWZ": ("Suiza", "Super League"),
    "USA": ("Estados Unidos", "MLS"),
}
NEW_BY_COUNTRY = {"Argentina": "ARG", "Austria": "AUT", "Brazil": "BRA", "China": "CHN", "Denmark": "DNK",
                  "Finland": "FIN", "Ireland": "IRL", "Japan": "JPN", "Mexico": "MEX", "Norway": "NOR",
                  "Poland": "POL", "Romania": "ROU", "Russia": "RUS", "Sweden": "SWE", "Switzerland": "SWZ",
                  "USA": "USA"}

# Estadísticas de partido: (columna local, columna visitante, etiqueta, líneas total, líneas por equipo)
MATCH_STATS = {
    "corners": ("HC", "AC", "Córners", [6.5, 7.5, 8.5, 9.5, 10.5, 11.5], [2.5, 3.5, 4.5, 5.5, 6.5]),
    "cards": ("HCARDS", "ACARDS", "Tarjetas", [2.5, 3.5, 4.5, 5.5, 6.5], [0.5, 1.5, 2.5, 3.5]),
    "sot": ("HST", "AST", "Tiros al arco", [6.5, 7.5, 8.5, 9.5, 10.5], [2.5, 3.5, 4.5, 5.5]),
    "shots": ("HS", "AS", "Tiros", [19.5, 21.5, 23.5, 25.5, 27.5], [8.5, 10.5, 12.5, 14.5]),
    "fouls": ("HF", "AF", "Faltas", [20.5, 22.5, 24.5, 26.5], [9.5, 11.5, 13.5]),
}


def _csv(url: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(get(url, timeout=60).content.decode("utf-8-sig", errors="replace")),
                       on_bad_lines="skip")


def _to_ec(d: str, t: str | float) -> str:
    """football-data publica fecha/hora en hora del Reino Unido."""
    try:
        t = t if isinstance(t, str) and ":" in t else "12:00"
        dt = datetime.strptime(f"{d} {t}", "%d/%m/%Y %H:%M").replace(tzinfo=ZoneInfo("Europe/London"))
        return dt.astimezone(ECUADOR).isoformat()
    except (ValueError, TypeError):
        return ""


_loaded: dict[str, pd.DataFrame] = {}


def load_results() -> dict[str, pd.DataFrame]:
    """Se baja una sola vez por actualización (son ~70 archivos): el historial usa lo mismo que el modelo."""
    if not _loaded:
        _loaded.update(_download())
    return _loaded


def _download() -> dict[str, pd.DataFrame]:
    out = {}
    for div in MAIN:
        parts = []
        for s in SEASONS:
            try:
                parts.append(_csv(f"{FD}/mmz4281/{s}/{div}.csv"))
            except Exception as e:
                print(f"Aviso {div} {s}: {e}")
        if not parts:
            continue
        df = pd.concat(parts, ignore_index=True).rename(columns={"HomeTeam": "home", "AwayTeam": "away",
                                                                  "FTHG": "hg", "FTAG": "ag"}).copy()
        if "HST" in df and "AST" in df:  # football-data no trae xG: aproximación por tiros al arco
            df["HxG"] = XG_PER_SOT * pd.to_numeric(df["HST"], errors="coerce")
            df["AxG"] = XG_PER_SOT * pd.to_numeric(df["AST"], errors="coerce")
        df["HCARDS"] = df.get("HY", np.nan) + df.get("HR", 0).fillna(0)
        df["ACARDS"] = df.get("AY", np.nan) + df.get("AR", 0).fillna(0)
        out[div] = df
    for code in NEW:
        try:
            df = _csv(f"{FD}/new/{code}.csv")
        except Exception as e:
            print(f"Aviso {code}: {e}")
            continue
        df = df.rename(columns={"Home": "home", "Away": "away", "HG": "hg", "AG": "ag"})
        out[code] = df
    for div, df in out.items():
        df = df.dropna(subset=["home", "away", "hg", "ag"]).copy()
        df["dt"] = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
        df = df.dropna(subset=["dt"])
        df = df[df["dt"] >= df["dt"].max() - pd.Timedelta(days=730)]
        out[div] = df.reset_index(drop=True)
    return out


def load_fixtures() -> list[dict]:
    fx = []
    try:
        a = _csv(f"{FD}/fixtures.csv")
        for r in a.to_dict("records"):
            if r.get("Div") in MAIN:
                fx.append({**r, "div": r["Div"], "home": r["HomeTeam"], "away": r["AwayTeam"]})
    except Exception as e:
        print("Aviso fixtures:", e)
    try:
        b = _csv(f"{FD}/new_league_fixtures.csv")
        for r in b.to_dict("records"):
            code = NEW_BY_COUNTRY.get(r.get("Country"))
            if code:
                fx.append({**r, "div": code, "home": r["Home"], "away": r["Away"]})
    except Exception as e:
        print("Aviso fixtures nuevas:", e)
    return fx


# ------------------------------------------------------------------ goles
def fit_goals(df: pd.DataFrame, today: pd.Timestamp) -> dict:
    teams = sorted(set(df["home"]) | set(df["away"]))
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    hi = df["home"].map(idx).to_numpy()
    ai = df["away"].map(idx).to_numpy()
    yh = df["hg"].to_numpy(float)
    ya = df["ag"].to_numpy(float)
    if "HxG" in df.columns:
        hx, ax = df["HxG"].to_numpy(float), df["AxG"].to_numpy(float)
        ok = ~np.isnan(hx) & ~np.isnan(ax)
        yh = np.where(ok, XG_WEIGHT * hx + (1 - XG_WEIGHT) * yh, yh)
        ya = np.where(ok, XG_WEIGHT * ax + (1 - XG_WEIGHT) * ya, ya)
    w = np.exp(-XI * (today - df["dt"]).dt.days.to_numpy())
    lam_pen = 2.0

    def nll(p):
        att, dfn, home, mu = p[:n], p[n:2 * n], p[2 * n], p[2 * n + 1]
        lh = mu + home + att[hi] + dfn[ai]
        la = mu + att[ai] + dfn[hi]
        ll = w * (yh * lh - np.exp(lh)) + w * (ya * la - np.exp(la))
        pen = lam_pen * (np.sum(att ** 2) + np.sum(dfn ** 2))
        g_lh = w * (yh - np.exp(lh))
        g_la = w * (ya - np.exp(la))
        grad = np.zeros_like(p)
        np.add.at(grad, hi, g_lh); np.add.at(grad, ai, g_la)                 # ataque
        np.add.at(grad[n:2 * n], ai, g_lh); np.add.at(grad[n:2 * n], hi, g_la)  # defensa
        grad[2 * n] = g_lh.sum()
        grad[2 * n + 1] = g_lh.sum() + g_la.sum()
        grad[:2 * n] -= 2 * lam_pen * p[:2 * n]
        return -(ll.sum() - pen), -grad

    x0 = np.zeros(2 * n + 2); x0[2 * n + 1] = np.log(1.3)
    res = minimize(nll, x0, jac=True, method="L-BFGS-B")
    p = res.x
    return {"idx": idx, "att": p[:n], "def": p[n:2 * n], "home": p[2 * n], "mu": p[2 * n + 1],
            "games": {t: int(((df["home"] == t) | (df["away"] == t)).sum()) for t in teams}}


def score_matrix(lh: float, la: float) -> np.ndarray:
    g = np.arange(MAX_G + 1)
    m = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    m[0, 0] *= 1 - lh * la * RHO
    m[0, 1] *= 1 + lh * RHO
    m[1, 0] *= 1 + la * RHO
    m[1, 1] *= 1 - RHO
    return m / m.sum()


def goal_markets(m: np.ndarray) -> dict:
    g = np.arange(MAX_G + 1)
    H, A = np.meshgrid(g, g, indexing="ij")
    tot, diff = H + A, H - A
    P = lambda mask: float(m[mask].sum())  # noqa: E731
    out = {
        "1": P(diff > 0), "X": P(diff == 0), "2": P(diff < 0),
        "1X": P(diff >= 0), "X2": P(diff <= 0), "12": P(diff != 0),
        "home_scores": P(H >= 1), "away_scores": P(A >= 1), "btts": P((H >= 1) & (A >= 1)),
        "home_o15": P(H >= 2), "away_o15": P(A >= 2),
    }
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        out[f"o{line}"] = P(tot > line)
    ah = {}
    for line in (-2.5, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.5):
        adj = diff + line
        ah[f"{line:+g}"] = {"win": r3(P(adj > 0)), "push": r3(P(adj == 0)), "lose": r3(P(adj < 0))}
    out["ah_home"] = ah
    top = np.dstack(np.unravel_index(np.argsort(m.ravel())[::-1][:5], m.shape))[0]
    out["top_scores"] = [{"s": f"{i}-{j}", "p": r3(m[i, j])} for i, j in top]
    return {k: (r3(v) if isinstance(v, float) else v) for k, v in out.items()}


# ------------------------------------------------------------------ estadísticas de partido
def fit_counts(df: pd.DataFrame, hcol: str, acol: str, today: pd.Timestamp) -> dict | None:
    if hcol not in df.columns or acol not in df.columns:
        return None
    d = df.dropna(subset=[hcol, acol])
    if len(d) < 40:
        return None
    w = np.exp(-XI * 1.5 * (today - d["dt"]).dt.days.to_numpy())
    Lh, La = np.average(d[hcol], weights=w), np.average(d[acol], weights=w)
    teams = sorted(set(d["home"]) | set(d["away"]))
    f = {}
    for t in teams:
        h, a = d["home"] == t, d["away"] == t
        def rel(mask, col, base):
            k = int(mask.sum())
            if k == 0:
                return 1.0
            r = np.average(d.loc[mask, col], weights=w[mask.to_numpy()]) / base
            return float(1 + (r - 1) * k / (k + 5))
        f[t] = {"for_h": rel(h, hcol, Lh), "ag_h": rel(h, acol, La),
                "for_a": rel(a, acol, La), "ag_a": rel(a, hcol, Lh)}
    disp_h = float(np.clip(d[hcol].var() / max(Lh, 0.1), 1.0, 5.0))
    disp_a = float(np.clip(d[acol].var() / max(La, 0.1), 1.0, 5.0))
    ref = {}
    if "Referee" in d.columns:
        tot = d[hcol] + d[acol]
        base = Lh + La
        for r, g in d.groupby("Referee"):
            k = len(g)
            ref[r] = float(1 + (tot[g.index].mean() / base - 1) * k / (k + 6))
    return {"Lh": Lh, "La": La, "f": f, "disp_h": disp_h, "disp_a": disp_a, "ref": ref}


def nb_over(mean: float, disp: float, line: float) -> float:
    from scipy.stats import nbinom
    k = int(np.floor(line))
    if disp <= 1.02:
        return float(1 - poisson.cdf(k, mean))
    r = mean / (disp - 1)
    return float(1 - nbinom.cdf(k, r, r / (r + mean)))


# Tarjetas: un partido desparejo tiene menos (backtest de 16.6k partidos, estable en las dos mitades de ligas:
# ~9% menos en el cuartil más desigual). fav = |P(local) − P(visitante)|; media 0.263.
CARDS_FAV_COEF, FAV_MEAN = -0.25, 0.263
# Árbitro (solo hay dato en las ligas británicas, 4.5k partidos): el factor entero no mejora; elevado a 0.45 sí
# (ajustado en la primera mitad del periodo, comprobado en la segunda).
REF_POWER = 0.45


def stat_markets(fit: dict, home: str, away: str, spec, referee=None, fav: float | None = None) -> dict | None:
    fh, fa = fit["f"].get(home), fit["f"].get(away)
    if not fh or not fa:
        return None
    key = next((k for k, v in MATCH_STATS.items() if v[2] == spec[2]), None)
    sh = STAT_SHRINK.get(key, 0.5)
    mh = fit["Lh"] + sh * (fit["Lh"] * fh["for_h"] * fa["ag_a"] - fit["Lh"])
    ma = fit["La"] + sh * (fit["La"] * fa["for_a"] * fh["ag_h"] - fit["La"])
    rf = fit["ref"].get(referee, 1.0) ** REF_POWER if referee and isinstance(referee, str) else 1.0
    mh, ma = mh * rf, ma * rf
    if key == "cards" and fav is not None:
        k_f = float(np.exp(CARDS_FAV_COEF * (fav - FAV_MEAN)))
        mh, ma = mh * k_f, ma * k_f
    dm = STAT_DISP_MULT.get(key, 1.0)
    dh, da = fit["disp_h"] * dm, fit["disp_a"] * dm
    mt = mh + ma
    dt = (mh * dh + ma * da) / mt
    _, _, label, tot_lines, team_lines = spec
    return {
        "label": label, "home_mean": round(mh, 2), "away_mean": round(ma, 2), "total_mean": round(mt, 2),
        "home_disp": round(dh, 2), "away_disp": round(da, 2), "total_disp": round(dt, 2),
        "ref_factor": round(rf, 2) if rf != 1.0 else None,
        "total": {f"{l}": r3(nb_over(mt, dt, l)) for l in tot_lines},
        "home": {f"{l}": r3(nb_over(mh, dh, l)) for l in team_lines},
        "away": {f"{l}": r3(nb_over(ma, da, l)) for l in team_lines},
    }


# ------------------------------------------------------------------ comparación con mercado
def _f(r, k):
    try:
        v = float(r.get(k))
        return v if v > 1 else None
    except (TypeError, ValueError):
        return None


def market_picks(r: dict, gm: dict, home: str, away: str) -> tuple[list[dict], dict]:
    picks, mkt = [], {}
    # referencia "sharp": Pinnacle si hay, si no Betfair Exchange, si no promedio
    for ref in ("PS", "BFE", "Avg"):
        trio = [_f(r, f"{ref}{x}") for x in "HDA"]
        if all(trio):
            mkt["ref"] = ref
            mkt["p"] = [r3(x) for x in devig_1x2(trio)]
            break
    best = [_f(r, f"Max{x}") for x in "HDA"]
    mkt["best_1x2"] = best
    for lab, key, odd, mp in zip(("1 " + home, "X", "2 " + away), ("1", "X", "2"), best, mkt.get("p", [None] * 3)):
        if odd:
            picks.append({"market": "1X2", "pick": lab, "prob": gm[key], "odds": odd, "mkt_prob": mp,
                          "ev": r3(ev(gm[key], odd))})
    o, u = _f(r, "Max>2.5"), _f(r, "Max<2.5")
    ao, au = _f(r, "Avg>2.5"), _f(r, "Avg<2.5")
    mp = devig([ao, au]) if ao and au else [None, None]
    if o:
        picks.append({"market": "Goles", "pick": "Más de 2.5", "prob": gm["o2.5"], "odds": o, "mkt_prob": r3(mp[0]),
                      "ev": r3(ev(gm["o2.5"], o))})
    if u:
        picks.append({"market": "Goles", "pick": "Menos de 2.5", "prob": r3(1 - gm["o2.5"]), "odds": u,
                      "mkt_prob": r3(mp[1]), "ev": r3(ev(1 - gm["o2.5"], u))})
    try:
        line = float(r.get("AHh"))
        hh, ha = _f(r, "MaxAHH"), _f(r, "MaxAHA")
        key = f"{line:+g}"
        if key in gm["ah_home"] and hh and ha:
            x = gm["ah_home"][key]
            # EV con devolución en push
            evh = x["win"] * (hh - 1) - x["lose"]
            eva = x["lose"] * (ha - 1) - x["win"]
            mh, ma = devig([_f(r, "AvgAHH"), _f(r, "AvgAHA")])
            picks.append({"market": "Hándicap asiático", "pick": f"{home} {key}", "prob": x["win"], "odds": hh,
                          "mkt_prob": r3(mh), "ev": r3(evh)})
            picks.append({"market": "Hándicap asiático", "pick": f"{away} {-line:+g}", "prob": x["lose"], "odds": ha,
                          "mkt_prob": r3(ma), "ev": r3(eva)})
    except (TypeError, ValueError):
        pass
    return picks, mkt


# ------------------------------------------------------------------ orquestación
PI = json.loads((CONFIG / "pi_ratings.json").read_text()) if (CONFIG / "pi_ratings.json").exists() else None


def pi_ratings(df: pd.DataFrame) -> tuple[dict, dict]:
    """Pi-ratings (Constantinou y Fenton 2013): rating de local y de visitante por equipo, actualizado por el
    error en la diferencia de goles con rendimientos decrecientes. Devuelve (rating local, rating visitante)."""
    lam, gam, c, b = PI["lam"], PI["gam"], PI["c"], PI["b"]
    g = lambda R: np.sign(R) * (b ** (abs(R) / c) - 1)  # noqa: E731
    d = df.dropna(subset=["home", "away", "hg", "ag"]).copy()
    d["_d"] = pd.to_datetime(d["Date"], dayfirst=True, errors="coerce")
    H, A = {}, {}
    for h, a, hg, ag in d.sort_values("_d", kind="stable")[["home", "away", "hg", "ag"]].itertuples(index=False):
        rhH, rhA, raH, raA = H.get(h, 0.0), A.get(h, 0.0), H.get(a, 0.0), A.get(a, 0.0)
        pred, obs = g(rhH) - g(raA), hg - ag
        psi = c * np.log10(1 + abs(obs - pred)) * (1 if obs > pred else -1)
        H[h] = rhH + psi * lam; A[h] = rhA + psi * lam * gam
        A[a] = raA - psi * lam; H[a] = raH - psi * lam * gam
    return H, A


def pi_adjust(gm: dict, H: dict, A: dict, home: str, away: str) -> None:
    """Mezcla log-lineal (30 %) del 1X2 de Poisson con el de pi-ratings. Backtest 5.2k partidos:
    log-loss 0.9967 -> 0.9938, mejora en las dos mitades del período."""
    if not PI or home not in H or away not in A:
        return
    b, c = PI["b"], PI["c"]
    g = lambda R: np.sign(R) * (b ** (abs(R) / c) - 1)  # noqa: E731
    z = PI["slope"] * (g(H[home]) - g(A[away])) + PI["shift"]
    s = lambda t: 1 / (1 + np.exp(-t))  # noqa: E731
    p2, p1 = s(PI["th_away"] - z), 1 - s(PI["th_home"] - z)
    pp, w = [p1, 1 - p1 - p2, p2], PI["weight"]
    q = [max(gm[k], 1e-9) ** (1 - w) * max(v, 1e-9) ** w for k, v in zip(("1", "X", "2"), pp)]
    q = [float(v / sum(q)) for v in q]
    gm["1"], gm["X"], gm["2"] = q
    gm["1X"], gm["X2"], gm["12"] = q[0] + q[1], q[1] + q[2], q[0] + q[2]


def espn_fixtures(fixtures: list[dict], results: dict) -> tuple[list[dict], list[str]]:
    """football-data publica el calendario una vez por semana: los partidos que ESPN ya tiene programados en los
    próximos 3 días y que no están en ese archivo se agregan aquí, con los nombres de equipo de football-data."""
    import espn_soccer as E
    from concurrent.futures import ThreadPoolExecutor
    from difflib import SequenceMatcher
    from history import DIV_ESPN
    from logos import ALIAS
    from odds_api import _n, _sim
    divs = [d for d in results if d in DIV_ESPN]
    with ThreadPoolExecutor(12) as ex:
        ups = dict(zip(divs, ex.map(lambda d: E.upcoming(DIV_ESPN[d]), divs)))
    added, unmatched = [], []
    for div in divs:
        teams = sorted(set(results[div]["home"]) | set(results[div]["away"]))
        have = [(r["home"], r["away"]) for r in fixtures if r["div"] == div]
        def name(x):
            # el segundo número desempata cuando un nombre contiene a otro: Dundee / Dundee United, Club Brugge / Cercle Brugge
            sc = sorted(((max(_sim(t, x), _sim(ALIAS.get(t, t), x)),
                          max(SequenceMatcher(None, _n(n), _n(x)).ratio() for n in (t, ALIAS.get(t, t))), t) for t in teams), reverse=True)
            return sc[0][2] if sc and sc[0][0] >= 0.6 and (len(sc) < 2 or sc[0][:2] > sc[1][:2]) else None
        for e in ups[div]:
            h, a = name(e["home"]), name(e["away"])
            if not h or not a:
                unmatched.append(f"{div}: {e['home']} vs {e['away']}")
                continue
            if (h, a) in have:
                continue
            uk = datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/London"))
            added.append({"Div": div, "div": div, "home": h, "away": a, "Date": uk.strftime("%d/%m/%Y"),
                          "Time": uk.strftime("%H:%M"), "source_fixture": "ESPN"})
            have.append((h, a))
    print(f"Calendario de respaldo ESPN: {len(added)} partidos agregados, {len(unmatched)} sin emparejar")
    return added, unmatched


def run() -> dict:
    today = pd.Timestamp(date.today())
    results = load_results()
    fixtures = load_fixtures()
    unmatched = []
    try:
        extra_fx, unmatched = espn_fixtures(fixtures, {d: df for d, df in results.items() if len(df) >= 60})
        fixtures += extra_fx
    except Exception as e:
        print("Aviso calendario ESPN:", e)
    goal_fits, stat_fits = {}, {}
    for div, df in results.items():
        if len(df) < 60:
            continue
        goal_fits[div] = fit_goals(df, today)
        dg = (df["hg"] - df["ag"]).clip(-3, 3)
        goal_fits[div]["margins"] = [max(float((dg == k).mean()), 1e-4) for k in range(-3, 4)]
        if PI:
            goal_fits[div]["pi"] = pi_ratings(df)
        import premium_rates
        teams = sorted(set(df["home"]) | set(df["away"]))
        stat_fits[div] = {k: fit_counts(df, s[0], s[1], today) or premium_rates.fit(div, k, teams)
                          for k, s in MATCH_STATS.items()}
    matches = []
    cutoff = (datetime.now(ECUADOR) - pd.Timedelta(hours=2)).isoformat()
    for r in fixtures:
        div = r["div"]
        if _to_ec(r.get("Date"), r.get("Time")) < cutoff:
            continue  # ya se jugó
        gf = goal_fits.get(div)
        if not gf:
            continue
        home, away = r["home"], r["away"]
        if home not in gf["idx"] or away not in gf["idx"]:
            continue
        i, j = gf["idx"][home], gf["idx"][away]
        lh = float(np.exp(gf["mu"] + gf["home"] + gf["att"][i] + gf["def"][j]))
        la = float(np.exp(gf["mu"] + gf["att"][j] + gf["def"][i]))
        gm = goal_markets(score_matrix(lh, la))
        if gf.get("pi"):
            pi_adjust(gm, *gf["pi"], home, away)
        gm["base_margins"] = gf["margins"]   # reparto real de la liga, lo usa fair.football
        stats = {}
        for k, spec in MATCH_STATS.items():
            fit = stat_fits[div].get(k)
            if fit:
                s = stat_markets(fit, home, away, spec, r.get("Referee") if k == "cards" else None, fav=abs(gm["1"] - gm["2"]))
                if s:
                    stats[k] = s
        picks, mkt = market_picks(r, gm, home, away)
        try:
            import player_shots
            pshots = player_shots.project(div, home, away, stat_fits[div].get("shots"), stat_fits[div].get("sot"))
        except Exception as e:  # nunca romper el pipeline por esto
            print("Aviso tiros por jugador:", e)
            pshots = None
        country, league = (MAIN.get(div) or NEW.get(div))
        low_data = min(gf["games"].get(home, 0), gf["games"].get(away, 0)) < 8
        matches.append({
            "div": div, "country": country, "league": league, "kickoff": _to_ec(r.get("Date"), r.get("Time")),
            "home": home, "away": away, "referee": r.get("Referee") if isinstance(r.get("Referee"), str) else None,
            "xg_home": round(lh, 2), "xg_away": round(la, 2), "goals": gm, "stats": stats,
            "fair": {"1": fair_odds(gm["1"]), "X": fair_odds(gm["X"]), "2": fair_odds(gm["2"])},
            "mkt": mkt, "picks": picks, "low_data": low_data, "player_shots": pshots,
        })
    matches.sort(key=lambda m: m["kickoff"])
    print(f"Fútbol: {len(goal_fits)} ligas modeladas, {len(matches)} partidos próximos")
    return {"sport": "futbol", "matches": matches, "unmatched": unmatched, "leagues": {d: f"{(MAIN.get(d) or NEW.get(d))[0]} · {(MAIN.get(d) or NEW.get(d))[1]}" for d in goal_fits}}


if __name__ == "__main__":
    out = run()
    if out["matches"]:
        import json
        print(json.dumps(out["matches"][0], ensure_ascii=False)[:1500])
