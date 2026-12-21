"""Monte Carlo: ¿qué rinde más a largo plazo, una simple a 1.50, dobles, o combinadas de 5 a 1.20?

Cada pata tiene probabilidad real p = (1 + ventaja) / cuota_pata.
  ventaja -5% = cuota normal de casa (margen ~5% por pata)
  ventaja  0% = cuota justa
  ventaja +3% = pick con value real
Apuesta plana del 2% del bank inicial en cada boleto, 500 boletos, 20.000 simulaciones.
"""
from __future__ import annotations

import numpy as np

STRATS = {
    "Simple 1.50": [1.50],
    "Doble 1.2247 x2 (=1.50)": [1.2247, 1.2247],
    "Doble 1.25 x2 (=1.56)": [1.25, 1.25],
    "Combinada 5 x 1.20 (=2.49)": [1.20] * 5,
}
EDGES = {"Casa normal (-5% por pata)": -0.05, "Cuota justa (0%)": 0.0, "Con value (+3% por pata)": 0.03}
N_BETS, SIMS, STAKE, BANK = 500, 20_000, 0.02, 1.0
rng = np.random.default_rng(7)


def sim(legs, edge):
    p_leg = np.array([(1 + edge) / o for o in legs])
    p = float(np.prod(p_leg))
    odds = float(np.prod(legs))
    wins = rng.random((SIMS, N_BETS)) < p
    pnl = np.where(wins, STAKE * (odds - 1), -STAKE)
    path = BANK + np.cumsum(pnl, axis=1)
    final = path[:, -1]
    ruin = (path.min(axis=1) <= 0).mean()
    # peor racha de derrotas típica
    dd = (np.maximum.accumulate(path, axis=1) - path).max(axis=1)
    # crecimiento con Kelly (apuesta óptima) para comparar
    b = odds - 1
    kelly = max(0.0, (p * b - (1 - p)) / b)
    g = p * np.log1p(kelly * b) + (1 - p) * np.log1p(-kelly) if kelly > 0 else 0.0
    return {"p": p, "odds": odds, "ev": p * odds - 1, "mean": final.mean(), "median": np.median(final),
            "p_profit": (final > BANK).mean(), "ruin": ruin, "dd": np.median(dd), "kelly": kelly, "growth": g}


for en, e in EDGES.items():
    print(f"\n=== {en} ===")
    print(f"{'Estrategia':28} {'Prob':>6} {'Cuota':>6} {'EV/boleto':>9} {'Bank medio':>10} {'Mediana':>8} "
          f"{'P(ganar)':>8} {'Caída típ.':>10} {'Kelly':>6} {'Crec.log x1000':>14}")
    for sn, legs in STRATS.items():
        r = sim(legs, e)
        print(f"{sn:28} {r['p']:6.3f} {r['odds']:6.2f} {r['ev']*100:+8.2f}% {r['mean']:10.3f} {r['median']:8.3f} "
              f"{r['p_profit']*100:7.1f}% {r['dd']*100:9.1f}% {r['kelly']*100:5.1f}% {r['growth']*1000:14.3f}")
