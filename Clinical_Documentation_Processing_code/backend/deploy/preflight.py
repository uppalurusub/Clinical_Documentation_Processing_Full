"""Environment preflight: is this machine ready to run the pilot?

    python -m backend.deploy.preflight                  # local checks (no network)
    python -m backend.deploy.preflight --load-model      # also load the embedding model (downloads once)
    python -m backend.deploy.preflight --online          # also check the OpenRouter key (no tokens used)

Each check is PASS, WARN (pilot can run, with a limitation) or FAIL (fix before the pilot).
Result: outputs/deploy/preflight_<time>.json (inside the configured outputs folder).
"""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata as md
import json
import platform
import shutil
import socket
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from backend.core.paths import PROJECT_ROOT

PACKAGES = [  # (distribution, import name, required)
    ("fastapi", "fastapi", True), ("uvicorn", "uvicorn", True), ("pydantic", "pydantic", True),
    ("pydantic-settings", "pydantic_settings", True), ("python-multipart", "multipart", True),
    ("httpx", "httpx", True), ("PyYAML", "yaml", True), ("pymupdf", "pymupdf", True),
    ("chromadb", "chromadb", True), ("langgraph", "langgraph", True), ("numpy", "numpy", True),
    ("sentence-transformers", "sentence_transformers", False), ("scikit-learn", "sklearn", False),
    ("pdfplumber", "pdfplumber", False), ("python-docx", "docx", False), ("python-pptx", "pptx", False),
    ("pytest", "pytest", False),
]
CONFIG_FILES = ["project.yaml", "requirements.yaml", "kpis.yaml", "pricing.yaml", "prompts.yaml",
                "abbreviations.yaml", "demo.yaml", "defects.yaml", "roadmap.yaml"]


@dataclass
class Check:
    name: str
    status: str          # PASS | WARN | FAIL
    detail: str


def _version(dist: str) -> str | None:
    try:
        return md.version(dist)
    except md.PackageNotFoundError:
        return None


def run_checks(load_model: bool = False, online: bool = False) -> list[Check]:
    out: list[Check] = []
    add = lambda n, ok, d, warn=False: out.append(Check(n, "PASS" if ok else ("WARN" if warn else "FAIL"), d))  # noqa: E731

    v = sys.version_info
    add("python", (3, 10) <= v[:2] <= (3, 13), f"{platform.python_version()} ({sys.executable})",
        warn=v[:2] > (3, 13))
    for dist, mod, required in PACKAGES:
        ver = _version(dist)
        ok = ver is not None and importlib.util.find_spec(mod) is not None
        add(f"package {dist}", ok, ver or "not installed - pip install -r requirements.txt", warn=not required)

    env = PROJECT_ROOT / ".env"
    add(".env file", env.exists(), str(env) if env.exists() else "missing - run python -m backend.deploy.configure",
        warn=True)
    try:
        from backend.core.settings import Settings
        s = Settings()
        add("settings load", True, f"environment={s.environment}, version={s.app_version}")
    except Exception as exc:                                    # noqa: BLE001
        add("settings load", False, str(exc).splitlines()[0][:300])
        return out
    add("environment is pilot", s.environment == "pilot", s.environment, warn=True)

    import yaml
    bad = []
    for f in CONFIG_FILES:
        try:
            yaml.safe_load((s.config_dir / f).read_text(encoding="utf-8"))
        except Exception as exc:                                # noqa: BLE001
            bad.append(f"{f}: {str(exc).splitlines()[0][:80]}")
    add("config files", not bad, "; ".join(bad) or f"{len(CONFIG_FILES)} YAML files parse")
    try:
        from backend.core.config_loader import load_project_config
        from backend.planning import validate
        rep = validate(load_project_config(s.config_dir))
        add("requirements config", rep.passed, "valid" if rep.passed else "; ".join(rep.errors[:3]))
    except Exception as exc:                                    # noqa: BLE001
        add("requirements config", False, str(exc)[:200])

    for label, d in (("uploads", s.uploads_dir), ("outputs", s.outputs_dir),
                     ("vector store", s.vector_store_dir), ("backups", s.backup_dir)):
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
            probe = Path(d) / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            add(f"storage {label} writable", True, str(d))
        except OSError as exc:
            add(f"storage {label} writable", False, f"{d}: {exc}")
    inside_code = s.storage_dir is not None and str(Path(s.storage_dir).resolve()).startswith(str(PROJECT_ROOT.resolve()))
    add("storage outside code folder", s.storage_dir is not None and not inside_code,
        f"{s.storage_dir or 'CNLP_STORAGE_DIR not set'}" + (" (inside the project folder: keep it when upgrading)"
                                                         if inside_code else ""), warn=True)
    free = shutil.disk_usage(s.outputs_dir).free
    add("disk space", free > 2 * 1024 ** 3, f"{free / 1024 ** 3:.1f} GB free", warn=free > 200 * 1024 ** 2)

    from backend.deploy.storage import StorageLock
    other = StorageLock(s).holder()
    add("storage not in use", other is None,
        "free" if other is None else f"used by {other.get('owner')} pid {other.get('pid')} (server running?)", warn=True)
    with socket.socket() as sock:
        free_port = sock.connect_ex((s.host if s.host != "0.0.0.0" else "127.0.0.1", s.port)) != 0
    add("port free", free_port, f"{s.host}:{s.port}" + ("" if free_port else " in use (server already running?)"),
        warn=True)

    pdfs = list(Path(s.dataset_dir).rglob("*.pdf"))
    add("demo dataset", bool(pdfs), f"{len(pdfs)} PDFs in {s.dataset_dir}" if pdfs else
        "missing - python -m backend.dataset.generate_dataset", warn=True)
    ev = Path(s.evaluation_dir) / "evaluation_set.json"
    add("evaluation set", ev.exists(), str(ev) if ev.exists() else "missing - python -m backend.evaluation.dataset",
        warn=True)

    if s.embedding_provider == "sentence_transformers":
        name = s.embedding_model.replace("/", "_")
        cache = Path(s.embedding_cache_dir)
        cached = cache.exists() and any(name in p.name or s.embedding_model.split("/")[-1] in p.name
                                        for p in cache.rglob("*") if p.is_dir())
        add("embedding model cached", cached, f"{s.embedding_model} in {cache}" if cached else
            "not downloaded yet - run with --load-model once while online", warn=True)
        if load_model:
            from backend.vectorstore.embeddings import build_embedder
            emb = build_embedder(s)
            ok = emb.provider == "sentence_transformers"
            add("embedding model loads", ok, f"{emb.model_name} dim {emb.dim}" if ok else
                f"fell back to {emb.provider}: {getattr(emb, 'load_error', '')}")
    else:
        add("semantic embeddings", False, f"provider is {s.embedding_provider} (lexical only)", warn=True)

    add("OpenRouter API key set", bool(s.openrouter_api_key),
        "set (hidden)" if s.openrouter_api_key else "missing - answers use the extractive fallback", warn=True)
    if online and s.openrouter_api_key:
        import httpx
        try:
            r = httpx.get(f"{s.openrouter_base_url.rstrip('/')}/key", timeout=15,
                          headers={"Authorization": f"Bearer {s.openrouter_api_key}"})
            data = r.json().get("data", {}) if r.status_code == 200 else {}
            limit = data.get("limit_remaining")
            add("OpenRouter key valid", r.status_code == 200,
                f"HTTP {r.status_code}" + (f", credit remaining {limit}" if limit is not None else ""))
        except httpx.HTTPError as exc:
            add("OpenRouter key valid", False, f"not reachable: {exc}")
    return out


def summarize(checks: list[Check]) -> dict:
    counts = {k: sum(c.status == k for c in checks) for k in ("PASS", "WARN", "FAIL")}
    return {"at": datetime.now(timezone.utc).isoformat(), "host": socket.gethostname(),
            "platform": platform.platform(terse=True), "ready": counts["FAIL"] == 0, "counts": counts,
            "checks": [asdict(c) for c in checks]}


def preflight(load_model: bool = False, online: bool = False, save: bool = True) -> dict:
    result = summarize(run_checks(load_model, online))
    if save:
        try:
            from backend.core.settings import Settings
            out = Path(Settings().outputs_dir) / "deploy"
            out.mkdir(parents=True, exist_ok=True)
            path = out / f"preflight_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json"
            path.write_text(json.dumps(result, indent=2), encoding="utf-8")
            result["file"] = str(path)
        except Exception:                                       # noqa: BLE001 - settings failure already reported
            pass
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Check this machine before the pilot")
    ap.add_argument("--load-model", action="store_true", help="Load the embedding model (downloads once)")
    ap.add_argument("--online", action="store_true", help="Check the OpenRouter key (no tokens used)")
    a = ap.parse_args()
    r = preflight(a.load_model, a.online)
    for c in r["checks"]:
        print(f"[{c['status']}] {c['name']:<30} {c['detail']}")
    print(f"\n{'READY' if r['ready'] else 'NOT READY'}: {r['counts']}" + (f" -> {r.get('file')}" if r.get("file") else ""))
    return 0 if r["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
