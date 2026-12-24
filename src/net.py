"""Acceso a internet: todas las fuentes gratis pasan por aquí, con el mismo trato.

Ninguna puede frenar ni tumbar una actualización: esperas cortas, reintentos con pausa y un interruptor que deja de
insistir cuando una fuente no contesta. Además hay un tope de tiempo por fuente y otro para toda la actualización. Quien
llama recibe `Down` (o None, si la fuente dice que eso no existe) y sigue con lo que ya tenía guardado.
Se apunta cuándo respondió bien cada una por última vez (data/sources.json): lo usan la página, para avisar, y el
Historial, para no anular una apuesta solo porque su fuente estuvo caída.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from http.cookiejar import DefaultCookiePolicy
from urllib.parse import urlsplit

import requests

from common import DATA, intact, read_json, write_json

FILE = DATA / "sources.json"
# fuente -> (dominio, segundos como mucho por actualización, fallos seguidos antes de hacer una pausa)
SOURCES = {
    "ESPN": ("site.api.espn.com", 420, 6), "football-data": ("football-data.co.uk", 150, 3),
    "TheSportsDB": ("thesportsdb.com", 200, 3), "Wikipedia": ("wikipedia.org", 60, 3),
    "The Odds API": ("api.the-odds-api.com", 60, 3), "API-Football": ("api-sports.io", 45, 2),
    "NHL": ("api-web.nhle.com", 45, 2), "MLB": ("statsapi.mlb.com", 45, 2), "nflverse": ("raw.githubusercontent.com", 45, 2),
}
TOTAL = 14 * 60        # segundos para toda la red de una actualización (lo normal es 1 minuto; el trabajo se corta a los 20)
TIMEOUT = (6, 20)      # segundos para conectar y para recibir
PAUSES = (5, 15, 30)   # pausas antes de volver a probar una fuente que falla; si tampoco, se da por caída en esta actualización
_start = time.monotonic()
_local = threading.local()


class Down(requests.RequestException):
    """La fuente no responde o se acabó su tiempo: se sigue con lo guardado."""


class Source:
    def __init__(self, name: str, budget: float, limit: int):
        self.name, self.budget, self.limit = name, budget, limit
        self.cond = threading.Condition()
        self.ok = self.bad = self.none = self.streak = self.active = 0
        self.busy = self.since = 0.0
        self.state, self.why, self.prober = "ok", None, None   # ok, pausa (un hilo está probando) o caida

    def spent(self) -> float:
        return self.busy + (time.monotonic() - self.since if self.active else 0)

    def enter(self) -> None:
        with self.cond:
            while self.state == "pausa" and self.prober != threading.get_ident():
                self.cond.wait()
            if self.state != "caida" and self.spent() > self.budget:
                self.state, self.why = "caida", "demasiado lenta"
                self.cond.notify_all()
            if self.state == "caida":
                raise Down(f"{self.name}: {self.why}")
            if time.monotonic() - _start > TOTAL:
                raise Down(f"{self.name}: se acabó el tiempo de la actualización")
            if not self.active:
                self.since = time.monotonic()
            self.active += 1

    def leave(self) -> None:
        with self.cond:
            self.active -= 1
            if not self.active:
                self.busy += time.monotonic() - self.since

    def good(self, found: bool) -> None:
        with self.cond:
            self.ok += found
            self.none += not found
            self.streak = 0

    def fail(self, why: str) -> bool:
        """Apunta un fallo. Devuelve True al único hilo que tiene que hacer la pausa y volver a probar."""
        with self.cond:
            self.bad += 1
            self.streak += 1
            self.why = why
            if self.state != "ok" or self.streak < self.limit:
                return False
            self.state, self.prober = "pausa", threading.get_ident()
            return True

    def wait(self, seconds: float) -> None:
        self.busy += seconds
        time.sleep(seconds)

    def resume(self, alive: bool) -> None:
        with self.cond:
            self.state, self.prober = "ok" if alive else "caida", None
            self.cond.notify_all()


_sources = {n: Source(n, b, k) for n, (_, b, k) in SOURCES.items()}


def source(url: str) -> Source:
    host = urlsplit(url).hostname or ""
    for n, (dom, _, _) in SOURCES.items():
        if host == dom or host.endswith("." + dom):
            return _sources[n]
    return _sources.setdefault(host, Source(host, 60, 3))


def _session() -> requests.Session:
    """Una conexión por hilo, sin guardar cookies."""
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    return _local.s


def _once(s: Source, url: str, params, headers, read, timeout):
    """(respuesta ya leída, None) o (None, motivo). «Ya leída»: una página de aviso en HTML o un JSON a medias no valen."""
    s.enter()
    try:
        r = _session().get(url, params=params, headers=headers, timeout=timeout)
        if r.status_code in (400, 404):
            return (r, None), None
        if r.status_code == 401:
            return None, ("clave rechazada o cuota agotada", -1)
        if r.status_code != 200:
            wait = r.headers.get("Retry-After")
            return None, (f"HTTP {r.status_code}", min(float(wait), 60) if wait and wait.isdigit() else 0)
        return (r, read(r)), None
    except requests.RequestException as e:
        return None, (type(e).__name__, 0)
    except (ValueError, TypeError) as e:
        return None, (f"respuesta ilegible ({e})"[:80], 0)
    finally:
        s.leave()


def _json(r: requests.Response, kind=dict):
    j = json.loads(r.content)
    if not isinstance(j, kind):
        raise ValueError("no es lo esperado")
    return j


def as_list(r: requests.Response) -> list:
    return _json(r, list)


def _text(r: requests.Response) -> str:
    t = r.content.decode("utf-8-sig", errors="replace")
    if not t.strip() or t.lstrip()[0] == "<":
        raise ValueError("vacía o una página web")
    return t


def fetch(url: str, params: dict | None = None, headers: dict | None = None, read=_json, tries: int = 3, timeout=TIMEOUT, full: bool = False):
    """Lo que contesta la fuente, ya leído; None si dice que eso no existe (400 o 404). Si no hay manera, `Down`.
    `full`: (contenido o None, respuesta), para quien necesita las cabeceras."""
    s, why = source(url), ("", 0)
    for i in range(tries):
        got, why = _once(s, url, params, headers, read, timeout)
        if got is None and why[1] < 0:       # insistir no lo arregla: no se le pregunta más en esta actualización
            s.fail(why[0])
            s.resume(False)
            raise Down(f"{s.name}: {why[0]}")
        if got is None and s.fail(why[0]):   # demasiados fallos seguidos: pausa para todos y este hilo vuelve a probar
            try:
                for p in PAUSES:
                    s.wait(max(p, why[1]))
                    got, why = _once(s, url, params, headers, read, timeout)
                    if got is not None:
                        break
                    s.bad, s.why = s.bad + 1, why[0]
            finally:                         # también si se acabó el tiempo mientras probaba: nadie se queda esperando
                s.resume(got is not None)
            if got is None:
                raise Down(f"{s.name}: {s.why}")
        if got is not None:
            r, body = got
            s.good(r.status_code == 200)
            return (body, r) if full else body
        if i < tries - 1:
            time.sleep(max(1.5 * (i + 1), why[1]))
    raise Down(f"{s.name}: {why[0]}")


def text(url: str, params: dict | None = None, **k) -> str | None:
    return fetch(url, params, read=_text, **k)


def try_fetch(url: str, params: dict | None = None, **k):
    """Como `fetch`, pero None también si la fuente falla: para lo que no es imprescindible."""
    try:
        return fetch(url, params, **k)
    except Down:
        return None


def size(url: str) -> int:
    """Lo que pesa un archivo, sin descargarlo; 0 si no existe. Va aparte de las fuentes: las fotos están en otros servidores, y
    que uno falle no quiere decir que falle la fuente."""
    try:
        r = _session().head(url, timeout=(4, 8))
    except requests.RequestException as e:
        raise Down(f"{urlsplit(url).hostname}: {type(e).__name__}")
    if r.status_code not in (200, 404):
        raise Down(f"{urlsplit(url).hostname}: HTTP {r.status_code}")
    return int(r.headers.get("Content-Length") or 1) if r.status_code == 200 else 0


# ---------- estado de cada fuente ----------
def odd(name: str, why: str) -> None:
    """Contestó, pero con algo que no es lo que publica siempre: cuenta como fallo sin dejar de preguntarle."""
    s = _sources[name]
    with s.cond:
        s.ok, s.bad, s.why = s.ok - 1, s.bad + 1, why


def healthy(name: str) -> bool:
    """La fuente contestó en esta actualización y no se quedó por el camino."""
    s = _sources[name]
    return s.ok > 0 and s.state != "caida" and s.ok >= s.bad


def last_ok(name: str) -> datetime | None:
    """Última vez que respondió bien, contando esta actualización."""
    if healthy(name):
        return datetime.now(timezone.utc)
    t = intact(read_json(FILE, {})).get(name, {}).get("ok")
    try:
        return datetime.fromisoformat(t) if t else None
    except (TypeError, ValueError):
        return None


def report() -> dict:
    """Guarda y devuelve {fuente: {ok: última respuesta buena, since: desde cuándo falla, why: motivo}}."""
    now, out = datetime.now(timezone.utc).isoformat(timespec="minutes"), intact(read_json(FILE, {}))
    for n, s in list(_sources.items()):
        if not s.ok + s.bad + s.none:
            continue   # en esta actualización no hizo falta preguntarle
        e = out.setdefault(n, {})
        if healthy(n):
            out[n] = {"ok": now}
        else:
            e.setdefault("since", now)
            e["why"] = s.why or "sin datos (404)"
        print(f"Fuente {n}: {s.ok} respuestas buenas, {s.bad} fallos, {s.busy:.0f} s" + ("" if healthy(n) else f" — NO DISPONIBLE ({s.why})"))
    write_json(FILE, out)
    return out
