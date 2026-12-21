"""Convierte la caché cruda de TheStatsAPI en tasas derivadas (estas sí se publican en el repo).

data/derived/player_rates.json : por liga y equipo, tiros y tiros al arco por 90 de cada jugador, minutos recientes
data/derived/team_rates.json   : por liga, medias de liga y factores por equipo (local/visita) de córners,
                                 tarjetas, tiros, tiros al arco, faltas y xG
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np

from common import DATA, write_json
from thestats import CACHE

OUT = DATA / "derived"
HALF_LIFE_DAYS = 120
STATS = {"corners": "corner_kicks", "yellow": "yellow_cards", "red": "red_cards", "shots": "total_shots",
         "sot": "shots_on_target", "fouls": "fouls", "xg": "expected_goals"}


def load_cache():
    matches, stats, players = {}, {}, {}
    comp_name = {}
    for f in CACHE.glob("*.json"):
        j = json.loads(f.read_text(encoding="utf-8"))
        key = j.get("_key", "")
        if key.startswith("/football/matches?"):
            for m in j.get("data", []):
                matches[m["id"]] = m
        elif key.endswith("/player-stats?") and "data" in j:
            players[key.split("/")[3]] = j["data"]
        elif key.endswith("/stats?") and "/matches/" in key and "data" in j:
            stats[key.split("/")[3]] = j["data"]
    cov = DATA / "premium" / "thestats_coverage.json"
    if cov.exists():
        comp_name = {c["id"]: f'{c["country"]} · {c["name"]}' for c in json.loads(cov.read_text(encoding="utf-8"))}
    return matches, stats, players, comp_name


def _w(date: str, now: datetime) -> float:
    d = (now - datetime.fromisoformat(date.replace("Z", "+00:00"))).days
    return 0.5 ** (max(d, 0) / HALF_LIFE_DAYS)


def build_teams(matches, stats, comp_name, now):
    by_comp = defaultdict(list)
    for mid, s in stats.items():
        m = matches.get(mid)
        ov = (s or {}).get("overview") or {}
        if not m or not ov:
            continue
        row = {"date": m["utc_date"], "home": m["home_team"]["name"], "away": m["away_team"]["name"]}
        for k, field in STATS.items():
            v = ((ov.get(field) or {}).get("all") or {})
            row[f"h_{k}"], row[f"a_{k}"] = v.get("home"), v.get("away")
        by_comp[m["competition_id"]].append(row)
    out = {}
    for comp, rows in by_comp.items():
        res = {"name": comp_name.get(comp, comp), "matches": len(rows), "stats": {}}
        for k in STATS:
            rr = [r for r in rows if r[f"h_{k}"] is not None and r[f"a_{k}"] is not None]
            if len(rr) < 20:
                continue
            w = np.array([_w(r["date"], now) for r in rr])
            h = np.array([r[f"h_{k}"] for r in rr], float)
            a = np.array([r[f"a_{k}"] for r in rr], float)
            Lh, La = np.average(h, weights=w), np.average(a, weights=w)
            teams = {}
            for t in {r["home"] for r in rr} | {r["away"] for r in rr}:
                mh = np.array([r["home"] == t for r in rr]); ma = np.array([r["away"] == t for r in rr])
                def rel(mask, vals, base):
                    n = int(mask.sum())
                    if not n or base <= 0:
                        return 1.0
                    return round(float(1 + (np.average(vals[mask], weights=w[mask]) / base - 1) * n / (n + 5)), 3)
                teams[t] = {"for_h": rel(mh, h, Lh), "ag_h": rel(mh, a, La), "for_a": rel(ma, a, La),
                            "ag_a": rel(ma, h, Lh), "n_h": int(mh.sum()), "n_a": int(ma.sum())}
            res["stats"][k] = {"Lh": round(float(Lh), 3), "La": round(float(La), 3),
                               "disp_h": round(float(np.clip(h.var() / max(Lh, .1), 1, 5)), 3),
                               "disp_a": round(float(np.clip(a.var() / max(La, .1), 1, 5)), 3), "teams": teams}
        out[comp] = res
    return out


def build_players(matches, players, comp_name, now):
    acc = defaultdict(lambda: defaultdict(list))  # comp -> player_id -> apariciones
    team_names = {}
    for mid, rows in players.items():
        m = matches.get(mid)
        if not m:
            continue
        for t in ("home_team", "away_team"):
            team_names[m[t]["id"]] = m[t]["name"]
        for p in rows:
            mins = p.get("minutes_played") or 0
            if not p.get("played") or mins <= 0:
                continue
            sh = p.get("shooting") or {}
            acc[m["competition_id"]][p["player_id"]].append({
                "date": m["utc_date"], "team": team_names.get(p.get("team_id"), p.get("team_id")), "name": p["player_name"],
                "pos": p.get("position"), "min": mins, "started": bool(p.get("started")),
                "shots": sh.get("total_shots") or 0, "sot": sh.get("shots_on_target") or 0, "xg": sh.get("expected_goals"),
            })
    out = {}
    for comp, plist in acc.items():
        teams = defaultdict(list)
        for pid, apps in plist.items():
            apps.sort(key=lambda x: x["date"])
            last = apps[-1]
            w = np.array([_w(a["date"], now) for a in apps])
            mins = np.array([a["min"] for a in apps], float)
            tot_min = float((mins * w).sum())
            if tot_min < 90:
                continue
            per90 = lambda k: float((np.array([a[k] for a in apps], float) * w).sum() / tot_min * 90)  # noqa: E731
            recent = apps[-5:]
            teams[last["team"]].append({
                "id": pid, "name": last["name"], "pos": last["pos"], "games": len(apps),
                "starts": sum(a["started"] for a in apps),
                "min_recent": round(float(np.mean([a["min"] for a in recent])), 1),
                "shots90": round(per90("shots"), 3), "sot90": round(per90("sot"), 3),
                "l5_shots": [a["shots"] for a in recent], "l5_sot": [a["sot"] for a in recent],
                "last_date": last["date"][:10],
            })
        out[comp] = {"name": comp_name.get(comp, comp),
                     "teams": {t: sorted(v, key=lambda x: -x["shots90"]) for t, v in teams.items()}}
    return out


def main():
    now = datetime.now(timezone.utc)
    matches, stats, players, comp_name = load_cache()
    print(f"caché: {len(matches)} partidos, {len(stats)} con estadísticas, {len(players)} con jugadores")
    teams = build_teams(matches, stats, comp_name, now)
    pl = build_players(matches, players, comp_name, now)
    write_json(OUT / "team_rates.json", {"built": now.isoformat(timespec="minutes"), "source": "TheStatsAPI", "competitions": teams})
    write_json(OUT / "player_rates.json", {"built": now.isoformat(timespec="minutes"), "source": "TheStatsAPI", "competitions": pl})
    for c, v in teams.items():
        print(f"  equipos  {v['name']}: {v['matches']} partidos, stats {list(v['stats'])}")
    for c, v in pl.items():
        print(f"  jugadores {v['name']}: {len(v['teams'])} equipos, {sum(len(x) for x in v['teams'].values())} jugadores")


if __name__ == "__main__":
    main()
