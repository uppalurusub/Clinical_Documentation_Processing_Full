import os
import sys
import tempfile
from pathlib import Path

# allow "import backend" when pytest is run from the Clinical_NLP folder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests never touch the real vector store and never download a model:
# the offline hashing embedder and a throw-away ChromaDB folder are used unless a test
# passes its own settings (tests/test_vector_index.py also exercises a real
# Sentence Transformers model built locally).
os.environ.setdefault("CNLP_EMBEDDING_PROVIDER", "hashing")
os.environ["CNLP_VECTOR_STORE_DIR"] = tempfile.mkdtemp(prefix="cnlp_test_vectors_")


def pytest_collection_modifyitems(config, items):
    """Group tests for the Phase 8 reports: unit (tests/unit), integration (tests/integration),
    e2e (tests/e2e, real server with the pilot configuration),
    regression (the original per-component suites in tests/)."""
    import pytest
    for item in items:
        parts = Path(str(item.fspath)).parts
        group = ("unit" if "unit" in parts else "integration" if "integration" in parts
                 else "e2e" if "e2e" in parts else "regression")
        item.add_marker(getattr(pytest.mark, group))
