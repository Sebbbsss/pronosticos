"""Copas nacionales que ninguna API gratis trae: calendario y resultados desde Wikipedia (API pública de MediaWiki).

Wikipedia publica cada ronda con sus cruces, fecha (a veces hora) y resultado. Se leen tres formatos: «Football box»,
«OneLegResult» y tablas. La fuerza de los equipos sale de sus ligas (TheSportsDB) más los resultados de la copa.
Caché en data/wikicups/{copa}_{temporada}.json; cada página se pide como mucho cada 6 h (cada hora si falta un resultado).
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import net
from common import DATA, read_json, write_json

API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "LineaJusta/1.0 (personal football stats page; python-requests)"}
DIR = DATA / "wikicups"
REFRESH_H = 6
PLAY_H = 2.5   # horas desde el inicio hasta dar por terminado un partido (incluye una prórroga)

# clave -> (país, nombre en la página, título en Wikipedia con {s} = temporada, zona horaria, ligas de apoyo TheSportsDB)
CUPS = {
    "cro": ("Croacia", "Copa", "{s} Croatian Football Cup", "Europe/Zagreb", ["4629", "4952"]),
    "srb": ("Serbia", "Copa", "{s} Serbian Cup", "Europe/Belgrade", ["4671", "5074"]),
    "cze": ("República Checa", "MOL Cup", "{s} Czech Cup", "Europe/Prague", ["4631", "4954"]),
    "svk": ("Eslovaquia", "Copa", "{s} Slovak Cup", "Europe/Bratislava", ["4672", "5314"]),
    "isr": ("Israel", "State Cup", "{s} Israel State Cup", "Asia/Jerusalem", ["4644", "4966"]),
    "isr_toto": ("Israel", "Toto Cup", "{s} Toto Cup Al", "Asia/Jerusalem", ["4644"]),
    "por_liga": ("Portugal", "Taça da Liga", "{s} Taça da Liga", "Europe/Lisbon", ["4344"]),
    "jpn_liga": ("Japón", "J.League Cup", "{s} J.League Cup", "Asia/Tokyo", ["4633", "4824"]),
    "mex_cpm": ("México", "Copa por México", "{y} Copa por México", "America/Mexico_City", ["4350"]),
}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}
DATE_RE = re.compile(r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})", re.I)
SCORE_RE = re.compile(r"^\s*'*\s*(\d+)\s*[–\-−]\s*(\d+)")
_last = [0.0]


def seasons(now: datetime | None = None) -> list[tuple[str, str]]:
    """[(temporada anterior), (actual)] como (formato «2026–27», año «2027»)."""
    now = now or datetime.now(timezone.utc)
    a = now.year if now.month >= 7 else now.year - 1
    return [(f"{a - 1}–{str(a)[2:]}", str(a)), (f"{a}–{str(a + 1)[2:]}", str(a + 1))]


def _wikitext(title: str) -> str | None:
    """Texto de la página; None si no existe. Lanza `net.Down` si Wikipedia no contesta."""
    wait = 1.5 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    j = net.fetch(API, {"action": "parse", "page": title, "prop": "wikitext", "format": "json", "redirects": 1}, headers=UA)
    return (((j or {}).get("parse") or {}).get("wikitext") or {}).get("*")


ALIAS = {"Hapoel Acre": "Hapoel Akko"}  # Wikipedia -> TheSportsDB


def _clean(x: str) -> str | None:
    """Nombre visible de un equipo: «[[FK Partizan|Partizan]]» -> «Partizan»; quita negritas, división y notas."""
    x = re.sub(r"<ref.*?(</ref>|/>)", "", x or "", flags=re.S)
    m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", x)
    name = (m.group(2) or m.group(1)) if m else re.sub(r"\{\{.*?\}\}", "", x)
    name = re.sub(r"'''?|\(.*?\)|\{\{.*?\}\}|<.*?>", "", name).strip(" '|")
    if not name or re.search(r"winner|loser|match \d|tbd|^–$", name, re.I):
        return None
    return ALIAS.get(name, name)


def _date(x: str):
    m = re.search(r"Start date\|(\d{4})\|(\d{1,2})\|(\d{1,2})", x or "")
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = DATE_RE.search(x or "")
    if m:
        return int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))
    return None


def _when(d, t: str | None, tz: str) -> tuple[str, bool]:
    m = re.search(r"(\d{1,2}):(\d{2})", t or "")
    hh, mm, tbd = (int(m.group(1)), int(m.group(2)), False) if m else (18, 0, True)
    dt = datetime(d[0], d[1], d[2], hh, mm, tzinfo=ZoneInfo(tz))
    return dt.astimezone(timezone.utc).isoformat(), tbd


def parse(s: str, tz: str) -> list[dict]:
    out = []
    # 1) cajas «Football box» (y variantes)
    for b in re.finditer(r"\{\{\s*football\s*box[^\n]*\n(.*?)\n\s*\}\}", s, re.S | re.I):
        f = {}
        for line in b.group(1).split("\n"):
            m = re.match(r"\s*\|\s*(\w+)\s*=\s*(.*)$", line)
            if m and m.group(1).lower() not in f:
                f[m.group(1).lower()] = m.group(2)
        d, h, a = _date(f.get("date")), _clean(f.get("team1")), _clean(f.get("team2"))
        if d and h and a:
            extra = " (aet)" if (f.get("aet") or "").strip() or (f.get("penaltyscore") or "").strip() else ""
            out.append((d, f.get("time"), h, a, (f.get("score") or "") + extra))
    # 2) plantillas «OneLegResult» con fila de fecha antes; 3) tablas con fecha en fila o en celda
    cur = None
    for line in re.split(r"\n", s):
        dd = _date(line) if (line.startswith("!") or "colspan" in line or line.startswith("|colspan")) else None
        if dd:
            cur = dd
            continue
        m = re.match(r"\{\{\s*OneLegResult\|(.*)\}\}\s*$", line.strip(), re.I)
        if m and cur:
            parts = re.split(r"\|(?![^\[]*\]\])", m.group(1))
            parts = [p for p in parts if p.strip() != ""]
            if len(parts) >= 3:
                h, sc, a = _clean(parts[0]), parts[1], _clean(parts[2])
                if h and a:
                    out.append((cur, None, h, a, sc))
    for tbl in re.finditer(r"\{\|(.*?)\n\|\}", s, re.S):
        cur = None
        for row in re.split(r"\n\|-[^\n]*", tbl.group(1)):
            if row.strip().startswith("!") and _date(row):
                cur = _date(row)
                continue
            cells = [c.strip() for c in re.split(r"\n\||\|\||^\|", row.strip()) if c.strip() and not c.strip().startswith("!")]
            cells = [re.sub(r"^\s*style=\"[^\"]*\"\s*\|", "", c) for c in cells]
            d = next((_date(c) for c in cells if _date(c) and "[[" not in c), None) or cur
            teams = [i for i, c in enumerate(cells) if "[[" in c and not _date(c)]
            if not d or len(teams) < 2:
                continue
            i, j = teams[0], teams[1]
            between = cells[i + 1:j]
            sc = next((c for c in between if SCORE_RE.match(c) or c.strip() in ("", "v", "–")), "")
            h, a = _clean(cells[i]), _clean(cells[j])
            if h and a:
                out.append((d, None, h, a, sc))
    seen, res = set(), []
    for d, t, h, a, sc in out:
        key = (d, h, a)
        if key in seen:
            continue
        seen.add(key)
        try:
            when, tbd = _when(d, t, tz)
        except ValueError:   # fecha imposible (31 de noviembre): alguien se equivocó al escribirla
            continue
        m = SCORE_RE.match(re.sub(r"'''?", "", sc or ""))
        et = bool(re.search(r"a\.?\s?e\.?\s?t|after extra time|penalt|\bpen\b|\(p\)", sc or "", re.I))
        res.append({**({"et": True} if et else {}), "id": f"{d[0]}{d[1]:02d}{d[2]:02d}|{h}|{a}", "date": when, "time_tbd": tbd, "home": h, "away": a,
                    "hg": int(m.group(1)) if m else None, "ag": int(m.group(2)) if m else None, "done": bool(m)})
    return res


def update(keys=None) -> dict[str, list[dict]]:
    """Lee (o reusa) las páginas de la temporada anterior y la actual de cada copa."""
    now = datetime.now(timezone.utc)
    out = {}
    for k in keys or CUPS:
        pais, nombre, title, tz, _ = CUPS[k]
        rows = []
        for s, y in seasons(now):
            f = DIR / f"{k}_{s}.json"
            c = read_json(f, {"fetched": "", "matches": []})
            if not all(isinstance(m, dict) and m.get("date") and "done" in m for m in c["matches"]):
                c = {"fetched": "", "matches": []}   # algo roto: se vuelve a leer la página
            ended = any(not m["done"] and timedelta(hours=PLAY_H) < now - datetime.fromisoformat(m["date"]) < timedelta(days=3)
                        for m in c.get("matches", []))
            old = c.get("fetched") and (now - datetime.fromisoformat(c["fetched"])) < timedelta(hours=0.7 if ended else REFRESH_H)
            # temporada anterior terminada: no se vuelve a pedir
            if not old and not (c.get("matches") and s == seasons(now)[0][0] and all(m["done"] for m in c["matches"])):
                had = c.get("matches", [])
                try:
                    w = _wikitext(title.format(s=s, y=y))
                except net.Down:   # sin apuntar la consulta: se repite en la próxima actualización
                    rows += had
                    continue
                got = parse(w, tz) if w else []
                if len(got) * 2 < len(had):   # página borrada, en blanco o a medio editar: vale lo que ya se sabía
                    print(f"Aviso Wikipedia {k} {s}: la página trae {len(got)} partidos y había {len(had)}; se conserva lo guardado")
                    got = had
                c = {"fetched": now.isoformat(), "matches": got}
                for m in c["matches"]:   # hay quien escribe el marcador durante el partido: no es el final
                    if m["done"] and datetime.fromisoformat(m["date"]) + timedelta(hours=PLAY_H) > now:
                        m.update(done=False, hg=None, ag=None)
                write_json(f, c)
            rows += c.get("matches", [])
        out[k] = rows
    return out


if __name__ == "__main__":
    for k, rows in update().items():
        up = [r for r in rows if not r["done"]]
        print(k, len(rows), "partidos,", sum(r["done"] for r in rows), "jugados; próximos:",
              [(r["date"][:16], r["home"], r["away"], "hora?" if r["time_tbd"] else "") for r in sorted(up, key=lambda r: r["date"])[:4]])
