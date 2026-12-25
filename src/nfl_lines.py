"""Líneas de jugador de la NFL: cuánto se espera de cada uno y cada cuánto se queda en blanco o a medias.

Lo esperado: las veces que participa (pesan mucho los últimos partidos) por lo que saca de cada una (memoria más larga y
acercado a lo normal de la liga), con una parte de lo que concede el rival y acercado a la media.
"""
from __future__ import annotations

import math

KEEP = 25                                             # partidos de cada jugador que se miran
MEMORY = {"tgt": 3.5, "rush_att": 2, "pass_att": 6}   # vida media, en partidos, de las veces que participa
QB_RUSH, SKILL = 6, 15                                # la de los acarreos del quarterback y la de lo que saca de cada vez
# Lo que saca de cada vez: (qué, de qué, lo normal en la liga, con cuántas veces pesa)
RATE = {"rec": ("rec", "tgt", 0.68, 12), "rec_yds": ("rec_yds", "tgt", 7.6, 15), "rec_td": ("rec_td", "tgt", 0.045, 100),
        "rush_yds": ("rush_yds", "rush_att", 4.3, 60), "rush_td": ("rush_td", "rush_att", 0.03, 180),
        "cmp": ("cmp", "pass_att", 0.64, 150), "pass_yds": ("pass_yds", "pass_att", 7.0, 150), "pass_td": ("pass_td", "pass_att", 0.044, 300)}


def use(rows: list, qb: bool) -> tuple[dict, dict, dict]:
    """Por estadística: lo que se espera sin corregir, en cuántas jugadas toca el balón y cuánto varía eso de un partido a
    otro (1 = lo normal). `rows`: [(fecha, estadísticas)]."""
    last = [s for _, s in rows[-KEEP:]][::-1]

    def avg(k, half):
        w = [0.5 ** (i / half) for i in range(len(last))]
        return sum(a * s.get(k, 0) for a, s in zip(w, last)) / sum(w)

    n = {k: avg(k, QB_RUSH if qb and k == "rush_att" else h) for k, h in MEMORY.items()}
    w = [0.5 ** (i / SKILL) for i in range(len(last))]
    x = {k: n[of] * (sum(a * s.get(what, 0) for a, s in zip(w, last)) + usual * c) / (sum(a * s.get(of, 0) for a, s in zip(w, last)) + c)
         for k, (what, of, usual, c) in RATE.items()}
    x |= {"rush_att": n["rush_att"], "pass_att": n["pass_att"], "rr_yds": x["rec_yds"] + x["rush_yds"], "td": x["rec_td"] + x["rush_td"]}
    run, both = n["rush_att"], x["rec"] + n["rush_att"]
    big, sq = sum(w), sum(a * a for a in w)

    def sway(keys, usual):
        xs = [sum(s.get(k, 0) for k in keys) for s in last]
        m = sum(a * v for a, v in zip(w, xs)) / big
        var = sum(a * (v - m) ** 2 for a, v in zip(w, xs)) / (big - sq / big)
        return (big * big / sq * max(1, var / max(m, 0.1)) / usual + 6) / (big * big / sq + 6)

    a, b, c = sway(("rec",), 1.3), sway(("rush_att",), 2.6), sway(("rec", "rush_att"), 2.2)
    return x, {"rec": x["rec"], "rec_yds": x["rec"], "rush_att": run, "rush_yds": run, "rr_yds": both, "td": both}, \
        {"rec": a, "rec_yds": a, "rush_att": b, "rush_yds": b, "rr_yds": c, "td": c}


# Los números los saca nfl_fit.py de las temporadas 2013 a 2026. De cuatro en cuatro: la media (base, exponente, rival, pocos
# partidos), la parte de partidos perdidos (base, veces que participa, pocos partidos, irregular) y la dispersión (base, media,
# yardas por jugada, irregular; los touchdowns no la llevan)
SK = {"rec": (-0.008, 0.965, 0.348, -0.44, -2.106, -1.615, 0.236, 0.43, -1.025, -0.411, 0.0, 0.637),
      "rec_yds": (-0.04, 1.012, 0.351, -0.237, 0.031, -2.013, 0.693, 0.393, 1.875, 0.258, 0.46, 0.065),
      "rush_att": (0.028, 0.863, 0.618, -0.223, -2.275, -1.093, -0.184, 0.354, 0.686, -0.542, 0.0, 0.745),
      "rush_yds": (0.022, 0.878, 0.6, -0.218, 0.574, -1.904, 1.165, 0.652, 3.053, 0.12, 0.052, 0.276),
      "rr_yds": (-0.011, 0.938, 0.633, -0.282, 0.372, -2.044, 0.918, 0.933, 2.933, 0.165, 0.128, 0.321),
      "td": (0.026, 0.915, 0.5, -0.366, -0.308, -1.365, -0.026, 0.715)}
QB = {"pass_yds": (0.017, 0.615, 0.387, -0.238, -2.559, 0.0, 0.268, 0.0, 2.945, -0.686, 0.0, 0.0),
      "cmp": (0.003, 0.652, 0.365, -0.119, -2.859, 0.0, 0.022, 0.0, -0.867, 0.165, 0.0, 0.0),
      "pass_att": (-0.005, 0.581, 0.297, -0.035, -3.147, 0.0, 1.139, 0.0, -0.1, -0.528, 0.0, 0.0),
      "pass_td": (0.06, 0.81, 0.283, -0.773, -5.267, 0.0, -0.161, 0.0),
      "rush_yds": (0.03, 0.986, 0.334, -0.199, 0.977, -2.393, 0.04, 0.0, 2.89, 0.429, 0.0, 0.0),
      "rush_att": (-0.068, 0.919, -0.044, -0.427, -3.75, -0.931, -0.046, 0.0, -0.557, 0.569, 0.0, 0.0),
      "rr_yds": (-0.003, 0.91, 0.301, -0.171, 1.327, -2.637, 0.221, 0.0, 2.993, 0.437, 0.0, 0.0),
      "td": (0.255, 1.021, 0.454, 0.243, -2.093, -0.375, 0.001, 0.0)}
HALF = ("pass_yds", "cmp", "pass_att")   # aquí los partidos perdidos son a medias: el quarterback se lesiona o lo sientan


def curve(st: str, seen: tuple, level: float, fac: float, n: int, qb: bool, keep: float = 1.0) -> tuple[float, float, float]:
    """(media, dispersión, parte de partidos perdidos). `seen`: lo que devuelve `use`; `level`: la media de la liga, a la que se
    acerca (la de ahora: en 2024 se pasaba un 9% menos que en 2016); `fac`: lo que concede el rival; `n`: partidos con que se
    mide al jugador; `keep`: lo que queda cuando falta su quarterback."""
    row = (QB if qb else SK)[st]
    a, b, c = row[:4], row[4:8], row[8:]
    want, touch, sway = max(seen[0][st], 0.01), max(seen[1].get(st, 1), 0.1), math.log(seen[2].get(st, 1))
    rel = math.exp(a[0] + a[1] * math.log(want / level) + a[2] * math.log(fac) + a[3] / n) * keep
    z = 1 / (1 + math.exp(-b[0] - b[1] * math.log(touch) - b[2] / n - b[3] * sway))
    disp = 1 + math.exp(c[0] + c[1] * math.log(rel) + c[2] * math.log(want / touch) + c[3] * sway) if c else 1.0
    return level * rel, disp, min(z, 0.8)
