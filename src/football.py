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
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson

import json

import net
from common import CONFIG, DATA, ECUADOR, ev, devig, fair_odds, r3, devig_1x2, read_json, safe, when, write_json, write_text

FD = "https://www.football-data.co.uk"
CACHE = DATA / "football"   # últimos resultados y calendario buenos de cada liga, por si la web no responde
FRESH_H = 3                 # los resultados cambian una o dos veces por semana: no hace falta pedir 50 archivos cada hora
STALE = timedelta(days=3)   # más atraso que esto se completa con los resultados de ESPN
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


NUM = ["hg", "ag", "HS", "AS", "HST", "AST", "HC", "AC", "HF", "AF", "HY", "AY", "HR", "AR"]


def seasons(today: date) -> list[str]:
    """Temporada anterior y actual como las nombra football-data («2526», «2627»); la nueva empieza en julio."""
    y = today.year - (today.month < 7)
    return [f"{a % 100:02d}{(a + 1) % 100:02d}" for a in (y - 1, y)]


def _csv(text: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(text), on_bad_lines="skip")


def _day(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, dayfirst=True, errors="coerce")


def _tidy(df: pd.DataFrame) -> pd.DataFrame:
    """Solo lo que usa el modelo y con números de verdad: una fila rara no puede tumbar una liga."""
    df = df.rename(columns={"HomeTeam": "home", "AwayTeam": "away", "FTHG": "hg", "FTAG": "ag", "Home": "home", "Away": "away", "HG": "hg", "AG": "ag"})
    miss = [c for c in ("Date", "home", "away", "hg", "ag") if c not in df]
    if miss:
        raise ValueError(f"el archivo no trae {', '.join(miss)}")
    df = df[[c for c in ("Date", "home", "away", *NUM, "Referee") if c in df]].copy()
    for c in NUM:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
            df.loc[~df[c].between(0, 100), c] = np.nan
    df = df.dropna(subset=["home", "away", "hg", "ag"])
    d = _day(df["Date"])
    ok = d.notna() & (d <= pd.Timestamp(date.today()) + pd.Timedelta(days=1))
    df, d = df[ok], d[ok]
    if not len(df):
        raise ValueError("el archivo no trae resultados")
    return df[d >= d.max() - pd.Timedelta(days=730)].reset_index(drop=True)


def _derive(df: pd.DataFrame) -> pd.DataFrame:
    """Columnas calculadas: fecha, xG aproximado por los tiros al arco (football-data no lo trae) y tarjetas."""
    df = df.copy()
    if "HST" in df and "AST" in df:
        df["HxG"], df["AxG"] = XG_PER_SOT * df["HST"], XG_PER_SOT * df["AST"]
    if "HY" in df and "AY" in df:
        df["HCARDS"] = df["HY"] + (df["HR"].fillna(0) if "HR" in df else 0)
        df["ACARDS"] = df["AY"] + (df["AR"].fillna(0) if "AR" in df else 0)
    df["dt"] = _day(df["Date"])
    return df


def _worse(new: pd.DataFrame, old: pd.DataFrame | None) -> str | None:
    """Por qué no fiarse de un archivo recién bajado: le faltan partidos que ya se tenían (llegó cortado)."""
    if old is None:
        return None
    a, b = _day(new["Date"]), _day(old["Date"])
    had = int((b >= a.min()).sum())
    if a.max() < b.max() - pd.Timedelta(days=10) or len(a) < 0.9 * had:
        return f"llega con {len(a)} partidos hasta el {a.max():%d/%m/%Y} y había {had} hasta el {b.max():%d/%m/%Y}"
    return None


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
    """Se lee una sola vez por actualización: el historial usa lo mismo que el modelo."""
    if not _loaded:
        st = read_json(CACHE / "state.json", {})
        for div in (*MAIN, *NEW):
            df = _league(div, st)
            if df is not None:
                _loaded[div] = df
        write_json(CACHE / "state.json", st)
    return _loaded


def _league(div: str, st: dict) -> pd.DataFrame | None:
    """Resultados de una liga: los de football-data si llegan enteros; si no, los últimos guardados y, cuando ya llevan días
    de atraso, los de ESPN encima."""
    f, old, now = CACHE / f"{div}.csv", None, datetime.now(timezone.utc)
    try:
        old = _tidy(pd.read_csv(f, dtype={"Date": str}))
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as e:
        print(f"Aviso {div}: lo guardado está dañado ({e})")
    asked = safe(when, st[div]) if st.get(div) else None
    if old is not None and asked and now - asked < timedelta(hours=FRESH_H):
        return _derive(old)
    urls = [f"{FD}/mmz4281/{s}/{div}.csv" for s in seasons(date.today())] if div in MAIN else [f"{FD}/new/{div}.csv"]
    try:
        parts = [_csv(t) for u in urls if (t := net.text(u)) is not None]
        if not parts:
            raise ValueError("el archivo no existe")
        new = _tidy(pd.concat(parts, ignore_index=True))
        why = _worse(new, old)
        if why:
            raise ValueError(why)
    except (net.Down, ValueError) as e:   # los errores de lectura de pandas también son ValueError
        if not isinstance(e, net.Down):
            net.odd("football-data", str(e))
        print(f"Aviso {div}: {e}" + ("; se usa lo guardado" if old is not None else ""))
        if old is not None and asked and now - asked > STALE:
            old = _extend(div, old)
        return None if old is None else _derive(old)
    st[div] = now.isoformat(timespec="minutes")
    text = new.to_csv(index=False, lineterminator="\n")
    if not f.exists() or f.read_bytes() != text.encode("utf-8"):
        write_text(f, text)
    return _derive(new)


def _extend(div: str, df: pd.DataFrame) -> pd.DataFrame:
    """Añade los partidos ya jugados que ESPN tiene y football-data todavía no, con los nombres de football-data."""
    import espn_soccer as E
    from history import DIV_ESPN
    if div not in DIV_ESPN:
        return df
    d = _day(df["Date"])
    name = namer(sorted(set(df["home"]) | set(df["away"])))
    have = {(h, a): t for h, a, t in zip(df["home"], df["away"], d)}
    add = []
    for r in E.load(DIV_ESPN[div]):
        if not r.get("done") or r.get("hg") is None:
            continue
        day = when(r["date"]).astimezone(ZoneInfo("Europe/London")).replace(tzinfo=None)
        if day < d.max() - pd.Timedelta(days=10):
            continue
        h, a = name(r["home"]), name(r["away"])
        if not h or not a or abs(have.get((h, a), pd.Timestamp(0)) - day) < pd.Timedelta(days=5):
            continue
        add.append({"Date": day.strftime("%d/%m/%Y"), "home": h, "away": a, "hg": r["hg"], "ag": r["ag"],
                    **{c: r.get(f"{s}_{k}") for k, cs in (("shots", ("HS", "AS")), ("sot", ("HST", "AST")), ("corners", ("HC", "AC")),
                                                         ("fouls", ("HF", "AF")), ("yellow", ("HY", "AY")), ("red", ("HR", "AR")))
                       for s, c in zip("ha", cs) if c in df}})
    if add:
        print(f"  {div}: {len(add)} resultados completados con ESPN")
        df = pd.concat([df, pd.DataFrame(add)], ignore_index=True)
    return df


def _fixtures(file: str, need: tuple) -> list[dict]:
    """Calendario de football-data (trae las cuotas); si no responde o llega roto, el último guardado."""
    f = CACHE / file

    def rows(text):
        df = _csv(text)
        if any(c not in df for c in need):
            raise ValueError("el calendario no trae las columnas de siempre")
        return df.to_dict("records")
    try:
        text = net.text(f"{FD}/{file}")
        if text is None:
            raise ValueError("el calendario no existe")
        out = rows(text)
        if not f.exists() or f.read_bytes() != text.encode("utf-8"):
            write_text(f, text)
        return out
    except (net.Down, ValueError) as e:
        if not isinstance(e, net.Down):
            net.odd("football-data", str(e))
        print(f"Aviso {file}: {e}" + ("; se usa el guardado" if f.exists() else ""))
    try:
        return rows(f.read_bytes().decode("utf-8")) if f.exists() else []
    except ValueError:
        return []


def load_fixtures() -> list[dict]:
    fx = [{**r, "div": r["Div"], "home": r["HomeTeam"], "away": r["AwayTeam"]}
          for r in _fixtures("fixtures.csv", ("Div", "Date", "HomeTeam", "AwayTeam")) if r["Div"] in MAIN]
    fx += [{**r, "div": NEW_BY_COUNTRY[r["Country"]], "home": r["Home"], "away": r["Away"]}
           for r in _fixtures("new_league_fixtures.csv", ("Country", "Date", "Home", "Away")) if r["Country"] in NEW_BY_COUNTRY]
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
    if disp <= 1.0001:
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


def namer(teams: list[str], cut: float = 0.6):
    """Función que pasa el nombre de un equipo en otra fuente al que tiene en `teams`; None si no está claro cuál es."""
    from difflib import SequenceMatcher
    from logos import ALIAS
    from odds_api import _n, _sim
    memo: dict[str, str | None] = {}

    def name(x):
        if x not in memo:
            # el segundo número desempata cuando un nombre contiene a otro: Dundee / Dundee United, Club Brugge / Cercle Brugge
            sc = sorted(((max(_sim(t, x), _sim(ALIAS.get(t, t), x)),
                          max(SequenceMatcher(None, _n(n), _n(x)).ratio() for n in (t, ALIAS.get(t, t))), t) for t in teams), reverse=True)
            memo[x] = sc[0][2] if sc and sc[0][0] >= cut and (len(sc) < 2 or sc[0][:2] > sc[1][:2]) else None
        return memo[x]
    return name


def espn_stats(div: str, teams: list[str], today) -> dict:
    """Córners, tarjetas, tiros y faltas desde ESPN, en las ligas de las que football-data solo da el marcador."""
    from espn_model import _frame
    from history import DIV_ESPN
    df = _frame([DIV_ESPN[div]]) if div in DIV_ESPN else pd.DataFrame()
    if len(df) < 60:
        return {}
    name = namer(teams)
    df["home"], df["away"] = df["home"].map(name), df["away"].map(name)
    df = df.dropna(subset=["home", "away"])
    return {k: fit_counts(df.dropna(subset=[s[0], s[1]]), s[0], s[1], today) for k, s in MATCH_STATS.items()}


def espn_fixtures(fixtures: list[dict], results: dict) -> tuple[list[dict], list[str]]:
    """football-data publica el calendario una vez por semana: los partidos que ESPN ya tiene programados en los
    próximos 3 días y que no están en ese archivo se agregan aquí, con los nombres de equipo de football-data."""
    import espn_soccer as E
    from history import DIV_ESPN
    added, unmatched = [], []
    for div in [d for d in results if d in DIV_ESPN]:
        name = namer(sorted(set(results[div]["home"]) | set(results[div]["away"])))
        have = [(r["home"], r["away"]) for r in fixtures if r["div"] == div]
        for e in E.upcoming(DIV_ESPN[div]):
            h, a = name(e["home"]), name(e["away"])
            if not h or not a:
                unmatched.append(f"{div}: {e['home']} vs {e['away']}")
                continue
            if (h, a) in have:
                continue
            uk = when(e["date"]).astimezone(ZoneInfo("Europe/London"))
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
    import premium_rates
    goal_fits, stat_fits = {}, {}
    for div, df in results.items():
        if len(df) < 60:
            continue
        try:
            fit = fit_goals(df, today)
            dg = (df["hg"] - df["ag"]).clip(-3, 3)
            fit["margins"] = [max(float((dg == k).mean()), 1e-4) for k in range(-3, 4)]
            if PI:
                fit["pi"] = pi_ratings(df)
            teams = sorted(set(df["home"]) | set(df["away"]))
            fits = {k: fit_counts(df, s[0], s[1], today) or premium_rates.fit(div, k, teams) for k, s in MATCH_STATS.items()}
            # las tres ligas que usaban la prueba gratuita pasan a ESPN cuando esa foto caduca
            stat_fits[div] = fits if any(fits.values()) or div not in premium_rates.COMP else espn_stats(div, teams, today)
            goal_fits[div] = fit
        except Exception as e:   # una liga que falle no puede llevarse por delante a las demás
            print(f"Aviso {div}: no se pudo ajustar ({type(e).__name__}: {e})")
    cutoff = (datetime.now(ECUADOR) - pd.Timedelta(hours=2)).isoformat()

    def one(r: dict) -> dict | None:
        div = r["div"]
        if _to_ec(r.get("Date"), r.get("Time")) < cutoff:
            return None  # ya se jugó
        gf = goal_fits.get(div)
        if not gf:
            return None
        home, away = r["home"], r["away"]
        if home not in gf["idx"] or away not in gf["idx"]:
            return None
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
        return {
            "div": div, "country": country, "league": league, "kickoff": _to_ec(r.get("Date"), r.get("Time")),
            "home": home, "away": away, "referee": r.get("Referee") if isinstance(r.get("Referee"), str) else None,
            "xg_home": round(lh, 2), "xg_away": round(la, 2), "goals": gm, "stats": stats,
            "fair": {"1": fair_odds(gm["1"]), "X": fair_odds(gm["X"]), "2": fair_odds(gm["2"])},
            "mkt": mkt, "picks": picks, "low_data": low_data, "player_shots": pshots,
        }
    matches = [m for r in fixtures if (m := safe(one, r))]
    matches.sort(key=lambda m: m["kickoff"])
    print(f"Fútbol: {len(goal_fits)} ligas modeladas, {len(matches)} partidos próximos")
    return {"sport": "futbol", "matches": matches, "unmatched": unmatched, "leagues": {d: f"{(MAIN.get(d) or NEW.get(d))[0]} · {(MAIN.get(d) or NEW.get(d))[1]}" for d in goal_fits}}


if __name__ == "__main__":
    out = run()
    if out["matches"]:
        import json
        print(json.dumps(out["matches"][0], ensure_ascii=False)[:1500])
