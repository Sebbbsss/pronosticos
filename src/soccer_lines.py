"""Líneas de jugador de fútbol: lo que hace cada uno por minuto, por los minutos que suele jugar de titular.

Lo que hace tiene una memoria distinta en cada estadística y se acerca a lo normal de su puesto en esa competición. Después se
corrige por el rival, por jugar en casa y por los goles que se esperan de cada equipo en el partido, que ya cuentan lo que
dicen las casas. Los goles y los tiros al arco salen sobre todo de cuánto tira, y las tarjetas, de cuántas faltas hace.
Todas las líneas son para cuando sale de titular; mientras no haya alineación se dice con qué probabilidad lo será.
"""
from __future__ import annotations

import math

import numpy as np

import espn_soccer as E
import soccer_box as B

STATS = ("sh", "sot", "g", "a", "fc", "fs", "y", "sv")   # las de soccer_box; «y» es ver una tarjeta, amarilla o roja
MEMORY = np.array([20, 40, 40, 40, 40, 40, 40, 20])      # vida media, en partidos, de lo que hace por minuto
PRIOR = np.array([600, 1000, 2000, 3000, 800, 400, 3000, 500])   # minutos que pesa lo normal
# minutos que se suman a quien entró de suplente: ESPN no cuenta el descuento, y al final se tira más y hay más tarjetas
LATE = np.array([8, 9, 10, 11, 9, 5, 19, 0])
MINS, CALM = 6, 3         # vida media, en titularidades, de los minutos que juega, y cuántas pesan los normales: 84, o 70 si casi siempre entra de suplente
SPOTS = 10                # vida media, en titularidades, del puesto en que juega
RECENT, WHOLE = 300, 40   # partidos: vida media de lo normal de una competición, y lo que pesa el conjunto de todas
AGAINST, FIRM = 20, 8     # partidos: vida media de lo que concede un equipo, y lo que pesa lo normal
FROM = {"sot": "sh", "g": "sh", "a": "sh", "y": "fc"}   # de qué otra estadística sale también
SEEN = 3                  # partidos que tiene que haber jugado para salir en la página
LAST = 10                 # partidos del equipo que dicen quién juega
ABROAD = ("uefa", "conmebol", "concacaf", "afc", "caf", "fifa", "campeones")
NATIONAL = {*E.POOLS["selecciones"], *E.POOLS["selecciones_fem"]}
WIDE = np.r_[np.full(7, 900), 90]   # minutos que juntan en un partido los diez de campo, y el portero

# Los números los saca soccer_fit.py de los partidos guardados. SPOT: lo que hace por minuto cada puesto (portero, central,
# lateral, medio, mediapunta y delantero) frente al conjunto. LINES: cuánto pesa cada cosa que multiplica lo normal (en el orden
# de `inputs`) y, al final, la dispersión. START: cuánto pesa cada cosa para ser titular (en el orden de `known`)
SPOT = np.array([[0.02, 0.02, 0.02, 0.05, 0.02, 0.19, 0.30, 1.00],
                 [0.44, 0.35, 0.35, 0.28, 0.84, 0.61, 1.09, 0.02],
                 [0.53, 0.43, 0.32, 0.91, 0.93, 0.88, 1.03, 0.02],
                 [0.96, 0.88, 0.76, 1.11, 1.10, 1.10, 1.09, 0.02],
                 [1.64, 1.72, 1.66, 1.82, 0.99, 1.34, 0.85, 0.02],
                 [1.93, 2.25, 2.62, 1.40, 1.12, 1.28, 0.77, 0.02]])
LINES = {
    "sh": (-0.024, 1.076, 1.073, 0.637, 0.128, 0.214, -0.108, 0.311, 0.000, 1.157),
    "sot": (-0.051, 0.251, 1.043, 0.383, 0.103, 0.332, -0.102, 0.307, 0.939, 1.056),
    "g": (-0.073, 0.416, 1.201, 0.124, 0.062, 0.542, -0.145, 0.304, 0.872, 1.000),
    "a": (-0.051, 0.661, 1.421, 0.080, 0.036, 0.646, -0.135, 0.348, 0.386, 1.000),
    "fc": (-0.028, 1.133, 0.855, 0.881, -0.005, 0.002, 0.021, 0.429, 0.000, 1.059),
    "fs": (-0.030, 1.019, 0.966, 0.839, 0.013, 0.005, 0.008, 0.239, 0.000, 1.111),
    "y": (0.015, 0.701, 1.257, 0.491, -0.058, -0.088, 0.134, 0.507, 0.791, 1.000),
    "sv": (0.124, 0.212, 0.000, 0.237, -0.069, -0.117, 0.393, 1.175, 0.000, 1.213),
}
START = (-1.42, -0.75, -0.63, 0.83, 0.09, -0.64, -2.95, 3.90, 0.60, -0.69, 0.09, 0.41, -1.44, -1.18, -0.96, 1.62,
         0.57, -0.91, 0.61, -0.82, 0.36, -1.79, 1.42, -0.41, 0.34, -0.80, 1.32, -2.20, 1.18, -0.56, -1.40, 1.43,
         0.34, 0.74, -0.41, -1.06, 0.94, -1.10, 0.25, -1.17, 0.73, -0.75, -0.79, -0.17)


class Past:
    """Los partidos guardados, del más viejo al más nuevo, ordenados por jugador, por equipo y por competición. Lo que se pide
    con `upto` solo cuenta los `upto` primeros: los que ya se habían jugado."""

    def __init__(self, box: dict):
        games = sorted((b for b in box.values() if b.get("p")), key=lambda b: b["date"])
        self.n, self.dates, self.league = len(games), [b["date"] for b in games], [b["l"] for b in games]
        self.at = np.array([d[:16] for d in self.dates], "datetime64[m]")
        self.national = np.array([lg in NATIONAL for lg in self.league], bool)
        self.tier = [0 if lg in NATIONAL or kind(lg) else int(lg[-1]) + ("usl" in lg) for lg in self.league]
        self.goals = np.array([b.get("g") or (0, 0) for b in games], float).reshape(-1, 2)   # los que esperaban las casas
        self.bench = [[set(x) for x in b.get("b") or ((), ())] for b in games]
        rows = [(k, s, *p[:4]) for k, b in enumerate(games) for s in (0, 1) for p in b["p"][s]]
        self.game, self.side, self.pid, self.spot, self.first, self.mins = np.array(rows, int).reshape(-1, 6).T
        self.team = np.array([b["t"] for b in games], int).reshape(-1, 2)[self.game, self.side]
        did = np.frombuffer("".join(p[4] for b in games for s in (0, 1) for p in b["p"][s]).encode(), np.uint8).reshape(-1, len(B.STATS)).astype(float)
        did = np.where(did > 90, did - 87, did - 48)   # cifras en base 36
        r = list(B.STATS).index("r")
        self.sent = did[:, r] > 0
        self.x = np.column_stack([did[:, :r - 1], did[:, r - 1] + did[:, r] > 0, did[:, r + 1:]])
        self.row = np.searchsorted(self.game, np.arange(self.n + 1))   # dónde empieza cada partido
        longest = np.maximum.reduceat(self.mins, self.row[:-1]) if self.n else np.ones(0)
        self.end = np.where(longest > 90, 120, 90)
        self.total = np.zeros((self.n, 2, 8))   # lo que hizo cada equipo, en 90 minutos
        np.add.at(self.total, (self.game, self.side), self.x)
        self.total *= 90 / self.end[:, None, None]
        out = self.spot > 0
        self.field, self.goalie = (np.bincount(self.game[t], self.mins[t], self.n) for t in (out, ~out))
        self.teams, self.leagues = {}, {}
        for k, b in enumerate(games):
            self.leagues.setdefault(b["l"], []).append(k)
            for s in (0, 1):
                self.teams.setdefault(b["t"][s], []).append((k, s))
        self.order = np.argsort(self.pid, kind="stable")
        ids, at = np.unique(self.pid[self.order], return_index=True)
        self.of = dict(zip(ids.tolist(), zip(at.tolist(), [*at[1:].tolist(), len(self.pid)])))

    def before(self, date: str) -> int:
        """Cuántos se habían jugado antes de esa hora (UTC, como la da ESPN)."""
        return int(np.searchsorted(self.dates, date))

    def player(self, pid: int, upto: int | None = None) -> np.ndarray:
        """Sus filas, de la más vieja a la más nueva."""
        a, b = self.of.get(pid, (0, 0))
        rows = self.order[a:b]
        return rows if upto is None else rows[:np.searchsorted(self.game[rows], upto)]

    def level(self, team: int, upto: int | None = None) -> int:
        """La categoría de su liga: 1 es primera; 9, que no se sabe (casi siempre, un equipo de más abajo)."""
        return next((self.tier[k] for k, _ in reversed(self.teams.get(team, [])) if self.tier[k] and (upto is None or k < upto)), 9)

    def _sum(self, k: np.ndarray, w: np.ndarray) -> tuple:
        x = (w[:, None, None] * self.total[k] * self.end[k, None, None] / 90).sum((0, 1))
        return x, np.r_[np.full(7, w @ self.field[k]), w @ self.goalie[k]]

    def usual(self, league: str, upto: int | None = None) -> np.ndarray:
        """Lo que se hace por minuto en una competición; con pocos partidos, cerca de lo que se hace en todas."""
        upto = self.n if upto is None else upto
        k = np.array(self.leagues.get(league, []), int)
        k = k[:np.searchsorted(k, upto)][-3 * RECENT:]
        everywhere = np.arange(max(0, upto - 5000), upto)
        X, M = self._sum(everywhere, np.ones(len(everywhere)))
        x, m = self._sum(k, 0.5 ** (np.arange(len(k))[::-1] / RECENT))
        rest = WHOLE * M / max(len(everywhere), 1)
        return (x + X / np.maximum(M, 1) * rest) / np.maximum(m + rest, 1)

    def concedes(self, team: int, usual: np.ndarray, upto: int | None = None) -> np.ndarray:
        """Lo que hacen los rivales de un equipo frente a lo normal (1 = como contra cualquiera)."""
        g = self.teams.get(team, [])
        if upto is not None:
            g = g[:np.searchsorted([k for k, _ in g], upto)]
        g = g[-3 * AGAINST:]
        if not g:
            return np.ones(8)
        k, s = np.array(g).T
        w = 0.5 ** (np.arange(len(k))[::-1] / AGAINST)
        n = min(len(k), AGAINST / math.log(2))
        return 1 + (w @ self.total[k, 1 - s] / w.sum() / (usual * WIDE) - 1) * n / (n + FIRM)


def use(p: Past, rows: np.ndarray, usual: np.ndarray) -> dict:
    """Lo que se sabe de un jugador por sus partidos: lo que hace por minuto, los minutos que juega de titular y su puesto."""
    age, x, sub, on = np.arange(len(rows))[::-1], p.x[rows], p.first[rows] == 0, (p.first[rows] > 0) & (p.spot[rows] < 6)
    first = rows[on]
    old = np.arange(len(first))[::-1]
    mix = np.bincount(p.spot[first], 0.5 ** (old / SPOTS), 6)
    # sin titularidades no se sabe el puesto: el de cualquiera que no sea portero
    mix = mix / mix.sum() if len(first) else np.array([0, 0.1, 0.1, 0.25, 0.25, 0.3])
    w = 0.5 ** (old / MINS)
    norm = np.maximum(usual * (mix @ SPOT), 1e-6)
    keep = 0.5 ** (age[:, None] / MEMORY)
    came, mins = keep[:, 0] @ sub / keep[:, 0].sum(), p.mins[rows][:, None] + LATE * sub[:, None]
    return {"rate": ((keep * x).sum(0) + norm * PRIOR) / ((keep * mins).sum(0) + PRIOR), "norm": norm, "mix": mix,
            "mins": (w @ np.minimum(p.mins[first], 90) + (84 - 14 * came) * CALM) / (w.sum() + CALM)}


def inputs(st: str, u: dict, rival: np.ndarray, home: float, goals: tuple, today: int | None = None) -> tuple[float, list]:
    """Lo normal en un partido entero y lo que lo multiplica (logaritmos): el jugador, los minutos, el rival, la casa, los goles
    de su equipo y del rival, el puesto de hoy y la otra estadística. `home`: 0.5 en casa, -0.5 fuera y 0 en campo neutral;
    `goals`: los que se esperan de su equipo y del rival; `today`: su puesto, si ya hay alineación."""
    j = STATS.index(st)
    other = STATS.index(FROM.get(st, st))
    spot = math.log(max(SPOT[today, j], 0.05) / max(u["mix"] @ SPOT[:, j], 0.05)) if today is not None and today < 6 else 0.0
    return u["norm"][j] * 80, [1, math.log(u["rate"][j] / u["norm"][j]), 0.0 if st == "sv" else math.log(u["mins"] / 80), math.log(max(rival[j], 0.2)),
                               home, math.log(goals[0] / 1.35), math.log(goals[1] / 1.35), spot, math.log(u["rate"][other] / u["norm"][other]) if other != j else 0.0]


def mean(st: str, *what) -> float:
    """Lo que se espera de él. Con la dispersión, que está al final de `LINES`, sale cualquier línea (props._over)."""
    base, x = inputs(st, *what)
    return float(f"{base * math.exp(sum(a * b for a, b in zip(LINES[st], x))):.3g}")


def kind(league: str) -> int:
    """0, una liga; 1, una copa de un país; 2, un torneo entre países, de clubes o de selecciones."""
    first, *_, last = league.split(".")
    return 2 if first in ABROAD else 0 if last.isdigit() else 1


def known(p: Past, team: int, rival: int, league: str, date: str, upto: int | None = None) -> tuple[list, np.ndarray]:
    """Quién puede salir de titular en un equipo y lo que se sabe de cada uno, en el orden de `START`: si fue titular, si entró, si
    se quedó en el banquillo y si ni eso, los minutos de los dos últimos, la roja y si es portero. En las copas (más si el rival es
    de una categoría menor), con menos de cinco días de descanso y después de una pausa larga todo eso dice menos, y de una liga a
    una copa cambia quién juega."""
    g = p.teams.get(team, [])
    if upto is not None:
        g = g[:np.searchsorted([k for k, _ in g], upto)]
    g, n, seen, who, X = g[:-LAST - 1:-1], min(len(g), LAST), {}, [], []
    if not g:
        return who, np.zeros((0, len(START)))
    here, cups = kind(league), np.array([kind(p.league[k]) > 0 for k, _ in g])
    alike, after = cups == (here > 0), float(cups[0] and not here)
    rest = (np.datetime64(date[:16]) - p.at[g[0][0]]) / np.timedelta64(1, "D")
    pause, short, lower = min(max(rest - 14, 0) / 60, 1), rest < 4.5, here == 1 and p.level(rival, upto) > p.level(team, upto)
    bench = [p.bench[k][s] for k, s in g]
    share = lambda h, on=1: (w := 0.5 ** (np.arange(n) / h) * on) / max(w.sum(), 1e-9)   # noqa: E731
    w2, w3, w6, w3a = share(2), share(3), share(6), share(3, alike)
    for i, (k, s) in enumerate(g):
        for r in range(p.row[k], p.row[k + 1]):
            if p.side[r] == s:
                seen.setdefault(int(p.pid[r]), {})[i] = r
    for pid, rows in seen.items():
        mine = p.player(pid, upto)
        # no cuenta quien después jugó en otro equipo; de la selección al club y del club a la selección se va y se vuelve
        if p.team[mine[p.national[p.game[mine]] == (league in NATIONAL)][-1]] != team:
            continue
        first, came, mins = np.zeros((3, n))
        for i, r in rows.items():
            (first if p.first[r] else came)[i], mins[i] = 1, p.mins[r] / 90
        sat = np.array([pid in b for b in bench], float)   # en el banquillo, sin jugar
        gone = [float(bool(b) and i not in rows and not sat[i]) for i, b in enumerate(bench[:2])] + [0.0]
        now, long, last = first @ w2, first @ w6, mins[0]
        who.append(pid)
        X.append([1, first[0], now, long, came[0], came @ w3, 0 in rows and p.sent[rows[0]], last, mins[1] if n > 1 else 0, now * first[0],
                  any(p.spot[r] == 0 for r in rows.values()), sat[0], sat @ w3, gone[0], gone[0] * gone[1], gone[0] * long,
                  *(c * x for c in (here == 1, here == 2, pause) for x in (1, now, long, last)),
                  first @ w3a, alike.any(), after * first[0], after * long,
                  *(c * x for c in (short, short and here == 1, lower) for x in (1, now, long, last))])
    return who, np.array(X, float) if who else np.zeros((0, len(START)))


def spots(p: Past) -> np.ndarray:
    """Lo que hace por minuto un titular de cada puesto frente al conjunto de los de campo; el portero, frente a los porteros."""
    on = p.first > 0
    rate = np.array([p.x[on & (p.spot == g)].sum(0) / p.mins[on & (p.spot == g)].sum() for g in range(6)])
    field = on & (p.spot > 0) & (p.spot < 6)
    out = rate / np.maximum(p.x[field].sum(0) / p.mins[field].sum(), 1e-9)
    out[:, 7] = [1, 0, 0, 0, 0, 0]
    return np.maximum(out, 0.02)
