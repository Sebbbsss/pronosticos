"""Corre todo: descarga, modelos y genera los JSON que lee la página (site/data).

Cada paso va por separado: si uno falla se apunta y los demás siguen. Lo que una fuente no pudo dar sale de lo último
guardado o de su respaldo, y en meta.json queda qué fuente falla y desde cuándo.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from common import CONFIG, SITE_DATA, env, failure, now_ec, read_json, safe, skipped, when, write_json
from odds_api import SPORT_KEY as KEYS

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
SECRETS = {"ODDS_API_KEY": "The Odds API", "API_FOOTBALL_KEY": "API-Football"}   # en GitHub: Settings > Secrets > Actions
MANY_BAD = 25   # registros ilegibles en una actualización a partir de los que se avisa: una fuente cambió de formato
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


def _priced(nba: dict | None, fut: dict | None, extra: dict | None, ten: dict | None):
    """Cada pick con cuota, tal como está en su partido, y los datos de ese partido."""
    for lab, data in [("NBA", nba)] + [(k.upper(), v) for k, v in (extra or {}).items()]:
        for g in (data or {}).get("games", []):
            for p in g["model"].get("picks", []):
                yield p, {"sport": lab, "event": f"{g['away']} @ {g['home']}", "when": g["date"], "low_data": g.get("low_data"),
                          "eid": g.get("event_id"), "home": g["home"], "away": g["away"]}
    for m in (ten or {}).get("matches", []):
        for p in m.get("picks", []):
            yield p, {"sport": "Tenis", "event": f"{m['p1']} vs {m['p2']}", "league": m["event"], "when": m["date"],
                      "low_data": m.get("low_data"), "eid": m["id"], "tour": m["tour"], "p1": m["p1"], "p2": m["p2"]}
    for m in (fut or {}).get("matches", []):
        for p in m.get("picks", []):
            yield p, {"sport": "Fútbol", "event": f"{m['home']} vs {m['away']}", "league": m["league"],
                      "div": m.get("div"), "when": m["kickoff"], "low_data": m["low_data"], "home": m["home"], "away": m["away"]}


def _mix(p: dict) -> tuple[float, float, float]:
    """Peso del modelo, probabilidad y valor esperado finales: el mercado sin margen ya incluye lesiones y noticias que el modelo no ve."""
    w = weight_for(p)
    return w, round(w * p["prob"] + (1 - w) * p["mkt_prob"], 3), round(w * p["ev"] + (1 - w) * (p["mkt_prob"] * p["odds"] - 1), 3)


def final_ev(nba: dict | None, fut: dict | None, extra: dict | None = None, ten: dict | None = None) -> None:
    """Deja en los picks de cada partido su valor esperado final, que es el que se enseña: el del modelo solo daba «+107%» a un
    equipo recién ascendido contra uno grande."""
    for p, info in _priced(nba, fut, extra, ten):
        if p.get("ev") is not None and p.get("mkt_prob") is not None:
            p["evf"] = _mix({**info, **p})[2]


def blended(nba: dict | None, fut: dict | None, extra: dict | None = None, ten: dict | None = None) -> list[dict]:
    """Todos los picks con cuota, con la probabilidad final (modelo + mercado sin margen)."""
    import specs
    good = []
    for p in [{**info, **p} for p, info in _priced(nba, fut, extra, ten) if p.get("ev") is not None]:
        p.pop("evf", None)
        p["spec"], p["ids"] = specs.spec_of(p), specs.ids_of(p)
        p["prob_model"], p["ev_model"] = p["prob"], p["ev"]
        p["tier"] = 2 if p.get("mkt_prob") is None else 1   # 1 = mercado + modelo, 2 = solo modelo (la etiqueta de color de la página)
        if p.get("mkt_prob") is not None:
            if p["mkt_prob"] * p["odds"] - 1 > 0.15:
                p["outlier"] = True  # cuota fuera de mercado: casi siempre un dato erróneo o desactualizado
            p["weight"], p["prob"], p["ev"] = _mix(p)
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
            if not (m.get("home_ml") or m.get("total")):
                continue   # sin cuotas (calendario de respaldo) no sirve para el backtest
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
    import football
    slugs = sorted(set(E.SLUGS.values()) | {DIV_ESPN[d] for d in {**football.MAIN, **football.NEW} if d in DIV_ESPN})
    ups = {s: E.upcoming(s) for s in slugs}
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


@contextmanager
def step(label: str, errors: list):
    """Un paso de la actualización: si falla, se apunta y se sigue con el siguiente."""
    try:
        yield
    except Exception:
        failure(label, errors)


def football_block(errors: list) -> tuple[dict | None, list]:
    """Fútbol: football-data, ESPN, TheSportsDB y Wikipedia. Cada fuente que falle deja a las demás."""
    import espn_model, espn_soccer, football, respaldo, sportsdb, wikicups
    fut, parts, cover = {"sport": "futbol", "matches": [], "unmatched": [], "leagues": {}}, 0, []
    with step("ESPN fútbol", errors):   # primero: los calendarios de football-data salen de aquí
        espn_soccer.update()
    with step("Respaldo de fútbol", errors):
        respaldo.soccer()
    with step("Fútbol", errors):
        fut = football.run()
        parts += 1
    more = []
    with step("ESPN fútbol", errors):   # competencias que football-data no cubre (copas, LigaPro, Libertadores, Champions...)
        more += espn_model.run()
        parts += 1
    cups, act = {}, []
    with step("Wikipedia", errors):
        cups = wikicups.update()
        act = espn_model.wiki_active(cups)
    with step("TheSportsDB", errors):   # ligas que ni football-data ni ESPN cubren
        more += espn_model.run_sportsdb(sportsdb.update(budget_s=150, extra_sync=[x for k in act for x in wikicups.CUPS[k][4]]))
        parts += 1
    with step("Wikipedia", errors):
        more += espn_model.run_wikicups({k: cups[k] for k in act})
    fut["matches"] = sorted(fut["matches"] + more, key=lambda m: m["kickoff"])
    with step("Cuotas de ESPN", errors):
        print("Partidos de football-data con id de ESPN: {}, y con cuotas de ESPN: {}".format(*espn_soccer.attach(fut["matches"])))
    with step("Escudos", errors):   # después: el id de ESPN dice qué equipo es cada uno
        import logos
        print("Escudos de fútbol:", logos.attach(fut))
    with step("Alineaciones", errors):
        import lineups
        lineups.attach(fut)
    with step("Cobertura", errors):
        cover = coverage_check(fut)
    return (fut if parts else None), cover


def playing(name: str, data: dict) -> dict:
    """Los partidos de NBA, NFL, NHL y MLB salen de los cálculos en cuanto empiezan. En la página siguen unas horas más, tal
    como se publicaron antes de empezar, para poder ver cómo van y cómo acabaron."""
    if not isinstance(data.get("games"), list):
        return data
    now, have = datetime.now(timezone.utc), {str(g.get("event_id")) for g in data["games"]}
    old = read_json(SITE_DATA / f"{name}.json", {"games": []})["games"]
    keep = [g for g in old if isinstance(g, dict) and str(g.get("event_id")) not in have
            and (at := safe(when, g.get("date"))) and now - timedelta(hours=4) < at <= now]
    return {**data, "games": keep + data["games"]}


def main() -> None:
    errors: list = []
    nba = ten = fut = None
    coverage: list = []
    extra: dict = {}
    with step("NBA", errors):
        import nba_data, nba_model
        games, players = nba_data.update()
        nba = nba_model.run(games, players, nba_data.upcoming(2), nba_data.injuries(), now_ec().date())
        print(f"NBA: {len(nba['games'])} partidos próximos modelados")
    with step("Registro de cuotas NBA", errors):
        if nba:
            log_nba_odds(nba)
    with step("Fútbol", errors):
        fut, coverage = football_block(errors)
    for sp in US:  # NFL, NHL, MLB (ESPN)
        with step(sp.upper(), errors):
            import us_sports
            if sp == "mlb":  # abridores de los partidos nuevos (ratings de lanzadores)
                import espn_hist
                us_sports.update(sp)
                espn_hist.update(sp)
            extra[sp] = us_sports.run(sp)
        with step(f"Props {sp.upper()}", errors):
            if sp in ("nfl", "nhl") and sp in extra:
                import props
                box = props.update(sp, list(us_sports.load(sp)["games"].values()))
                print(f"Props {sp.upper()}: {props.attach(sp, extra[sp], box)} jugadores proyectados")
    with step("Tenis", errors):
        import tennis
        ten = tennis.run()
    with step("Saque y resto", errors):
        import tennis_serve
        print("Saque/resto tenis:", tennis_serve.attach(ten), "partidos")
    import daily
    import history
    import odds_api
    fixed, house, again = None, None, set()
    with step("Combinada del día", errors):
        fixed = history.fixed("dia_todos")
    with step("Precio de 1xBet", errors):
        import onexbet
        again = onexbet.Prices(nba, extra).late(fixed["display"]["legs"]) if fixed else again
    with step("The Odds API", errors):  # mejores cuotas entre casas
        odds_api.update(combo=not fixed, again=again)
    with step("Cuotas de varias casas", errors):   # con las recién pedidas o, si no responde, con las últimas guardadas
        print(f"The Odds API: {odds_api.enrich_nba(nba)} NBA y {odds_api.enrich_football(fut)} fútbol con cuotas de varias casas")
        print("The Odds API:", {k: odds_api.enrich_nba(v, KEYS[k]) for k, v in extra.items()}, "tenis", odds_api.enrich_tennis(ten))
    with step("Cuota mínima", errors):  # probabilidad final y cuota mínima por mercado
        import fair
        fair.football(fut, weight_for)
        fair.nba(nba, MODEL_WEIGHT)
        for k, v in extra.items():
            fair.nba(v, SPORT_WEIGHT[k.upper()], TOTAL_WEIGHT[k.upper()])
        fair.tennis(ten, SPORT_WEIGHT["Tenis"])
        final_ev(nba, fut, extra, ten)
    with step("Jugadores de fútbol", errors):   # después de la cuota mínima: usa los goles que esperan las casas
        import soccer_players
        if fut:
            soccer_players.attach(fut)
    with step("Fotos", errors):
        import photos
        photos.run(fut, ten)
    with step("Jugadores de fútbol", errors):
        if fut:
            before = soccer_players.publish(fut)
            import player_track
            player_track.keep("futbol", before, read_json(SITE_DATA / "players.json", {}))
    for name in ("nba", "nfl", "nhl"):   # lo que decía la página, antes de cambiarla
        with step(f"Historial de jugadores, {name.upper()}", errors):
            import player_track
            player_track.keep(name, read_json(SITE_DATA / f"{name}.json", {}))
    if fut:
        fut["min_ev"] = MIN_EV
    for name, data in (("nba", nba), ("futbol", fut), ("tenis", ten), *extra.items()):
        if data:   # lo que no se pudo calcular se queda como estaba en la página
            write_json(SITE_DATA / f"{name}.json", {**playing(name, data), "at": now_ec().isoformat(timespec="minutes")})
    allp, value, combos = [], [], []
    with step("Picks", errors):
        allp, value = blended(nba, fut, extra, ten), best_picks(nba, fut, extra, ten)
    with step("Combinadas", errors):
        combos = fair.parlays(value)
    with step("CLV", errors):
        import clv
        c = clv.update(value, allp)
        print(f"CLV: {c['n']} picks cerrados, media {c['mean']}, pendientes {c['pending']}")
    # vacía de partida: si hoy no se puede calcular, la ya publicada sigue saliendo del historial
    dd = {**daily.double([]), "all": daily.all_markets(None, None, {}), "multi": daily.all_markets(None, None, {}, days=2)}
    with step("Combinada del día", errors):
        dd.update(daily.double(allp))
    with step("Precio de 1xBet", errors):   # sin él, la combinada se elige como si no hubiera precios
        house = onexbet.prices(nba, fut, extra, fixed)
    with step("Combinada del día", errors):
        dd["all"] = daily.all_markets(nba, fut, extra, house=house)
    with step("Combinada del día", errors):
        dd["multi"] = daily.all_markets(nba, fut, extra, days=2, skip=dd["all"]["best"])
    saved, single = False, None
    with step("Simple del día", errors):
        single = daily.single(nba, fut, extra, house)
    with step("Historial", errors):
        history.run(value, combos, dd, lambda c: daily.refresh(c, nba, fut, extra, house), single)
        saved = True
    if not saved:
        with step("Combinada del día", errors):
            history.keep_daily(dd)
    with step("Resultados", errors):
        history.track_events(nba, fut, extra, ten)
    with step("Seguimiento del modelo", errors):
        history.track_model(nba, fut, extra, ten)
    arbs = []
    with step("Arbitrajes", errors):
        arbs = arbitrages(nba, fut, extra, ten)
    write_json(SITE_DATA / "picks.json", {"value": value, "parlays": combos, "daily": dd, "arbs": arbs,
                                          "params": {"min_ev": MIN_EV, "max_gap": MAX_GAP, "min_prob": MIN_PROB,
                                                     "model_weight": MODEL_WEIGHT, "sport_weights": SPORT_WEIGHT, "total_weights": TOTAL_WEIGHT,
                                                     "football_weights": WEIGHTS}})
    with step("Últimos partidos", errors):
        import form
        form.run()
    with step("Posiciones", errors):
        import standings
        standings.run()
    with step("Buscador", errors):
        import teams
        teams.run()
    with step("Partidos de fútbol, jugador por jugador", errors):   # lo último que se le pide a ESPN: si se cansa de tantas fichas, lo demás ya está
        import soccer_box
        soccer_box.update()
    for name in ("futbol", "nba", "nfl", "nhl"):   # con las fichas recién llegadas
        with step(f"Historial de jugadores, {name.upper()}", errors):
            import player_track
            player_track.settle(name)
    if skipped:
        print("Registros ilegibles que se saltaron:", dict(skipped))
    if sum(skipped.values()) >= MANY_BAD:
        errors.append(f"Datos ilegibles: {sum(skipped.values())}")
    with step("API-Football", errors):
        import api_football
        api_football.check()
    missing = [n for k, n in SECRETS.items() if not env(k)]   # sin clave esa fuente no se usa: que se sepa
    if missing:
        print("FALTA LA CLAVE de", " y ".join(missing))
    import net
    write_json(SITE_DATA / "meta.json", {"updated": now_ec().isoformat(timespec="minutes"), "errors": errors, "coverage": coverage,
                                         "missing": missing, "sources": net.report()})
    if nba is None and fut is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
