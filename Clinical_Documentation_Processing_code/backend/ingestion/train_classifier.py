"""Train the ML document classifier on the sample dataset and save it as a file.

Run from the Clinical_NLP folder (after generating the dataset):
    python -m backend.ingestion.train_classifier
Writes outputs/models/document_classifier.pkl (path set by CNLP_CLASSIFIER_MODEL_PATH).
With the model present, CNLP_CLASSIFIER_MODE=hybrid (default) or ml uses it automatically.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from backend.core.config_loader import load_project_config
from backend.core.settings import Settings, get_settings
from .classifier import MLClassifier
from .pipeline import IngestionPipeline


@dataclass
class DatasetDoc:
    file: str
    label: str
    group: str
    pages_expected: int
    has_title: bool
    state: object                  # processed DocumentState (not saved to outputs)


def load_dataset(settings: Settings, mode: str = "rules") -> list[DatasetDoc]:
    """Run every dataset PDF through the ingestion pipeline in memory."""
    labels_csv = Path(settings.dataset_dir) / "labels.csv"
    if not labels_csv.exists():
        raise FileNotFoundError(f"{labels_csv} not found - run: python -m backend.dataset.generate_dataset")
    pipe = IngestionPipeline(load_project_config(settings.config_dir), settings, classifier_mode=mode)
    docs = []
    with open(labels_csv, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            path = Path(settings.dataset_dir) / row["file"]
            docs.append(DatasetDoc(row["file"], row["document_type"], row["category_group"],
                                   int(row["pages"]), row["has_title"] == "True",
                                   pipe.process(path, doc_id=path.stem)))
    return docs


def train_and_save(settings: Settings) -> MLClassifier:
    docs = load_dataset(settings)
    model = MLClassifier.train([d.state.raw_text for d in docs], [d.label for d in docs])
    model.save(settings.classifier_model_path)
    return model


def main() -> None:
    s = get_settings()
    model = train_and_save(s)
    print(f"Trained on {model.info['n_samples']} documents, {len(model.info['classes'])} classes")
    print(f"Saved model to {s.classifier_model_path}")


if __name__ == "__main__":
    main()
