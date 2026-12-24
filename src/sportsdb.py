"""TheSportsDB (clave pública de prueba «123», gratis): ligas que ni ESPN ni football-data cubren.

La clave gratis limita casi todo a pocos resultados, pero la consulta por jornada (eventsround) devuelve la jornada
completa con resultados y partidos programados. Límite: 30 consultas por minuto, por eso cada consulta espera 2.2 s.
Caché en data/sportsdb/{id}_{temporada}.json: {jornada: [partidos]}. Una jornada con todos sus partidos terminados
no se vuelve a pedir; en cada actualización solo se piden las jornadas en curso y las próximas.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

import net
from common import DATA, read_json, safe, when, write_json

BASE = "https://www.thesportsdb.com/api/v1/json/123/"
DIR = DATA / "sportsdb"
GAP = 6.5   # segundos entre consultas: cada 3 s corta a la undécima y castiga 2 minutos; cada 6 s no falla (medido el 2026-12-23)
_last = [0.0]

# id TheSportsDB -> (país, nombre en la página, temporada por año calendario)
LEAGUES: dict[str, tuple[str, str, bool]] = {}
LEAGUES_FILE = DATA / "sportsdb_leagues.json"


def _get(path: str, params: dict) -> dict:
    """Respuesta de TheSportsDB, a su ritmo. Lanza `net.Down` si no contesta."""
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    return net.fetch(BASE + path, params) or {}


def _seasons(current: str) -> list[str]:
    """Temporada actual y la anterior, en el formato de la liga ("2026-2027" o "2026")."""
    if "-" in current:
        a = int(current[:4])
        return [f"{a - 1}-{a}", current]
    return [str(int(current) - 1), current]


# TheSportsDB publica el marcador mientras se juega: con «hay marcador» no basta para darlo por terminado (así quedaron
# guardados como finales un 2-0 que acabó 5-2 y un 0-0 que acabó 2-2). Manda el estado del partido.
FINAL = {"FT", "AET", "PEN", "AP", "MATCH FINISHED"}
NOT_FINAL = {"NS", "NOT STARTED", "TBD", "POSTPONED", "PST", "CANC", "CANCELLED", "ABD", "ABANDONED", "AWD", "WO", "SUSP", "INT",
             "1H", "HT", "2H", "ET", "BT", "P", "LIVE"}
CHECK_FROM = "2026-12-20"   # desde esta fecha también se descargaba durante los partidos: lo guardado sin estado se vuelve a pedir


def firm(x: dict) -> bool:
    """Marcador final comprobado (no uno descargado con el partido en juego)."""
    return x["done"] and ("st" in x or x["date"][:10] < CHECK_FROM)


def _closed(x: dict, now: datetime) -> bool:
    """Partido que ya no hace falta volver a pedir."""
    return ("st" in x or x["date"][:10] < CHECK_FROM) and (x["done"] or datetime.fromisoformat(x["date"]) < now - timedelta(days=4))


def _row(e: dict) -> dict:
    hs, as_ = e.get("intHomeScore"), e.get("intAwayScore")
    at = when((e.get("strTimestamp") or f"{e.get('dateEvent')}T{e.get('strTime') or '12:00:00'}").replace(" ", "T"))
    st = str(e.get("strStatus") or "").strip().upper()
    old = at < datetime.now(timezone.utc) - timedelta(hours=4)
    done = hs not in (None, "") and as_ not in (None, "") and st not in NOT_FINAL and (st in FINAL or old)
    return {"id": e["idEvent"], "date": at.isoformat(), "home": e["strHomeTeam"], "away": e["strAwayTeam"],
            "hg": int(hs) if done else None, "ag": int(as_) if done else None, "done": bool(done),
            "st": st, **({"et": True} if st in ("AET", "PEN", "AP") else {}),
            "round": e.get("intRound"), "home_logo": e.get("strHomeTeamBadge"), "away_logo": e.get("strAwayTeamBadge")}


CUP_ROUNDS = list(range(0, 11)) + [16, 32, 64, 125, 150, 160, 170, 180, 200, 500]


def _day(now: datetime) -> str:
    """El día de las revisiones diarias cambia a las 06:00 de Ecuador, no en plena jornada."""
    return (now - timedelta(hours=11)).date().isoformat()


def _rounds(f) -> dict:
    """Lo guardado de una temporada: {jornada: partidos}, `_empty` y `_complete`. Una jornada con algo roto se vuelve a pedir."""
    c = read_json(f, {"_empty": {}, "_complete": False})
    bad = [k for k, v in c.items() if not k.startswith("_")
           and not (isinstance(v, list) and all(isinstance(x, dict) and x.get("id") and x.get("date") for x in v))]
    return {**{k: v for k, v in c.items() if k not in bad}, **({"_complete": False} if bad else {})}


def update_league(lid: str, current: str, max_round: int = 50, cup: bool = False, deadline: float | None = None) -> bool:
    """Descarga (o completa) las dos últimas temporadas por jornada. Si llega a `deadline` o la fuente falla guarda lo que
    lleva y devuelve False: la próxima corrida sigue desde ahí."""
    now = datetime.now(timezone.utc)
    cut, today = False, _day(now)
    for season in _seasons(current):
        f = DIR / f"{lid}_{season}.json"
        cache = _rounds(f)
        empties = cache.pop("_empty")   # jornadas vacías: se vuelven a mirar como mucho una vez al día
        complete = cache.pop("_complete")
        if not complete:
            empty = 0
            for r in (CUP_ROUNDS if cup else range(1, max_round + 1)):
                k = str(r)
                have = cache.get(k)
                if have and all(_closed(x, now) for x in have):
                    empty = 0
                    continue
                if not have and empties.get(k) == today:
                    empty += 1
                    if empty >= 3 and not cup:
                        break
                    continue
                # jornadas lejanas en el futuro: basta con pedirlas cuando se acerquen
                if have and min(datetime.fromisoformat(x["date"]) for x in have) > now + timedelta(days=10):
                    continue
                if deadline and time.time() > deadline:
                    cut = True
                    break
                try:
                    j = _get("eventsround.php", {"id": lid, "r": r, "s": season})
                except net.Down:
                    cut = True
                    break
                ev = [x for e in j.get("events") or [] if (x := safe(_row, e)) and x["home"] and x["away"]]
                if ev:
                    cache[k] = ev
                    empties.pop(k, None)
                    empty = 0
                else:
                    empties[k] = today
                    empty += 1
                    if empty >= 3 and not cup:
                        break
            # temporada pasada sin partidos pendientes de los últimos 30 días: no se vuelve a pedir
            if not cut and season != current and cache and not any(not x["done"] and datetime.fromisoformat(x["date"]) > now - timedelta(days=30)
                                                       for v in cache.values() for x in v):
                complete = True
        if cache or empties:
            write_json(f, {**cache, "_empty": empties, "_complete": complete})
        if cut:
            return False
    return True


def _leagues() -> dict:
    return {c: v for c, v in read_json(LEAGUES_FILE, {}).items() if isinstance(v, list) and all(isinstance(l, dict) and l.get("id") for l in v)}


def discover(countries: list[str]) -> dict:
    """Ligas de fútbol masculino de cada país (una sola vez; se guarda)."""
    out = _leagues()
    for c in countries:
        if c in out:
            continue
        try:
            j = _get("search_all_leagues.php", {"c": c, "s": "Soccer"})
        except net.Down:
            continue
        out[c] = [{"id": l["idLeague"], "name": l["strLeague"], "div": l.get("intDivision"), "season": l.get("strCurrentSeason"),
                   "gender": l.get("strGender"), "cup": l.get("idCup")} for l in (j.get("countries") or [])]
        write_json(LEAGUES_FILE, out, indent=0)
    return out


if __name__ == "__main__":
    import sys
    C = ["Croatia", "Serbia", "Czech Republic", "Bulgaria", "Hungary", "Slovakia", "Slovenia", "Estonia", "Latvia", "Lithuania",
         "Iceland", "Ukraine", "Moldova", "Kazakhstan", "South Korea", "Qatar", "United Arab Emirates", "Egypt", "Canada",
         "Nicaragua", "Austria", "Denmark", "Norway", "Switzerland", "Sweden", "Turkey", "Finland", "Colombia", "Belgium",
         "Greece", "Poland", "Russia", "Portugal", "Ecuador", "Paraguay", "Uruguay", "Costa Rica", "China", "Japan",
         "Israel", "Chile", "Mexico", "Saudi Arabia", "Cyprus"]
    d = discover(C)
    for c in C:
        print(c, [(l["id"], l["name"], l["div"], l["season"]) for l in d.get(c, []) if l["gender"] != "Female"])


# ------------------------------------------------------------------ ligas a cubrir
# id -> (país, nombre en la página, ids de apoyo para el ajuste: liga local de los equipos de una copa)
TARGETS = {
    "4629": ("Croacia", "HNL", []), "4671": ("Serbia", "Super Liga", []), "4631": ("República Checa", "Chance Liga", []),
    "4626": ("Bulgaria", "efbet League", []), "4690": ("Hungría", "NB I.", []), "4672": ("Eslovaquia", "Nike liga", []),
    "4692": ("Eslovenia", "Prva Liga", []), "4634": ("Estonia", "Meistriliiga", []), "4650": ("Letonia", "Virsliga", []),
    "4651": ("Lituania", "TOPLYGA", []), "4642": ("Islandia", "Besta deild karla", []), "4354": ("Ucrania", "Premier League", []),
    "4655": ("Moldavia", "Super Liga", []), "4649": ("Kazajistán", "Premier League", []), "4689": ("Corea del Sur", "K League 1", []),
    "4663": ("Catar", "QSL", []), "4678": ("Emiratos Árabes Unidos", "UAE League", []), "4829": ("Egipto", "Premier League", []),
    "4820": ("Canadá", "Canadian Premier League", []), "4806": ("Nicaragua", "Liga Primera", []),
    "4683": ("Dinamarca", "1.ª División", []), "4457": ("Noruega", "OBOS-ligaen", []), "4713": ("Suiza", "Challenge League", []),
    "5474": ("Finlandia", "Ykkösliiga", []), "4963": ("Finlandia", "Ykkonen", []), "4951": ("Colombia", "Primera B", []),
    # copas: se ajustan junto con la liga local (también de TheSportsDB, para que los nombres coincidan)
    "5967": ("Bulgaria", "Copa", ["4626", "4913"]), "5909": ("Bulgaria", "Supercopa", ["4626"]),
    "5969": ("Hungría", "Copa", ["4690", "4965"]), "5196": ("Eslovenia", "Copa", ["4692", "5313"]),
    "5711": ("Letonia", "Copa", ["4650", "5527"]), "5657": ("Lituania", "Copa", ["4651", "5656"]),
    "5635": ("Corea del Sur", "Copa", ["4689", "4822"]), "5192": ("Catar", "QSL Cup", ["4663"]),
    "4971": ("Catar", "Emir Cup", ["4663", "5991"]), "5198": ("Emiratos Árabes Unidos", "Copa de la Liga", ["4678"]),
    "5185": ("Egipto", "League Cup", ["4829"]), "5922": ("Canadá", "Championship", ["4820"]),
    "5883": ("Austria", "ÖFB Cup", ["4621", "4796"]), "5634": ("Noruega", "NM Cup", ["4358", "4457"]),
    "5489": ("Suiza", "Swiss Cup", ["4675", "4713"]), "4756": ("Suecia", "Svenska Cupen", ["4347"]),
    "5831": ("Bélgica", "Copa", ["4338", "4623"]), "5923": ("Bélgica", "Supercopa", ["4338"]),
    "5830": ("Grecia", "Copa", ["4336"]), "5838": ("Polonia", "Copa", ["4422", "4661"]),
    "5193": ("Rusia", "Copa de Rusia", ["4355"]), "5636": ("Ecuador", "Copa Ecuador", ["4686", "4957"]),
    "5499": ("Paraguay", "Copa Paraguay", ["4687", "4900"]), "5526": ("Uruguay", "Copa AUF Uruguay", ["4432", "5072"]),
    "5525": ("China", "FA Cup", ["4359", "4628"]), "5858": ("Chile", "Copa de la Liga", ["4627"]),
    "5650": ("Arabia Saudita", "Supercopa", ["4668"]), "4960": ("Turquía", "Copa", ["4339", "4676"]), "5744": ("Chipre", "Copa", ["4630"]),
}
STATE = DIR / "state.json"
ACTIVE_DAYS = 10


def _end(season) -> int:
    """Año en que acaba una temporada («2026» o «2026-2027»); 0 si no lo parece."""
    return int(season[-4:]) if re.fullmatch(r"\d{4}(-\d{4})?", str(season or "")) else 0


def _season_of(lid: str, s: dict, now: datetime) -> str | None:
    """Temporada en curso. La de la lista de ligas se guardó una vez: cuando se acaba (al cambiar el año o en julio) hay que
    preguntar por la nueva, como mucho una vez por semana; si no, la liga dejaría de salir."""
    known = max([s.get("season")] + [l.get("season") for ls in _leagues().values() for l in ls if l["id"] == lid], key=_end)
    last = _end(known)
    over = not last or now.year > last or ("-" in known and now.year == last and now.month >= 7)
    if over and (s.get("asked") or "") < (now - timedelta(days=7)).isoformat():
        try:
            l = (_get("lookupleague.php", {"id": lid}).get("leagues") or [{}])[0] or {}
            s["asked"] = now.isoformat(timespec="minutes")
            known = max(known, l.get("strCurrentSeason"), key=_end)
        except net.Down:
            pass
    if _end(known):
        s["season"] = known
        return known
    return None


def update(budget_s: int = 600, extra_sync: list[str] = ()) -> list[str]:
    """Una vez al día mira cuándo juega cada liga; descarga solo las que tienen partidos en los próximos 10 días
    (y su liga de apoyo). Para cuando se acaba el tiempo y sigue en la próxima corrida. Devuelve los ids activos."""
    t0, now = time.time(), datetime.now(timezone.utc)
    st = {lid: s for lid, s in read_json(STATE, {}).items() if isinstance(s, dict)}
    today = _day(now)
    for lid in TARGETS:
        if time.time() - t0 > budget_s / 2:
            break
        s = st.setdefault(lid, {})
        if (s.get("checked") or "") >= today:
            continue
        try:
            ev = _get("eventsnextleague.php", {"id": lid}).get("events") or []
        except net.Down:
            continue
        row = safe(_row, ev[0]) if ev else None
        s["next"], s["checked"] = row and row["date"], today
        if row:   # el próximo partido dice de qué temporada es
            s["season"] = max(s.get("season"), ev[0].get("strSeason"), key=_end)
        write_json(STATE, st, indent=0)

    def pending(lid, wait=0.0):  # partidos ya jugados cuyo resultado todavía no bajó (para liquidar el historial)
        return any(not _closed(r, now) and datetime.fromisoformat(r["date"]) + timedelta(hours=wait) <= now for r in load(lid))
    active = [lid for lid in TARGETS if ((st.get(lid) or {}).get("next")
              and datetime.fromisoformat(st[lid]["next"]) <= now + timedelta(days=ACTIVE_DAYS)) or pending(lid)]
    ended = {lid for lid in active if pending(lid, 1.8)}   # ya deberían haber terminado: primero estas y en cada actualización
    for lid in sorted(active, key=lambda x: x not in ended) + ["_extra"]:
        if time.time() - t0 > budget_s:
            print("TheSportsDB: tiempo agotado, sigue en la próxima actualización")
            break
        for x in ([lid] + TARGETS[lid][2]) if lid in TARGETS else list(extra_sync):
            if time.time() - t0 > budget_s:
                break
            s = st.setdefault(x, {})
            # la competencia que juega cada 6 h (cada hora si espera un resultado); sus ligas de apoyo una vez al día
            every = 0.7 if x in ended else 6 if x == lid else 24
            if s.get("synced") and (now - datetime.fromisoformat(s["synced"])).total_seconds() < every * 3600:
                continue
            season = _season_of(x, s, now)
            if not season:
                continue
            if not update_league(x, season, cup=bool(TARGETS.get(x, ("", "", []))[2]), deadline=t0 + budget_s):
                print("TheSportsDB: se quedó a mitad de una liga, sigue en la próxima actualización")
                break
            s["synced"] = now.isoformat()
            write_json(STATE, st, indent=0)
    write_json(STATE, st, indent=0)
    print(f"TheSportsDB: {len(active)} competencias con partidos en los próximos {ACTIVE_DAYS} días, {int(time.time() - t0)} s")
    return active


def load(lid: str) -> list[dict]:
    """Partidos guardados de una liga. `q` dice en qué consulta (liga/jornada/temporada) viene cada uno. Un marcador que se
    descargó con el partido en juego no cuenta como final para nadie hasta que se vuelve a pedir."""
    out = {}
    for f in DIR.glob(f"{lid}_*.json"):
        for k, v in _rounds(f).items():
            if k.startswith("_"):
                continue
            for x in v:
                out[x["id"]] = {**x, **({} if firm(x) else {"done": False, "hg": None, "ag": None}), "q": f"{lid}/{k}/{f.stem.split('_', 1)[1]}"}
    return list(out.values())
