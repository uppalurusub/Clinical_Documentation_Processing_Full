"""Tiny file-based store: JSON records and CSV tables under outputs/. No database."""
from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import time
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .paths import OUTPUTS_DIR


def _to_jsonable(obj: Any) -> Any:
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Not JSON serialisable: {type(obj)}")


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> Path:
    """Write to a temporary file in the same folder, flush it to disk, then rename it over the target.
    A crash or power cut leaves either the old file or the new one - never half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(10):          # Windows: the target may be open in a reader for a moment
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05 * (attempt + 1))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


class FileStore:
    def __init__(self, root: Path = OUTPUTS_DIR):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, *parts: str) -> Path:
        p = self.root.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    # ---- JSON ----
    def save_json(self, data: Any, *parts: str) -> Path:
        return atomic_write_text(self.path(*parts),
                                 json.dumps(data, indent=2, ensure_ascii=False, default=_to_jsonable))

    def load_json(self, *parts: str) -> Any:
        return json.loads(self.path(*parts).read_text(encoding="utf-8"))

    def list_json(self, folder: str) -> list[Path]:
        d = self.root / folder
        return sorted(d.glob("*.json")) if d.exists() else []

    # ---- JSON Lines (one record per line, e.g. chunks) ----
    def save_jsonl(self, records: Iterable[Any], *parts: str) -> Path:
        text = "".join(json.dumps(r, ensure_ascii=False, default=_to_jsonable) + "\n" for r in records)
        return atomic_write_text(self.path(*parts), text)

    def load_jsonl(self, *parts: str) -> list[Any]:
        p = self.root.joinpath(*parts)
        if not p.exists():
            return []
        lines = [line for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        out = []
        for i, line in enumerate(lines):
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                if i == len(lines) - 1:      # a line cut off by a crash while appending: skip it
                    break
                raise
        return out

    # ---- CSV ----
    def save_csv(self, rows: Iterable[dict[str, Any]], *parts: str) -> Path:
        rows = list(rows)
        buf = io.StringIO()
        if rows:
            writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        return atomic_write_text(self.path(*parts), buf.getvalue())

    # ---- Text / Markdown ----
    def save_text(self, text: str, *parts: str) -> Path:
        return atomic_write_text(self.path(*parts), text)
