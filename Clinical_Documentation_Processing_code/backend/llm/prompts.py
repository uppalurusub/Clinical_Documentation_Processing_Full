"""Build chat prompts from retrieved clinical chunks (templates in config/prompts.yaml)."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from backend.core.config_loader import load_yaml


@dataclass
class Source:
    """One retrieved chunk as shown to the model, tagged [S1], [S2], ..."""
    sid: str
    chunk_id: str
    doc_id: str
    file_name: str
    document_type: str
    section: str
    page_start: Optional[int]
    page_end: Optional[int]
    char_start: int
    char_end: int
    score: float
    text: str

    @property
    def pages(self) -> str:
        if self.page_start is None:
            return "?"
        return str(self.page_start) if self.page_end in (None, self.page_start) else f"{self.page_start}-{self.page_end}"

    def as_dict(self) -> dict:
        return asdict(self) | {"pages": self.pages}


def load_templates(config_dir: Path) -> dict:
    return load_yaml(Path(config_dir) / "prompts.yaml")


class PromptBuilder:
    def __init__(self, templates: dict, char_budget: int = 6000):
        self.t = templates
        self.version = templates.get("version", "unversioned")
        self.char_budget = char_budget

    def select_sources(self, passages: list[dict], k: int, file_names: Optional[dict] = None) -> list[Source]:
        """Take the top-k passages that fit the character budget; trim the last one at a sentence end."""
        out, used, seen = [], 0, set()
        for p in passages:
            key = (p["doc_id"], p["char_start"], p["char_end"])
            if key in seen:
                continue
            seen.add(key)
            text = p["text"].strip()
            room = self.char_budget - used
            if room < 200:
                break
            if len(text) > room:
                cut = max(text.rfind(". ", 0, room), text.rfind("\n", 0, room))
                text = text[: cut + 1 if cut > 100 else room].rstrip()
            out.append(Source(f"S{len(out) + 1}", p["chunk_id"], p["doc_id"],
                              (file_names or {}).get(p["doc_id"]) or p.get("file_name") or p["doc_id"],
                              p.get("document_type", ""), p.get("section", ""), p.get("page_start"),
                              p.get("page_end"), p["char_start"], p["char_start"] + len(text), p["score"], text))
            used += len(text)
            if len(out) >= k:
                break
        return out

    def context(self, sources: list[Source]) -> str:
        return "\n".join(self.t["source"].format(sid=s.sid, file_name=s.file_name, document_type=s.document_type or "-",
                                                 pages=s.pages, section=s.section or "-",
                                                 text=re.sub(r"\n{2,}", "\n", s.text)).rstrip() + "\n"
                         for s in sources)

    def messages(self, question: str, sources: list[Source], previous_answer: Optional[str] = None,
                 problems: Optional[list[str]] = None) -> list[dict[str, str]]:
        msgs = [{"role": "system", "content": self.t["system"].strip()},
                {"role": "user", "content": self.t["user"].format(question=question, context=self.context(sources)).strip()}]
        if previous_answer is not None:                       # one repair turn after failed validation
            msgs += [{"role": "assistant", "content": previous_answer},
                     {"role": "user", "content": self.t["regenerate"].format(
                         problems="\n".join(f"- {p}" for p in problems or []),
                         previous_answer=previous_answer).strip()}]
        return msgs
