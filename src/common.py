"""Utilidades compartidas: rutas, HTTP con reintentos y matemática de cuotas."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE_DATA = ROOT / "site" / "data"
CONFIG = ROOT / "config"

ECUADOR = timezone(timedelta(hours=-5))


def env(name: str) -> str | None:
    """Lee una clave de las variables de entorno (GitHub Secrets) o del archivo .env local."""
    import os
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


_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0 (pronosticos-estadisticos)"


def get(url: str, params: dict | None = None, tries: int = 4, timeout: int = 30) -> requests.Response:
    last = None
    for i in range(tries):
        try:
            r = _session.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code} {url}")
        except requests.RequestException as e:  # red caída, timeout
            last = e
        time.sleep(1.5 * (i + 1))
    raise last  # type: ignore[misc]


_OFF = re.compile("CANCEL|POSTPON|ABANDON|SUSPEND|FORFEIT")


def espn_ended(st: dict) -> bool:
    """Partido de ESPN jugado hasta el final. Uno cancelado o suspendido no vale aunque ESPN lo dé por cerrado."""
    return bool(st.get("completed")) and not _OFF.search(st.get("name") or "")


def now_ec() -> datetime:
    return datetime.now(ECUADOR)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=float), encoding="utf-8")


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
