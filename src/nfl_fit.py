"""Vuelve a medir los números de nfl_lines.py. La página no lo usa: se lanza a mano al acabar una temporada.

Con nflverse (qué hizo cada jugador y quién pisó el campo, desde 2012) rehace la lista que la página habría sacado antes de
cada partido, busca los números que mejor explican lo que pasó después y los comprueba en las temporadas que no vio. Quien
jugó sin tocar el balón cuenta como 0, que es como paga la casa: sin ellos, las líneas salen optimistas.
Escribe las tablas SK y QB, y lo que dice cada línea junto a lo que cumple. Tarda unos dos minutos.
"""
from __future__ import annotations

import csv
import gzip
import io
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date

import numpy as np
from scipy.optimize import minimize
from scipy.special import betainc, expit, gammaln

import net
import nfl_lines
import props
import quarterbacks
from respaldo import NFL

FIRST = 2012   # la primera temporada con las jugadas de cada uno; se mide desde la siguiente
WHERE = "https://github.com/nflverse/nflverse-data/releases/download/"
TEAM = {**NFL, "OAK": "LV", "SD": "LAC", "STL": "LAR"}   # los que se mudaron: el calendario conserva el nombre viejo
COLS = {"attempts": "pass_att", "completions": "cmp", "passing_yards": "pass_yds", "passing_tds": "pass_td", "carries": "rush_att",
        "rushing_yards": "rush_yds", "rushing_tds": "rush_td", "targets": "tgt", "receptions": "rec", "receiving_yards": "rec_yds",
        "receiving_tds": "rec_td"}


def _csv(path: str) -> list[dict]:
    read = lambda r: gzip.decompress(r.content) if path.endswith(".gz") else r.content   # noqa: E731
    return list(csv.DictReader(io.StringIO(net.fetch(WHERE + path, read=read, timeout=(10, 90)).decode("utf-8"))))


def _season(s: int) -> tuple[dict, dict]:
    """({partido: [jugadores, como en la ficha de ESPN]}, {partido: jugadores que pisaron el campo en ataque})."""
    box, field = defaultdict(list), defaultdict(set)
    for r in _csv(f"stats_player/stats_player_week_{s}.csv.gz"):
        v = {k: float(r[c]) if r[c] not in ("", "NA") else 0.0 for c, k in COLS.items()}
        if not any(v[k] for k in ("pass_att", "rush_att", "tgt", "rec")):
            continue
        v |= {"rr_yds": v["rush_yds"] + v["rec_yds"], "td": v["rush_td"] + v["rec_td"]}
        box[r["game_id"]].append([r["player_id"], r["player_display_name"], TEAM.get(r["team"], r["team"]),
                                  "QB" if v["pass_att"] and r["position"] == "QB" else "SK", v])
    for r in _csv(f"snap_counts/snap_counts_{s}.csv"):
        if float(r["offense_snaps"] or 0) > 0:
            field[r["game_id"]].add(r["pfr_player_id"])
    return box, field


def sample(seasons, games, box, field) -> list:
    """Una fila por jugador que habría salido en la página y que después jugó."""
    out, stats = [], sorted({*nfl_lines.SK, *nfl_lines.QB})
    for s in seasons:
        B = {i: {"date": f"{g['gameday']}T18:00Z", "home": g["home"], "away": g["away"], "p": box[i]}
             for i, g in games.items() if i in box and int(g["season"]) in (s - 1, s)}
        weeks, order = defaultdict(list), sorted(B, key=lambda i: B[i]["date"])
        for i in B:
            if int(games[i]["season"]) == s:
                weeks[int(games[i]["week"])].append(i)
        for ids in weeks.values():
            cut = min(B[i]["date"] for i in ids)
            hist, factor, lg = props.build("nfl", B, cut)
            season, prev = quarterbacks.season(B, date.fromisoformat(cut[:10])), {}
            for i in order:
                if B[i]["date"] < cut:
                    prev[B[i]["home"]] = prev[B[i]["away"]] = B[i]
            for i in ids:
                now, g = {x[0]: x for x in B[i]["p"]}, games[i]
                for t, opp, qb in ((g["home"], g["away"], g["home_qb_id"]), (g["away"], g["home"], g["away_qb_id"])):
                    b = prev.get(t)
                    fresh = b and (date.fromisoformat(g["gameday"]) - date.fromisoformat(b["date"][:10])) <= props.STALE
                    who = {x[0] for x in b["p"] if x[2] == t and not hist[x[0]]["qb"]} if fresh else set()
                    who |= {qb} if hist.get(qb, {}).get("qb") else set()
                    for pid in who:
                        h = hist[pid]
                        if pid not in field[i] or len(h["rows"]) < 3 or (pid in now and now[pid][2] != t):
                            continue
                        want, touch, sway = h["use"] = h.get("use") or nfl_lines.use(h["rows"], h["qb"])
                        keep, did = quarterbacks.lost(season.get(t), qb), now[pid][4] if pid in now else {}
                        out += [(st, h["qb"], s, want[st], touch.get(st, 1), sway.get(st, 1), lg["_mean_" + st], factor.get((opp, st), 1.0), len(h["rows"]),
                                 1 if h["qb"] else 1 - quarterbacks.MATES.get(st, 0) * keep, max(0, did.get(st, 0)))
                                for st in stats if st in (nfl_lines.QB if h["qb"] else nfl_lines.SK) and want[st] >= props.MIN_MEAN[st] * 0.8]
    return out


def _tail(k, m, d):
    """P(más de k) de la binomial negativa."""
    d = np.maximum(d, 1.0001)
    return betainc(k + 1.0, m / (d - 1), 1 - 1 / d)


def fit(job) -> tuple[str, bool, str, str]:
    st, qb, rows = job
    s, want, touch, sway, level, fac, n, keep, y = np.array([r[2:] for r in rows]).T
    want, touch = np.maximum(want, 0.01), np.maximum(touch, 0.1)
    half, flat, yds = qb and st in nfl_lines.HALF, st in ("td", "pass_td"), st.endswith("yds") and not qb
    pas = st in ("pass_yds", "cmp", "pass_att", "pass_td")
    U, V = (float(np.exp(np.log(x).mean())) for x in (touch, want / touch))   # para centrar: al final se deshace
    A = np.column_stack([np.ones(len(y)), np.log(want / level), np.log(fac), 1 / n])
    Z = np.column_stack([np.ones(len(y)), np.log(touch / U) * (not pas), 1 / n, np.log(sway) * (not qb)])
    per, sw = np.log(want / touch / V) * yds, np.log(sway) * (not qb)

    def curve(x, t):
        rel = np.exp(A[t] @ x[:4]) * keep[t]
        z = np.minimum(expit(Z[t] @ x[4:8]), 0.8)
        d = 0 * rel if flat else np.exp(x[8] + x[9] * np.log(rel) + x[10] * per[t] + x[11] * sw[t])
        return level[t] * rel / (1 - z / 2 if half else 1 - z), 1.0001 + d, z

    def loss(x, t):
        m, d, z = curve(x, t)
        r, v = m / (d - 1), y[t]
        p = np.exp(gammaln(v + r) - gammaln(r) - gammaln(v + 1) - r * np.log(d) + v * np.log1p(-1 / d))
        p = (1 - z) * p + z * ((v <= m) / (np.floor(m) + 1) if half else v == 0)
        return -np.log(p).mean() + (soft * (x - x0) ** 2).sum()

    def over(k, m, d, z):
        return (1 - z) * _tail(k, m, d) + (z * np.clip(1 - (k + 1) / (np.floor(m) + 1), 0, 1) if half else 0)

    x0 = np.array([0, 0.9, 0.5, 0, -2.5 if qb else -1.5, 0 if qb else -1.5, 0, 0, 0 if st in ("cmp", "pass_att", "rush_att", "rec") else 2.5, 0.2, 0, 0])
    soft = np.array([0, 3, 10, 3, 1, 1, 1, 1, 0, 3, 3, 1]) * 1e-4   # solo sujeta lo que los datos no deciden
    best = lambda t: minimize(loss, x0, (t,), method="L-BFGS-B", options={"maxiter": 90}).x   # noqa: E731
    P = np.empty((3, len(y)))
    for k in range(4):
        test = s % 4 == k
        P[:, test] = curve(best(np.flatnonzero(~test)[::1 if qb else 3]), test)
    said, new = [], s > s.max() - 3
    for q in (0.85, 0.75, 0.5):
        line, alive = np.full(len(y), -1), np.ones(len(y), bool)
        for k in range(450):
            alive &= over(k, *P) >= q
            if not alive.any():
                break
            line[alive] = k
        on = line >= 0
        if on.sum() > 200:
            said.append(f"L{q * 100:.0f} {over(line, *P)[on].mean():.1%} -> {(y > line)[on].mean():.1%} (últimas tres: {(y > line)[on & new].mean():.0%})")
    x = best(np.arange(len(y))[::1 if qb else 2])
    x[5], x[7], x[10], x[11] = x[5] * (not pas), x[7] * (not qb), x[10] * yds, x[11] * (not qb)
    x[4] -= x[5] * np.log(U)
    x[8] -= x[10] * np.log(V)
    return st, qb, f'"{st}": ({", ".join(str(round(float(v), 3)) for v in (x[:8] if flat else x))}),', f"{len(y):6} casos  " + "  ".join(said)


def main() -> None:
    text = net.text("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv")
    games = {g["game_id"]: {**g, "home": TEAM.get(g["home_team"], g["home_team"]), "away": TEAM.get(g["away_team"], g["away_team"])}
             for g in csv.DictReader(io.StringIO(text)) if int(g["season"]) >= FIRST and g["home_score"]}
    ids = {r["pfr_id"]: r["gsis_id"] for r in _csv("players/players.csv.gz") if r["pfr_id"]}
    box, field, years = {}, defaultdict(set), sorted({int(g["season"]) for g in games.values()})
    with ThreadPoolExecutor(4) as ex:
        for b, f in ex.map(_season, years):
            box |= b
            field |= {i: {ids.get(p) for p in who} for i, who in f.items()}
    parts = [years[1:][i::4] for i in range(4)]
    with ProcessPoolExecutor(4) as ex:
        rows = defaultdict(list)
        for got in ex.map(sample, parts, [games] * 4, [box] * 4, [field] * 4):
            for r in got:
                rows[r[:2]].append(r)
        done = list(ex.map(fit, [(st, qb, r) for (st, qb), r in sorted(rows.items(), key=lambda x: -len(x[1]))]))
    for name, qb in (("SK", False), ("QB", True)):
        table = nfl_lines.QB if qb else nfl_lines.SK
        got = {st: (line, how) for st, q, line, how in done if q == qb}
        print(f"\n{name} = {{", *(f"      {got[st][0]}   # {got[st][1]}" for st in table), "}", sep="\n")


if __name__ == "__main__":
    main()
