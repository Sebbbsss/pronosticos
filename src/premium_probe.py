"""Revisa qué ligas cubre cada API de prueba gastando el mínimo de consultas (~4 en total).

Guarda las respuestas crudas en data/premium/ (fuera de git: los datos de pago no se republican).
"""
from __future__ import annotations

import json
import sys

import requests

from common import DATA, env

OUT = DATA / "premium"
WANT = ["Ecuador", "LigaPro", "Libertadores", "Sudamericana", "Argentin", "Brasil", "Brazil", "Liga MX", "Mexico",
        "MLS", "Champions", "Premier League", "LaLiga", "Serie A", "Bundesliga", "Ligue 1", "Colombia", "Chile",
        "Peru", "Uruguay", "Paraguay", "Bolivia", "Venezuela", "Saudi", "Turk", "Portugal", "Eredivisie"]


def call(url: str, key: str, params: dict | None = None) -> dict:
    r = requests.get(url, headers={"Authorization": f"Bearer {key}"}, params=params, timeout=60)
    quota = {k: v for k, v in r.headers.items() if "limit" in k.lower() or "quota" in k.lower()}
    print(f"  {r.status_code} {r.url}\n  cuota: {quota}")
    r.raise_for_status()
    return r.json()


def save(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def thestats() -> None:
    key = env("THESTATSAPI_KEY")
    if not key:
        print("TheStatsAPI: falta THESTATSAPI_KEY en .env"); return
    print("TheStatsAPI")
    rows, page = [], 1
    while True:
        j = call("https://api.thestatsapi.com/api/coverage/leagues", key, {"per_page": 200, "page": page})
        rows += j.get("data", [])
        if page >= (j.get("meta") or {}).get("total_pages", 1):
            break
        page += 1
    save("thestats_coverage.json", rows)
    print(f"  {len(rows)} competiciones")
    for r in rows:
        txt = json.dumps(r, ensure_ascii=False)
        if any(w.lower() in txt.lower() for w in WANT):
            print("   ·", txt[:220])


def datasports() -> None:
    key = env("DATASPORTSAPI_KEY")
    if not key:
        print("DataSportsAPI: falta DATASPORTSAPI_KEY en .env"); return
    print("DataSportsAPI")
    j = call("https://api.datasportsapi.com/v2/coverage", key, {"sport": "football"})
    save("datasports_coverage.json", j)
    txt = json.dumps(j, ensure_ascii=False)
    print(f"  {len(txt)} bytes")
    for w in WANT:
        i = txt.lower().find(w.lower())
        if i >= 0:
            print(f"   · {w}: …{txt[max(0, i - 80): i + 120]}…")


if __name__ == "__main__":
    which = sys.argv[1:] or ["thestats", "datasports"]
    if "thestats" in which:
        thestats()
    if "datasports" in which:
        datasports()
