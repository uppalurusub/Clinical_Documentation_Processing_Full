"""Turn the phase plan into dated weeks and a Mermaid Gantt chart."""
from __future__ import annotations

from datetime import date, timedelta

from backend.core.models import ProjectConfig


def schedule(cfg: ProjectConfig) -> list[dict]:
    start = date.fromisoformat(cfg.plan_start_date)
    rows = []
    for p in sorted(cfg.phases, key=lambda x: x.week):
        week_start = start + timedelta(weeks=p.week - 1)
        week_end = week_start + timedelta(weeks=p.duration_weeks - 1, days=4)   # last Friday
        rows.append({
            "phase": p.phase,
            "week": p.week if p.duration_weeks == 1 else f"{p.week}-{p.week + p.duration_weeks - 1}",
            "duration_weeks": p.duration_weeks,
            "name": p.name,
            "start": week_start.isoformat(),
            "end": week_end.isoformat(),
            "milestone": p.milestone,
            "deliverables": p.deliverables,
            "objective": p.objective,
        })
    return rows


def mermaid_gantt(rows: list[dict]) -> str:
    lines = ["```mermaid", "gantt", "    title Clinical NLP - Project Plan",
             "    dateFormat YYYY-MM-DD", "    axisFormat %d %b"]
    for r in rows:
        lines.append(f"    section Phase {r['phase']}")
        days = 7 * r.get("duration_weeks", 1) - 2
        lines.append(f"    {r['name']} :p{r['phase']}, {r['start']}, {days}d")
        lines.append(f"    {r['milestone']} :milestone, m{r['phase']}, {r['end']}, 0d")
    lines.append("```")
    return "\n".join(lines)
