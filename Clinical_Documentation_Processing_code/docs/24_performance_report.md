# Performance report: latency and throughput

Run `load_20261216073431_5531b2` (2026-12-16T07:35:56.384152+00:00). 48 PDFs, embedding `hashing`, 2 CPU cores, one uvicorn worker. LLM: local fake OpenRouter answering after ~0.8 s (network-free stand-in for Llama 3.3).

Latencies are in seconds, measured by the client (includes HTTP).

| scenario | concurrency | requests | errors | throughput_rps | mean | p50 | p90 | p95 | max |
|---|---|---|---|---|---|---|---|---|---|
| upload (1 PDF/request) | 1 | 24 | 0 | 19.312 | 0.0406 | 0.039 | 0.0608 | 0.0622 | 0.0708 |
| upload (1 PDF/request) | 4 | 24 | 0 | 25.621 | 0.1317 | 0.1365 | 0.1536 | 0.1554 | 0.1612 |
| search | 1 | 24 | 0 | 67.412 | 0.0061 | 0.0059 | 0.0068 | 0.008 | 0.0095 |
| rag/ask | 1 | 24 | 0 | 0.934 | 1.0567 | 0.876 | 1.641 | 1.6986 | 1.7195 |
| query (graph) | 1 | 12 | 0 | 0.935 | 1.0581 | 0.8955 | 1.7127 | 1.7127 | 1.7401 |
| search | 2 | 24 | 0 | 64.062 | 0.0134 | 0.0133 | 0.0182 | 0.019 | 0.0292 |
| rag/ask | 2 | 24 | 0 | 1.794 | 1.0549 | 0.8639 | 1.6732 | 1.7676 | 1.7963 |
| query (graph) | 2 | 12 | 0 | 1.791 | 1.0784 | 0.7655 | 1.7921 | 1.7921 | 1.8449 |
| search | 4 | 24 | 0 | 83.893 | 0.0262 | 0.02 | 0.0643 | 0.0649 | 0.0745 |
| rag/ask | 4 | 24 | 0 | 3.227 | 1.0699 | 0.907 | 1.6913 | 1.7233 | 1.7461 |
| query (graph) | 4 | 12 | 0 | 2.945 | 1.0853 | 0.9135 | 1.5089 | 1.5089 | 1.6902 |
| search | 8 | 32 | 0 | 89.746 | 0.0507 | 0.0529 | 0.0777 | 0.0785 | 0.0825 |
| rag/ask | 8 | 32 | 0 | 6.827 | 1.0681 | 0.9114 | 1.7861 | 1.8202 | 1.9006 |
| query (graph) | 8 | 16 | 0 | 5.521 | 1.0349 | 0.9339 | 1.7209 | 1.7209 | 1.9053 |

## Server-side timings (from outputs/metrics and graph run files)

```json
{
  "document_processing": {
    "documents": 48,
    "status": {
      "completed": 48
    },
    "seconds_per_document": {
      "count": 48,
      "mean": 0.032,
      "min": 0.0215,
      "max": 0.0542,
      "p50": 0.0292,
      "p90": 0.0447,
      "p95": 0.0506,
      "p99": 0.0534
    },
    "seconds_per_page": 0.0274,
    "documents_per_minute": 1873.7,
    "by_node": {
      "intake": {
        "count": 48,
        "mean": 0.0045,
        "min": 0.0024,
        "max": 0.0143,
        "p50": 0.0032,
        "p95": 0.0109
      },
      "extraction": {
        "count": 48,
        "mean": 0.0012,
        "min": 0.0008,
        "max": 0.0034,
        "p50": 0.0011,
        "p95": 0.0022
      },
      "retrieval": {
        "count": 48,
        "mean": 0.0263,
        "min": 0.0176,
        "max": 0.0477,
        "p50": 0.0251,
        "p95": 0.0403
      },
      "validation": {
        "count": 48,
        "mean": 0.0,
        "min": 0.0,
        "max": 0.0,
        "p50": 0.0,
        "p95": 0.0
      }
    }
  },
  "query_latency": {
    "queries": 156,
    "status": {
      "completed": 140,
      "needs_review": 16
    },
    "seconds": {
      "count": 156,
      "mean": 1.0536,
      "min": 0.6533,
      "max": 1.897,
      "p50": 0.8759,
      "p90": 1.6969,
      "p95": 1.7498,
      "p99": 1.8648
    },
    "retrieval_attempts": {
      "1": 111,
      "2": 45
    },
    "by_node": {
      "retrieval": {
        "count": 201,
        "mean": 0.0086,
        "min": 0.0031,
        "max": 0.1985,
        "p50": 0.0051,
        "p95": 0.0168
      },
      "answer": {
        "count": 201,
        "mean": 0.8041,
        "min": 0.6444,
        "max": 1.1185,
        "p50": 0.8013,
        "p95": 0.939
      },
      "validation": {
        "count": 201,
        "mean": 0.0012,
        "min": 0.0002,
        "max": 0.0066,
        "p50": 0.0012,
        "p95": 0.002
      }
    }
  }
}
```

## Reading the numbers

* `rag/ask` latency is dominated by the LLM call; throughput rises with concurrency until the LLM provider or the single worker saturates. With the fake LLM the extra time over the LLM delay is retrieval + validation + prompt building.
* p90 and above are close to two LLM delays: those questions were regenerated after failed validation, or retrieved twice (weak evidence -> hybrid retry).
* `search` measures embedding + ChromaDB retrieval alone.
* Upload latency is per PDF: extraction, classification, chunking, embedding and indexing.
* One worker scales well here because requests mostly wait on the LLM. Several workers are not supported (file stores are single-process, see known limitations); keep `CNLP_LLM_CACHE=true` to avoid repeat LLM calls.
