"""Write the final application configuration (.env) from the pilot template.

    python -m backend.deploy.configure                                   # .env from config/pilot.env
    python -m backend.deploy.configure --storage D:\\ClinicalNLP\\storage --port 8000
    python -m backend.deploy.configure --set CNLP_LOG_LEVEL=DEBUG --set CNLP_RAG_TOP_K=4
    python -m backend.deploy.configure --show                            # effective settings, key hidden

* Starts from config/pilot.env (the finalized pilot values).
* Keeps OPENROUTER_API_KEY from the current .env or the environment - the key is never printed.
* The previous .env is kept as .env.bak_<time>.
* Loads the result with the real Settings class, so a bad value fails here, not on pilot day.
* Creates the storage folders.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from backend.core.paths import PROJECT_ROOT

TEMPLATE = PROJECT_ROOT / "config" / "pilot.env"
KEY = "OPENROUTER_API_KEY"
LINE = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=(.*)$")


def read_env(path: Path) -> dict[str, str]:
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("#"):
                continue
            m = LINE.match(line)
            if m:
                out[m.group(1)] = m.group(2).split(" #")[0].strip()
    return out


def render(template: str, values: dict[str, str]) -> str:
    """Replace values in the template, keeping its comments; append keys the template lacks."""
    done, lines = set(), []
    for line in template.splitlines():
        m = LINE.match(line)
        if m and m.group(1) in values:
            k = m.group(1)
            comment = ""
            if " #" in m.group(2) and not line.lstrip().startswith("#"):
                comment = "  #" + m.group(2).split(" #", 1)[1]
            lines.append(f"{k}={values[k]}{comment}")
            done.add(k)
        else:
            lines.append(line)
    extra = [k for k in values if k not in done]
    if extra:
        lines += ["", "# --- set by configure ---"] + [f"{k}={values[k]}" for k in extra]
    return "\n".join(lines) + "\n"


def configure(storage: str | None = None, host: str | None = None, port: int | None = None,
              sets: list[str] | None = None, env_path: Path = PROJECT_ROOT / ".env",
              template: Path = TEMPLATE) -> dict:
    values: dict[str, str] = {}
    if storage:
        values["CNLP_STORAGE_DIR"] = storage
    if host:
        values["CNLP_HOST"] = host
    if port:
        values["CNLP_PORT"] = str(port)
    for item in sets or []:
        k, _, v = item.partition("=")
        if not k or not _:
            raise SystemExit(f"--set needs KEY=VALUE, got {item!r}")
        values[k.strip()] = v.strip()
    key = os.environ.get(KEY) or read_env(env_path).get(KEY)
    if key and KEY not in values:
        values[KEY] = key

    text = render(template.read_text(encoding="utf-8"), values)
    # validate before touching the real .env
    from backend.core.settings import Settings
    tmp = env_path.with_name(".env.configure_check")
    tmp.write_text(text, encoding="utf-8")
    try:
        s = Settings(_env_file=tmp)
    finally:
        tmp.unlink(missing_ok=True)

    backup = None
    if env_path.exists():
        backup = env_path.with_name(f".env.bak_{datetime.now():%Y%m%d_%H%M%S}")
        shutil.copy2(env_path, backup)
    env_path.write_text(text, encoding="utf-8")
    for d in (s.uploads_dir, s.outputs_dir, s.vector_store_dir, s.backup_dir, s.embedding_cache_dir):
        Path(d).mkdir(parents=True, exist_ok=True)
    return {"env_file": str(env_path), "previous_env": str(backup) if backup else None,
            "environment": s.environment, "storage_dir": str(s.storage_dir), "uploads_dir": str(s.uploads_dir),
            "outputs_dir": str(s.outputs_dir), "vector_store_dir": str(s.vector_store_dir),
            "backup_dir": str(s.backup_dir), "url": f"http://{s.host}:{s.port}",
            "embedding": f"{s.embedding_provider}:{s.embedding_model}", "llm_model": s.llm_model,
            "api_key_set": bool(s.openrouter_api_key)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Write .env from the pilot configuration")
    ap.add_argument("--storage", help="Folder for all persistent data (default: storage/ in the project)")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="Override any setting")
    ap.add_argument("--show", action="store_true", help="Print the effective settings and exit")
    a = ap.parse_args()
    if a.show:
        from backend.api.routers.system import effective_config
        from backend.core.settings import Settings
        print(json.dumps(effective_config(Settings()), indent=2, default=str))
        return 0
    r = configure(a.storage, a.host, a.port, a.set)
    for k, v in r.items():
        print(f"{k:<17} {v}")
    if not r["api_key_set"]:
        print(f"\nNo {KEY} yet: add it to .env (answers fall back to extractive quotes without it).",
              file=sys.stderr)
    print("\nNext: python -m backend.deploy.preflight")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
