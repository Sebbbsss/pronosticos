"""API-Football (plan gratis, 100 consultas al día y 10 por minuto): respaldo del calendario y los resultados de fútbol, y las
fotos de los jugadores (photos.py).

Una sola consulta por fecha trae todos los partidos del mundo con su estado y el marcador a los 90 minutos. El plan
gratis solo deja ver ayer, hoy y mañana (hora UTC): sirve para liquidar y, si ESPN no responde, para el calendario
(respaldo.py). Se consulta únicamente si hace falta y no se guarda en disco.
"""
from __future__ import annotations

import difflib
import html
import re
from datetime import datetime, timedelta, timezone

import net
from common import env, safe, when

BASE = "https://v3.football.api-sports.io"
DONE = {"FT", "AET", "PEN"}
# país en la página -> país en API-Football
COUNTRY = {"Alemania": "Germany", "Arabia Saudita": "Saudi-Arabia", "Argentina": "Argentina", "Australia": "Australia", "Austria": "Austria",
           "Bolivia": "Bolivia", "Brasil": "Brazil", "Bulgaria": "Bulgaria", "Bélgica": "Belgium", "Canadá": "Canada",
           "Catar": "Qatar", "Chile": "Chile", "China": "China", "Chipre": "Cyprus", "Colombia": "Colombia", "Corea del Sur": "South-Korea",
           "Costa Rica": "Costa-Rica", "Croacia": "Croatia", "Dinamarca": "Denmark", "Ecuador": "Ecuador", "Egipto": "Egypt",
           "Emiratos Árabes Unidos": "United-Arab-Emirates", "Escocia": "Scotland", "Eslovaquia": "Slovakia", "Eslovenia": "Slovenia",
           "España": "Spain", "Estados Unidos": "USA", "Estonia": "Estonia", "Finlandia": "Finland", "Francia": "France", "Grecia": "Greece",
           "Hungría": "Hungary", "Inglaterra": "England", "Irlanda": "Ireland", "Islandia": "Iceland", "Israel": "Israel", "Italia": "Italy",
           "Japón": "Japan", "Kazajistán": "Kazakhstan", "Letonia": "Latvia", "Lituania": "Lithuania", "Moldavia": "Moldova",
           "México": "Mexico", "Nicaragua": "Nicaragua", "Noruega": "Norway", "Paraguay": "Paraguay", "Países Bajos": "Netherlands",
           "Perú": "Peru", "Polonia": "Poland", "Portugal": "Portugal", "República Checa": "Czech-Republic", "Rumanía": "Romania",
           "Rusia": "Russia", "Serbia": "Serbia", "Sudáfrica": "South-Africa", "Suecia": "Sweden", "Suiza": "Switzerland",
           "Turquía": "Turkey", "Ucrania": "Ukraine", "Uruguay": "Uruguay", "Venezuela": "Venezuela",
           **dict.fromkeys(("Europa", "Sudamérica", "Norteamérica", "África", "Asia", "Oceanía", "Mundo"), "World")}
# competencia en API-Football -> la misma en ESPN (comprobadas con su lista de ligas el 2026-12-23)
LEAGUES = {39: "eng.1", 40: "eng.2", 41: "eng.3", 42: "eng.4", 45: "eng.fa", 48: "eng.league_cup", 46: "eng.trophy",
           140: "esp.1", 141: "esp.2", 143: "esp.copa_del_rey", 556: "esp.super_cup", 78: "ger.1", 79: "ger.2", 81: "ger.dfb_pokal",
           135: "ita.1", 136: "ita.2", 137: "ita.coppa_italia", 547: "ita.super_cup", 61: "fra.1", 62: "fra.2", 66: "fra.coupe_de_france",
           526: "fra.super_cup", 88: "ned.1", 89: "ned.2", 90: "ned.cup", 94: "por.1", 96: "por.taca.portugal", 144: "bel.1", 203: "tur.1",
           179: "sco.1", 180: "sco.2", 181: "sco.tennents", 185: "sco.cis", 128: "arg.1", 130: "arg.copa", 1032: "arg.copa_de_la_superliga",
           71: "bra.1", 72: "bra.2", 73: "bra.copa_do_brazil", 265: "chi.1", 267: "chi.copa_chi", 239: "col.1", 241: "col.copa",
           242: "ecu.1", 243: "ecu.2", 250: "par.1", 252: "par.1", 281: "per.1", 268: "uru.1", 270: "uru.1", 299: "ven.1", 344: "bol.1",
           964: "bol.copa", 162: "crc.1", 253: "usa.1", 255: "usa.usl.1", 257: "usa.open", 262: "mex.1", 263: "mex.2", 857: "mex.campeon",
           218: "aut.1", 169: "chn.1", 119: "den.1", 244: "fin.1", 197: "gre.1", 357: "irl.1", 98: "jpn.1", 103: "nor.1", 106: "pol.1",
           283: "rou.1", 235: "rus.1", 207: "sui.1", 113: "swe.1",
           307: "ksa.1", 504: "ksa.kings.cup", 188: "aus.1", 288: "rsa.1", 318: "cyp.1", 383: "isr.1",
           2: "uefa.champions", 3: "uefa.europa", 848: "uefa.europa.conf", 531: "uefa.super_cup", 13: "conmebol.libertadores",
           11: "conmebol.sudamericana", 541: "conmebol.recopa", 16: "concacaf.champions", 1028: "concacaf.central.american.cup",
           885: "campeones.cup", 772: "concacaf.leagues.cup", 12: "caf.champions", 17: "afc.champions", 18: "afc.cup", 15: "fifa.cwc",
           1168: "fifa.intercontinental_cup", 1: "fifa.world", 10: "fifa.friendly", 4: "uefa.euro", 5: "uefa.nations", 9: "conmebol.america",
           22: "concacaf.gold", 536: "concacaf.nations.league", 6: "caf.nations", 30: "fifa.worldq.afc", 31: "fifa.worldq.concacaf",
           32: "fifa.worldq.uefa", 33: "fifa.worldq.ofc", 34: "fifa.worldq.conmebol", 37: "fifa.wcq.ply"}
OTHER = re.compile(r"women|femen|femin|feminine|dam(en|er)|frauen|\bu-?\d\d\b|youth|junior|reserve|primavera", re.I)
_days: dict[str, list] = {}
left: int | None = None   # consultas que quedan hoy, según la última respuesta


def _ask(path: str, params: dict) -> list | None:
    """Lo que contesta; None si no hay clave, cuota o respuesta."""
    global left
    key = env("API_FOOTBALL_KEY")
    try:
        got = net.fetch(BASE + path, params, headers={"x-apisports-key": key}, timeout=(6, 40), full=True) if key else (None, None)
    except net.Down:
        return None
    j, r = got
    n = str(r.headers.get("x-ratelimit-requests-remaining") if r is not None else "")
    left = int(n) if n.isdigit() else left
    if j and j.get("errors"):   # contesta 200 también cuando se acabó la cuota o la fecha está fuera del plan
        print("API-Football:", *params.values(), j["errors"])
        net.odd("API-Football", "sin cuota o fuera del plan gratis")
        return None
    return j.get("response") or [] if j else None


def _row(f: dict) -> dict | None:
    lg, h, a = f["league"], f["teams"]["home"]["name"], f["teams"]["away"]["name"]
    if OTHER.search(lg["name"]) or h.endswith(" W") or a.endswith(" W"):   # femenino y juveniles: otros partidos de los mismos clubes
        return None
    ft = (f.get("score") or {}).get("fulltime") or {}
    return {"id": f["fixture"]["id"], "date": when(f["fixture"]["date"]), "state": f["fixture"]["status"]["short"], "country": lg["country"],
            "league": lg["id"], "home": h, "away": a, "home_id": f["teams"]["home"].get("id"), "away_id": f["teams"]["away"].get("id"),
            "home_logo": f["teams"]["home"].get("logo"), "away_logo": f["teams"]["away"].get("logo"),
            "hg": ft.get("home"), "ag": ft.get("away")}


def day(d: str) -> list[dict]:
    """Partidos de una fecha UTC («2026-12-24»); lista vacía si no hay clave, cuota o respuesta."""
    if d not in _days:
        _days[d] = [r for f in _ask("/fixtures", {"date": d}) or [] if (r := safe(_row, f))]
    return _days[d]


def squad(team: int) -> list | None:
    """Plantilla actual de un equipo: [[número del jugador, nombre, dorsal], …]; None si no contesta."""
    got = _ask("/players/squads", {"team": team})
    return None if got is None else [[p["id"], html.unescape(p["name"]), p.get("number")] for t in got for p in t.get("players") or [] if p.get("id") and p.get("name")]


def injuries(d: str) -> list | None:
    """Bajas y dudas de los partidos de una fecha UTC; None si no contesta. El plan gratis solo da la de hoy y la de mañana."""
    return _ask("/injuries", {"date": d})


def check() -> None:
    """Una vez al día mira que la clave siga valiendo (no gasta consultas): esto solo se usa cuando otra fuente falla, y si
    estuviera roto no se notaría hasta entonces. La respuesta trae datos de la cuenta: ni se guarda ni se imprime."""
    key, last = env("API_FOOTBALL_KEY"), net.last_ok("API-Football")
    if not key or (last and datetime.now(timezone.utc) - last < timedelta(hours=20)):
        return
    j = net.try_fetch(f"{BASE}/status", headers={"x-apisports-key": key}, tries=1)   # si no, mañana será otro día: no se espera
    if j and (j.get("errors") or not j.get("response")):
        net.odd("API-Football", "clave rechazada")


def result(country: str | None, home: str, away: str, at: datetime) -> dict | None:
    """Marcador a los 90 minutos, o None. Los nombres cambian de una fuente a otra (AEL es Larisa; ZED, Masr): dentro del
    mismo país basta con que coincida con claridad uno de los dos si la hora de inicio es la misma."""
    from odds_api import _n, _sim
    now, c = datetime.now(timezone.utc), COUNTRY.get(country)
    at = at.astimezone(timezone.utc)
    if not c or at + timedelta(minutes=100) > now or at.date() < now.date() - timedelta(days=1):
        return None

    def same(a, b):
        return difflib.SequenceMatcher(None, _n(a), _n(b)).ratio()
    good = []
    for r in day(at.date().isoformat()):
        gap = abs((r["date"] - at).total_seconds())
        if r["country"] != c or gap > 3 * 3600:
            continue
        both = min(_sim(home, r["home"]), _sim(away, r["away"]))
        one = max(same(home, r["home"]), same(away, r["away"]))
        if both >= 0.6 or (c != "World" and gap <= 1200 and one >= 0.8):
            good.append((both >= 0.6, both + one, r))
    good.sort(key=lambda x: x[:2], reverse=True)
    if not good or (len(good) > 1 and good[0][:2] == good[1][:2]):
        return None
    r = good[0][2]
    if r["state"] not in DONE or r["hg"] is None or r["ag"] is None:
        return None
    return {"done": True, "hs": r["hg"], "as": r["ag"], "stats": {}, **({"et": True} if r["state"] != "FT" else {})}
