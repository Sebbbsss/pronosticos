"""API-Football (plan gratis, 100 consultas al día): respaldo para saber cómo terminó un partido.

Una sola consulta por fecha trae todos los partidos del mundo con su estado y el marcador a los 90 minutos. El plan
gratis solo deja ver ayer, hoy y mañana (hora UTC): sirve para liquidar, no para calcular. Se consulta únicamente si a
algún partido ya jugado le falta el resultado (como mucho 2 consultas por actualización) y no se guarda en disco.
"""
from __future__ import annotations

import difflib
import re
from datetime import datetime, timedelta, timezone

import requests

from common import env

URL = "https://v3.football.api-sports.io/fixtures"
DONE = {"FT", "AET", "PEN"}
# país en la página -> país en API-Football (solo las ligas que ESPN no lleva: football-data, TheSportsDB y Wikipedia)
COUNTRY = {"Arabia Saudita": "Saudi-Arabia", "Austria": "Austria", "Bulgaria": "Bulgaria", "Bélgica": "Belgium", "Canadá": "Canada",
           "Catar": "Qatar", "Chile": "Chile", "China": "China", "Chipre": "Cyprus", "Colombia": "Colombia",
           "Corea del Sur": "South-Korea", "Croacia": "Croatia", "Dinamarca": "Denmark", "Ecuador": "Ecuador", "Egipto": "Egypt",
           "Emiratos Árabes Unidos": "United-Arab-Emirates", "Eslovaquia": "Slovakia", "Eslovenia": "Slovenia", "Estonia": "Estonia",
           "Finlandia": "Finland", "Grecia": "Greece", "Hungría": "Hungary", "Irlanda": "Ireland", "Islandia": "Iceland",
           "Israel": "Israel", "Japón": "Japan", "Kazajistán": "Kazakhstan", "Letonia": "Latvia", "Lituania": "Lithuania",
           "Moldavia": "Moldova", "México": "Mexico", "Nicaragua": "Nicaragua", "Noruega": "Norway", "Paraguay": "Paraguay",
           "Polonia": "Poland", "Portugal": "Portugal", "República Checa": "Czech-Republic", "Rumanía": "Romania", "Rusia": "Russia",
           "Serbia": "Serbia", "Suecia": "Sweden", "Suiza": "Switzerland", "Turquía": "Turkey", "Ucrania": "Ukraine", "Uruguay": "Uruguay"}
OTHER = re.compile(r"women|femin|dam(en|er)|\bu-?\d\d\b|youth|junior|reserve|primavera", re.I)
_days: dict[str, list] = {}


def day(d: str) -> list[dict]:
    if d not in _days:
        _days[d] = []
        key = env("API_FOOTBALL_KEY")
        if key:
            try:
                j = requests.get(URL, params={"date": d}, headers={"x-apisports-key": key}, timeout=60).json()
                if j.get("errors"):
                    print("API-Football:", d, j["errors"])
                for f in j.get("response") or []:
                    if not OTHER.search(f["league"]["name"]):
                        _days[d].append({"date": datetime.fromisoformat(f["fixture"]["date"]), "state": f["fixture"]["status"]["short"],
                                         "country": f["league"]["country"], "home": f["teams"]["home"]["name"], "away": f["teams"]["away"]["name"],
                                         "hg": f["score"]["fulltime"]["home"], "ag": f["score"]["fulltime"]["away"]})
            except (requests.RequestException, ValueError, KeyError, TypeError) as e:
                print("Aviso API-Football:", type(e).__name__)
    return _days[d]


def result(country: str, home: str, away: str, when: datetime) -> dict | None:
    """Marcador a los 90 minutos, o None. Los nombres cambian de una fuente a otra (AEL es Larisa; ZED, Masr): dentro del
    mismo país basta con que coincida con claridad uno de los dos si la hora de inicio es la misma."""
    from odds_api import _n, _sim
    now, c = datetime.now(timezone.utc), COUNTRY.get(country)
    when = when.astimezone(timezone.utc)
    if not c or when + timedelta(minutes=100) > now or when.date() < now.date() - timedelta(days=1):
        return None

    def same(a, b):
        return difflib.SequenceMatcher(None, _n(a), _n(b)).ratio()
    good = []
    for r in day(when.date().isoformat()):
        gap = abs((r["date"] - when).total_seconds())
        if r["country"] != c or gap > 3 * 3600:
            continue
        both = min(_sim(home, r["home"]), _sim(away, r["away"]))
        one = max(same(home, r["home"]), same(away, r["away"]))
        if both >= 0.6 or (gap <= 1200 and one >= 0.8):
            good.append((both >= 0.6, both + one, r))
    good.sort(key=lambda x: x[:2], reverse=True)
    if not good or (len(good) > 1 and good[0][:2] == good[1][:2]):
        return None
    r = good[0][2]
    if r["state"] not in DONE or r["hg"] is None or r["ag"] is None:
        return None
    return {"done": True, "hs": r["hg"], "as": r["ag"], "stats": {}, **({"et": True} if r["state"] != "FT" else {})}
