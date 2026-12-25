"""Vuelve a medir los números de LINES en nba_model.py. La página no lo usa: se lanza a mano al acabar una temporada.

Con los partidos de ESPN desde 2020 (sportsdataverse) rehace lo que la página sabía antes de cada partido, busca los números
que mejor explican lo que pasó después y los comprueba en las temporadas que no vio.
Escribe la tabla y lo que dice cada línea junto a lo que cumple. Tarda menos de dos minutos.
"""
from __future__ import annotations

import csv
import io
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import betainc, digamma, expit, gammaln

import nba_model as M
import net

FIRST, LAST = 2020, 2027   # cada temporada lleva el año en que acaba
WHERE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_player_boxscores/player_box_{}.csv"
COLS = {"pts": "points", "reb": "rebounds", "ast": "assists", "fg3m": "three_point_field_goals_made", "stl": "steals", "blk": "blocks"}


def sample(year: int) -> np.ndarray:
    """Una fila por jugador que habría salido en la página y que después jugó: temporada, eliminatorias, minutos previstos,
    cuánto varían y, por estadística, lo que se espera, lo que concede el rival y lo que hizo."""
    num = lambda v: float(v) if v not in ("", "NA") else 0.0   # noqa: E731
    p = pd.DataFrame([{"event_id": r["game_id"], "date": r["game_date"], "team": r["team_abbreviation"], "opp": r["opponent_team_abbreviation"],
                       "pid": r["athlete_id"], "post": r["season_type"] == "3", "min": num(r["minutes"]), **{k: num(r[c]) for k, c in COLS.items()}}
                      for r in csv.DictReader(io.StringIO(net.text(WHERE.format(year)))) if r["season_type"] in ("2", "3", "5") and num(r["minutes"])])
    p = M._add_combos(p).sort_values(["date", "event_id"], kind="stable")
    played = {t: sorted(set(x)) for t, x in p.groupby("team")["date"]}
    games, known = p.groupby(["event_id", "date", "opp"])[[*M.STATS, "min"]].sum().reset_index(), {}
    for d in sorted(set(p["date"]))[5:]:
        q = games[games["date"] < d]
        known[d] = M.opponent_factors(q, date.fromisoformat(d)), (q[M.STATS].sum() / q["min"].sum()).to_numpy()
    rows = []
    for _, x in p.groupby("pid"):
        v, mins, days, team, opp, post = (x[c].to_numpy() for c in (M.STATS, "min", "date", "team", "opp", "post"))
        for i in range(3, len(x)):
            last = [d for d in played[team[i]] if d < days[i]][-10:]
            mine = days[:i][team[:i] == team[i]]
            if days[i] not in known or opp[i] not in known[days[i]][0] or len(mine) < 3 or team[i - 1] != team[i] \
                    or not set(mine) & set(last[-3:]) and len(set(mine) & set(last)) < 3:
                continue
            fac, usual = known[days[i]]
            want, m, sway = M.use(v[:i], mins[:i], usual)
            if m >= 12:
                rows.append([year, post[i], m, sway, *want, *fac[opp[i]].values(), *v[i]])
    return np.array(rows, float)


def fit(job) -> tuple[str, str]:
    j, X = job
    n, q = len(M.STATS), M.SHORT / (M.SHORT + 1)
    want, fac, y = np.maximum(X[:, 4 + j], 0.02), X[:, 4 + n + j], X[:, 4 + 2 * n + j]
    level, one = y.mean(), np.ones(len(X))   # la media de todos, para centrar: al final se deshace
    A = np.column_stack([one, np.log(want / level), np.log(fac), X[:, 1]])
    Z = np.column_stack([one, np.log(X[:, 2] / 24), np.log(X[:, 3]), X[:, 1]])
    D = Z[:, :3]

    def curve(x, t):
        em, z = A[t] @ x[:4], np.minimum(expit(Z[t] @ x[4:8]), 0.6)
        return level * np.exp(em) / (1 - q * z), 1 + np.exp(np.minimum(D[t] @ x[8:11] + x[11] * em, 4)), z

    def loss(x, t):
        """Lo que se aleja de lo que pasó y su derivada."""
        a, b, h, v = A[t], Z[t], D[t], y[t]
        em, z = a @ x[:4], expit(b @ x[4:8])
        le = np.minimum(h @ x[8:11] + x[11] * em, 4)
        e, m = np.exp(le), level * np.exp(em) / (1 - q * z)
        r, l1 = m / e, np.log1p(e)
        full = np.exp(gammaln(v + r) - gammaln(r) - gammaln(v + 1) - r * l1 + v * (le - l1))
        dm = r * (digamma(v + r) - digamma(r) - l1)
        de = v - (v + r) * e / (1 + e) - dm
        s0, s1 = (np.clip(1 - (v + i) / (m + 1), 1e-12, 1) for i in (0, 1))
        cut = s0 ** M.SHORT - s1 ** M.SHORT + 1e-300
        dc = m * M.SHORT * (s0 ** (M.SHORT - 1) * v * (s0 > 1e-12) - s1 ** (M.SHORT - 1) * (v + 1) * (s1 > 1e-12)) / (m + 1) ** 2 / cut
        p = (1 - z) * full + z * cut + 1e-300
        f, c = (1 - z) * full / p, z * cut / p
        g = np.r_[a.T @ (f * (dm + x[11] * de) + c * dc), b.T @ (c * (1 - z) - f * z + (f * dm + c * dc) * z * (1 - z) * q / (1 - q * z)),
                  h.T @ (f * de), (f * de * em).sum()]
        return -np.log(p).mean() + (soft * (x - x0) ** 2).sum(), -g / len(v) + 2 * soft * (x - x0)

    x0 = np.array([0, 0.95, 0.5, 0, -2.5, 0, 0, 0, 0.3 if level > 7 else -1.5, 0, 0, 0.2])
    soft = np.array([0, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1]) * 1e-5   # solo sujeta lo que los datos no deciden
    best = lambda t: minimize(loss, x0, (t,), jac=True, method="L-BFGS-B", options={"maxiter": 300}).x   # noqa: E731
    P = np.empty((3, len(y)))
    for k in range(4):
        test = X[:, 0] % 4 == k
        P[:, test] = curve(best(np.flatnonzero(~test)[::3]), test)
    m, d, z = P

    def over(k):
        return (1 - z) * betainc(k + 1.0, m / (d - 1), 1 - 1 / d) + z * np.clip(1 - (k + 1) / (np.floor(m) + 1), 0, 1) ** M.SHORT

    said = []
    for goal in (0.85, 0.75, 0.5):
        line, alive = np.full(len(y), -1), np.ones(len(y), bool)
        for k in range(100):
            alive &= over(k) >= goal
            if not alive.any():
                break
            line[alive] = k
        on = line >= 0
        if on.sum() > 1000:
            p, won = over(line), y > line
            said.append(f"L{goal * 100:.0f} {p[on].mean():.1%} -> {won[on].mean():.1%} (eliminatorias {won[on & (X[:, 1] == 1)].mean():.0%}, últimas tres {won[on & (X[:, 0] > LAST - 3)].mean():.0%})")
    x = best(np.arange(0, len(y), 2))
    x[0] += np.log(level) * (1 - x[1])
    x[8] -= x[11] * np.log(level)
    return f'"{M.STATS[j]}": ({", ".join(str(round(float(v), 3)) for v in x)}),', f"{len(y)} casos  " + "  ".join(said)


def main() -> None:
    with ProcessPoolExecutor(4) as ex:
        X = np.concatenate(list(ex.map(sample, range(FIRST, LAST + 1))))
        done = list(ex.map(fit, [(j, X) for j in range(len(M.STATS))]))
    print("LINES = {", *(f"    {line}   # {how}" for line, how in done), "}", sep="\n")


if __name__ == "__main__":
    main()
