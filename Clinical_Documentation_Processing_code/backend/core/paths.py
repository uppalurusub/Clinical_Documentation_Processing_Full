"""Central place for all project paths. Everything is file-based."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]   # .../Clinical_NLP
CONFIG_DIR = PROJECT_ROOT / "config"
DOCS_DIR = PROJECT_ROOT / "docs"
DATA_DIR = PROJECT_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
INBOX_DIR = DATA_DIR / "inbox"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def ensure_dirs() -> None:
    """Create the working folders if they do not exist."""
    for folder in (DOCS_DIR, SAMPLES_DIR, INBOX_DIR, OUTPUTS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
