# Pronósticos estadísticos

Página personal de pronósticos basados solo en estadística: NBA y fútbol (NFL, MLB, NHL y tenis en camino).

- `src/` — descarga de datos y modelos (Python)
  - `nba_data.py` / `nba_model.py` — ESPN (sin clave): equipos, 1ª mitad y props de jugadores
  - `football.py` — football-data.co.uk (sin clave): goles (Dixon-Coles + xG), córners, tarjetas, tiros
  - `run_all.py` — corre todo y genera `site/data/*.json`
- `site/` — la página (HTML + JS, sin servidor)
- `config/ligas_futbol.yaml` — ligas fijadas de Flashscore con prioridad
- `.github/workflows/actualizar.yml` — se ejecuta solo 5 veces al día en GitHub Actions y publica en GitHub Pages

Correr en local:

```powershell
.\.venv\Scripts\python src\run_all.py
.\.venv\Scripts\python -m http.server 8000 -d site
```
