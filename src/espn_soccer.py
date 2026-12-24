"""Fútbol desde la API pública de ESPN (gratis, sin clave): calendario, resultados y estadísticas
(córners, tiros, tiros al arco, faltas, tarjetas) para las ligas fijadas que football-data no cubre.

Caché por liga en data/espn_soccer/{slug}.json: cada fecha pasada se descarga una sola vez.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import espn
from common import DATA, american_to_decimal, espn_ended, intact, read_json, safe, when, write_json
from respaldo import is_backup

DIR = DATA / "espn_soccer"

# (país, nombre en ligas fijadas) -> slug ESPN.  Solo competencias que football-data no trae.
SLUGS = {
    ("Alemania", "DFB-Pokal"): "ger.dfb_pokal", ("Escocia", "Scottish Cup"): "sco.tennents",
    ("Escocia", "League Cup"): "sco.cis", ("España", "Copa del Rey"): "esp.copa_del_rey",
    ("España", "Supercopa"): "esp.super_cup", ("Francia", "Copa de Francia"): "fra.coupe_de_france",
    ("Francia", "Supercopa"): "fra.super_cup", ("Inglaterra", "FA Cup"): "eng.fa", ("Inglaterra", "EFL Cup"): "eng.league_cup",
    ("Inglaterra", "EFL Trophy"): "eng.trophy", ("Italia", "Copa Italia"): "ita.coppa_italia", ("Italia", "Supercopa"): "ita.super_cup",
    ("Países Bajos", "Keuken Kampioen Divisie"): "ned.2", ("Países Bajos", "KNVB Beker"): "ned.cup",
    ("Portugal", "Taça de Portugal"): "por.taca.portugal",
    ("Argentina", "Copa de la Liga Profesional"): "arg.copa_de_la_superliga", ("Argentina", "Copa Argentina"): "arg.copa",
    ("Bolivia", "División Profesional"): "bol.1", ("Bolivia", "Copa Paceña"): "bol.copa",
    ("Brasil", "Brasileirao Serie B"): "bra.2", ("Brasil", "Copa do Brasil"): "bra.copa_do_brazil",
    ("Chile", "Liga de Primera"): "chi.1", ("Chile", "Copa Chile"): "chi.copa_chi",
    ("Colombia", "Primera A"): "col.1", ("Colombia", "Copa Colombia"): "col.copa", ("Ecuador", "Liga Pro"): "ecu.1",
    ("Paraguay", "Copa de Primera"): "par.1", ("Perú", "Liga 1"): "per.1", ("Uruguay", "Liga AUF Uruguaya"): "uru.1",
    ("Venezuela", "Liga FUTVE"): "ven.1", ("Costa Rica", "Primera División"): "crc.1",
    ("Estados Unidos", "USL Championship"): "usa.usl.1", ("Estados Unidos", "US Open Cup"): "usa.open",
    ("México", "Liga de Expansión MX"): "mex.2", ("México", "Campeón de Campeones"): "mex.campeon",
    ("México", "Liga MX Femenil"): "mex.w.1", ("Arabia Saudita", "Saudi Professional League"): "ksa.1",
    ("Arabia Saudita", "King Cup"): "ksa.kings.cup", ("Australia", "A-League"): "aus.1",
    ("Sudáfrica", "Betway Premiership"): "rsa.1", ("Chipre", "Cyprus League"): "cyp.1", ("Israel", "Ligat ha'Al"): "isr.1",
    ("Ecuador", "Serie B"): "ecu.2", ("México", "Copa MX"): "mex.copa_mx", ("Asia", "AFC Champions League 2"): "afc.cup",
    ("Mundo", "Repechaje Mundial"): "fifa.wcq.ply",
    ("Europa", "Champions League"): "uefa.champions", ("Europa", "Europa League"): "uefa.europa",
    ("Europa", "Conference League"): "uefa.europa.conf", ("Europa", "Supercopa UEFA"): "uefa.super_cup",
    ("Europa", "Champions League Femenina"): "uefa.wchampions",
    ("Sudamérica", "Copa Libertadores"): "conmebol.libertadores", ("Sudamérica", "Copa Sudamericana"): "conmebol.sudamericana",
    ("Sudamérica", "Recopa Sudamericana"): "conmebol.recopa",
    ("Norteamérica", "CONCACAF Champions Cup"): "concacaf.champions",
    ("Norteamérica", "CONCACAF Central American Cup"): "concacaf.central.american.cup",
    ("Norteamérica", "Campeones Cup"): "campeones.cup", ("Norteamérica", "Leagues Cup"): "concacaf.leagues.cup",
    ("Norteamérica", "CONCACAF Champions Cup Femenina"): "concacaf.w.champions_cup",
    ("África", "Liga de Campeones CAF"): "caf.champions", ("Asia", "AFC Champions League"): "afc.champions",
    ("Mundo", "Mundial de Clubes"): "fifa.cwc", ("Mundo", "Copa Intercontinental"): "fifa.intercontinental_cup",
    ("Mundo", "Campeonato del Mundo"): "fifa.world", ("Mundo", "Juegos Olímpicos"): "fifa.olympics",
    ("Mundo", "Juegos Olímpicos Femenino"): "fifa.w.olympics", ("Mundo", "Amistosos Internacionales"): "fifa.friendly",
    ("Europa", "Eurocopa"): "uefa.euro", ("Europa", "UEFA Nations League"): "uefa.nations",
    ("Europa", "Eliminatorias Mundial UEFA"): "fifa.worldq.uefa", ("Europa", "Eurocopa Femenina"): "uefa.weuro",
    ("Europa", "UEFA Nations League Femenina"): "uefa.w.nations", ("Sudamérica", "Copa América"): "conmebol.america",
    ("Sudamérica", "Eliminatorias Mundial CONMEBOL"): "fifa.worldq.conmebol", ("Norteamérica", "Copa Oro"): "concacaf.gold",
    ("Norteamérica", "CONCACAF Nations League"): "concacaf.nations.league",
    ("Norteamérica", "Eliminatorias Mundial CONCACAF"): "fifa.worldq.concacaf",
    ("África", "Copa de África de Naciones"): "caf.nations", ("África", "Eliminatorias Mundial CAF"): "fifa.worldq.caf",
    ("Asia", "Eliminatorias Mundial AFC"): "fifa.worldq.afc", ("Oceanía", "Eliminatorias Mundial OFC"): "fifa.worldq.ofc",
}
# Competencias que se ajustan juntas (pocos partidos por equipo en cada una por separado)
POOLS = {
    "selecciones": ["fifa.world", "fifa.friendly", "uefa.euro", "uefa.nations", "fifa.worldq.uefa", "conmebol.america",
                    "fifa.worldq.conmebol", "concacaf.gold", "concacaf.nations.league", "fifa.worldq.concacaf",
                    "caf.nations", "fifa.worldq.caf", "fifa.worldq.afc", "fifa.worldq.ofc", "fifa.olympics", "fifa.wcq.ply"],
    "uefa_clubes": ["uefa.champions", "uefa.europa", "uefa.europa.conf", "uefa.super_cup", "fifa.cwc",
                    "fifa.intercontinental_cup"],
    "afc_clubes": ["afc.champions", "afc.cup"],
    "conmebol_clubes": ["conmebol.libertadores", "conmebol.sudamericana", "conmebol.recopa"],
    "concacaf_clubes": ["concacaf.champions", "concacaf.central.american.cup", "campeones.cup", "concacaf.leagues.cup"],
    "selecciones_fem": ["uefa.weuro", "uefa.w.nations", "fifa.w.olympics"],
}
# Ligas locales que se suman al ajuste de copas y torneos continentales (no se muestran: football-data ya las
# cubre o no hacen falta). ESPN usa el mismo nombre de equipo en todas sus competencias, así que la fuerza de un
# equipo en su liga entra a la copa, y los cruces entre países conectan el nivel de cada liga.
_EU = ["eng.1", "esp.1", "ger.1", "ita.1", "fra.1", "por.1", "ned.1", "bel.1", "tur.1", "sco.1"]
_SA = ["arg.1", "bra.1", "col.1", "ecu.1", "chi.1", "uru.1", "par.1", "per.1", "bol.1"]
SUPPORT = {
    "uefa_clubes": _EU, "conmebol_clubes": _SA, "concacaf_clubes": ["mex.1", "usa.1"],
    "eng.fa": ["eng.1", "eng.2", "eng.3"], "eng.league_cup": ["eng.1", "eng.2", "eng.3"], "eng.trophy": ["eng.3", "eng.4"],
    "esp.copa_del_rey": ["esp.1", "esp.2"], "esp.super_cup": ["esp.1"], "ger.dfb_pokal": ["ger.1", "ger.2"],
    "ita.coppa_italia": ["ita.1", "ita.2"], "ita.super_cup": ["ita.1"], "fra.coupe_de_france": ["fra.1", "fra.2"],
    "fra.super_cup": ["fra.1"], "ned.cup": ["ned.1", "ned.2"], "sco.tennents": ["sco.1", "sco.2"], "sco.cis": ["sco.1", "sco.2"],
    "arg.copa": ["arg.1"], "bra.copa_do_brazil": ["bra.1", "bra.2"], "chi.copa_chi": ["chi.1"], "col.copa": ["col.1"],
    "bol.copa": ["bol.1"], "usa.open": ["usa.1", "usa.usl.1"], "ksa.kings.cup": ["ksa.1"], "afc_clubes": ["ksa.1"],
    "mex.copa_mx": ["mex.1", "mex.2"], "ecu.2": ["ecu.1"],
}
STATS = {"wonCorners": "corners", "totalShots": "shots", "shotsOnTarget": "sot", "foulsCommitted": "fouls"}


def _dates(league: dict) -> list[str]:
    out = set()
    for c in league.get("calendar") or []:
        if isinstance(c, str):
            out.add(c[:10])
            continue
        for e in c.get("entries") or [c]:
            try:
                a = datetime.fromisoformat(e["startDate"].replace("Z", "+00:00")).date()
                b = datetime.fromisoformat(e["endDate"].replace("Z", "+00:00")).date()
            except (KeyError, ValueError, AttributeError, TypeError):
                continue
            while a <= b:
                out.add(a.isoformat()); a += timedelta(days=1)
    return sorted(out)


def _odds(c: dict) -> dict:
    o = (c.get("odds") or [None])[0]
    if not o:
        return {}

    def dig(*path):
        x = o
        for k in path:
            x = x.get(k) if isinstance(x, dict) else None
        return x

    # El enlace de cada cuota termina en su resultado en la casa: 1 el local, 3 el visitante. Al revés, ESPN tiene los equipos
    # cambiados y la cuota es la del rival: pasó en 2 de 2.463 partidos, justo los 2 que no cuadraban con las demás casas.
    if [str(dig("moneyline", s, "close", "link", "href"))[-2:] for s in ("home", "away")] == ["_3", "_1"]:
        return {}

    def am(*path):
        x = dig(*path)
        try:
            return american_to_decimal(float(str(x).replace("EVEN", "100"))) if x not in (None, "", "OFF") else None
        except (TypeError, ValueError):
            return None

    out = {"1": am("moneyline", "home", "close", "odds") or am("homeTeamOdds", "moneyLine"),
           "X": am("moneyline", "draw", "close", "odds") or am("drawOdds", "moneyLine"),
           "2": am("moneyline", "away", "close", "odds") or am("awayTeamOdds", "moneyLine"),
           "line": o.get("overUnder"),
           "over": am("total", "over", "close", "odds"), "under": am("total", "under", "close", "odds"),
           "book": (o.get("provider") or {}).get("name")}
    return {k: v for k, v in out.items() if v is not None}


def _regular_time(c: dict, side: dict, score: tuple) -> tuple:
    """Marcador a los 90 minutos (con descuento) de un partido con prórroga o penales: ESPN da el final, pero las casas
    liquidan a los 90. Se restan los goles del minuto 91 en adelante; si el detalle no cuadra con el final, (None, None)."""
    ids = [side[k]["team"]["id"] for k in ("home", "away")]
    goals = [d for d in c.get("details") or [] if d.get("scoringPlay") and not d.get("shootout")]
    late, total = [0, 0], [0, 0]
    for d in goals:
        tid = (d.get("team") or {}).get("id")
        if tid not in ids:
            return None, None
        i = ids.index(tid)
        total[i] += 1
        m = re.match(r"(\d+)", str((d.get("clock") or {}).get("displayValue") or ""))
        if not m:
            return None, None
        late[i] += int(m.group(1)) > 90   # «90'+4'» es tiempo reglamentario
    if tuple(total) != tuple(score):
        return None, None
    return score[0] - late[0], score[1] - late[1]


def _compact(e: dict) -> dict | None:
    c = e["competitions"][0]
    side = {t["homeAway"]: t for t in c["competitors"]}
    if "home" not in side or "away" not in side:
        return None
    st = e["status"]["type"]
    row = {"id": e["id"], "date": e["date"], "state": st.get("state"), "done": espn_ended(st),
           "detail": st.get("name"), "home": side["home"]["team"]["displayName"], "away": side["away"]["team"]["displayName"],
           "home_id": side["home"]["team"]["id"], "away_id": side["away"]["team"]["id"],
           "home_logo": side["home"]["team"].get("logo"), "away_logo": side["away"]["team"].get("logo")}
    if row["done"]:
        for k, t in (("hg", side["home"]), ("ag", side["away"])):
            try:
                row[k] = int(t.get("score"))
            except (TypeError, ValueError):
                row[k] = None
        if row["detail"] in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN"):
            row["et"], row["final"] = True, [row["hg"], row["ag"]]
            row["hg"], row["ag"] = _regular_time(c, side, (row["hg"], row["ag"]))
        for s, t in (("h", side["home"]), ("a", side["away"])):
            vals = {x["name"]: x.get("displayValue") for x in t.get("statistics") or []}
            for k, name in STATS.items():
                try:
                    row[f"{s}_{name}"] = float(vals[k])
                except (KeyError, TypeError, ValueError):
                    pass
        det = c.get("details") or []
        if det or any(k.startswith("h_") for k in row):
            for s, tid in (("h", row["home_id"]), ("a", row["away_id"])):
                row[f"{s}_yellow"] = sum(1 for d in det if (d.get("team") or {}).get("id") == tid
                                         and (d.get("type") or {}).get("text") == "Yellow Card")
                row[f"{s}_red"] = sum(1 for d in det if (d.get("team") or {}).get("id") == tid
                                      and (d.get("type") or {}).get("text") in ("Red Card", "Yellow Red Card"))
    else:
        odds = _odds(c)
        if odds:
            row["odds"] = odds
    return row


def _load(slug):
    data = read_json(DIR / f"{slug}.json", {"events": {}, "fetched": {}})
    good = intact(data["events"], "id", "date", "home", "away")
    return data if len(good) == len(data["events"]) else {**data, "events": good, "fetched": {}}   # lo que falta se vuelve a pedir


def _update_slug(slug: str, results: bool = False) -> tuple[str, int, int]:
    """`results`: liga que solo hace falta para el calendario y para liquidar (el modelo usa football-data): bastan los
    días cercanos y los que falten desde la última vez que ESPN respondió."""
    data = _load(slug)
    today, asked = datetime.now(timezone.utc).date(), data["fetched"]
    if results:
        last = max(asked.values(), default="")[:10]
        back = min(21, 4 + (today - datetime.fromisoformat(last).date()).days) if last else 4
        dates = {(today + timedelta(days=d)).isoformat() for d in range(-back, 4)}
    else:
        sb = espn.scoreboard(f"soccer/{slug}")
        if not sb or not sb.get("leagues"):
            return slug, 0, 0
        dates = set(_dates(sb["leagues"][0])) | {(today + timedelta(days=d)).isoformat() for d in range(-2, 4)}
        data["league_name"] = sb["leagues"][0].get("name")
    calls, limit = 0, (today + timedelta(days=3)).isoformat()
    for d in sorted(x for x in dates if x <= limit and not espn.closed(x, asked.get(x))):
        j = espn.scoreboard(f"soccer/{slug}", d)
        calls += 1
        if j is not None and espn.merge(data["events"], j["events"], d, _compact):
            asked[d] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    if results and not data["events"]:
        return slug, calls, 0   # ESPN no lleva esta liga: no se guarda un archivo vacío
    write_json(DIR / f"{slug}.json", data)
    return slug, calls, len(data["events"])


def _one(job) -> tuple[str, int, int]:
    """Una liga que falle no puede llevarse por delante a las demás."""
    try:
        return _update_slug(*job)
    except Exception as e:
        print(f"Aviso ESPN {job[0]}: {type(e).__name__} {e}")
        return job[0], 0, 0


def update() -> None:
    from history import DIV_ESPN
    slugs = sorted(set(SLUGS.values()) | {x for v in SUPPORT.values() for x in v})
    only = sorted(set(DIV_ESPN.values()) - set(slugs))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(_one, [(s, False) for s in slugs] + [(s, True) for s in only]))
    _UP.clear()
    print(f"ESPN fútbol: {len(slugs)} competencias (y {len(only)} solo para calendario y resultados), {sum(r[1] for r in res)} consultas, "
          f"{sum(r[2] for r in res)} partidos en caché")


_UP: dict = {}


def upcoming(slug: str, days: int = 3) -> list[dict]:
    """Partidos por jugar de hoy a hoy+days: lo que acaba de bajar `update` o, si ESPN no responde, lo último guardado."""
    if slug not in _UP:
        today = datetime.now(timezone.utc).date()
        lo, hi = today.isoformat(), (today + timedelta(days=days)).isoformat()
        _UP[slug] = [r for r in _load(slug)["events"].values() if r.get("state") == "pre" and lo <= (r.get("q") or r["date"][:10]) <= hi]
    return _UP[slug]


def _clean(rows: list[dict]) -> list[dict]:
    """ESPN rellena con ceros las estadísticas que no tiene, y el modelo se los creía (Costa Rica, Chipre, Uruguay...:
    «menos de 3.5 tarjetas, 81%»). Un partido sin un solo tiro, córner o falta no existe: es un dato que falta. Sin
    amarillas sí los hay (hasta un 15%): ese cero solo vale donde, en los partidos de esas fechas, casi siempre hay."""
    done = sorted((r for r in rows if r.get("done")), key=lambda r: r["date"])

    def tot(r, k):
        return (r.get(f"h_{k}") or 0) + (r.get(f"a_{k}") or 0)

    def drop(r, *ks):
        for k in ks:
            r.pop(f"h_{k}", None), r.pop(f"a_{k}", None)
    for r in done:
        if tot(r, "shots") == 0:
            drop(r, "shots", "sot", "fouls", "corners")
        drop(r, *(k for k in ("corners", "sot", "fouls") if tot(r, k) == 0))
    cards = [r for r in done if "h_yellow" in r]
    zero, shots = [tot(r, "yellow") == 0 for r in cards], ["h_shots" in r for r in cards]
    bad = []
    for i, r in enumerate(cards):
        if zero[i]:
            near = range(max(0, i - 20), min(len(cards), i + 21))
            same = [zero[j] for j in near if shots[j]] if shots[i] else [zero[j] for j in near]
            if len(same) < 8 or sum(same) / len(same) > (0.3 if shots[i] else 0.2):
                bad.append(r)
    for r in bad:
        drop(r, "yellow", "red")
    return rows


def odds(slug: str, r: dict) -> dict:
    """Cuotas de un partido por jugar, solo si se consultaron hoy: con ESPN caída, una línea vieja daría un «value» falso."""
    asked = _load(slug)["fetched"].get(r.get("q"))
    return (r.get("odds") or {}) if asked and datetime.now(timezone.utc) - when(asked) < timedelta(hours=24) else {}


def load(slug: str) -> list[dict]:
    return _clean(list(_load(slug)["events"].values()))


def coverage(slug: str, last: int = 40) -> dict[str, float]:
    """Parte de los últimos partidos terminados en la que ESPN sí publicó cada estadística (para poder liquidarla)."""
    done = sorted((r for r in load(slug) if r.get("done")), key=lambda r: r["date"])[-last:]
    return {k: sum(f"h_{c}" in r for r in done) / len(done) if done else 0.0
            for k, c in (("corners", "corners"), ("cards", "yellow"), ("sot", "sot"), ("shots", "shots"), ("fouls", "fouls"))}


def find(rows: list[dict], home: str, away: str, at: datetime, hours: float = 36) -> dict | None:
    """El partido de ESPN que corresponde a uno de otra fuente: los dos nombres (con sus alias) y la fecha."""
    from logos import ALIAS
    from odds_api import _sim
    best, sc = None, 0.0
    for r in rows:
        if abs((when(r["date"]) - at).total_seconds()) > hours * 3600:
            continue
        s = min(max(_sim(x, r[k]), _sim(ALIAS.get(x, x), r[k])) for x, k in ((home, "home"), (away, "away")))
        if s > sc:
            best, sc = r, s
    return best if sc >= 0.6 else None


def attach(matches: list[dict]) -> tuple[int, int]:
    """Lo que ESPN añade a los partidos de football-data: su id (con él la página pide el marcador en vivo y se liquida sin
    dudas) y las cuotas de DraftKings en lo que aún no tenga mercado, porque football-data solo las publica dos veces por
    semana. En 2.463 partidos de 16 ligas aciertan más que el modelo solo desde que salen (log-loss del 1X2 -0.012) y al cierre
    igualan a las de football-data (0.9861 y 0.9860)."""
    from espn_model import _picks
    from history import DIV_ESPN

    def one(m: dict) -> tuple[bool, bool]:
        slug = DIV_ESPN[m["div"]]
        r = find(upcoming(slug), m["home"], m["away"], datetime.fromisoformat(m["kickoff"]), 6)
        if not r:
            return False, False
        if not is_backup(r["id"]):
            m["espn_id"] = r["id"]
        picks, mkt = _picks(m["goals"], odds(slug, r), m["home"], m["away"])
        new = {p["market"] for p in picks} - {p["market"] for p in m["picks"] if p.get("mkt_prob") is not None}
        m["picks"] = [p for p in m["picks"] if p["market"] not in new] + [p for p in picks if p["market"] in new]
        if "1X2" in new:
            m["mkt"] = mkt
        return "espn_id" in m, bool(new)
    got = [safe(one, m) or (False, False) for m in matches if m.get("div") in DIV_ESPN and not m.get("espn_id")]
    return sum(i for i, _ in got), sum(p for _, p in got)


def pool_of(slug: str, support: bool = True) -> list[str]:
    members, name = [slug], slug
    for k, m in POOLS.items():
        if slug in m:
            members, name = list(m), k
    if support:
        extra = SUPPORT.get(name, []) + [x for mb in members for x in SUPPORT.get(mb, [])]
        members += [x for x in dict.fromkeys(extra) if x not in members]
    return members


if __name__ == "__main__":
    update()
