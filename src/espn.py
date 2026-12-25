"""ESPN: las consultas que comparten todos los deportes. Es gratis y sin clave, pero no es una API oficial: puede caerse,
cambiar de formato o cerrarse. Por eso lo que llega se comprueba, y lo último bueno queda guardado.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import net
import respaldo
from common import BAD, DATA, intact, read_json, skipped, when, write_json

BASE = "https://site.api.espn.com/apis/site/v2/sports"
CORE = "https://sports.core.api.espn.com/v2/sports"
INJURIES = DATA / "injuries.json"
# Estados con los que un jugador no juega (los demás, como «Questionable», son dudas)
OUT = ("out", "injured reserve", "doubtful", "suspension", "physically unable", "non-football", "ir")


def scoreboard(path: str, day: str | None = None, **params) -> dict | None:
    """Marcador de un día («2026-12-24»); None si no hay manera de leerlo."""
    j = net.try_fetch(f"{BASE}/{path}/scoreboard", {**({"dates": day.replace("-", "")} if day else {}), **params} or None)
    if j is not None and not isinstance(j.get("events"), list):
        net.odd("ESPN", "marcador sin la lista de partidos")
        return None
    return j


def summary(path: str, event: str) -> dict | None:
    return net.try_fetch(f"{BASE}/{path}/summary", {"event": event})


def played(event: str, pid: str) -> bool | None:
    """¿Jugó alguien que no sale en la ficha de un partido de la NFL? Ahí solo están los que tocaron el balón. None si no hay
    manera de saberlo. En 240 casos de 2026 acertó 231; en los otros 9 contaba a uno que no salió del banquillo."""
    url = f"{CORE}/football/leagues/nfl/events/{event}/competitions/{event}/competitors"
    try:
        teams = net.fetch(url)["items"]
        row = net.fetch(f"{url}/{teams[0]['id']}/roster/{pid}")   # con cualquiera de los dos equipos contesta lo mismo
    except (net.Down, *BAD):
        return None
    return bool(row) and row.get("didNotPlay") is False


def merge(items: dict, events: list, day: str, parse) -> bool:
    """Guarda en `items` los partidos de un día y quita los que ya no están en él (cambiados de fecha o borrados): si no,
    seguirían saliendo como próximos. Devuelve False si casi nada se pudo leer, para volver a pedir ese día."""
    if not events and sum(r.get("q") == day for r in items.values()) >= 2:
        net.odd("ESPN", "calendario vacío")
        return False
    seen, bad = set(), 0
    for e in events:
        try:
            row = parse(e)
            if row:
                when(row["date"])
        except BAD as x:
            skipped[f"ESPN {parse.__module__}: {type(x).__name__}"] += 1
            bad += 1
            continue
        if row:
            if not row["done"]:
                row["q"] = day
            items[row["id"]] = row
            seen.add(row["id"])
    if any(respaldo.is_backup(i) for i in items):
        respaldo.forget(items, [items[i] for i in seen])
    if bad:
        return bad * 2 <= len(events)
    for i in [i for i, r in items.items() if r.get("q") == day and i not in seen]:
        del items[i]
    return True


def closed(day: str, asked: str | None, margin: int = 2) -> bool:
    """Un día ya no se vuelve a pedir si se consultó al menos `margin` días después. Lo que se pidió antes de jugarse no
    trae los resultados: si la fuente estuvo caída varios días, al volver se recuperan todos."""
    return bool(asked) and asked[:10] >= (date.fromisoformat(day) + timedelta(days=margin)).isoformat()


def injuries(path: str) -> dict[str, str]:
    """{jugador: estado}. Si ESPN no responde valen las últimas guardadas, hasta dos días."""
    j, old = net.try_fetch(f"{BASE}/{path}/injuries"), intact(read_json(INJURIES, {}), "at")
    now = datetime.now(timezone.utc)
    if j is None or not isinstance(j.get("injuries"), list):
        e = old.get(path) or {}
        return e.get("list", {}) if e and now - when(e["at"]) < timedelta(days=2) else {}
    out = {}
    for t in j["injuries"]:
        for x in (t or {}).get("injuries") or []:
            n = ((x or {}).get("athlete") or {}).get("displayName")
            if n:
                out[n] = x.get("status") or ""
    write_json(INJURIES, {**old, path: {"at": now.isoformat(timespec="minutes"), "list": out}})
    return out
