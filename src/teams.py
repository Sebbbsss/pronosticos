"""Equipos para el buscador de la página. Los que juegan estos días ya están en sus partidos; esto sirve para encontrar también a
los demás: al tocar uno, la página le pregunta a ESPN cuándo vuelve a jugar. Sale de los partidos guardados, sin consultas."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import espn_soccer
import us_sports
from common import DATA, SITE_DATA, write_json
from football import MAIN, NEW
from history import DIV_ESPN
from logos import ALIAS

FILE = SITE_DATA / "teams.json"
KEEP = 400   # días sin jugar desde los que un equipo ya no se ofrece
# A igual parecido sale antes el de la liga más seguida
TOP = ("eng.1 esp.1 ita.1 ger.1 fra.1 ecu.1 arg.1 bra.1 por.1 ned.1 mex.1 usa.1 col.1 uru.1 chi.1 per.1 par.1 bol.1 ven.1 bel.1 tur.1 "
       "sco.1 gre.1 ksa.1 uefa.champions uefa.europa uefa.europa.conf").split()
MEN, WOMEN = "Selección", "Selección femenina"
MORE = {"eng.4": ("Inglaterra", "League Two"), "sco.2": ("Escocia", "Championship")}   # sin partidos en la página, pero con equipos
NBA = dict(x.split(":") for x in (
    "ATL:Atlanta Hawks|BKN:Brooklyn Nets|BOS:Boston Celtics|CHA:Charlotte Hornets|CHI:Chicago Bulls|CLE:Cleveland Cavaliers|DAL:Dallas Mavericks|"
    "DEN:Denver Nuggets|DET:Detroit Pistons|GS:Golden State Warriors|HOU:Houston Rockets|IND:Indiana Pacers|LAC:LA Clippers|LAL:Los Angeles Lakers|"
    "MEM:Memphis Grizzlies|MIA:Miami Heat|MIL:Milwaukee Bucks|MIN:Minnesota Timberwolves|NO:New Orleans Pelicans|NY:New York Knicks|"
    "OKC:Oklahoma City Thunder|ORL:Orlando Magic|PHI:Philadelphia 76ers|PHX:Phoenix Suns|POR:Portland Trail Blazers|SA:San Antonio Spurs|"
    "SAC:Sacramento Kings|TOR:Toronto Raptors|UTAH:Utah Jazz|WSH:Washington Wizards").split("|"))

# Cómo lo escribiría alguien en español, o por su apodo, cuando ESPN lo llama de otra forma. Por palabra del nombre...
WORDS = dict(x.split(":") for x in (
    "New:nueva nuevo|Philadelphia:filadelfia|Prague:praga|Athens:atenas|Belgrade:belgrado|Warsaw:varsovia|Kyiv:kiev|Hamburg:hamburgo|Cologne:colonia koln|"
    "Salzburg:salzburgo|United:utd|Brugge:brujas|Bucharest:bucarest|Sofia:sofía|Moscow:moscú|Lisbon:lisboa|Vienna:viena|Zurich:zúrich|Basel:basilea|"
    "Geneva:ginebra|Copenhagen:copenhague|København:copenhague copenhagen|Turin:turín|Marseille:marsella olympique|Lyon:olympique|Nice:niza|"
    "Strasbourg:estrasburgo|Napoli:nápoles|Genoa:génova|Fiorentina:florencia|Venezia:venecia|Torino:turín|Porto:oporto|Antwerp:amberes|Gent:gante|"
    "Liege:lieja|Mainz:maguncia|Dynamo:dinamo|Shakhtar:shajtar|Crete:creta|Islands:islas").split("|"))
# ...o por el nombre entero
NAMES = dict(x.split(":") for x in (
    "Barcelona:barça|Internazionale:inter milan|Athletic Club:bilbao|Tottenham Hotspur:spurs|Wolverhampton Wanderers:wolves|"
    "Paris Saint-Germain:psg|Sporting CP:lisboa|Benfica:lisboa|Red Star Belgrade:estrella roja crvena zvezda|"
    "Olympiacos:olimpiakos olympiakos|Heart of Midlothian:hearts|Liga de Quito:ldu ldq liga deportiva universitaria|Barcelona SC:bsc guayaquil|"
    "Independiente del Valle:idv|Atlético-MG:mineiro|Athletico-PR:paranaense|Guadalajara:chivas|Monterrey:rayados|América:aguilas|"
    "Atlético Junior:barranquilla|LAFC:los angeles|LA Galaxy:los angeles|Deportivo:coruña|"
    "Philadelphia 76ers:sixers|Cleveland Cavaliers:cavs|Dallas Mavericks:mavs|LA Clippers:los angeles|New England Patriots:pats|"
    "Tampa Bay Buccaneers:bucs|San Francisco 49ers:niners|Arizona Diamondbacks:dbacks|"
    "Netherlands:holanda|Czechia:república checa|Türkiye:turkey|United States:eeuu usa|Republic of Ireland:irlanda eire|Chinese Taipei:taipei|"
    "Ivory Coast:cote d'ivoire|Congo DR:zaire").split("|"))
# Las selecciones salen con su nombre en español (el de ESPN también sirve para buscarlas); las que se escriben igual no hacen falta
SPANISH = dict(x.split(":") for x in (
    "Afghanistan:Afganistán|Algeria:Argelia|American Samoa:Samoa Americana|Anguilla:Anguila|Antigua and Barbuda:Antigua y Barbuda|Azerbaijan:Azerbaiyán|"
    "Bahrain:Baréin|Bangladesh:Bangladés|Belarus:Bielorrusia|Belgium:Bélgica|Belize:Belice|Benin:Benín|Bermuda:Bermudas|Bhutan:Bután|Bonaire:Bonaire|"
    "Bosnia-Herzegovina:Bosnia y Herzegovina|Botswana:Botsuana|Brazil:Brasil|British Virgin Islands:Islas Vírgenes Británicas|Cambodia:Camboya|"
    "Cameroon:Camerún|Canada:Canadá|Cape Verde:Cabo Verde|Cayman Islands:Islas Caimán|Central African Republic:República Centroafricana|"
    "Chinese Taipei:Taiwán|Comoros:Comoras|Congo:Congo|Congo DR:República Democrática del Congo|Cook Islands:Islas Cook|Croatia:Croacia|Curaçao:Curazao|"
    "Cyprus:Chipre|Czechia:Chequia|Denmark:Dinamarca|Djibouti:Yibuti|Dominican Republic:República Dominicana|Egypt:Egipto|England:Inglaterra|"
    "Equatorial Guinea:Guinea Ecuatorial|Eswatini:Esuatini|Ethiopia:Etiopía|Faroe Islands:Islas Feroe|Fiji:Fiyi|Finland:Finlandia|France:Francia|"
    "French Guiana:Guayana Francesa|Gabon:Gabón|Germany:Alemania|Greece:Grecia|Grenada:Granada|Guadeloupe:Guadalupe|Haiti:Haití|Hungary:Hungría|"
    "Iceland:Islandia|Iran:Irán|Iraq:Irak|Italy:Italia|Ivory Coast:Costa de Marfil|Japan:Japón|Jordan:Jordania|Kazakhstan:Kazajistán|Kenya:Kenia|"
    "Kyrgyz Republic:Kirguistán|Latvia:Letonia|Lebanon:Líbano|Lesotho:Lesoto|Libya:Libia|Lithuania:Lituania|Luxembourg:Luxemburgo|Macau:Macao|"
    "Malawi:Malaui|Malaysia:Malasia|Maldives:Maldivas|Martinique:Martinica|Mauritius:Mauricio|Mexico:México|Moldova:Moldavia|Morocco:Marruecos|"
    "Netherlands:Países Bajos|New Caledonia:Nueva Caledonia|New Zealand:Nueva Zelanda|Niger:Níger|North Korea:Corea del Norte|"
    "North Macedonia:Macedonia del Norte|Northern Ireland:Irlanda del Norte|Norway:Noruega|Oman:Omán|Pakistan:Pakistán|Palestine:Palestina|Panama:Panamá|"
    "Papua New Guinea:Papúa Nueva Guinea|Peru:Perú|Philippines:Filipinas|Poland:Polonia|Qatar:Catar|Republic of Ireland:Irlanda|Romania:Rumanía|"
    "Russia:Rusia|Rwanda:Ruanda|Sao Tome and Principe:Santo Tomé y Príncipe|Saudi Arabia:Arabia Saudita|Scotland:Escocia|Singapore:Singapur|"
    "Sint Maarten:San Martín (Países Bajos)|Slovakia:Eslovaquia|Slovenia:Eslovenia|Solomon Islands:Islas Salomón|South Africa:Sudáfrica|South Korea:Corea del Sur|"
    "South Sudan:Sudán del Sur|Spain:España|St. Kitts and Nevis:San Cristóbal y Nieves|St. Lucia:Santa Lucía|St. Martin:San Martín (Francia)|"
    "St. Vincent and the Grenadines:San Vicente y las Granadinas|Sudan:Sudán|Suriname:Surinam|Sweden:Suecia|Switzerland:Suiza|Syria:Siria|Tahiti:Tahití|"
    "Tajikistan:Tayikistán|Tanzania:Tanzania|Thailand:Tailandia|Timor-Leste:Timor Oriental|Trinidad and Tobago:Trinidad y Tobago|Tunisia:Túnez|"
    "Turkmenistan:Turkmenistán|Turks and Caicos Islands:Islas Turcas y Caicos|Türkiye:Turquía|US Virgin Islands:Islas Vírgenes de EE. UU.|Ukraine:Ucrania|"
    "United Arab Emirates:Emiratos Árabes Unidos|United States:Estados Unidos|Uzbekistan:Uzbekistán|Wales:Gales|Zimbabwe:Zimbabue").split("|"))
BACK = defaultdict(list)
for _short, _name in ALIAS.items():
    BACK[_name].append(_short)


def _plain(t: str) -> list:
    """Las palabras de un nombre como las compara la página: en minúsculas, sin tildes ni signos."""
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"['’.]", "", t)).split()


def other(name: str, shown: str = "") -> str:
    """Otras palabras por las que buscarlo, sin las que ya encuentra el nombre que se ve (basta con el principio de cada una)."""
    more = [name] if shown else [v for k, v in WORDS.items() if re.search(rf"\b{k}\b", name)]
    out = [w for t in [NAMES.get(name, ""), *BACK.get(name, ()), *more] for w in _plain(t)]
    return " ".join(w for w in dict.fromkeys(out) if len(w) > 1 and not any(x.startswith(w) for x in _plain(shown or name)))


def _leagues() -> dict:
    """Competición de ESPN → [país, nombre], como salen en la página."""
    names = {**MAIN, **NEW}
    return {**{DIV_ESPN[d]: names[d] for d in names if d in DIV_ESPN}, **{s: k for k, s in espn_soccer.SLUGS.items()}, **MORE}


def soccer() -> tuple[list, list]:
    """Las competiciones [país, nombre, clave de ESPN] y los equipos [número, nombre, competición, otros nombres, 1 si no tiene escudo]."""
    leagues, seen = _leagues(), defaultdict(list)
    old = (datetime.now(timezone.utc) - timedelta(days=KEEP)).isoformat()
    for f in (DATA / "espn_soccer").glob("*.json"):
        if f.stem not in leagues:
            continue
        for r in espn_soccer._load(f.stem)["events"].values():
            for s in ("home", "away"):
                if str(r.get(f"{s}_id") or "").isdigit() and r["date"] > old:
                    seen[r[f"{s}_id"]].append((r["date"], f.stem, r[s], bool(r.get(f"{s}_logo"))))
    men, women = set(espn_soccer.POOLS["selecciones"]), set(espn_soccer.POOLS["selecciones_fem"])
    order = [s for s in TOP if s in leagues] + sorted(set(leagues) - set(TOP))
    lines = [[*leagues[s], s] for s in order]
    kinds = {k: len(lines) + i for i, k in enumerate((MEN, WOMEN))}
    out = []
    for i, games in seen.items():
        games.sort(reverse=True)
        name, crest = games[0][2], any(g[3] for g in games)
        last = Counter(g[1] for g in games[:12])   # dónde juega ahora: manda la liga sobre las copas
        slug = max(last, key=lambda s: (s.count(".") == 1 and s[-1].isdigit(), last[s], s))
        # sin escudo son casi todos de las primeras rondas de una copa: fuera, salvo en Asia y África, donde ESPN no los tiene
        if re.search(r"All-Stars|^(Winner|Loser|TBD)\b", name) or not (crest or slug.startswith(("afc.", "caf."))):
            continue
        where = kinds[MEN] if slug in men else kinds[WOMEN] if slug in women else order.index(slug)
        rank = 0 if where < len(TOP) else 1 if where == kinds[MEN] else 3 if where == kinds[WOMEN] or "Femen" in leagues[slug][1] else 2
        shown = SPANISH.get(name, name) if where >= len(lines) else name
        out.append(((rank, where, " ".join(_plain(shown)), int(i)), [int(i), shown, where, other(name, shown if where >= len(lines) else ""), *([] if crest else [1])]))
    return [*lines, [MEN, ""], [WOMEN, ""]], [r if r[3] or len(r) > 4 else r[:3] for _, r in sorted(out, key=lambda x: x[0])]


def us(sport: str) -> list:
    """Los de una liga de Estados Unidos: [abreviatura, nombre, otros nombres]."""
    names = dict(NBA)
    if sport != "nba":
        games = [g for g in us_sports.load(sport)["games"].values() if g.get("season_type") == 2]   # en la temporada regular: sin el Juego de las Estrellas
        n = Counter((g[s], g.get(f"{s}_name")) for g in games for s in ("home", "away"))
        names = {a: t for (a, t), c in sorted(n.items(), key=lambda x: x[1]) if t and c > 9}
    return [[a, t, *([other(t)] if other(t) else [])] for a, t in sorted(names.items(), key=lambda x: x[1])]


def run() -> None:
    leagues, teams = soccer()
    page = {"l": leagues, "futbol": teams, **{s: us(s) for s in ("nba", "nfl", "nhl", "mlb")}}
    write_json(FILE, page)
    print(f"Buscador: {len(teams)} equipos de fútbol y {sum(len(page[s]) for s in ('nba', 'nfl', 'nhl', 'mlb'))} de NBA, NFL, NHL y MLB")


if __name__ == "__main__":
    run()
