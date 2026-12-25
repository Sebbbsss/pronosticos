"""Vuelve a medir los números de soccer_lines.py. La página no lo usa: se lanza a mano una vez por temporada.

Con los partidos guardados en data/soccer_box rehace lo que la página sabía antes de cada uno, busca los números que mejor
explican lo que pasó después y los comprueba en los partidos que no vio.
Escribe las tablas y lo que dice cada línea junto a lo que cumple. Tarda un par de minutos.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.optimize import minimize
from scipy.special import betainc, digamma, expit, gammaln
from scipy.stats import poisson

import soccer_box as B
import soccer_lines as M

RARE = ("g", "a", "y")   # tan raras que no llevan dispersión
AFTER = 0.25             # primera parte de los partidos: solo sirve para saber algo de cada jugador
BLOCK = 40               # partidos seguidos que van juntos a la mitad que ajusta o a la que comprueba


def sample(box: dict, part: tuple, spot: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Una fila por titular que habría salido en la página: partido, liga, puesto de hoy, lo que hizo y, por estadística, lo
    normal y lo que lo multiplica. Y otra por jugador que podía ser titular: partido, liga, si lo fue y lo que se sabía de él."""
    p, M.SPOT = M.Past(box), spot
    lines, starts, names = [], [], sorted(p.leagues)
    league = {k: names.index(lg) for lg, ks in p.leagues.items() for k in ks}
    for k in range(int(p.n * AFTER), p.n):
        if k // BLOCK % part[1] != part[0]:
            continue
        lg = names[league[k]]
        usual, rows = p.usual(lg, k), np.arange(p.row[k], p.row[k + 1])
        for s in (0, 1):
            me, rival = p.team[rows[p.side[rows] == s][0]], p.team[rows[p.side[rows] != s][0]]
            first = {int(p.pid[r]) for r in rows if p.side[r] == s and p.first[r]}
            if all(p.bench[a][b] for a, b in [g for g in p.teams[me] if g[0] < k][-5:]):   # ahora siempre se sabe quién estuvo en el banquillo
                who, X = M.known(p, me, rival, lg, p.dates[k], k)
                starts += [np.r_[2 * k + s, league[k], pid in first, x] for pid, x in zip(who, X)]
            if not p.goals[k, 0]:
                continue
            conc, home = p.concedes(rival, usual, k), 0.5 - s
            for r in rows[(p.side[rows] == s) & (p.first[rows] > 0)]:
                old = p.player(int(p.pid[r]), k)
                if len(old) >= M.SEEN:
                    u = M.use(p, old, usual)
                    x = [M.inputs(st, u, conc, home, (p.goals[k, s], p.goals[k, 1 - s]), p.spot[r]) for st in M.STATS]
                    lines.append(np.r_[k, league[k], p.spot[r], p.x[r], [b for b, _ in x], np.ravel([v for _, v in x])])
    return np.array(lines, np.float32), np.array(starts, np.float32)


def fit(job) -> tuple[str, str]:
    st, D = job
    j = M.STATS.index(st)
    D = D[(D[:, 2] == 0) == (st == "sv")].astype(float)
    y, base, A = D[:, 3 + j], D[:, 11 + j], D[:, 19 + 9 * j:28 + 9 * j]
    used = [i for i in range(9) if i == 0 or np.ptp(A[:, i])]
    A, n, one = A[:, used], len(used), np.ones(len(y))
    y = np.minimum(y, 1) if st == "y" else y

    def curve(x, t):
        em = A[t] @ x[:n]
        return base[t] * np.exp(em), 1 + (0 if st in RARE else np.exp(x[n])) * one[t]

    def loss(x, a, b, v):
        """Lo que se aleja de lo que pasó y su derivada."""
        em, sure = a @ x[:n], (soft * (x - x0) ** 2).sum()
        m = b * np.exp(em)
        if st == "y":   # la ve o no la ve
            q = -np.expm1(-m)
            return (m * (1 - v) - v * np.log(q)).mean() + sure, a.T @ (m * (1 - v / q)) / len(v) + 2 * soft * (x - x0)
        if st in RARE:
            return (m - v * np.log(m)).mean() + sure, a.T @ (m - v) / len(v) + 2 * soft * (x - x0)
        e = np.exp(x[n])
        r, l1 = m / e, np.log1p(e)
        ll = gammaln(v + r) - gammaln(r) - gammaln(v + 1) - r * l1 + v * (x[n] - l1)
        dm = r * (digamma(v + r) - digamma(r) - l1)
        de = v - (v + r) * e / (1 + e) - dm
        return sure - ll.mean(), 2 * soft * (x - x0) - np.r_[a.T @ dm, de.sum()] / len(v)

    x0 = np.r_[0, [float(i in (1, 2)) for i in used[1:]], [] if st in RARE else [-2]]
    soft = np.r_[0, np.full(n - 1, 5e-5), [] if st in RARE else [0]]   # sin datos que digan otra cosa, los valores de partida
    solve = lambda t: minimize(loss, x0, (A[t], base[t], y[t]), jac=True, method="L-BFGS-B", options={"maxiter": 500}).x  # noqa: E731
    half, m, d = D[:, 0] // BLOCK % 2 == 0, np.empty(len(y)), np.empty(len(y))
    for te in (half, ~half):   # cada mitad, con los números sacados de la otra
        m[te], d[te] = curve(solve(~te), te)

    def over(k, t=slice(None)):
        return np.where(d[t] > 1, betainc(k + 1, m[t] / (np.maximum(d[t], 1 + 1e-9) - 1), 1 - 1 / np.maximum(d[t], 1 + 1e-9)), poisson.sf(k, m[t]))
    report = []
    for q in (0.85, 0.75, 0.5):
        line = np.full(len(y), -1)   # la más alta que pasa con esa probabilidad
        for k in range(20):
            line[(line == k - 1) & (over(k) >= q)] = k
        t = np.flatnonzero(line >= 0)
        if len(t) > 200:
            report.append(f"{q:.0%}: dice {over(line[t], t).mean():.1%} y pasa {(y[t] > line[t]).mean():.1%} ({len(t)})")
    for k in (0, 1, 2)[:1 if st == "y" else 3]:
        p = over(k)
        cut = np.quantile(p, [0, .25, .5, .75, .9, .98, 1])
        report.append(f"más de {k}.5: " + " ".join(f"{p[t].mean():.0%}→{(y[t] > k).mean():.0%}" for a, b in zip(cut, cut[1:]) if (t := (p >= a) & (p <= b)).any()))
    x, full = solve(slice(None)), np.zeros(9)
    full[used] = x[:n]
    return f"    {st!r}: ({', '.join(f'{v:.3f}' for v in np.r_[full, 1 + np.exp(x[n:]).sum()])}),", f"{st:4} " + " | ".join(report)


def start(S: np.ndarray) -> str:
    """La probabilidad de ser titular."""
    k, y, X = S[:, 0].astype(int) // 2, S[:, 2], S[:, 3:]

    def solve(t):
        x, v, b = X[t], y[t], np.zeros(X.shape[1])
        for _ in range(8):
            p = expit(x @ b).astype(np.float32)
            b = b + np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + np.eye(len(b)) / 2, x.T @ (v - p) - b / 2)
        return b
    half, p = k // BLOCK % 2 == 0, np.empty(len(y))
    for te in (half, ~half):
        p[te] = expit(X[te] @ solve(~te))
    cut = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1]
    print("titular: " + " ".join(f"{p[t].mean():.0%}→{y[t].mean():.0%}" for a, b in zip(cut, cut[1:]) if (t := (p >= a) & (p < b)).any()), f"({len(y)})")
    return "START = (" + ", ".join(f"{v:.2f}" for v in solve(slice(None))) + ")"


def main() -> None:
    box = {i: b for i, b in B.load()[0].items() if b.get("p")}
    M.SPOT = M.spots(M.Past(box))
    print("SPOT = np.array([" + ",\n                 ".join("[" + ", ".join(f"{v:.2f}" for v in r) + "]" for r in M.SPOT) + "])", flush=True)
    with ProcessPoolExecutor(3) as ex:
        parts = [np.concatenate(x) for x in zip(*ex.map(sample, [box] * 3, [(i, 3) for i in range(3)], [M.SPOT] * 3))]
        lines = sorted(ex.map(fit, [(st, parts[0]) for st in M.STATS]), key=lambda x: x[0])
        print("LINES = {", *(row for row, _ in lines), "}", start(parts[1]), *(r for _, r in lines), sep="\n")


if __name__ == "__main__":
    main()
