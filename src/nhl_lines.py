"""Líneas de jugador de la NHL: lo que saca cada uno por minuto, por los minutos que está jugando.

Lo que saca tiene una memoria distinta en cada estadística y se acerca a lo normal de la liga para su puesto. Después se corrige
por el rival, la casa y las eliminatorias; en golpes, bloqueos y atajadas también por el estadio, porque en cada uno los
apunta gente distinta. A los porteros se les descuentan los partidos que no acaban.
"""
from __future__ import annotations

import math

import numpy as np

STATS = ("sog", "goals", "ast", "pts", "blk", "hits", "saves")
MEMORY = np.array([30, 60, 60, 60, 60, 15, 15])         # vida media, en partidos, de lo que saca por minuto
PRIOR = np.array([200, 400, 400, 400, 200, 25, 200])    # minutos que pesa lo normal de la liga
MINS = 5                                                # vida media, en partidos, de los minutos que juega
RECENT, AGAINST, HOME = 400, 40, 41                     # partidos que miden la liga, al rival y a cada estadio
SHORT = 2                                               # forma de los partidos a medias: `half` en props._over
# Los números los saca nhl_fit.py de las temporadas 2013 a 2027.
# Lo que saca cada puesto por minuto frente al conjunto de la liga
SPOT = {"F": np.array([1.181, 1.398, 1.135, 1.232, 0.656, 1, 1]), "D": np.array([0.72, 0.386, 0.791, 0.641, 1.532, 1, 1])}
# Por orden: base, lo que saca, minutos, rival, casa, eliminatorias, estadio, el de su equipo, dispersión (base y según la media)
# y, en los porteros, los partidos que dejan a medias. Goles, asistencias y puntos no necesitan más que las seis primeras.
LINES = {"sog": (-0.014, 1.146, 1.034, 0.862, 0.044, -0.013, 0.0, 0.0, -2.284, -0.073),
         "goals": (0.024, 0.81, 1.407, 0.495, 0.09, -0.087),
         "ast": (0.01, 0.945, 1.369, 0.528, 0.092, -0.079),
         "pts": (-0.001, 1.056, 1.28, 0.512, 0.091, -0.09),
         "blk": (-0.003, 1.002, 0.9, 0.6, -0.042, 0.1, 0.794, -0.339, -2.348, 0.525),
         "hits": (-0.054, 0.987, 0.797, 0.43, 0.043, 0.282, 0.816, -0.411, -1.662, 0.287),
         "saves": (-0.032, 0.659, 0.0, 0.777, -0.042, 0.02, 0.375, -0.01, -0.459, 1.456, 0.042)}


def totals(b: dict) -> np.ndarray:
    """Lo que hizo cada equipo en un partido (local y visitante): STATS, minutos de los jugadores y minutos de los porteros."""
    out = np.zeros((2, 9))
    for _, _, team, grp, s in b["p"]:
        out[int(team != b["home"])] += [*(s.get(k, 0) for k in STATS), s["toi"] * (grp != "G"), s["toi"] * (grp == "G")]
    return out


def league(teams: list, X: np.ndarray) -> dict:
    """Lo que saca la liga por minuto y, por equipo, lo que concede y lo que se apunta en su estadio (1 = como los demás).
    `teams`: (local, visitante) de cada partido, del más viejo al más nuevo; `X`: sus `totals`."""
    seen, own = {}, {}
    for i, (h, a) in enumerate(teams):
        seen.setdefault(h, []).append((i, 1))
        seen.setdefault(a, []).append((i, 0))
        own.setdefault(h, []).append(i)
    got = {t: X[tuple(np.array(v[-AGAINST:]).T)][:, :7] for t, v in seen.items()}   # lo que le hicieron
    usual, now = np.concatenate(list(got.values())).mean(0), X[-RECENT:].sum((0, 1))
    rival = {}
    for t, v in got.items():
        w = 0.5 ** (np.arange(len(v))[::-1] / 20)
        rival[t] = 1 + (w @ v / w.sum() / usual - 1) * len(v) / (len(v) + 10)
    rink = {t: 1 + (X[v[-HOME:], :, :7].sum(1).mean(0) / usual / 2 - 1) * len(v[-HOME:]) / (len(v[-HOME:]) + 10) for t, v in own.items()}
    return {"usual": now[:7] / np.r_[[now[7]] * 6, now[8]], "rival": rival, "rink": rink}


def around(lg: dict, team: str, opp: str, place: str | None) -> list:
    """Lo que concede el rival y lo que se apunta en la cancha del partido y en la del equipo; 1 si es neutral o aún no se sabe."""
    return [lg[k].get(t, np.ones(7)) for k, t in (("rival", opp), ("rink", place), ("rink", team))]


def use(x: np.ndarray, mins: np.ndarray, usual: np.ndarray) -> tuple[np.ndarray, float]:
    """De los partidos de un jugador, del más viejo al más nuevo: lo que saca por minuto y los minutos previstos."""
    age = np.arange(len(mins))[::-1]
    w, near = 0.5 ** (age[:, None] / MEMORY), 0.5 ** (age / MINS)
    return ((w * x).sum(0) + usual * PRIOR) / (mins @ w + PRIOR), max(near @ mins / near.sum(), 2.0)


def curve(st: str, rate: float, mins: float, usual: float, rival: float, rink: float, own: float, home: float, post: bool) -> dict:
    """Media y dispersión de una estadística y, en los porteros, `z` y `half` de props._over. `home`: 0.5 en casa, -0.5 fuera."""
    t, full = LINES[st], 60 if st == "saves" else 18
    rel = sum(a * b for a, b in zip(t, (1, math.log(rate / usual), math.log(mins / full), math.log(rival), home, post, math.log(rink), math.log(own))))
    out = {"mean": round(float(usual * full * math.exp(rel)), 2), "disp": round(1 + math.exp(t[8] + t[9] * rel), 2) if len(t) > 8 else 1.0}
    return out | ({"z": t[10], "half": SHORT} if len(t) > 10 else {})
