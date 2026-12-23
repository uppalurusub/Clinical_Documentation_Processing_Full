"""Persistent document and vector storage: layout, lock, integrity check, repair, backup, restore.

    python -m backend.deploy.storage status            # folders, sizes, document / chunk / vector counts
    python -m backend.deploy.storage verify            # documents <-> uploads <-> chunks <-> vectors
    python -m backend.deploy.storage repair            # re-index documents whose vectors are missing/stale
    python -m backend.deploy.storage backup            # zip everything to <backup_dir>/backup_<time>.zip
    python -m backend.deploy.storage restore <zip>     # put a backup back (current data is kept aside)
    python -m backend.deploy.storage list-backups

Persistent data (all files, no database):
    uploads_dir        original uploaded files              <storage>/uploads/<doc_id>.<ext>
    outputs_dir        documents/<doc_id>.json, chunks/<doc_id>.jsonl, graph_runs/, llm_calls/, metrics/ ...
    vector_store_dir   embedded ChromaDB (chroma.sqlite3 + segment folders) + index_manifest.json

Stop the API before backup / restore / repair: the commands take the same lock as the server.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.core.settings import Settings, get_settings

LOCK_NAME = ".storage.lock"


# ------------------------------------------------------------------ lock (one server per storage)
class StorageLockedError(RuntimeError):
    pass


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":                      # os.kill(pid, 0) would terminate the process on Windows
        import ctypes
        k32 = ctypes.windll.kernel32         # type: ignore[attr-defined]
        handle = k32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(handle, ctypes.byref(code))
        k32.CloseHandle(handle)
        return bool(ok) and code.value == 259             # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class StorageLock:
    """A small JSON file in outputs_dir naming the process that uses the storage.
    Stale locks (process gone, or written on this host by a process that no longer exists) are taken over."""

    def __init__(self, settings: Settings, owner: str = "api"):
        self.path = Path(settings.outputs_dir) / LOCK_NAME
        self.owner = owner
        self.held = False

    def holder(self) -> Optional[dict]:
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        same_host = info.get("host") == socket.gethostname()
        if info.get("pid") == os.getpid() and same_host:
            return None                           # this process (re-entrant, e.g. tests)
        if same_host and not _pid_alive(int(info.get("pid", 0))):
            return None                           # stale
        return info

    def acquire(self) -> "StorageLock":
        other = self.holder()
        if other:
            raise StorageLockedError(
                f"Storage {self.path.parent} is in use by {other.get('owner')} (pid {other.get('pid')} on "
                f"{other.get('host')} since {other.get('since')}). Stop it first, or delete {self.path} if "
                "that process is gone.")
        from backend.core.file_store import atomic_write_text
        atomic_write_text(self.path, json.dumps({"owner": self.owner, "pid": os.getpid(), "host": socket.gethostname(),
                                                 "since": datetime.now(timezone.utc).isoformat()}))
        self.held = True
        return self

    def release(self) -> None:
        if not self.held:
            return
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
            if info.get("pid") == os.getpid():
                self.path.unlink()
        except (OSError, ValueError):
            pass
        self.held = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


# ------------------------------------------------------------------ layout and status
def roots(s: Settings) -> dict[str, Path]:
    return {"uploads": Path(s.uploads_dir), "outputs": Path(s.outputs_dir), "vector_store": Path(s.vector_store_dir)}


def _inside(p: Path, parent: Path) -> bool:
    try:
        p.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _files(s: Settings, name: str, root: Path):
    """Files of one storage root, without the lock, temp files, backups or another root nested in it."""
    if not root.exists():
        return
    others = [r for n, r in roots(s).items() if n != name and r != root and _inside(r, root)]
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name == LOCK_NAME or p.name.endswith(".tmp"):
            continue
        if any(_inside(p, o) for o in others) or _inside(p, Path(s.backup_dir)):
            continue
        yield p


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def status(s: Settings) -> dict:
    out = {"storage_dir": str(s.storage_dir) if s.storage_dir else None, "backup_dir": str(s.backup_dir),
           "folders": {}, "lock": None}
    for name, root in roots(s).items():
        files = list(_files(s, name, root))
        out["folders"][name] = {"path": str(root), "exists": root.exists(), "files": len(files),
                                "bytes": sum(f.stat().st_size for f in files)}
    o = Path(s.outputs_dir)
    out["documents"] = len(list((o / "documents").glob("*.json")))
    out["chunk_files"] = len(list((o / "chunks").glob("*.jsonl")))
    manifest = Path(s.vector_store_dir) / "index_manifest.json"
    out["indexed_documents"] = len(json.loads(manifest.read_text(encoding="utf-8"))) if manifest.exists() else 0
    lock = Path(s.outputs_dir) / LOCK_NAME
    if lock.exists():
        try:
            info = json.loads(lock.read_text(encoding="utf-8"))
            info["alive"] = _pid_alive(int(info.get("pid", 0))) if info.get("host") == socket.gethostname() else None
            out["lock"] = info
        except (OSError, ValueError):
            out["lock"] = {"unreadable": True}
    try:
        du = shutil.disk_usage(Path(s.outputs_dir) if Path(s.outputs_dir).exists() else Path.cwd())
        out["disk_free_bytes"] = du.free
    except OSError:
        pass
    return out


# ------------------------------------------------------------------ integrity
def verify(s: Settings, container=None) -> dict:
    """Cross-check the four places a document lives. Read-only."""
    from backend.services.container import ServiceContainer
    c = container or ServiceContainer.build(s)
    problems, docs = [], []
    manifest = c.indexing.manifest()
    fp = c.embedder.fingerprint
    uploads = {p.stem: p for p in Path(s.uploads_dir).glob("*") if p.is_file()}
    for doc_id in c.repository.list_ids():
        state = c.repository.get(doc_id)
        chunks = c.repository.get_chunks(doc_id)
        vec = c.vector_store.get_document_chunks(doc_id)
        n_vec = len(vec.get("ids") or [])
        entry = manifest.get(doc_id)
        row = {"doc_id": doc_id, "chunks": len(chunks), "vectors": n_vec,
               "upload": doc_id in uploads, "indexed": bool(entry),
               "current_model": bool(entry) and entry.get("fingerprint") == fp, "issues": []}
        if state is None:
            row["issues"].append("document record unreadable")
        original = Path(getattr(state, "file_path", "") or "")
        if doc_id not in uploads and not (original.name and original.exists()):
            row["issues"].append("original upload file missing")
        if s.auto_index and len(chunks) and n_vec != len(chunks):
            row["issues"].append(f"{n_vec} vectors for {len(chunks)} chunks")
        if s.auto_index and len(chunks) and not row["current_model"]:
            row["issues"].append("not indexed with the current embedding model")
        problems += [f"{doc_id}: {i}" for i in row["issues"]]
        docs.append(row)
    known = set(c.repository.list_ids())
    orphan_vectors = sorted({m.get("doc_id") for m in (c.vector_store.chunks.get(include=["metadatas"]).get("metadatas") or [])
                             if m and m.get("doc_id") not in known})
    orphan_chunks = sorted(p.stem for p in (Path(s.outputs_dir) / "chunks").glob("*.jsonl") if p.stem not in known)
    problems += [f"vectors for unknown document {d}" for d in orphan_vectors]
    problems += [f"chunk file without document {d}" for d in orphan_chunks]
    result = {"ok": not problems, "documents": len(docs), "chunks": sum(d["chunks"] for d in docs),
              "vectors": c.vector_store.chunks.count(), "embedding": fp, "problems": problems,
              "orphan_vectors": orphan_vectors, "orphan_chunk_files": orphan_chunks, "per_document": docs}
    return result


def repair(s: Settings) -> dict:
    """Re-index documents whose vectors are missing, partial or from another model; drop orphan vectors."""
    from backend.services.container import ServiceContainer
    c = ServiceContainer.build(s)
    before = verify(s, c)
    fixed = []
    for d in before["per_document"]:
        if any("vectors" in i or "embedding model" in i for i in d["issues"]):
            c.indexing.index_document(d["doc_id"], force=True)
            fixed.append(d["doc_id"])
    for d in before["orphan_vectors"]:
        c.vector_store.delete_document(d)
    after = verify(s, c)
    return {"reindexed": fixed, "orphans_removed": before["orphan_vectors"], "before_ok": before["ok"],
            "after_ok": after["ok"], "remaining_problems": after["problems"]}


# ------------------------------------------------------------------ backup / restore
def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup(s: Settings, label: str = "") -> Path:
    bdir = Path(s.backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = bdir / f"backup_{stamp}{('_' + label) if label else ''}.zip"
    files = {}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, root in roots(s).items():
            for p in _files(s, name, root):
                arc = f"{name}/{p.relative_to(root).as_posix()}"
                z.write(p, arc)
                files[arc] = {"bytes": p.stat().st_size, "sha256": _sha256(p)}
        manifest = {"created": datetime.now(timezone.utc).isoformat(), "app_version": s.app_version,
                    "embedding": f"{s.embedding_provider}:{s.embedding_model}", "roots": {k: str(v) for k, v in roots(s).items()},
                    "files": files}
        z.writestr("backup_manifest.json", json.dumps(manifest, indent=2))
    return target


def check_backup(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("backup_manifest.json"))
        bad = [a for a, meta in manifest["files"].items()
               if hashlib.sha256(z.read(a)).hexdigest() != meta["sha256"]]
    return {"files": len(manifest["files"]), "corrupt": bad, "ok": not bad, "created": manifest["created"],
            "app_version": manifest.get("app_version")}


def restore(s: Settings, path: Path) -> dict:
    check = check_backup(path)
    if not check["ok"]:
        raise ValueError(f"Backup is corrupt: {check['corrupt'][:5]}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    kept = {}
    nested = {n: r for n, r in roots(s).items()}
    for name, root in sorted(nested.items(), key=lambda kv: -len(str(kv[1]))):   # inner roots first
        if root.exists() and any(root.iterdir()):
            aside = root.with_name(f"{root.name}.before_restore_{stamp}")
            shutil.move(str(root), str(aside))
            kept[name] = str(aside)
        root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as z:
        for arc in z.namelist():
            if arc == "backup_manifest.json":
                continue
            name, rel = arc.split("/", 1)
            dest = nested[name] / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(arc) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
    return {"restored_files": check["files"], "previous_data_kept_in": kept, "backup": str(path)}


def list_backups(s: Settings) -> list[dict]:
    d = Path(s.backup_dir)
    return [{"file": p.name, "bytes": p.stat().st_size,
             "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()}
            for p in sorted(d.glob("backup_*.zip"))] if d.exists() else []


# ------------------------------------------------------------------ CLI
def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Persistent storage tools (stop the API first for backup/restore/repair)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("verify")
    sub.add_parser("repair")
    b = sub.add_parser("backup")
    b.add_argument("--label", default="")
    r = sub.add_parser("restore")
    r.add_argument("zip", type=Path)
    sub.add_parser("list-backups")
    a = ap.parse_args(argv)
    s = get_settings()
    if a.cmd == "status":
        st = status(s)
        for name, f in st["folders"].items():
            print(f"{name:<13} {f['path']}  {f['files']} files, {_size(f['bytes'])}")
        print(f"documents {st['documents']}, chunk files {st['chunk_files']}, indexed {st['indexed_documents']}")
        print(f"backups -> {st['backup_dir']}" + (f" | lock: {st['lock']}" if st["lock"] else ""))
        return 0
    if a.cmd == "list-backups":
        for x in list_backups(s):
            print(f"{x['file']}  {_size(x['bytes'])}  {x['modified']}")
        return 0
    try:
        with StorageLock(s, owner=f"storage {a.cmd}"):
            if a.cmd == "verify":
                v = verify(s)
                print(f"{'OK' if v['ok'] else 'PROBLEMS'}: {v['documents']} documents, {v['chunks']} chunks, "
                      f"{v['vectors']} vectors ({v['embedding']})")
                for p in v["problems"]:
                    print("  -", p)
                return 0 if v["ok"] else 1
            if a.cmd == "repair":
                r = repair(s)
                print(json.dumps(r, indent=2))
                return 0 if r["after_ok"] else 1
            if a.cmd == "backup":
                p = backup(s, a.label)
                c = check_backup(p)
                print(f"Backup written: {p} ({c['files']} files, {_size(p.stat().st_size)}, checksums ok={c['ok']})")
                return 0
            if a.cmd == "restore":
                r = restore(s, a.zip)
                print(json.dumps(r, indent=2))
                print("Run: python -m backend.deploy.storage verify")
                return 0
    except StorageLockedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
