"""Cliente de TheStatsAPI con caché en disco: cada URL se paga una sola vez.

Respuestas crudas en data/premium/cache/ (fuera de git).
"""
from __future__ import annotations

import hashlib
import json
import time

import requests

from common import DATA, env

BASE = "https://api.thestatsapi.com/api"
CACHE = DATA / "premium" / "cache"
remaining = None


def get(path: str, params: dict | None = None, refresh: bool = False) -> dict | None:
    global remaining
    params = {k: v for k, v in (params or {}).items() if v is not None}
    key = path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    f = CACHE / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".json")
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    for attempt in range(4):
        r = requests.get(BASE + path, params=params, timeout=60,
                         headers={"Authorization": f"Bearer {env('THESTATSAPI_KEY')}"})
        q = r.headers.get("x-monthly-quota-remaining")
        if q is not None:
            remaining = int(q)
        if r.status_code == 429 and "RATE" in r.text:
            time.sleep(int(r.headers.get("retry-after", 10)))
            continue
        break
    if r.status_code in (404, 409):
        out = {"_status": r.status_code, "_error": r.json().get("error") if r.text else None}
    elif r.status_code != 200:
        raise RuntimeError(f"{r.status_code} {key}: {r.text[:300]}")
    else:
        out = r.json()
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"_key": key, **out}, ensure_ascii=False), encoding="utf-8")
    return out


def matches(competition_id: str, season_id: str, status: str = "finished") -> list[dict]:
    out, page = [], 1
    while True:
        j = get("/football/matches", {"competition_id": competition_id, "season_id": season_id, "status": status,
                                      "per_page": 100, "page": page, "sort": "utc_date"})
        out += j.get("data", [])
        if page >= (j.get("meta") or {}).get("total_pages", 1):
            return out
        page += 1
