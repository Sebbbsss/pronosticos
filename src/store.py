"""Guardado por mes: los meses pasados no cambian y git no guarda copias nuevas en cada actualización."""
from __future__ import annotations

import json
from pathlib import Path

from common import intact, read_json, write_text


def load(folder: Path, legacy: Path | None = None) -> tuple[dict, dict]:
    """Devuelve (items por id, fechas consultadas)."""
    items, fetched = {}, {}
    if legacy and legacy.exists():  # formato viejo: un solo archivo
        old = read_json(legacy, {})
        items = old.get("games") or old.get("matches") or {}
        fetched = old.get("fetched", {})
    lost = set()
    if folder.exists():
        for f in sorted(folder.glob("20*.json")):
            rows = read_json(f)
            good = intact(rows, "date") if isinstance(rows, dict) else {}
            items.update(good)
            if not isinstance(rows, dict) or len(good) < len(rows):
                lost.add(f.stem)
        fetched.update(read_json(folder / "fetched.json", {}))
    if lost:   # un mes dañado se vuelve a descargar: sus días dejan de estar consultados
        fetched = {d: t for d, t in fetched.items() if d[:7] not in lost}
    return items, fetched


def save(folder: Path, items: dict, fetched: dict, legacy: Path | None = None) -> None:
    months: dict[str, dict] = {}
    for k, v in items.items():
        months.setdefault(v["date"][:7], {})[k] = v
    for m, rows in months.items():
        f = folder / f"{m}.json"
        txt = json.dumps(dict(sorted(rows.items())), ensure_ascii=False, separators=(",", ":"))
        if not f.exists() or f.read_bytes() != txt.encode("utf-8"):
            write_text(f, txt)
    for f in folder.glob("20*.json"):
        if f.stem not in months:   # su único partido se aplazó o se borró: si se queda el archivo, volvería a salir
            f.unlink()
    write_text(folder / "fetched.json", json.dumps(dict(sorted(fetched.items())), separators=(",", ":")))
    if legacy and legacy.exists():
        legacy.unlink()
