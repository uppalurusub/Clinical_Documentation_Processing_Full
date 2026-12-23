"""Execution and performance monitoring from files.

Document processing time and query latency come from the graph run files
(outputs/graph_runs/*.json: total seconds + per-node trace). API latency and error rates come from
the request log (outputs/metrics/requests-<date>.jsonl), written by the API middleware.
"""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.evaluation.metrics import percentiles


class RequestLog:
    """Append-only JSONL log of API requests (one line per request)."""

    def __init__(self, outputs_dir: Path, enabled: bool = True):
        self.dir = Path(outputs_dir) / "metrics"
        self.enabled = enabled
        self._lock = threading.Lock()

    def write(self, method: str, route: str, path: str, status: int, ms: float) -> None:
        if not self.enabled:
            return
        now = datetime.now(timezone.utc)
        line = json.dumps({"at": now.isoformat(), "method": method, "route": route, "path": path,
                           "status": status, "ms": round(ms, 2)})
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / f"requests-{now:%Y-%m-%d}.jsonl", "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


class PerformanceMonitor:
    def __init__(self, outputs_dir: Path):
        self.root = Path(outputs_dir)

    # ---------- graph runs ----------
    def runs(self, limit: Optional[int] = None) -> list[dict]:
        d = self.root / "graph_runs"
        files = sorted(d.glob("*.json"), reverse=True) if d.exists() else []
        out = []
        for f in files[: limit or None]:
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except ValueError:
                continue
        return out

    @staticmethod
    def _node_breakdown(runs: list[dict], stage: str) -> dict:
        per = defaultdict(list)
        for r in runs:
            for t in r.get("trace", []):
                if t.get("stage") == stage:
                    per[t["node"]].append(t["seconds"])
        return {n: percentiles(v, (50, 95)) for n, v in per.items()}

    def processing(self, limit: Optional[int] = None) -> dict:
        runs = self.runs(limit)
        ingest = [r for r in runs if r.get("mode") in ("ingest", "ingest_and_query")]
        query = [r for r in runs if r.get("mode") == "query"]
        ing_secs = [sum(t["seconds"] for t in r.get("trace", []) if t.get("stage") == "ingest") for r in ingest]
        pages = [r.get("num_pages") or 0 for r in ingest]
        total_ing = sum(ing_secs)
        return {
            "document_processing": {
                "documents": len(ingest),
                "status": _count(r.get("status") for r in ingest),
                "seconds_per_document": percentiles(ing_secs),
                "seconds_per_page": round(total_ing / sum(pages), 4) if sum(pages) else None,
                "documents_per_minute": round(60 * len(ingest) / total_ing, 1) if total_ing else None,
                "by_node": self._node_breakdown(ingest, "ingest"),
            },
            "query_latency": {
                "queries": len(query),
                "status": _count(r.get("status") for r in query),
                "seconds": percentiles([r.get("seconds", 0.0) for r in query]),
                "retrieval_attempts": _count(r.get("attempts", 0) for r in query),
                "by_node": self._node_breakdown(query, "query"),
            },
        }

    # ---------- API requests ----------
    def requests(self) -> dict:
        d = self.root / "metrics"
        rows = []
        for f in sorted(d.glob("requests-*.jsonl")) if d.exists() else []:
            rows += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        by = defaultdict(list)
        for r in rows:
            by[f"{r['method']} {r['route']}"].append(r)
        return {"requests": len(rows),
                "error_rate_5xx": round(sum(r["status"] >= 500 for r in rows) / len(rows), 4) if rows else 0.0,
                "client_error_rate_4xx": round(sum(400 <= r["status"] < 500 for r in rows) / len(rows), 4) if rows else 0.0,
                "by_endpoint": {k: {**percentiles([x["ms"] for x in v], (50, 95)),
                                    "errors": sum(x["status"] >= 400 for x in v)} for k, v in sorted(by.items())}}


def _count(values) -> dict:
    out = defaultdict(int)
    for v in values:
        out[str(v)] += 1
    return dict(out)
