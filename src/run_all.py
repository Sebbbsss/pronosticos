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
DEFAULT_FOOTBALL_WEIGHT = 0.1
try:
    WEIGHTS = json.loads((CONFIG / "model_weights.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    WEIGHTS = {}


def weight_for(p: dict) -> float:
    if p["sport"] == "NBA":
        return MODEL_WEIGHT
    w = WEIGHTS.get(p.get("div") or "", {})
    v = w.get("ou") if p.get("market") == "Goles" else w.get("1x2")
    return DEFAULT_FOOTBALL_WEIGHT if v is None else float(v)


def best_picks(nba: dict | None, fut: dict | None) -> list[dict]:
    out = []
    for g in (nba or {}).get("games", []):
        for p in g["model"].get("picks", []):
            out.append({"sport": "NBA", "event": f"{g['away']} @ {g['home']}", "when": g["date"], **p})
    for m in (fut or {}).get("matches", []):
        for p in m.get("picks", []):
            out.append({"sport": "Fútbol", "event": f"{m['home']} vs {m['away']}", "league": m["league"],
                        "div": m.get("div"), "when": m["kickoff"], "low_data": m["low_data"], **p})
    good = []
    for p in out:
        if p.get("ev") is None or p.get("low_data"):
            continue
        # Mezcla modelo + mercado sin margen (el mercado ya incluye lesiones y noticias que el modelo no ve).
        p["prob_model"], p["ev_model"] = p["prob"], p["ev"]
        if p.get("mkt_prob") is not None:
            ev_mkt = p["mkt_prob"] * p["odds"] - 1
            if ev_mkt > 0.15:
                continue  # cuota fuera de mercado: casi siempre un dato erróneo o desactualizado
            w = weight_for(p)
            p["weight"] = w
            p["prob"] = round(w * p["prob"] + (1 - w) * p["mkt_prob"], 3)
            p["ev"] = round(w * p["ev_model"] + (1 - w) * ev_mkt, 3)
            if abs(p["prob_model"] - p["mkt_prob"]) > MAX_GAP:
                p["warning"] = "El modelo y el mercado discrepan mucho: revisa bajas o rotaciones"
        else:
            p["warning"] = "Sin referencia de mercado: solo modelo"
        if p["ev"] < MIN_EV or p["prob"] < MIN_PROB:
            continue
        good.append(p)
    good.sort(key=lambda p: -p["ev"])
    return good[:60]


def arbitrages(nba: dict | None, fut: dict | None) -> list[dict]:
    """Arbitraje con la mejor cuota de cada resultado entre casas distintas."""
    cands = []
    for m in (fut or {}).get("matches", []):
        mk = m.get("mkt", {})
        cands.append((f"{m['home']} vs {m['away']}", m["league"], m["kickoff"], "1X2", mk.get("best_1x2"), mk.get("best_books")))
    for g in (nba or {}).get("games", []):
        bm = (g.get("model") or {}).get("best_ml") or {}
        cands.append((f"{g['away']} @ {g['home']}", "NBA", g["date"], "Ganador", bm.get("odds"), bm.get("books")))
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


def main() -> None:
    errors = []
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
            extra = espn_model.run()
            fut["matches"] = sorted(fut["matches"] + extra, key=lambda m: m["kickoff"])
        except Exception:
            errors.append("ESPN fútbol: " + traceback.format_exc(limit=3))
            print(errors[-1])
        write_json(SITE_DATA / "futbol.json", fut)
    except Exception:
        errors.append("Fútbol: " + traceback.format_exc(limit=3))
        print(errors[-1])
    try:  # mejores cuotas entre casas (The Odds API)
        import odds_api
        odds_api.update()
        print(f"The Odds API: {odds_api.enrich_nba(nba)} NBA y {odds_api.enrich_football(fut)} fútbol con cuotas de varias casas")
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
        if nba:
            write_json(SITE_DATA / "nba.json", nba)
        if fut:
            fut["min_ev"] = MIN_EV
            write_json(SITE_DATA / "futbol.json", fut)
    except Exception:
        errors.append("Cuota mínima: " + traceback.format_exc(limit=3))
        print(errors[-1])
    value = best_picks(nba, fut)
    try:
        import fair
        combos = fair.parlays(value)
    except Exception:
        combos = []
        errors.append("Combinadas: " + traceback.format_exc(limit=3))
    write_json(SITE_DATA / "picks.json", {"value": value, "parlays": combos, "arbs": arbitrages(nba, fut),
                                          "params": {"min_ev": MIN_EV, "max_gap": MAX_GAP, "min_prob": MIN_PROB,
                                                     "model_weight": MODEL_WEIGHT, "football_weights": WEIGHTS}})
    write_json(SITE_DATA / "meta.json", {"updated": now_ec().isoformat(timespec="minutes"), "errors": errors})
    if errors and nba is None and fut is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
