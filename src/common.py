"""Utilidades compartidas: rutas, archivos, fechas y matemática de cuotas (internet, en net.py)."""
from __future__ import annotations

import json
import math
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE_DATA = ROOT / "site" / "data"
CONFIG = ROOT / "config"

ECUADOR = timezone(timedelta(hours=-5))


def env(name: str) -> str | None:
    """Lee una clave de las variables de entorno (GitHub Secrets) o del archivo .env local."""
    if os.environ.get(name):
        return os.environ[name]
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name and v.strip():
                return v.strip().strip('"').strip("'")
    return None


SECRETS = ("ODDS_API_KEY", "API_FOOTBALL_KEY", "THESTATSAPI_KEY", "DATASPORTSAPI_KEY", "GH_TOKEN", "GITHUB_TOKEN")


def redact(text: str) -> str:
    """Quita cualquier clave de un texto: los errores de red llevan la dirección completa, con la clave dentro, y lo que
    se escribe en site/data es público."""
    for v in filter(None, map(env, SECRETS)):
        text = text.replace(v, "***")
    return re.sub(r"(?i)((?:api_?-?key|token|secret|password|authorization)[\"']?\s*[=:]\s*[\"']?(?:Bearer )?)[^\s&\"')]+", r"\1***", text)


def failure(label: str, errors: list) -> None:
    """Apunta un fallo: el detalle solo en el registro de la actualización; en la página, una línea sin direcciones."""
    import sys
    import traceback
    e = sys.exc_info()[1]
    print(redact(f"{label}: {traceback.format_exc(limit=3)}"))
    errors.append(f"{label}: {type(e).__name__}")


_OFF = re.compile("CANCEL|POSTPON|ABANDON|SUSPEND|FORFEIT")


def espn_ended(st: dict) -> bool:
    """Partido de ESPN jugado hasta el final. Uno cancelado o suspendido no vale aunque ESPN lo dé por cerrado."""
    return bool(st.get("completed")) and not _OFF.search(st.get("name") or "")


def now_ec() -> datetime:
    return datetime.now(ECUADOR)


def read_json(path: Path, default=None):
    """Lee un JSON guardado. Uno dañado no puede parar la página: se avisa y se sigue con `default` (la próxima descarga lo
    rehace). Si `default` es un diccionario también dice la forma que tiene que tener: lo que no encaje se descarta, porque
    si no fallaría en todas las actualizaciones. Lo que no se puede volver a descargar, como el Historial, no se lee con esto."""
    try:
        j = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        print(f"Aviso: {path.name} está dañado ({type(e).__name__}); se empieza de nuevo")
        return default
    if not isinstance(default, dict):
        return j
    bad = [k for k, v in default.items() if k in j and not isinstance(j[k], type(v))] if isinstance(j, dict) else ["todo"]
    if bad:
        print(f"Aviso: {path.name} no tiene la forma esperada ({', '.join(bad)}); se empieza de nuevo")
    return {**default, **{k: v for k, v in j.items() if k not in bad}} if isinstance(j, dict) else default


def intact(rows: dict, *need: str) -> dict:
    """Solo los registros enteros de unos datos guardados: diccionarios que traen todos los campos de `need`."""
    return {k: r for k, r in rows.items() if isinstance(r, dict) and all(r.get(n) for n in need)}


def read_own(path: Path) -> dict:
    """Datos propios, que no se pueden volver a descargar (Historial, seguimiento, valor de cierre). Si el archivo está dañado
    se usa la copia de la actualización anterior; si tampoco vale, error: empezar uno vacío y guardarlo encima lo borraría todo
    (el bueno sigue en las versiones anteriores del repositorio)."""
    bad = False
    for p in (path, path.with_suffix(".bak")):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            j = None
        if isinstance(j, dict):
            if bad:
                print(f"Aviso: {path.name} está dañado; se usa la copia de la actualización anterior")
            return j
        bad = True
    if bad:
        raise ValueError(f"{path.name} está dañado y no hay una copia buena")
    return {}


def write_own(path: Path, obj: dict, indent: int | None = None) -> None:
    """Guarda datos propios y deja al lado lo que había, si estaba bien (es el mismo contenido: en el repositorio no ocupa más)."""
    try:
        old = path.read_bytes().decode("utf-8")
        if isinstance(json.loads(old), dict):
            write_text(path.with_suffix(".bak"), old)
    except (OSError, ValueError):
        pass
    write_json(path, obj, indent)


def _finite(x):
    """Un NaN o infinito no es JSON válido y dejaría la página sin leer el archivo entero: pasa a ser «sin dato»."""
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    if isinstance(x, str) or x is None or isinstance(x, (bool, int)):
        return x
    x = float(x)
    return x if math.isfinite(x) else None


def write_text(path: Path, text: str) -> None:
    """Escribe entero o no escribe: si la actualización se corta a mitad, queda el archivo anterior."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    for i in range(5):   # en Windows otro programa puede tenerlo abierto un instante
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if i == 4:
                raise
            time.sleep(1 + i)


def write_json(path: Path, obj, indent: int | None = None) -> None:
    kw = {"ensure_ascii": False, "separators": (",", ":") if indent is None else (",", ": "), "indent": indent}
    try:
        text = json.dumps(obj, default=float, allow_nan=False, **kw)
    except ValueError:
        text = json.dumps(_finite(obj), allow_nan=False, **kw)
    write_text(path, text)


BAD = (KeyError, TypeError, ValueError, AttributeError, IndexError)   # lo que lanza un registro mal formado
skipped: Counter = Counter()


def safe(fn, *args):
    """Un registro mal formado se salta y se cuenta; no puede llevarse por delante a los demás."""
    try:
        return fn(*args)
    except BAD as e:
        skipped[f"{fn.__module__}.{fn.__name__.strip('_')}: {type(e).__name__}"] += 1
        return None


def when(s) -> datetime:
    """Fecha con hora de cualquier fuente; siempre con zona horaria. Lanza ValueError si no es una fecha."""
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------- cuotas ----------
def american_to_decimal(a) -> float | None:
    try:
        a = float(a)
    except (TypeError, ValueError):
        return None
    if a == 0:
        return None
    return round(1 + (a / 100 if a > 0 else 100 / -a), 3)


def devig(odds: list[float | None]) -> list[float | None]:
    """Probabilidades sin margen (método proporcional)."""
    if not odds or any(o is None or o <= 1 for o in odds):
        return [None] * len(odds)
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv]


# Corrección del sesgo favorito-sorpresa al quitar el margen del 1X2 de fútbol (backtest 16.6k partidos de
# Pinnacle, entrenado en el 70% antiguo: log-loss 0.9859 -> 0.9845 al cierre, 0.9900 -> 0.9883 en apertura).
# p_i ∝ p_prop_i ** A · exp(C si es empate). En EE. UU. (DraftKings, 2 resultados) NO mejora: no se aplica.
DEVIG_1X2_A, DEVIG_1X2_C = 1.10, 0.06


def devig_1x2(odds: list[float | None]) -> list[float | None]:
    import math
    p = devig(odds)
    if p[0] is None:
        return p
    z = [p[0] ** DEVIG_1X2_A, p[1] ** DEVIG_1X2_A * math.exp(DEVIG_1X2_C), p[2] ** DEVIG_1X2_A]
    s = sum(z)
    return [x / s for x in z]


def ev(prob: float | None, odds: float | None) -> float | None:
    """Valor esperado por unidad apostada."""
    if prob is None or odds is None or odds <= 1:
        return None
    return prob * odds - 1


def fair_odds(prob: float) -> float | None:
    return round(1 / prob, 2) if prob and prob > 0 else None


def r3(x):
    return None if x is None else round(float(x), 3)
