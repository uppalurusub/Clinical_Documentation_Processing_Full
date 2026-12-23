"""Future enhancements document from config/roadmap.yaml.

    python -m backend.deploy.enhancements      # docs/32_future_enhancements.md
"""
from __future__ import annotations

from pathlib import Path

import yaml

from backend.core.paths import CONFIG_DIR, DOCS_DIR

EFFORT = {"S": "under 1 week", "M": "1-3 weeks", "L": "over 3 weeks"}


def render() -> str:
    rm = yaml.safe_load((CONFIG_DIR / "roadmap.yaml").read_text(encoding="utf-8"))
    lims = yaml.safe_load((CONFIG_DIR / "defects.yaml").read_text(encoding="utf-8")).get("known_limitations", [])
    md = ["# Future enhancements", "",
          "What comes after the controlled pilot, ordered by horizon. Source: `config/roadmap.yaml` (edit there and "
          "run `python -m backend.deploy.enhancements`).", "",
          "## Summary", "", "| id | enhancement | area | horizon | priority | effort |", "|---|---|---|---|---|---|"]
    order = {"next": 0, "later": 1, "vision": 2}
    pri = {"high": 0, "medium": 1, "low": 2}
    items = sorted(rm["enhancements"], key=lambda e: (order[e["horizon"]], pri[e["priority"]], e["id"]))
    md += [f"| {e['id']} | {e['title']} | {e['area']} | {rm['horizon_labels'][e['horizon']]} | {e['priority']} | "
           f"{e['effort']} ({EFFORT[e['effort']]}) |" for e in items]
    for h, label in rm["horizon_labels"].items():
        md += ["", f"## {label}", ""]
        for e in [x for x in items if x["horizon"] == h]:
            md += [f"### {e['id']} - {e['title']}", "",
                   f"* **Why:** {e['why']}", f"* **What:** {e['what']}",
                   f"* **Priority / effort:** {e['priority']} / {e['effort']} ({EFFORT[e['effort']]})"]
            if e.get("addresses"):
                md.append(f"* **Addresses:** {', '.join(e['addresses'])}")
            md.append("")
    md += ["## Known limitations these address", ""] + [f"* {x}" for x in lims] + [
        "", "## Deliberately out of scope for the pilot", "",
        "Security (authentication, roles, audit, encryption), a database server and Docker were excluded on "
        "purpose so the pilot runs on one machine from files. FE-05, FE-06 and FE-07 bring them in before any "
        "production use with real patient data.", ""]
    return "\n".join(md)


def write(out: Path = DOCS_DIR) -> Path:
    p = out / "32_future_enhancements.md"
    p.write_text(render(), encoding="utf-8")
    return p


if __name__ == "__main__":
    print(f"Written: {write()}")
