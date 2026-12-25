"""Vuelve a medir los números de nhl_lines.py. La página no lo usa: se lanza a mano al acabar una temporada.

Con los datos oficiales de la NHL (sportsdataverse) rehace lo que la página sabía antes de cada partido, busca los números que
mejor explican lo que pasó después y los comprueba en las temporadas que no vio.
Escribe las tablas y lo que dice cada línea junto a lo que cumple. Tarda menos de dos minutos.
"""
from __future__ import annotations

import csv
import io
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from scipy.optimize import minimize
from scipy.special import betainc, digamma, expit, gammaln
from scipy.stats import poisson

import net
import nhl_lines as M

FIRST, LAST = 2013, 2027   # cada temporada lleva el año en que acaba
WHERE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/nhl_{0}_boxscores/{0}_box_{1}.csv"
COLS = ("shots_on_goal", "goals", "assists", "points", "blocked_shots", "hits", "saves")
RINK, RARE = ("blk", "hits", "saves"), ("goals", "ast", "pts")   # con estadio; tan raras que no llevan dispersión


def season(year: int) -> dict:
    """Los partidos de una temporada, como los guarda la página: fecha, local, visitante y lo que hizo cada jugador."""
    games = {}
    for kind in ("skater", "goalie"):
        for r in csv.DictReader(io.StringIO(net.text(WHERE.format(kind, year)))):
            m, _, s = r["toi"].partition(":")
            if r["game_id"][4:6] in ("02", "03") and m.isdigit() and int(m) + int(s):
                g = games.setdefault(r["game_id"], {"date": r["game_date"], "p": []})
                g[r["home_away"]] = r["team_abbrev"]
                num = {k: float(r[c]) for k, c in zip(M.STATS, COLS) if r.get(c) not in (None, "", "NA")}
                g["p"].append([r["player_id"], r.get("starter") == "true", r["team_abbrev"], {"D": "D", "G": "G"}.get(r["position"], "F") if kind == "skater" else "G",
                               {**num, "toi": int(m) + int(s) / 60}])
    return games


def sample(years: list) -> np.ndarray:
    """Una fila por jugador que habría salido en la página y que después jugó (uno de cada dos partidos: sobran): temporada, puesto, casa, eliminatorias, minutos
    previstos y, por estadística, lo que saca, lo normal, el rival, el estadio, el suyo y lo que hizo."""
    with ThreadPoolExecutor(3) as ex:
        old = dict(zip(range(years[0] - 1, years[-1] + 1), ex.map(season, range(years[0] - 1, years[-1] + 1))))
    rows = []
    for year in years:
        box = sorted((old[year - 1] | old[year]).items(), key=lambda x: (x[1]["date"], x[0]))
        teams, X, days = [(b["home"], b["away"]) for _, b in box], np.stack([M.totals(b) for _, b in box]), np.array([b["date"] for _, b in box])
        known, hist, last = {}, {}, {}
        for i, (gid, b) in enumerate(box):
            now = gid.startswith(str(year - 1))
            if now and b["date"] not in known:
                n = np.searchsorted(days, b["date"])
                known[b["date"]] = M.league(teams[:n], X[:n]) if n > 30 else None
            lg = known.get(b["date"])
            for pid, start, team, spot, s in b["p"]:
                h, opp = hist.setdefault(pid, []), b["away"] if team == b["home"] else b["home"]
                v = [s.get(k, 0.0) for k in M.STATS]
                if now and lg and len(h) >= 3 and (start if spot == "G" else len(h) % 2 and h[-1][0] == last.get(team)):
                    usual = lg["usual"] * M.SPOT.get(spot, 1)
                    rate, mins = M.use(np.array([x for _, x, _ in h]), np.array([m for *_, m in h]), usual)
                    rows.append(np.r_[year, "FDG".index(spot), 0.5 if team == b["home"] else -0.5, gid[5] == "3", 60 if spot == "G" else mins,
                                      rate, usual, *M.around(lg, team, opp, b["home"]), v].astype(np.float32))
                h.append((gid, v, s["toi"]))
            last[b["home"]] = last[b["away"]] = gid
    return np.array(rows)


def fit(job) -> tuple[str, str]:
    st, X = job
    year, spot, home, post, mins = X[:, :5].astype(float).T
    rate, usual, rival, rink, own, y = X[:, 5:].astype(float).T
    full, one = 60 if st == "saves" else 18, np.ones(len(X))
    A = np.column_stack([one, np.log(rate / usual), np.log(mins / full), np.log(rival), home, post] + [np.log(rink), np.log(own)] * (st in RINK))
    n, q, base = A.shape[1], M.SHORT / (M.SHORT + 1), usual * full

    def curve(x, t):
        em, z = A[t] @ x[:n], expit(x[-1]) if st == "saves" else 0
        return base[t] * np.exp(em) / (1 - q * z), one[t] if st in RARE else 1 + np.exp(x[n] + x[n + 1] * em), z * one[t]

    def loss(x, a, b, v):
        """Lo que se aleja de lo que pasó y su derivada."""
        em, sure = a @ x[:n], (soft * (x - x0) ** 2).sum()
        if st in RARE:
            m = b * np.exp(em)
            return (m - v * np.log(m)).mean() + sure, a.T @ (m - v) / len(v) + 2 * soft * (x - x0)
        z = expit(x[-1]) if st == "saves" else 0.0
        le = x[n] + x[n + 1] * em
        e, m = np.exp(le), b * np.exp(em) / (1 - q * z)
        r, l1 = m / e, np.log1p(e)
        whole = np.exp(gammaln(v + r) - gammaln(r) - gammaln(v + 1) - r * l1 + v * (le - l1))
        dm = r * (digamma(v + r) - digamma(r) - l1)
        de = v - (v + r) * e / (1 + e) - dm
        s0, s1 = (np.clip(1 - (v + i) / (m + 1), 1e-12, 1) for i in (0, 1))
        cut = s0 ** M.SHORT - s1 ** M.SHORT + 1e-300
        dc = m * M.SHORT * (s0 ** (M.SHORT - 1) * v * (s0 > 1e-12) - s1 ** (M.SHORT - 1) * (v + 1) * (s1 > 1e-12)) / (m + 1) ** 2 / cut
        p = (1 - z) * whole + z * cut + 1e-300
        f, c = (1 - z) * whole / p, z * cut / p
        g = [*(a.T @ (f * (dm + x[n + 1] * de) + c * dc)), (f * de).sum(), (f * de * em).sum()]
        if st == "saves":
            g.append((c * (1 - z) - f * z + (f * dm + c * dc) * z * (1 - z) * q / (1 - q * z)).sum())
        return -np.log(p).mean() + sure, -np.array(g) / len(v) + 2 * soft * (x - x0)

    x0 = np.array([0, 0.9, 0.9 * (st != "saves"), 0.5, 0, 0] + [0, 0] * (st in RINK) + ([] if st in RARE else [0 if st == "saves" else -2, 0]) + [-3] * (st == "saves"), float)
    soft = np.r_[0, np.full(len(x0) - 1, 1e-5)]   # solo sujeta lo que los datos no deciden
    best = lambda t: minimize(loss, x0, (A[t], base[t], y[t]), jac=True, method="L-BFGS-B", options={"maxiter": 300}).x   # noqa: E731
    step, P = 1 if st == "saves" else 3, np.empty((3, len(y)))
    for k in range(4):
        test = year % 4 == k
        P[:, test] = curve(best(np.flatnonzero(~test)[::step]), test)
    m, d, z = P

    def over(k, t):
        nb = poisson.sf(k, m[t]) if st in RARE else betainc(k + 1.0, m[t] / (d[t] - 1), 1 - 1 / d[t])
        return (1 - z[t]) * nb + z[t] * np.clip(1 - (k + 1) / (np.floor(m[t]) + 1), 0, 1) ** M.SHORT

    said = []
    for goal in (0.85, 0.75, 0.5):
        line, t = np.full(len(y), -1), np.arange(len(y))
        for k in range(60):
            t = t[over(k, t) >= goal]
            line[t] = k
        on = np.flatnonzero(line >= 0)
        if len(on) > 1000:
            p, won = over(line[on], on), y[on] > line[on]
            said.append(f"L{goal * 100:.0f} {p.mean():.1%} -> {won.mean():.1%} (eliminatorias {won[post[on] == 1].mean():.0%}, últimas tres {won[year[on] > LAST - 3].mean():.0%})")
    x = best(np.arange(0, len(y), 1 if st == "saves" else 2))
    t = [*x[:n], *([0.0, 0.0] if st == "sog" else []), *x[n:n + 2], *([expit(x[-1])] if st == "saves" else [])]
    return f'"{st}": ({", ".join(str(round(float(v), 3)) for v in t)}),', f"{len(y)} casos  " + "  ".join(said)


def main() -> None:
    years = np.array_split(np.arange(FIRST, LAST + 1), 4)
    with ProcessPoolExecutor(4) as ex:
        X = np.concatenate(list(ex.map(sample, [[int(y) for y in b] for b in years])))
        skater = X[:, 1] < 2
        jobs = [(st, X[skater != (st == "saves")][:, [0, 1, 2, 3, 4, *range(5 + j, 47, 7)]]) for j, st in enumerate(M.STATS)]
        done = list(ex.map(fit, jobs))
    Y, toi = X[skater][:, 40:46], None
    F, D = X[X[:, 1] == 0], X[X[:, 1] == 1]
    spot = [["1" if st == "hits" else str(round(float(G[:, 40 + j].sum() / G[:, 4].sum() / (X[skater][:, 40 + j].sum() / X[skater][:, 4].sum())), 3))
             for j, st in enumerate(M.STATS[:6])] for G in (F, D)]
    print("SPOT = {" + ", ".join(f'"{k}": np.array([{", ".join(v)}, 1])' for k, v in zip("FD", spot)) + "}")
    print("LINES = {", *(f"    {line}   # {how}" for line, how in done), "}", sep="\n")


if __name__ == "__main__":
    main()
