"""Descarga histórica con la prueba de TheStatsAPI (presupuesto ~930 consultas, reserva 40).

TEAM  = estadísticas de partido (córners, tarjetas, tiros, tiros al arco, faltas, xG) -> 1 consulta por partido
PLAYER = estadísticas por jugador (tiros, tiros al arco, minutos) -> 1 consulta por partido
Los N partidos más recientes de cada temporada.
"""
from __future__ import annotations

import sys

import thestats as T

RESERVE = 40
PLAN = [
    # (nombre, competition_id, season_id, n_team, n_player)
    ("LigaPro Ecuador 2026", "comp_1917", "sn_0849775", 150, 0),
    ("Libertadores 2026", "comp_0499", "sn_1305503", 154, 0),
    ("Liga MX Apertura 2026", "comp_298265", "sn_2977262", 120, 54),
    ("Brasileirão 2026", "comp_4795", "sn_8459352", 90, 0),
    ("Liga Profesional Argentina 2026", "comp_4540", "sn_5721417", 90, 0),
    ("Premier League 26/27", "comp_3039", "sn_8406098", 0, 50),
    ("LaLiga 26/27", "comp_8814", "sn_8407970", 0, 50),
    ("Serie A 26/27", "comp_5840", "sn_6199313", 0, 50),
    ("Bundesliga 26/27", "comp_4643", "sn_0835912", 0, 45),
    ("Ligue 1 26/27", "comp_0256", "sn_3011424", 0, 45),
    ("Champions League 26/27", "comp_3498", "sn_8406903", 0, 36),
]


def low() -> bool:
    return T.remaining is not None and T.remaining <= RESERVE


def main() -> None:
    for name, comp, season, n_team, n_player in PLAN:
        if low():
            print("Reserva alcanzada: me detengo."); break
        ms = [m for m in T.matches(comp, season) if m.get("status") == "finished"]
        ms.sort(key=lambda m: m["utc_date"])
        print(f"{name}: {len(ms)} partidos terminados · quedan {T.remaining} consultas", flush=True)
        for kind, n in (("stats", n_team), ("player-stats", n_player)):
            for m in ms[-n:] if n else []:
                if low():
                    break
                T.get(f"/football/matches/{m['id']}/{kind}")
            print(f"   {kind}: {n} pedidos · quedan {T.remaining}", flush=True)
    print("FIN · quedan", T.remaining)


if __name__ == "__main__":
    if "--dry" in sys.argv:
        print(sum(a + b for *_, a, b in PLAN), "consultas planificadas (+ ~25 de listas)")
    else:
        main()
