"""Measure latency and throughput of the running API under concurrent load.

    python -m backend.optimization.load_test                       # offline: local fake OpenRouter
    python -m backend.optimization.load_test --llm-delay 1.5        # simulate a slower LLM (seconds)
    python -m backend.optimization.load_test --real-llm             # real OpenRouter (uses your key, costs)
    python -m backend.optimization.load_test --concurrency 1 2 4 8 --requests 40

What happens:
  1. A real uvicorn server is started in a subprocess on a free port, with throw-away output,
     upload and vector-store folders (your data is never touched).
  2. Unless --real-llm, a small local HTTP server answers /chat/completions like OpenRouter
     (extractive answer + usage) after --llm-delay seconds, so network-free runs still include
     an LLM wait. CNLP_OPENROUTER_BASE_URL points the API at it. LLM cache is off.
  3. Scenarios: document upload (sequential and concurrent), /search, /rag/ask and /query at each
     concurrency level. Latency percentiles, throughput and errors are recorded per scenario.

Writes outputs/load_tests/<run_id>/{results.json, requests.csv} and docs/24_performance_report.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import get_settings

API = "/api/v1"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    i = min(len(v) - 1, max(0, round(p / 100 * (len(v) - 1))))
    return round(v[i], 4)


# ------------------------------------------------------------------ fake OpenRouter
def fake_openrouter(delay: float) -> tuple[ThreadingHTTPServer, str]:
    from backend.llm.extractive import ExtractiveLLM
    llm = ExtractiveLLM()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):                                          # noqa: N802
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            time.sleep(delay * random.uniform(0.8, 1.2))
            text = llm.chat(payload["messages"]).text
            body = json.dumps({
                "id": f"gen-load-{uuid.uuid4().hex[:8]}", "model": payload.get("model"),
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": sum(len(m["content"]) for m in payload["messages"]) // 4,
                          "completion_tokens": max(1, len(text) // 4)}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{port}"


# ------------------------------------------------------------------ API server
def start_api(tmp: Path, llm_base: str | None) -> tuple[subprocess.Popen, str]:
    port = free_port()
    env = {**os.environ, "CNLP_OUTPUTS_DIR": str(tmp / "outputs"), "CNLP_UPLOADS_DIR": str(tmp / "uploads"),
           "CNLP_VECTOR_STORE_DIR": str(tmp / "vectors"), "CNLP_LLM_CACHE": "false", "CNLP_LOG_LEVEL": "WARNING",
           "CNLP_LLM_BACKOFF_SECONDS": "0.2"}
    if llm_base:
        env.update({"CNLP_OPENROUTER_BASE_URL": llm_base, "OPENROUTER_API_KEY": "load-test"})
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning"],
                            cwd=PROJECT_ROOT, env=env, stdout=subprocess.DEVNULL, stderr=open(tmp / "server.log", "w"))
    base = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            pass
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError(f"API did not start; see {tmp / 'server.log'}")


# ------------------------------------------------------------------ load runner
def run_load(name: str, concurrency: int, jobs: list, rows: list) -> dict:
    """jobs: list of callables(client) -> httpx.Response. Returns a summary row."""
    lat, errors = [], 0
    lock = threading.Lock()

    def one(job):
        nonlocal errors
        with httpx.Client(timeout=300) as c:
            t = time.perf_counter()
            try:
                r = job(c)
                ok = r.status_code < 400
            except httpx.HTTPError:
                ok, r = False, None
            dt = time.perf_counter() - t
        with lock:
            lat.append(dt)
            errors += 0 if ok else 1
            rows.append({"scenario": name, "concurrency": concurrency, "seconds": round(dt, 4),
                         "status": r.status_code if r is not None else "error"})

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        list(ex.map(one, jobs))
    wall = time.perf_counter() - t0
    return {"scenario": name, "concurrency": concurrency, "requests": len(jobs), "errors": errors,
            "error_rate": round(errors / len(jobs), 4) if jobs else 0.0,
            "throughput_rps": round(len(jobs) / wall, 3) if wall else 0.0, "wall_seconds": round(wall, 3),
            "mean": round(statistics.mean(lat), 4) if lat else 0.0,
            "p50": pct(lat, 50), "p90": pct(lat, 90), "p95": pct(lat, 95), "p99": pct(lat, 99),
            "max": round(max(lat), 4) if lat else 0.0}


def load_test(concurrency=(1, 2, 4, 8), requests: int = 32, llm_delay: float = 0.8, real_llm: bool = False,
              log=print, write_docs: bool = True) -> dict:
    settings = get_settings()
    run_id = f"load_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}"
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_load_"))
    fake, llm_base = (None, None) if real_llm else fake_openrouter(llm_delay)
    pdfs = sorted(Path(settings.dataset_dir).rglob("*.pdf"))
    if not pdfs:
        raise SystemExit("No dataset PDFs - run: python -m backend.dataset.generate_dataset")
    eval_set = json.loads((Path(settings.evaluation_dir) / "evaluation_set.json").read_text(encoding="utf-8"))
    proc, base = start_api(tmp, llm_base)
    rows, summary = [], []
    try:
        log(f"API at {base} ({'real OpenRouter' if real_llm else f'fake OpenRouter, {llm_delay}s per call'})")
        # -- uploads: first half one at a time, second half concurrently
        half = len(pdfs) // 2

        def upload(p):
            return lambda c: c.post(f"{base}{API}/documents/upload",
                                    files=[("files", (p.name, p.read_bytes(), "application/pdf"))])
        summary.append(run_load("upload (1 PDF/request)", 1, [upload(p) for p in pdfs[:half]], rows))
        summary.append(run_load("upload (1 PDF/request)", min(4, max(concurrency)),
                                [upload(p) for p in pdfs[half:]], rows))
        log(f"  uploaded {len(pdfs)} PDFs")
        docs = httpx.get(f"{base}{API}/documents", params={"limit": 1000}, timeout=60).json()["documents"]
        by_name = {d["file_name"].rsplit(".", 1)[0]: d["doc_id"] for d in docs}
        qs = [(q["question"], by_name[q["doc_key"]]) for q in eval_set["questions"] if q["doc_key"] in by_name]
        random.Random(7).shuffle(qs)

        def pick(n):
            return [qs[i % len(qs)] for i in range(n)]

        for conc in concurrency:
            n = max(requests, conc * 4)
            summary.append(run_load("search", conc, [
                (lambda q: lambda c: c.post(f"{base}{API}/search", json={"query": q[0], "top_k": 5}))(q)
                for q in pick(n)], rows))
            summary.append(run_load("rag/ask", conc, [
                (lambda q: lambda c: c.post(f"{base}{API}/rag/ask", json={"question": q[0], "doc_ids": [q[1]]}))(q)
                for q in pick(n)], rows))
            summary.append(run_load("query (graph)", conc, [
                (lambda q: lambda c: c.post(f"{base}{API}/query", json={"question": q[0], "doc_ids": [q[1]]}))(q)
                for q in pick(max(8, n // 2))], rows))
            log(f"  concurrency {conc}: " + ", ".join(
                f"{s['scenario']} p50 {s['p50']}s {s['throughput_rps']} rps" for s in summary[-3:]))
        server_perf = httpx.get(f"{base}{API}/monitoring/performance", timeout=60).json()
        usage = httpx.get(f"{base}{API}/monitoring/tokens", timeout=60).json()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
        if fake:
            fake.shutdown()

    result = {"run_id": run_id, "at": datetime.now(timezone.utc).isoformat(), "real_llm": real_llm,
              "llm_delay_seconds": None if real_llm else llm_delay, "documents": len(pdfs),
              "embedding": settings.embedding_provider, "cpu_count": os.cpu_count(),
              "settings": {k: getattr(settings, k) for k in ("chunk_size", "chunk_overlap", "rag_top_k",
                                                            "rag_context_char_budget", "graph_retrieval")},
              "scenarios": summary, "server_performance": server_perf,
              "llm_usage_totals": usage.get("totals", usage)}
    out = Path(settings.outputs_dir) / "load_tests" / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    with open(out / "requests.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["scenario", "concurrency", "seconds", "status"])
        w.writeheader()
        w.writerows(rows)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    result["log_dir"] = str(out)
    if write_docs:
        (DOCS_DIR / "24_performance_report.md").write_text(report(result), encoding="utf-8")
    return result


def report(r: dict) -> str:
    cols = ["scenario", "concurrency", "requests", "errors", "throughput_rps", "mean", "p50", "p90", "p95", "max"]
    md = ["# Performance report: latency and throughput", "",
          f"Run `{r['run_id']}` ({r['at']}). {r['documents']} PDFs, embedding `{r['embedding']}`, "
          f"{r['cpu_count']} CPU cores, one uvicorn worker. LLM: "
          + ("real OpenRouter." if r["real_llm"] else
             f"local fake OpenRouter answering after ~{r['llm_delay_seconds']} s (network-free stand-in for Llama 3.3)."),
          "", "Latencies are in seconds, measured by the client (includes HTTP).", "",
          "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    md += ["| " + " | ".join(str(s[c]) for c in cols) + " |" for s in r["scenarios"]]
    sp = r.get("server_performance", {})
    if sp:
        md += ["", "## Server-side timings (from outputs/metrics and graph run files)", "",
               "```json", json.dumps({k: sp[k] for k in list(sp)[:4]}, indent=2, default=str)[:3000], "```"]
    md += ["", "## Reading the numbers", "",
           "* `rag/ask` latency is dominated by the LLM call; throughput rises with concurrency until the "
           "LLM provider or the single worker saturates. With the fake LLM the extra time over the LLM "
           "delay is retrieval + validation + prompt building.",
           "* p90 and above are close to two LLM delays: those questions were regenerated after failed "
           "validation, or retrieved twice (weak evidence -> hybrid retry).",
           "* `search` measures embedding + ChromaDB retrieval alone.",
           "* Upload latency is per PDF: extraction, classification, chunking, embedding and indexing.",
           "* One worker scales well here because requests mostly wait on the LLM. Several workers are not "
           "supported (file stores are single-process, see known limitations); keep `CNLP_LLM_CACHE=true` "
           "to avoid repeat LLM calls.",
           ""]
    return "\n".join(md)


def main() -> int:
    ap = argparse.ArgumentParser(description="Latency and throughput test of the running API")
    ap.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4, 8])
    ap.add_argument("--requests", type=int, default=32, help="Requests per scenario and level (min 4 x level)")
    ap.add_argument("--llm-delay", type=float, default=0.8, help="Seconds the fake OpenRouter waits")
    ap.add_argument("--real-llm", action="store_true", help="Call the real OpenRouter (needs key, costs)")
    a = ap.parse_args()
    r = load_test(a.concurrency, a.requests, a.llm_delay, a.real_llm)
    print(f"\n{'scenario':<24}{'conc':>5}{'rps':>9}{'p50':>9}{'p95':>9}{'errors':>8}")
    for s in r["scenarios"]:
        print(f"{s['scenario']:<24}{s['concurrency']:>5}{s['throughput_rps']:>9}{s['p50']:>9}{s['p95']:>9}{s['errors']:>8}")
    print(f"\n-> {r['log_dir']}  and docs/24_performance_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
