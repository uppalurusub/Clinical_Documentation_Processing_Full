"""Final end-to-end tests: a real uvicorn server started with the pilot configuration
(config/pilot.env), persistent storage in a temporary folder and a local fake OpenRouter.

Set CNLP_E2E_EMBEDDING=sentence_transformers to run them with the real embedding model."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from backend.core.paths import PROJECT_ROOT
from backend.dataset.generate_dataset import generate
from backend.deploy.configure import read_env
from backend.optimization.load_test import fake_openrouter, free_port


class Server:
    def __init__(self, storage: Path, dataset: Path, llm_base: str):
        self.storage, self.dataset, self.llm_base = storage, dataset, llm_base
        self.proc, self.url, self.log = None, None, storage.parent / "server.log"

    def env(self) -> dict:
        env = {**os.environ, **read_env(PROJECT_ROOT / "config" / "pilot.env")}
        env.update({
            "CNLP_STORAGE_DIR": str(self.storage), "CNLP_UPLOADS_DIR": str(self.storage / "uploads"),
            "CNLP_OUTPUTS_DIR": str(self.storage / "outputs"), "CNLP_VECTOR_STORE_DIR": str(self.storage / "vector_store"),
            "CNLP_BACKUP_DIR": str(self.storage / "backups"), "CNLP_DATASET_DIR": str(self.dataset),
            "CNLP_EMBEDDING_PROVIDER": os.environ.get("CNLP_E2E_EMBEDDING", "hashing"),
            "CNLP_OPENROUTER_BASE_URL": self.llm_base, "OPENROUTER_API_KEY": "e2e-test-key",
            "CNLP_LLM_CACHE": "false", "CNLP_LOG_LEVEL": "WARNING", "CNLP_LLM_BACKOFF_SECONDS": "0.1"})
        return env

    def start(self, expect_ok: bool = True, timeout: float = 120) -> int | None:
        port = free_port()
        self.url = f"http://127.0.0.1:{port}"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1", "--port", str(port),
             "--log-level", "warning"], cwd=PROJECT_ROOT, env=self.env(),
            stdout=subprocess.DEVNULL, stderr=open(self.log, "a"))
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                if expect_ok:
                    raise RuntimeError(f"server exited: {self.log.read_text()[-2000:]}")
                return self.proc.returncode
            try:
                if httpx.get(f"{self.url}/health", timeout=1).status_code == 200:
                    return None
            except httpx.HTTPError:
                time.sleep(0.3)
        raise TimeoutError("server did not start")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def get(self, path, **kw):
        return httpx.get(f"{self.url}{path}", timeout=120, **kw)

    def post(self, path, **kw):
        return httpx.post(f"{self.url}{path}", timeout=300, **kw)

    def cli(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", *args], cwd=PROJECT_ROOT, env=self.env(),
                              capture_output=True, text=True, timeout=600)


@pytest.fixture(scope="package")
def pilot(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("pilot")
    generate(tmp / "dataset", per_type=1, seed=41)
    fake, base = fake_openrouter(delay=0.02)
    srv = Server(tmp / "storage", tmp / "dataset", base)
    trained = srv.cli("backend.ingestion.train_classifier")          # same step as scripts/setup
    assert trained.returncode == 0, trained.stderr[-2000:]
    srv.start()
    srv.gold = json.loads((tmp / "dataset" / "qa_gold.json").read_text())
    yield srv
    srv.stop()
    fake.shutdown()
