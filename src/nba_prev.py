"""Temporada NBA anterior (2025-26) solo para el backtest contra el mercado: resultados y primera mitad desde el
scoreboard de ESPN (data/nba/games_prev.csv) y cuotas de cierre de DraftKings en data/nba_hist. El modelo en vivo
no la usa (su vida media de 35 días la haría pesar casi cero)."""
from __future__ import annotations

import csv
from datetime import date, timedelta

import requests

import espn_hist as H
import store
from common import DATA

OUT = DATA / "nba" / "games_prev.csv"
START, END = date(2025, 10, 21), date(2026, 6, 25)


def run():
    rows = []
    d = START
    s = requests.Session()
    while d <= END:
        j = s.get(f"{H.BASE}/basketball/nba/scoreboard", params={"dates": d.strftime("%Y%m%d")}, timeout=30).json()
        for e in j.get("events", []):
            if (e.get("season") or {}).get("type") not in (2, 3) or not e["status"]["type"].get("completed"):
                continue
            t = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
            ls = {k: [x.get("value") or 0 for x in v.get("linescores", [])] for k, v in t.items()}
            rows.append({"event_id": e["id"], "date": d.isoformat(), "home": t["home"]["team"]["abbreviation"],
                         "away": t["away"]["team"]["abbreviation"], "home_pts": float(t["home"]["score"]),
                         "away_pts": float(t["away"]["score"]),
                         "home_h1": sum(ls["home"][:2]) if len(ls["home"]) >= 2 else "",
                         "away_h1": sum(ls["away"][:2]) if len(ls["away"]) >= 2 else ""})
        d += timedelta(days=1)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"Temporada anterior: {len(rows)} partidos")
    # cuotas de cierre
    hist, fetched = store.load(DATA / "nba_hist")
    todo = [r for r in rows if r["event_id"] not in hist]
    from concurrent.futures import ThreadPoolExecutor

    def one(r):
        for _ in range(3):
            try:
                x = requests.get(f"{H.BASE}/basketball/nba/summary", params={"event": r["event_id"]}, timeout=30)
                if x.status_code == 200:
                    return r, x.json()
            except requests.RequestException:
                pass
        return r, None
    with ThreadPoolExecutor(8) as ex:
        for r, j in ex.map(one, todo):
            if j:
                hist[r["event_id"]] = {"date": r["date"], "home": r["home"], "away": r["away"], "hs": r["home_pts"],
                                       "as": r["away_pts"], **H._odds(j)}
    store.save(DATA / "nba_hist", hist, fetched)
    print(f"Con cuotas de cierre: {sum(1 for h in hist.values() if h.get('ml_h'))} de {len(hist)}")


if __name__ == "__main__":
    run()
