"""Corre todo: descarga, modelos y genera los JSON que lee la página (site/data)."""
from __future__ import annotations

import traceback

import json

from common import CONFIG, SITE_DATA, now_ec, write_json

MIN_EV = 0.03         # valor esperado mínimo para destacar un pick
MAX_GAP = 0.12        # si modelo y mercado difieren más que esto, probablemente falta info (lesión, rotación)
MIN_PROB = 0.25
# Peso del modelo frente al mercado. Fútbol: calibrado por liga con src/backtest.py (config/model_weights.json);
# en casi todas las ligas el mercado (Pinnacle) predice mejor, así que el peso óptimo es ~0.
# NBA y ligas de ESPN aún sin backtest contra cuotas: peso prudente.
MODEL_WEIGHT = 0.2
# NFL/NHL/MLB/tenis: modelos sin backtest contra cuotas (MLB ni siquiera ve al lanzador abridor): peso bajo.
SPORT_WEIGHT = {"NBA": MODEL_WEIGHT, "NFL": 0.2, "NHL": 0.15, "MLB": 0.1, "Tenis": 0.2}
TOTAL_WEIGHT = dict(SPORT_WEIGHT)
# Si existe el backtest contra cuotas de cierre (src/backtest_market.py), manda él: peso del ganador
try:
    for _k, _v in json.loads((CONFIG / "sport_weights.json").read_text(encoding="utf-8")).items():
        SPORT_WEIGHT[_k] = float(_v["ml"])
        TOTAL_WEIGHT[_k] = float(_v.get("total", _v["ml"]))
except (OSError, ValueError, KeyError):
    pass
MODEL_WEIGHT = SPORT_WEIGHT["NBA"]
US = ("nfl", "nhl", "mlb")
KEYS = {"nfl": "americanfootball_nfl", "nhl": "icehockey_nhl", "mlb": "baseball_mlb"}
DEFAULT_FOOTBALL_WEIGHT = 0.1
try:
    WEIGHTS = json.loads((CONFIG / "model_weights.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    WEIGHTS = {}


def weight_for(p: dict) -> float:
    if p["sport"] in SPORT_WEIGHT:
        return (TOTAL_WEIGHT if p.get("market") == "Total" else SPORT_WEIGHT)[p["sport"]]
    w = WEIGHTS.get(p.get("div") or "", {})
    v = w.get("ou") if p.get("market") == "Goles" else w.get("1x2")
    return DEFAULT_FOOTBALL_WEIGHT if v is None else float(v)


def best_picks(nba: dict | None, fut: dict | None, extra: dict | None = None, ten: dict | None = None) -> list[dict]:
    good = [p for p in blended(nba, fut, extra, ten)
            if not p.get("low_data") and not p.get("outlier") and p["ev"] >= MIN_EV and p["prob"] >= MIN_PROB]
    good.sort(key=lambda p: -p["ev"])
    return good[:60]


def blended(nba: dict | None, fut: dict | None, extra: dict | None = None, ten: dict | None = None) -> list[dict]:
    """Todos los picks con cuota, con la probabilidad final (modelo + mercado sin margen)."""
    out = []
    for lab, data in [("NBA", nba)] + [(k.upper(), v) for k, v in (extra or {}).items()]:
        for g in (data or {}).get("games", []):
            for p in g["model"].get("picks", []):
                out.append({"sport": lab, "event": f"{g['away']} @ {g['home']}", "when": g["date"], "low_data": g.get("low_data"),
                            "eid": g.get("event_id"), "home": g["home"], "away": g["away"], **p})
    for m in (ten or {}).get("matches", []):
        for p in m.get("picks", []):
            out.append({"sport": "Tenis", "event": f"{m['p1']} vs {m['p2']}", "league": m["event"], "when": m["date"],
                        "low_data": m.get("low_data"), "eid": m["id"], "tour": m["tour"], "p1": m["p1"], "p2": m["p2"], **p})
    for m in (fut or {}).get("matches", []):
        for p in m.get("picks", []):
            out.append({"sport": "Fútbol", "event": f"{m['home']} vs {m['away']}", "league": m["league"],
                        "div": m.get("div"), "when": m["kickoff"], "low_data": m["low_data"],
                        "home": m["home"], "away": m["away"], **p})
    import specs
    good = []
    for p in out:
        if p.get("ev") is None:
            continue
        p["spec"], p["ids"] = specs.spec_of(p), specs.ids_of(p)
        # Mezcla modelo + mercado sin margen (el mercado ya incluye lesiones y noticias que el modelo no ve).
        p["prob_model"], p["ev_model"] = p["prob"], p["ev"]
        if p.get("mkt_prob") is not None:
            ev_mkt = p["mkt_prob"] * p["odds"] - 1
            if ev_mkt > 0.15:
                p["outlier"] = True  # cuota fuera de mercado: casi siempre un dato erróneo o desactualizado
            w = weight_for(p)
            p["weight"] = w
            p["prob"] = round(w * p["prob"] + (1 - w) * p["mkt_prob"], 3)
            p["ev"] = round(w * p["ev_model"] + (1 - w) * ev_mkt, 3)
            if abs(p["prob_model"] - p["mkt_prob"]) > MAX_GAP:
                p["warning"] = "El modelo y el mercado discrepan mucho: revisa bajas o rotaciones"
        else:
            p["warning"] = "Sin referencia de mercado: solo modelo"
        good.append(p)
    return good


def arbitrages(nba: dict | None, fut: dict | None, extra: dict | None = None, ten: dict | None = None) -> list[dict]:
    """Arbitraje con la mejor cuota de cada resultado entre casas distintas."""
    cands = []
    for m in (fut or {}).get("matches", []):
        mk = m.get("mkt", {})
        cands.append((f"{m['home']} vs {m['away']}", m["league"], m["kickoff"], "1X2", mk.get("best_1x2"), mk.get("best_books")))
    for lab, data in [("NBA", nba)] + [(k.upper(), v) for k, v in (extra or {}).items()]:
        for g in (data or {}).get("games", []):
            bm = (g.get("model") or {}).get("best_ml") or {}
            cands.append((f"{g['away']} @ {g['home']}", lab, g["date"], "Ganador", bm.get("odds"), bm.get("books")))
    for m in (ten or {}).get("matches", []):
        mk = m.get("mkt") or {}
        cands.append((f"{m['p1']} vs {m['p2']}", m["event"], m["date"], "Ganador", mk.get("best"), mk.get("books")))
    out = []
    for event, league, when, market, best, books in cands:
        if best and len(best) >= 2 and all(best):
            s = sum(1 / o for o in best)
            if s < 1:
                out.append({"event": event, "league": league, "when": when, "market": market, "odds": best,
                            "books": books, "margin": round(1 - s, 4), "stakes_pct": [round(100 / o / s, 2) for o in best]})
    return out


def log_nba_odds(nba: dict) -> None:
    """Guarda las cuotas de cada corrida (la última antes del partido = cierre) para el backtest de la NBA."""
    import csv
    from common import DATA
    f = DATA / "nba" / "odds_log.csv"
    cols = ["event_id", "logged", "date", "home", "away", "home_ml", "away_ml", "home_line", "home_line_odds",
            "away_line_odds", "total", "over_odds", "under_odds", "model_p_home", "model_margin", "model_total"]
    new = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        for g in nba.get("games", []):
            m, mdl = g.get("mkt") or {}, g.get("model") or {}
            w.writerow({"event_id": g.get("event_id"), "logged": now_ec().isoformat(timespec="minutes"),
                        "date": g.get("date"), "home": g.get("home"), "away": g.get("away"), **m,
                        "model_p_home": mdl.get("p_home"), "model_margin": mdl.get("margin"),
                        "model_total": mdl.get("total")})


def coverage_check(fut) -> list[str]:
    """Avisa de cada partido que ESPN tiene programado en los próximos 3 días en una liga seguida y que la página no
    muestra (equipo sin historial, nombre sin emparejar, liga caída...). Así ninguna liga desaparece en silencio."""
    import espn_soccer as E
    from history import DIV_ESPN
    from odds_api import _sim
    from logos import ALIAS
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timedelta, timezone
    import football
    slugs = sorted(set(E.SLUGS.values()) | {DIV_ESPN[d] for d in {**football.MAIN, **football.NEW} if d in DIV_ESPN})
    with ThreadPoolExecutor(12) as ex:
        ups = dict(zip(slugs, ex.map(E.upcoming, slugs)))
    shown = [(m["home"], m["away"], datetime.fromisoformat(m["kickoff"])) for m in fut.get("matches", [])]
    now, out = datetime.now(timezone.utc), []
    for slug, evs in ups.items():
        for e in evs:
            t = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            if not now + timedelta(minutes=15) <= t <= now + timedelta(hours=71):   # más allá, la página aún no los calcula
                continue
            ok = any(abs((t - k).total_seconds()) < 6 * 3600 and
                     max(_sim(e["home"], h), _sim(e["home"], ALIAS.get(h, h))) >= 0.6 and
                     max(_sim(e["away"], a), _sim(e["away"], ALIAS.get(a, a))) >= 0.6 for h, a, k in shown)
            if not ok:
                out.append(f"{slug} · {t.astimezone(timezone(timedelta(hours=-5))):%d/%m %H:%M} · {e['home']} vs {e['away']}")
    try:  # ligas de TheSportsDB: partidos programados en los próximos 3 días que no salen
        import sportsdb
        for lid, (pais, nombre, _) in sportsdb.TARGETS.items():
            for r in sportsdb.load(lid):
                t = datetime.fromisoformat(r["date"])
                if r["done"] or not (now + timedelta(minutes=15) <= t <= now + timedelta(days=3)):
                    continue
                if not any(abs((t - k).total_seconds()) < 6 * 3600 and _sim(r["home"], h) >= 0.9 for h, a, k in shown):
                    out.append(f"{pais} {nombre} · {t.astimezone(timezone(timedelta(hours=-5))):%d/%m %H:%M} · {r['home']} vs {r['away']}")
        import wikicups
        for k, rows in wikicups.update().items():
            pais, nombre = wikicups.CUPS[k][:2]
            for r in rows:
                t = datetime.fromisoformat(r["date"])
                if r["done"] or not (now + timedelta(minutes=15) <= t <= now + timedelta(days=3)):
                    continue
                if not any(abs((t - kk).total_seconds()) < 12 * 3600 and _sim(r["home"], h) >= 0.9 for h, a, kk in shown):
                    out.append(f"{pais} {nombre} · {t.astimezone(timezone(timedelta(hours=-5))):%d/%m} · {r['home']} vs {r['away']}"
                               " (equipo sin historial suficiente)")
    except Exception as e:
        print("Aviso cobertura TheSportsDB/Wikipedia:", e)
    print(f"Cobertura: {len(out)} partidos programados que no salen en la página")
    for x in out[:40]:
        print("   ", x)
    return out


def main() -> None:
    errors = []
    coverage = []
    nba = fut = None
    try:
        import nba_data, nba_model
        games, players = nba_data.update()
        nba = nba_model.run(games, players, nba_data.upcoming(2), nba_data.injuries(), now_ec().date())
        write_json(SITE_DATA / "nba.json", nba)
        print(f"NBA: {len(nba['games'])} partidos próximos modelados")
        log_nba_odds(nba)
    except Exception:
        errors.append("NBA: " + traceback.format_exc(limit=3))
        print(errors[-1])
    try:
        import football
        fut = football.run()
        try:  # competencias que football-data no cubre (copas, LigaPro, Libertadores, Champions...)
            import espn_soccer, espn_model
            espn_soccer.update()
            espn_extra = espn_model.run()
            try:  # ligas que ni football-data ni ESPN cubren
                import sportsdb, wikicups
                cups = wikicups.update()
                act = espn_model.wiki_active(cups)
                sup = [x for k in act for x in wikicups.CUPS[k][4]]
                espn_extra += espn_model.run_sportsdb(sportsdb.update(budget_s=150, extra_sync=sup))
                espn_extra += espn_model.run_wikicups({k: cups[k] for k in act})
            except Exception:
                errors.append("TheSportsDB: " + traceback.format_exc(limit=3))
                print(errors[-1])
            fut["matches"] = sorted(fut["matches"] + espn_extra, key=lambda m: m["kickoff"])
            import logos
            print("Escudos de fútbol:", logos.attach(fut))
            print("Partidos de football-data con id de ESPN:", espn_soccer.attach_ids(fut["matches"]))
            import lineups
            lineups.attach(fut)
            coverage = coverage_check(fut)
        except Exception:
            errors.append("ESPN fútbol: " + traceback.format_exc(limit=3))
            print(errors[-1])
        write_json(SITE_DATA / "futbol.json", fut)
    except Exception:
        errors.append("Fútbol: " + traceback.format_exc(limit=3))
        print(errors[-1])
    extra, ten = {}, None
    for sp in US:  # NFL, NHL, MLB (ESPN)
        try:
            import us_sports
            if sp == "mlb":  # abridores de los partidos nuevos (ratings de lanzadores)
                import espn_hist
                us_sports.update(sp)
                espn_hist.update(sp)
            extra[sp] = us_sports.run(sp)
            if sp in ("nfl", "nhl"):
                try:
                    import props
                    box = props.update(sp, list(us_sports.load(sp)["games"].values()))
                    print(f"Props {sp.upper()}: {props.attach(sp, extra[sp], box)} jugadores proyectados")
                except Exception:
                    errors.append(f"Props {sp.upper()}: " + traceback.format_exc(limit=3))
                    print(errors[-1])
        except Exception:
            errors.append(f"{sp.upper()}: " + traceback.format_exc(limit=3))
            print(errors[-1])
    try:
        import tennis
        ten = tennis.run()
        import tennis_serve
        print("Saque/resto tenis:", tennis_serve.attach(ten), "partidos")
    except Exception:
        errors.append("Tenis: " + traceback.format_exc(limit=3))
        print(errors[-1])
    try:  # mejores cuotas entre casas (The Odds API)
        import odds_api
        odds_api.update()
        print(f"The Odds API: {odds_api.enrich_nba(nba)} NBA y {odds_api.enrich_football(fut)} fútbol con cuotas de varias casas")
        print("The Odds API:", {k: odds_api.enrich_nba(v, KEYS[k]) for k, v in extra.items()}, "tenis", odds_api.enrich_tennis(ten))
        if nba:
            write_json(SITE_DATA / "nba.json", nba)
        if fut:
            write_json(SITE_DATA / "futbol.json", fut)
    except Exception:
        errors.append("The Odds API: " + traceback.format_exc(limit=3))
        print(errors[-1])
    try:  # probabilidad final y cuota mínima por mercado
        import fair
        fair.football(fut, weight_for)
        fair.nba(nba, MODEL_WEIGHT)
        for k, v in extra.items():
            fair.nba(v, SPORT_WEIGHT[k.upper()], TOTAL_WEIGHT[k.upper()])
        fair.tennis(ten, SPORT_WEIGHT["Tenis"])
        if nba:
            write_json(SITE_DATA / "nba.json", nba)
        if fut:
            fut["min_ev"] = MIN_EV
            write_json(SITE_DATA / "futbol.json", fut)
    except Exception:
        errors.append("Cuota mínima: " + traceback.format_exc(limit=3))
        print(errors[-1])
    for k, v in extra.items():
        write_json(SITE_DATA / f"{k}.json", v)
    if ten:
        write_json(SITE_DATA / "tenis.json", ten)
    value = best_picks(nba, fut, extra, ten)
    try:
        import fair
        combos = fair.parlays(value)
    except Exception:
        combos = []
        errors.append("Combinadas: " + traceback.format_exc(limit=3))
    allp = blended(nba, fut, extra, ten)
    try:
        import clv
        c = clv.update(value, allp)
        print(f"CLV: {c['n']} picks cerrados, media {c['mean']}, pendientes {c['pending']}")
    except Exception:
        errors.append("CLV: " + traceback.format_exc(limit=3))
    try:
        import daily
        dd = daily.double(allp)
        dd["all"] = daily.all_markets(nba, fut, extra)
        dd["multi"] = daily.all_markets(nba, fut, extra, days=2)
    except Exception:
        dd = None
        errors.append("Combinada del día: " + traceback.format_exc(limit=3))
    try:
        import history
        dd = history.run(value, combos, dd)
        history.track_events(nba, fut, extra, ten)
        history.track_model(nba, fut, extra, ten)
    except Exception:
        errors.append("Historial: " + traceback.format_exc(limit=3))
        print(errors[-1])
    write_json(SITE_DATA / "picks.json", {"value": value, "parlays": combos, "daily": dd, "arbs": arbitrages(nba, fut, extra, ten),
                                          "params": {"min_ev": MIN_EV, "max_gap": MAX_GAP, "min_prob": MIN_PROB,
                                                     "model_weight": MODEL_WEIGHT, "sport_weights": SPORT_WEIGHT, "total_weights": TOTAL_WEIGHT,
                                                     "football_weights": WEIGHTS}})
    write_json(SITE_DATA / "meta.json", {"updated": now_ec().isoformat(timespec="minutes"), "errors": errors,
                                         "coverage": coverage})
    if errors and nba is None and fut is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
