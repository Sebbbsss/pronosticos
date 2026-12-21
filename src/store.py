"""Guardado por mes: los meses pasados no cambian y git no guarda copias nuevas en cada actualización."""
from __future__ import annotations

import json
from pathlib import Path


def load(folder: Path, legacy: Path | None = None) -> tuple[dict, dict]:
    """Devuelve (items por id, fechas consultadas)."""
    items, fetched = {}, {}
    if legacy and legacy.exists():  # formato viejo: un solo archivo
        old = json.loads(legacy.read_text(encoding="utf-8"))
        items = old.get("games") or old.get("matches") or {}
        fetched = old.get("fetched", {})
    if folder.exists():
        for f in sorted(folder.glob("20*.json")):
            items.update(json.loads(f.read_text(encoding="utf-8")))
        ff = folder / "fetched.json"
        if ff.exists():
            fetched.update(json.loads(ff.read_text(encoding="utf-8")))
    return items, fetched


def save(folder: Path, items: dict, fetched: dict, legacy: Path | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    months: dict[str, dict] = {}
    for k, v in items.items():
        months.setdefault(v["date"][:7], {})[k] = v
    for m, rows in months.items():
        f = folder / f"{m}.json"
        txt = json.dumps(dict(sorted(rows.items())), ensure_ascii=False, separators=(",", ":"))
        if not f.exists() or f.read_text(encoding="utf-8") != txt:
            f.write_text(txt, encoding="utf-8")
    (folder / "fetched.json").write_text(json.dumps(dict(sorted(fetched.items())), separators=(",", ":")), encoding="utf-8")
    if legacy and legacy.exists():
        legacy.unlink()
