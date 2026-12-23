"""Build the pilot-ready application package (a zip of the code, configuration, data and docs).

    python -m backend.deploy.package                      # dist/clinical_nlp_<version>.zip
    python -m backend.deploy.package --verify dist/clinical_nlp_1.0.0.zip

Included: backend/, config/, scripts/, tests/, docs/, data/dataset, data/evaluation, data/samples,
          requirements.txt, VERSION, README.md, .env.example, pytest.ini
Never included: .env (API key), storage/, outputs/, backups/, uploads, model caches, __pycache__, dist/.
A PACKAGE_MANIFEST.json inside the zip lists every file with its SHA-256 and the package versions the
build was tested with; --verify recomputes the hashes.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.metadata as md
import json
import platform
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from backend.core.paths import PROJECT_ROOT

INCLUDE = ["backend", "config", "scripts", "tests", "docs", "data/dataset", "data/evaluation", "data/samples",
           "requirements.txt", "VERSION", "README.md", ".env.example", "pytest.ini"]
EXCLUDE = ["*/__pycache__/*", "*.pyc", ".env", ".env.*", "*.tmp", "*/.pytest_cache/*", "*.log",
           "storage/*", "outputs/*", "backups/*", "dist/*", "data/uploads/*", "models/*", "*/.storage.lock"]
KEEP_ENV = {".env.example"}
ROOT_NAME = "Clinical_NLP"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect(root: Path = PROJECT_ROOT) -> list[Path]:
    files = []
    for item in INCLUDE:
        p = root / item
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files += [f for f in sorted(p.rglob("*")) if f.is_file()]
    out = []
    for f in files:
        rel = f.relative_to(root).as_posix()
        if rel in KEEP_ENV or not any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("/" + rel, pat) for pat in EXCLUDE):
            out.append(f)
    return out


def _secret_scan(rel: str, data: bytes) -> bool:
    """True if the file looks like it contains a real OpenRouter key."""
    import re
    return bool(re.search(rb"sk-or-v1-[0-9a-f]{20,}", data)) and not rel.endswith(".md")


def build(out_dir: Path | None = None, root: Path = PROJECT_ROOT) -> dict:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    out_dir = Path(out_dir or root / "dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"clinical_nlp_{version}.zip"
    files, manifest_files, leaks = collect(root), {}, []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            rel = f.relative_to(root).as_posix()
            data = f.read_bytes()
            if _secret_scan(rel, data):
                leaks.append(rel)
                continue
            z.writestr(f"{ROOT_NAME}/{rel}", data)
            manifest_files[rel] = {"bytes": len(data), "sha256": _sha(data)}
        tested = {}
        for dist in ("fastapi", "uvicorn", "pydantic", "pydantic-settings", "httpx", "pymupdf", "chromadb",
                     "langgraph", "sentence-transformers", "scikit-learn", "numpy", "python-pptx"):
            try:
                tested[dist] = md.version(dist)
            except md.PackageNotFoundError:
                pass
        manifest = {"name": "clinical-nlp", "version": version, "built": datetime.now(timezone.utc).isoformat(),
                    "built_on": {"python": platform.python_version(), "platform": platform.platform(terse=True)},
                    "tested_with": tested, "files": manifest_files,
                    "excluded_secret_files": leaks}
        z.writestr(f"{ROOT_NAME}/PACKAGE_MANIFEST.json", json.dumps(manifest, indent=2))
    if leaks:
        raise RuntimeError(f"Files with an API key were left out of the package: {leaks}")
    return {"package": str(target), "version": version, "files": len(manifest_files),
            "bytes": target.stat().st_size}


def verify(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read(f"{ROOT_NAME}/PACKAGE_MANIFEST.json"))
        names = set(z.namelist())
        bad = [rel for rel, meta in manifest["files"].items()
               if f"{ROOT_NAME}/{rel}" not in names or _sha(z.read(f"{ROOT_NAME}/{rel}")) != meta["sha256"]]
        forbidden = [n for n in names if n.endswith("/.env") or "/storage/" in n or "/outputs/" in n]
    return {"version": manifest["version"], "files": len(manifest["files"]), "mismatched": bad,
            "forbidden": forbidden, "ok": not bad and not forbidden}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build or verify the pilot package")
    ap.add_argument("--verify", type=Path, help="Check a package zip against its manifest")
    ap.add_argument("--out", type=Path, help="Output folder (default dist/)")
    a = ap.parse_args()
    if a.verify:
        r = verify(a.verify)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    r = build(a.out)
    print(f"Package: {r['package']}  ({r['files']} files, {r['bytes'] / 1024 / 1024:.1f} MB)")
    v = verify(Path(r["package"]))
    print(f"Verified: {v['ok']}")
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
