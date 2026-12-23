"""Deployment tooling: storage layout, atomic writes, lock, backup/restore, configure, package."""
import json
import os
import zipfile

import pytest

from backend.core.file_store import FileStore, atomic_write_text
from backend.core.settings import Settings
from backend.deploy import storage
from backend.deploy.configure import configure, read_env
from backend.deploy.package import build, verify


@pytest.fixture(autouse=True)
def own_folders(monkeypatch):
    """tests/conftest.py points every test at one shared vector folder; these tests need their own layout."""
    for k in list(os.environ):
        if k.startswith("CNLP_") and k.endswith(("_DIR", "_PATH")):
            monkeypatch.delenv(k)


def test_storage_dir_derives_all_persistent_folders(tmp_path):
    s = Settings(storage_dir=tmp_path / "st", _env_file=None)
    assert s.uploads_dir == tmp_path / "st" / "uploads" and s.outputs_dir == tmp_path / "st" / "outputs"
    assert s.vector_store_dir == tmp_path / "st" / "vector_store" and s.backup_dir == tmp_path / "st" / "backups"
    assert s.classifier_model_path == tmp_path / "st" / "models" / "document_classifier.pkl"
    explicit = Settings(storage_dir=tmp_path / "st", vector_store_dir=tmp_path / "vec", _env_file=None)
    assert explicit.vector_store_dir == tmp_path / "vec"


def test_atomic_write_replaces_whole_file_and_cleans_up(tmp_path):
    p = tmp_path / "a" / "rec.json"
    atomic_write_text(p, '{"v": 1}')
    atomic_write_text(p, '{"v": 2}')
    assert json.loads(p.read_text()) == {"v": 2}
    assert [f.name for f in p.parent.iterdir()] == ["rec.json"]          # no temp files left


def test_truncated_last_jsonl_line_is_skipped(tmp_path):
    fs = FileStore(tmp_path)
    fs.save_jsonl([{"a": 1}, {"a": 2}], "x.jsonl")
    with open(tmp_path / "x.jsonl", "a", encoding="utf-8") as fh:
        fh.write('{"a": 3, "b": ')                                         # crash while appending
    assert fs.load_jsonl("x.jsonl") == [{"a": 1}, {"a": 2}]


def test_storage_lock_blocks_other_live_process_and_ignores_stale(tmp_path):
    s = Settings(storage_dir=tmp_path, _env_file=None)
    lock = storage.StorageLock(s)
    lock.path.parent.mkdir(parents=True, exist_ok=True)
    import socket
    other = {"owner": "api", "pid": os.getppid(), "host": socket.gethostname(), "since": "t"}   # a live process
    lock.path.write_text(json.dumps(other))
    with pytest.raises(storage.StorageLockedError):
        lock.acquire()
    lock.path.write_text(json.dumps({**other, "pid": 999_999_9}))       # process gone -> stale
    lock.acquire()
    assert json.loads(lock.path.read_text())["pid"] == os.getpid()
    lock.release()
    assert not lock.path.exists()


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_backup_restore_round_trip(tmp_path):
    s = Settings(storage_dir=tmp_path / "st", _env_file=None)
    for d, name in ((s.uploads_dir, "doc1.pdf"), (s.outputs_dir / "documents", "doc1.json"),
                    (s.vector_store_dir, "chroma.sqlite3")):
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(f"content of {name}")
    b = storage.backup(s, "t")
    assert storage.check_backup(b)["ok"] and storage.check_backup(b)["files"] == 3
    (s.uploads_dir / "doc1.pdf").write_text("changed")
    r = storage.restore(s, b)
    assert (s.uploads_dir / "doc1.pdf").read_text() == "content of doc1.pdf"
    assert set(r["previous_data_kept_in"]) == {"uploads", "outputs", "vector_store"}
    with zipfile.ZipFile(b, "a") as z:                                    # tamper -> refused
        z.writestr("uploads/doc1.pdf", "tampered")
    with pytest.raises(ValueError):
        storage.restore(s, b)


def test_configure_keeps_key_validates_and_backs_up(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OPENROUTER_API_KEY=sk-or-abc\n")
    r = configure(storage=str(tmp_path / "st"), port=8123, env_path=env)
    values = read_env(env)
    assert values["OPENROUTER_API_KEY"] == "sk-or-abc" and values["CNLP_PORT"] == "8123"
    assert values["CNLP_ENVIRONMENT"] == "pilot" and r["api_key_set"] and r["previous_env"]
    assert "sk-or-abc" not in json.dumps(r)
    with pytest.raises(Exception):
        configure(sets=["CNLP_PORT=not-a-number"], env_path=env)
    assert read_env(env)["CNLP_PORT"] == "8123"                          # bad value never written


def test_package_excludes_secrets_and_runtime_data(tmp_path):
    root = tmp_path / "proj"
    (root / "backend").mkdir(parents=True)
    (root / "backend" / "app.py").write_text("print('hi')")
    (root / "outputs").mkdir()
    (root / "outputs" / "x.json").write_text("{}")
    (root / "VERSION").write_text("9.9.9")
    (root / ".env").write_text("OPENROUTER_API_KEY=sk-or-v1-" + "a" * 40)
    (root / ".env.example").write_text("OPENROUTER_API_KEY=")
    r = build(tmp_path / "dist", root=root)
    names = zipfile.ZipFile(r["package"]).namelist()
    assert "Clinical_NLP/backend/app.py" in names and "Clinical_NLP/.env.example" in names
    assert not any(n.endswith("/.env") or "/outputs/" in n for n in names)
    assert verify(r["package"])["ok"]
