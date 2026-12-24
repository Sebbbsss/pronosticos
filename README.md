# Xpecta99 · Solo datos.

Página personal de pronósticos basados solo en estadística: fútbol, NBA, NFL, NHL, MLB y tenis.
https://sebbbsss.github.io/pronosticos/

- `src/`: descarga de datos y modelos (Python). `run_all.py` corre todo y genera `site/data/*.json`
- `site/`: la página (HTML + JS, sin servidor). `data/historial-AAAA-MM.json` trae lo jugado cada día de ese mes para el Calendario
- `config/`: ligas fijadas, casas y ajustes medidos con backtest
- `data/`: lo descargado y lo propio (Historial, seguimiento del modelo, valor de cierre)
- `.github/workflows/`: `reloj.yml` lanza `actualizar.yml` cada hora entre las 06:00 y las 23:00 de Ecuador; esta corre los
  modelos, guarda los datos y publica en GitHub Pages

## De qué depende y qué pasa si falla

Todas las fuentes son gratis y cualquiera puede caerse, cambiar o cerrarse. Toda descarga pasa por `src/net.py` (esperas
cortas, reintentos, un tope de tiempo por fuente y otro para toda la actualización), y lo último bueno queda guardado en `data/`.

| Fuente | Para qué | Si no responde |
|---|---|---|
| ESPN | calendario, resultados y estadísticas de todos los deportes; marcador en vivo | lo guardado, y `src/respaldo.py`: NHL y MLB (sus propias ligas), nflverse (NFL), The Odds API (NBA), API-Football (fútbol) |
| football-data.co.uk | 33 ligas de fútbol: resultados, cuotas (dos veces por semana) y estadísticas | lo guardado; el calendario, los resultados y las cuotas (DraftKings) también están en ESPN |
| TheSportsDB, Wikipedia | ligas y copas que las otras no traen; de TheSportsDB, también el marcador en vivo | lo guardado |
| The Odds API | cuotas de varias casas (500 créditos al mes) | sin cuotas de hoy no se marca «value»; las probabilidades siguen |
| API-Football | ligas que faltan y respaldo del fútbol (100 consultas al día) | lo guardado |

El tenis no tiene respaldo gratis. El Historial espera un resultado hasta 21 días antes de darlo por perdido y guarda una copia
de la actualización anterior (`*.bak`).

## Correr en local

```powershell
.\.venv\Scripts\python src\run_all.py
.\.venv\Scripts\python -m http.server 8000 -d site
```
