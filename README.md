# Xpecta99 · Solo datos.

Página personal de pronósticos basados solo en estadística: fútbol, NBA, NFL, NHL, MLB y tenis.
https://sebbbsss.github.io/pronosticos/

- `src/`: descarga de datos y modelos (Python). `run_all.py` corre todo y genera `site/data/*.json`
- `site/`: la página (HTML + JS, sin servidor). `data/historial-AAAA-MM.json` trae lo jugado cada día de ese mes para el Calendario
  `data/form.json` los últimos partidos de cada equipo y sus enfrentamientos (`src/form.py`: salen de los resultados ya guardados;
  a ESPN solo se le pide, una vez por partido, lo que jugaron entre ellos otros años) y `data/tables.json` la tabla de posiciones
  de las ligas que juegan esos días (`src/standings.py`: la oficial de ESPN o, donde ESPN no la tiene, calculada con los resultados
  guardados; la última buena queda 4 días en `data/standings.json`). `data/teams.json` son los equipos del buscador
- `config/`: ligas fijadas, casas y ajustes medidos con backtest
- `data/`: lo descargado y lo propio (Historial, seguimiento del modelo, valor de cierre)
- `.github/workflows/`: `reloj.yml` lanza `actualizar.yml` cada hora entre las 06:00 y las 23:00 de Ecuador; esta corre los
  modelos, guarda los datos y publica en GitHub Pages

## De qué depende y qué pasa si falla

Todas las fuentes son gratis y cualquiera puede caerse, cambiar o cerrarse. Toda descarga pasa por `src/net.py` (esperas
cortas, reintentos, un tope de tiempo por fuente y otro para toda la actualización), y lo último bueno queda guardado en `data/`.

| Fuente | Para qué | Si no responde |
|---|---|---|
| ESPN | calendario, resultados, estadísticas, tablas de posiciones y fotos de todos los deportes; marcador en vivo y, en el buscador, cuándo vuelve a jugar un equipo | lo guardado, y `src/respaldo.py`: NHL y MLB (sus propias ligas), nflverse (NFL), The Odds API (NBA), API-Football (fútbol) |
| football-data.co.uk | 33 ligas de fútbol: resultados, cuotas (dos veces por semana) y estadísticas | lo guardado; el calendario, los resultados y las cuotas (DraftKings) también están en ESPN |
| TheSportsDB, Wikipedia | ligas y copas que las otras no traen; de TheSportsDB, también el marcador en vivo (sin el minuto, que la página calcula con la hora de inicio) y los escudos de las ligas que no están en ESPN, y las fotos de los tenistas menos conocidos | lo guardado |
| The Odds API | cuotas de varias casas y lo que paga 1xBet (500 créditos al mes) | sin cuotas de hoy no se marca «value» ni se sabe el precio de 1xBet; las probabilidades siguen |
| API-Football | ligas que faltan, respaldo del fútbol, fotos de los futbolistas y bajas (100 consultas al día) | lo guardado |

El tenis no tiene respaldo gratis. El Historial espera un resultado hasta 21 días antes de darlo por perdido y guarda una copia
de la actualización anterior (`*.bak`).

## Precio de 1xBet en la combinada del día

`src/onexbet.py` busca lo que paga 1xBet, la única casa de las que se usan que está en los datos. Entre los pares que tienen
precio, la combinada de «Todos los mercados» es el que mejor paga para su probabilidad; sin precios, el más probable. La pareja
queda fija con la primera publicación del día, pero en la última hora y media antes del primer partido se vuelven a pedir sus
cuotas y cambian la probabilidad, la mínima y el precio, siempre los tres del mismo momento. El Historial cuenta la mínima de la
primera publicación y apunta al lado lo que pagaba 1xBet entonces.

Para saber si compensa más una sola apuesta, el Historial lleva también una simple al día (`daily.single`): el equipo ganador que
mejor paga 1xBet para su probabilidad, con una cuota justa como la de la combinada. Solo sirve para comparar y no sale en la
portada.

Los 500 créditos del mes se reparten por días de Ecuador (sábado y domingo, el doble) y, antes de elegir la combinada, hasta un
tercio de los de hoy se guarda para preguntar partido a partido. La consulta de antes del partido se hace aunque ya no queden
para ese día (6 créditos como mucho).

## Quarterback de la NFL

`src/quarterbacks.py` dice quién sale: el primero sano de la lista de titulares de ESPN, que en 2025 y 2026 acertó el 96% de las
veces (la última buena queda una semana en `data/nfl_qb.json`; sin ella, el último que jugó y no está de baja, que acierta el
91%). Si no es el que más ha jugado esta temporada, su equipo pierde puntos según la parte de los pases que lanzaba el que falta
(hasta unos 5, más si ataca bien), el rival gana hasta 1.5 y sus compañeros bajan en recepciones, yardas y touchdowns. Los
números están medidos con los partidos desde 2000 (nflverse); al lado de cada uno dice con cuántos.

## Líneas de jugador de la NFL

`src/nfl_lines.py` calcula cuántas veces va a participar cada uno (pesan mucho sus últimos partidos) y lo que saca de cada vez, con
una parte de lo que concede el rival, y lo acerca a la media de la liga. Después descuenta los partidos en blanco (el 18% de los de
un receptor acaban sin una yarda) y los que el quarterback deja a medias. Por eso muchos no tienen L85: ni la línea más baja llega.

Los números salen de las temporadas 2013 a 2026 (nflverse) y se comprueban en temporadas que no vieron. `python src/nfl_fit.py`
los vuelve a medir (un par de minutos) y escribe las tablas `SK` y `QB` para pegarlas en `nfl_lines.py`; conviene lanzarlo al
acabar cada temporada.

Quien juega sin tocar el balón hizo 0, y así se cierra en el Historial, como en las casas; si no jugó, la apuesta se anula. La
ficha del partido no lo dice, así que se le pregunta a ESPN por su alineación (`espn.lineup`).

## Líneas de jugador de la NBA

`src/nba_model.py` multiplica los minutos previstos (memoria de tres partidos) por lo que saca en cada uno (memoria de quince,
acercado a lo normal de la liga) y por parte de lo que concede el rival. Después descuenta los partidos que se le acaban pronto
por lesión, faltas o paliza, que son más si sus minutos varían mucho y en eliminatorias. Sin eso, una L85 pasaba el 84% de las veces.

Los números salen de las temporadas 2020 a 2027 (sportsdataverse, con datos de ESPN) y se comprueban en temporadas que no vieron.
`python src/nba_fit.py` los vuelve a medir (menos de dos minutos) y escribe la tabla `LINES` para pegarla en `nba_model.py`.

## Líneas de jugador de la NHL

`src/nhl_lines.py` multiplica los minutos que está jugando cada uno (memoria de cinco partidos) por lo que saca en cada minuto, que
tiene una memoria distinta según la estadística (de quince partidos en golpes y atajadas a sesenta en goles y puntos) y se acerca a
lo normal de la liga para un delantero o un defensa. Después corrige por el rival, la casa y las eliminatorias; y en golpes, bloqueos
y atajadas también por el estadio, porque en cada uno los apunta gente distinta.

De los porteros sale el que ESPN espera de titular: acertó 29 de 30 a menos de tres horas del partido, y el que jugó el último, 14.
Si ESPN no dice ninguno, sale el último con el aviso «si es titular».

Los números salen de las temporadas 2013 a 2027 (sportsdataverse, con datos de la propia NHL, que coinciden con los de ESPN) y se
comprueban en temporadas que no vieron. `python src/nhl_fit.py` los vuelve a medir (menos de dos minutos) y escribe las tablas `SPOT`
y `LINES` para pegarlas en `nhl_lines.py`.

## Líneas de jugador de fútbol

ESPN dice en la ficha de cada partido qué hizo cada futbolista: tiros, goles, asistencias, faltas, tarjetas y atajadas.
`src/soccer_box.py` pide cada ficha una sola vez, hasta 200 por actualización, y la guarda un año en `data/soccer_box`. Va lo
último, porque ESPN deja de contestar un rato a quien le pregunta demasiado seguido. En algunas competiciones no lleva esa cuenta,
y ahí no hay jugadores.

`src/soccer_lines.py` multiplica lo que hace cada uno por minuto, acercado a lo normal de su puesto y su liga, por los minutos que
suele jugar de titular, y lo corrige por el rival, la casa y los goles que se esperan de cada equipo. A quien entró de suplente se
le suman unos minutos (ESPN no cuenta el descuento, y al final se tira más): sin eso, los suplentes habituales salían hasta un 20%
altos. También dice con qué probabilidad será titular cada uno, por quién jugó, quién se quedó en el banquillo y quién ni eso en
los últimos partidos; en las copas, con menos de cinco días de descanso y después de una pausa larga sabe menos. Con la alineación confirmada salen solo los once.

`src/soccer_players.py` lo junta con las bajas de API-Football (hoy y mañana, unas 12 consultas al día) y escribe
`site/data/players.json`, que la página pide al abrir «Jugadores». Estos mercados no entran en la combinada del día.

Los números salen de los partidos de 2026 y se comprueban en partidos que no vieron. `python src/soccer_fit.py` los vuelve a medir
(un par de minutos) y escribe las tablas `SPOT`, `LINES` y `START` para pegarlas en `soccer_lines.py`.

## Seguimiento de las líneas de jugadores

`src/player_track.py` mira si se cumplen las de fútbol, NBA, NFL y NHL. De cada partido guarda lo último que se publicó antes de empezar y,
en la primera actualización después del final, lo cierra con lo que hizo cada jugador. Sigue, en cada estadística, la línea más alta a la
que la página daba 75% o más; lo que casi nunca llega a tanto (marcar, asistir, ver tarjeta, anotar un touchdown) se cuenta con todos.
Quien no jugó no cuenta y, en el fútbol, quien no salió de titular tampoco. El Historial enseña cuánto decía y cuánto pasó, sin sumar
dinero: las fuentes gratis no dan la cuota de los jugadores.

Las sumas van en `data/history/players_{deporte}.json` y no se borran; de los partidos, solo los últimos (`SHOWN`) se pueden mirar uno por
uno. La página lee `site/data/players_log.json` (las sumas) y, al mirar un deporte, `players_log_{deporte}.json` (sus partidos).

## Fotos de los jugadores

Las de NBA, NFL, NHL y MLB las pide la página a ESPN con el número del jugador. Las de fútbol y tenis las busca `src/photos.py`,
una vez por jugador, y las apunta en `data/photos.json`:

- Fútbol: la plantilla del equipo sale de API-Football (vale 60 días; se piden hasta 8 por actualización, de los partidos de las
  próximas 36 horas, y siempre quedan 55 consultas del día para las bajas y el respaldo). Cada titular se reconoce por el nombre y el dorsal.
- Tenis: ESPN tiene a los más conocidos; los demás se buscan por el nombre en TheSportsDB, 6 por actualización.

Si no está claro de quién es una foto no se pone, y salen las iniciales. No se guarda ninguna imagen: la página las enseña desde
su sitio de origen.

## Buscador

La lupa busca a la vez en los partidos, ligas y jugadores que ya están en la página (los de estos días) y en `data/teams.json`:
los equipos que han jugado en los últimos 400 días, sacados de los resultados guardados (`src/teams.py`, sin consultas). Ahí van
también los apodos y los nombres en español (`WORDS`, `NAMES` y `SPANISH`); para que un equipo se encuentre de otra forma, se
añade ahí. Al tocar un equipo que no juega estos días, la página le pregunta a ESPN por sus tres próximos partidos.

## Correr en local

```powershell
.\.venv\Scripts\python src\run_all.py
.\.venv\Scripts\python -m http.server 8000 -d site
```
