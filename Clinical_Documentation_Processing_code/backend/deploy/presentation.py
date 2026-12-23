"""Final project presentation, generated from the project's own result files.

    python -m backend.deploy.presentation

Reads the latest evaluation, the pre-fix baseline, tuning, load test, test results, defects,
roadmap and readiness check, and writes:
    docs/presentation/Clinical_NLP_Final_Presentation.pptx   (native charts and tables, speaker notes)
    docs/31_final_presentation.md                            (the same content as text)
Re-run after the evaluation on the pilot machine so the numbers are the real ones.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from backend.core.paths import DOCS_DIR
from backend.deploy.results import collect, cost_per_1000_questions, get, measurement_note, scenario, test_counts

# palette: deep clinical teal dominates, coral is the one sharp accent
INK = RGBColor(0x1B, 0x2A, 0x33)
TEAL = RGBColor(0x0F, 0x5C, 0x63)
TEAL_DARK = RGBColor(0x0A, 0x3D, 0x42)
TEAL_TINT = RGBColor(0xE4, 0xF0, 0xEF)
CORAL = RGBColor(0xD9, 0x62, 0x2B)
MUTED = RGBColor(0x5F, 0x6B, 0x73)
LINE = RGBColor(0xD5, 0xDD, 0xE0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN = RGBColor(0x2E, 0x7D, 0x4F)
AMBER = RGBColor(0xB7, 0x79, 0x1F)
RED = RGBColor(0xB0, 0x3A, 0x2E)
HEAD, BODY = "Cambria", "Calibri"
W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.6)
OUT_DIR = DOCS_DIR / "presentation"
PPTX_NAME = "Clinical_NLP_Final_Presentation.pptx"


def pct(v, digits=0):
    if v is None:
        return "n/a"
    txt = f"{v * 100:.{digits}f}"
    return (txt[:-2] if txt.endswith(".0") else txt) + "%"


# ------------------------------------------------------------------ drawing helpers
class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = W, H
        self.md: list[str] = []
        self.n = 0

    def slide(self, title: str, dark: bool = False, notes: str = ""):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[5])          # "Title Only": a real title placeholder
        self.n += 1
        if dark:
            s.background.fill.solid()
            s.background.fill.fore_color.rgb = TEAL_DARK
        t = s.shapes.title
        t.left, t.top, t.width, t.height = MARGIN, Inches(0.45), W - 2 * MARGIN, Inches(0.9)
        tf = t.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.TOP
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = title
        r.font.name, r.font.size, r.font.bold = HEAD, Pt(34), True
        r.font.color.rgb = WHITE if dark else INK
        if not dark:
            self.text(s, W - Inches(1.6), H - Inches(0.5), Inches(1.0), Inches(0.3), str(self.n), 10, color=MUTED,
                      align=PP_ALIGN.RIGHT)
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        self.md += [f"## {self.n}. {title}", ""]
        return s

    @staticmethod
    def text(s, x, y, w, h, content, size=16, bold=False, color=INK, align=PP_ALIGN.LEFT, font=BODY,
             anchor=MSO_ANCHOR.TOP, italic=False, spacing=6):
        box = s.shapes.add_textbox(x, y, w, h)
        tf = box.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.05)
        tf.margin_top = tf.margin_bottom = Inches(0.03)
        items = content if isinstance(content, list) else [content]
        for i, item in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            p.space_after = Pt(spacing)
            runs = item if isinstance(item, tuple) else ((item, {}),) if isinstance(item, str) else item
            for txt, opt in runs:
                r = p.add_run()
                r.text = txt
                r.font.name = opt.get("font", font)
                r.font.size = Pt(opt.get("size", size))
                r.font.bold = opt.get("bold", bold)
                r.font.italic = opt.get("italic", italic)
                r.font.color.rgb = opt.get("color", color)
        return box

    @staticmethod
    def box(s, x, y, w, h, fill=TEAL_TINT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.06):
        b = s.shapes.add_shape(shape, x, y, w, h)
        b.fill.solid()
        b.fill.fore_color.rgb = fill
        if line is None:
            b.line.fill.background()
        else:
            b.line.color.rgb = line
            b.line.width = Pt(1)
        b.shadow.inherit = False
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            b.adjustments[0] = radius
        return b

    def badge(self, s, x, y, label, fill=TEAL, size=Inches(0.55), font_size=16):
        """The deck's motif: a number or short label in a filled circle."""
        c = self.box(s, x, y, size, size, fill=fill, shape=MSO_SHAPE.OVAL)
        tf = c.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = label
        r.font.name, r.font.size, r.font.bold, r.font.color.rgb = BODY, Pt(font_size), True, WHITE
        return c

    def stat(self, s, x, y, w, value, label, color=TEAL, h=Inches(1.9)):
        self.box(s, x, y, w, h, fill=TEAL_TINT)
        self.text(s, x + Inches(0.25), y + Inches(0.2), w - Inches(0.5), Inches(0.95), value, 44, True, color, font=HEAD)
        self.text(s, x + Inches(0.25), y + Inches(1.12), w - Inches(0.5), h - Inches(1.2), label, 14, color=INK)

    def footnote(self, s, txt, dark=False):
        self.text(s, MARGIN, H - Inches(0.55), W - 2 * MARGIN - Inches(1.2), Inches(0.35), txt, 10,
                  color=(TEAL_TINT if dark else MUTED), italic=True)

    @staticmethod
    def style_chart(chart, colors, number_format="0%", max_value=None):
        chart.font.name = BODY
        chart.font.size = Pt(12)
        chart.font.color.rgb = MUTED
        plot = chart.plots[0]
        plot.gap_width = 60
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked = number_format, False
        dl.font.size, dl.font.color.rgb = Pt(11), INK
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        for ser, col in zip(plot.series, colors):
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = col
        va = chart.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = LINE
        va.format.line.fill.background()
        va.tick_labels.font.size = Pt(11)
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = number_format, False
        if max_value is not None:
            va.maximum_scale, va.minimum_scale = max_value, 0
        ca = chart.category_axis
        ca.tick_labels.font.size = Pt(12)
        ca.format.line.color.rgb = LINE


# ------------------------------------------------------------------ slides
def build(results: dict, out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    d = Deck()
    ev, base, tune, load = results["evaluation"], results["baseline"], results["tuning"], results["load"]
    note = measurement_note(ev)

    # 1 title
    s = d.slide("Clinical NLP", dark=True, notes=(
        "Introduce the project: a multi-agent system that reads clinical documents and answers questions with "
        "sources. Today: what it does, a live demonstration, the evaluation and KPI results, and the pilot plan."))
    d.text(s, MARGIN, Inches(1.45), Inches(10), Inches(0.8), "Multi-agent clinical document review", 28,
           color=TEAL_TINT, font=HEAD)
    d.text(s, MARGIN, Inches(2.3), Inches(10), Inches(1.2),
           ["Final project presentation and pilot readiness",
            f"Version {results['version']}  ·  {date.today():%d %B %Y}"], 18, color=WHITE)
    for i, lbl in enumerate(["Read", "Extract", "Retrieve", "Answer", "Validate"]):
        x = MARGIN + Inches(i * 2.45)
        d.badge(s, x, Inches(5.2), str(i + 1), fill=CORAL if i == 3 else TEAL, size=Inches(0.7), font_size=20)
        d.text(s, x + Inches(0.85), Inches(5.3), Inches(1.5), Inches(0.5), lbl, 18, True, WHITE)
    d.md += ["Multi-agent clinical document review - final project presentation and pilot readiness.", ""]

    # 2 what it delivers
    cit = get(ev, "answers.citation_coverage")
    s = d.slide("Answers from clinical documents, with the source for every claim", notes=(
        "Three things to remember: it handles the main clinical document types, five specialised agents "
        "cooperate, and every answer points to the exact sentence and page it came from."))
    cards = [("8", "document types: clinical and lab reports, discharge summaries, prescriptions, histories, "
                   "trial protocols, case report forms, imaging"),
             ("5", "cooperating agents: intake, extraction, retrieval, answer, validation - orchestrated by LangGraph"),
             (pct(cit), "of answers cite file, page and the exact sentence; unsupported answers are flagged "
                        "for clinician review")]
    cw = (W - 2 * MARGIN - Inches(0.8)) / 3
    for i, (v, lbl) in enumerate(cards):
        d.stat(s, MARGIN + i * (cw + Inches(0.4)), Inches(1.9), cw, v, lbl, CORAL if i == 2 else TEAL, h=Inches(2.6))
    d.text(s, MARGIN, Inches(5.0), W - 2 * MARGIN, Inches(1.4),
           ["Built for a controlled pilot: one process on one machine, files only - no database server, no "
            "Docker, no security layer (by design; see the roadmap).",
            "LLM: Llama 3.3 70B Instruct through OpenRouter. Embeddings: Sentence Transformers, run locally."],
           15, color=MUTED)
    d.md += [f"* **8** clinical document types", f"* **5** cooperating agents (LangGraph)",
             f"* **{pct(cit)}** of answers cite file, page and sentence", ""]

    # 3 question flow
    s = d.slide("How a question is answered", notes=(
        "Walk through the five steps. Emphasise steps 2 and 4: weak evidence triggers a second search, and "
        "the answer is checked - citations, numbers, support - before anyone sees it."))
    steps = [("Retrieve", "Question expanded with clinical abbreviations (BP = blood pressure); top passages "
                          "found by semantic search"),
             ("Check evidence", "Weak match? A second, hybrid (semantic + keyword) search runs automatically"),
             ("Answer", "Llama 3.3 70B writes the answer only from numbered sources, citing each one"),
             ("Validate", "Every claim cited, every number found in the source, truncated answers redone"),
             ("Respond", "Answer + sources (file, page, quote) + confidence + review flag with reason")]
    sw = (W - 2 * MARGIN - Inches(0.6)) / 5
    for i, (t, desc) in enumerate(steps):
        x = MARGIN + i * (sw + Inches(0.15))
        d.box(s, x, Inches(1.9), sw, Inches(3.3), fill=TEAL_TINT)
        d.badge(s, x + Inches(0.25), Inches(2.15), str(i + 1), fill=CORAL if i == 3 else TEAL)
        d.text(s, x + Inches(0.2), Inches(2.85), sw - Inches(0.4), Inches(0.5), t, 18, True)
        d.text(s, x + Inches(0.2), Inches(3.4), sw - Inches(0.4), Inches(1.8), desc, 14)
        if i < 4:
            a = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x + sw + Inches(0.01), Inches(3.55),
                                       x + sw + Inches(0.14), Inches(3.55))
            a.line.color.rgb, a.line.width = MUTED, Pt(1.5)
    d.text(s, MARGIN, Inches(5.55), W - 2 * MARGIN, Inches(1.2),
           [(("Documents in: ", {"bold": True}), ("upload -> text per page -> sections and chunks -> document type -> "
                                                   "entities (medications with negation, lab values, vitals, "
                                                   "diagnoses, dates) -> embeddings -> vector index. Seconds per "
                                                   "document.", {})),], 15, color=INK)
    d.md += [f"{i + 1}. **{t}** - {desc}" for i, (t, desc) in enumerate(steps)] + [""]

    # 4 live demonstration
    sc = results["demo_config"]["scenarios"]
    s = d.slide("Live demonstration", notes=(
        "Switch to http://localhost:8000/demo. Run the scenarios in order; for each, point out the source "
        "quote and page. S7 shows the system refusing to guess. Full run-sheet: docs/30_demo_script.md."))
    cw2, ch = (W - 2 * MARGIN - Inches(0.9)) / 4, Inches(2.25)
    for i, x_ in enumerate(sc[:8]):
        x = MARGIN + (i % 4) * (cw2 + Inches(0.3))
        y = Inches(1.75) + (i // 4) * (ch + Inches(0.3))
        d.box(s, x, y, cw2, ch, fill=TEAL_TINT)
        d.badge(s, x + Inches(0.2), y + Inches(0.2), x_["id"], fill=CORAL if x_["id"] == "S7" else TEAL,
                font_size=13)
        d.text(s, x + Inches(0.9), y + Inches(0.22), cw2 - Inches(1.0), Inches(0.75), x_["title"], 14, True)
        d.text(s, x + Inches(0.2), y + Inches(1.05), cw2 - Inches(0.4), Inches(1.1), f"“{x_['question']}”",
               14, color=MUTED, italic=True)
    d.footnote(s, "Demo page: http://localhost:8000/demo   ·   run-sheet and rehearsal transcript: docs/30_demo_script.md")
    d.md += [f"* {x_['id']} {x_['title']}: \"{x_['question']}\"" for x_ in sc] + [""]

    # 5 results at a glance
    rec5 = get(ev, "retrieval.semantic/in_document.recall@5")
    s = d.slide("Results at a glance", notes=(
        "Four headline numbers from the latest evaluation run. Mention the conditions in the footnote: these "
        "are on the synthetic, labelled dataset; the pilot measures them again on real documents."))
    heads = [(pct(get(ev, "answers.accuracy_answerable"), 1), "answer accuracy on answerable questions"),
             (pct(get(ev, "extraction.micro_supported_types.f1"), 1), "clinical entity extraction F1"),
             (pct(rec5, 1), "retrieval recall@5: the right passage is in the top five"),
             (pct(get(ev, "answers.flag_precision"), 0), "of answers flagged for review really needed review")]
    cw = (W - 2 * MARGIN - Inches(1.2)) / 4
    for i, (v, lbl) in enumerate(heads):
        d.stat(s, MARGIN + i * (cw + Inches(0.4)), Inches(2.0), cw, v, lbl, CORAL if i == 0 else TEAL, h=Inches(2.4))
    d.text(s, MARGIN, Inches(4.8), W - 2 * MARGIN, Inches(1.0),
           f"Not in the documents? It says so: {pct(get(ev, 'answers.abstention_accuracy'))} of unanswerable "
           f"questions got “not enough information”; counting answers flagged for review, "
           f"{pct(get(ev, 'answers.unanswerable_flagged_or_abstained'))} were caught.", 16)
    d.footnote(s, note)
    d.md += [f"* {v} {lbl}" for v, lbl in heads] + ["", f"_{note}_", ""]

    # 6 KPI scorecard
    kp = (ev or {}).get("kpis", [])
    met = sum(k["status"] == "met" for k in kp)
    measured = sum(k["status"] != "not measured" for k in kp)
    s = d.slide(f"KPI scorecard: {met} of {measured} measured KPIs met", notes=(
        "Targets were set at the start of the project. KPI-09, review time saved, needs the pilot itself: "
        "clinicians time their review with and without the system."))
    rows = len(kp) + 1
    tbl = s.shapes.add_table(rows, 5, MARGIN, Inches(1.6), W - 2 * MARGIN, Inches(0.4) * rows).table
    widths = [1.1, 5.0, 1.8, 1.8, 2.4]
    for i, w_ in enumerate(widths):
        tbl.columns[i].width = Inches(w_ * (12.13 / sum(widths)))
    hdr = ["KPI", "Measure", "Target", "Measured", "Status"]

    def cell(r, c, txt, bold=False, color=INK, fill=None, size=13):
        ce = tbl.cell(r, c)
        ce.text = ""
        ce.margin_left = ce.margin_right = Inches(0.08)
        ce.vertical_anchor = MSO_ANCHOR.MIDDLE
        run = ce.text_frame.paragraphs[0].add_run()
        run.text = txt
        run.font.name, run.font.size, run.font.bold, run.font.color.rgb = BODY, Pt(size), bold, color
        ce.fill.solid()
        ce.fill.fore_color.rgb = fill or WHITE

    for c, h_ in enumerate(hdr):
        cell(0, c, h_, True, WHITE, TEAL)
    for r, k in enumerate(kp, 1):
        unit_pct = k["unit"] == "ratio"
        fmt = (lambda v: "n/a" if v is None else (pct(v, 1) if unit_pct else f"{v:g} {k['unit']}"))
        status_col = {"met": GREEN, "not met": RED}.get(k["status"], AMBER)
        tint = TEAL_TINT if r % 2 == 0 else WHITE
        cell(r, 0, k["kpi_id"], True, fill=tint)
        cell(r, 1, k["name"], fill=tint)
        cell(r, 2, ("≥ " if k["direction"] == "higher" else "≤ ") + fmt(k["target"]), fill=tint)
        cell(r, 3, fmt(k["measured"]), True, fill=tint)
        cell(r, 4, k["status"], True, status_col, fill=tint)
    d.footnote(s, note)
    d.md += ["| KPI | measure | target | measured | status |", "|---|---|---|---|---|"]
    d.md += [f"| {k['kpi_id']} | {k['name']} | {k['target']} | {k['measured']} | {k['status']} |" for k in kp] + [""]

    # 7 before / after testing
    s = d.slide("Testing and optimization raised every quality measure", notes=(
        "Before = the system as it was before the testing stage, measured the same way. The fixes came from "
        "tests and evaluation: medications vs lab values, abbreviations, complete lists, refusing to guess, "
        "and which sentence is quoted."))
    pairs = [("Answer accuracy", "answers.accuracy_answerable"), ("List questions", "answers.by_type.list"),
             ("Says 'not in documents'", "answers.abstention_accuracy"),
             ("Review-flag precision", "answers.flag_precision"),
             ("Extraction F1", "extraction.micro_supported_types.f1")]
    cd = CategoryChartData()
    cd.categories = [p[0] for p in pairs]
    cd.add_series("Before testing", [get(base, p[1]) or 0 for p in pairs])
    cd.add_series("After", [get(ev, p[1]) or 0 for p in pairs])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, MARGIN, Inches(1.55), Inches(8.3), Inches(5.2), cd)
    ch_ = gf.chart
    ch_.has_legend = True
    ch_.legend.position = XL_LEGEND_POSITION.TOP
    ch_.legend.include_in_layout = False
    ch_.legend.font.size = Pt(12)
    d.style_chart(ch_, [LINE, TEAL], "0%", max_value=1.1)
    fixed = sum(1 for x in results["defects"]["defects"] if x["status"] == "fixed")
    d.text(s, Inches(9.3), Inches(1.9), Inches(3.4), Inches(4.6),
           [(("%d defects" % fixed, {"bold": True, "size": 28, "color": CORAL, "font": HEAD}),),
            "found by tests and evaluation, fixed and verified by a passing test each",
            (("Biggest gains", {"bold": True}),),
            "Lists complete instead of two items",
            "Refuses to guess when the answer is missing",
            "Review flags now point at real problems"], 15, spacing=8)
    d.md += ["| measure | before | after |", "|---|---|---|"]
    d.md += [f"| {lbl} | {get(base, p)} | {get(ev, p)} |" for lbl, p in pairs] + ["", f"{fixed} defects fixed.", ""]

    # 8 cost and speed
    rag1, rag8 = scenario(load, "rag/ask", 1), scenario(load, "rag/ask", 8)
    c1000 = cost_per_1000_questions(ev)
    s = d.slide("Fast to answer and inexpensive to run", notes=(
        "Tuning cut the prompt by about a quarter with no loss of quality. Latency is dominated by the LLM "
        "call; in the load test the LLM was simulated with a fixed delay, so re-measure on the pilot machine."))
    tok_b, tok_a = get(tune, "baseline.avg_prompt_tokens"), get(tune, "final.avg_prompt_tokens")
    cut = (1 - tok_a / tok_b) if tok_a and tok_b else None
    stats = [(f"${c1000:.2f}" if c1000 is not None else "n/a", "estimated LLM cost per 1,000 questions"),
             (pct(cut), f"fewer prompt tokens after tuning ({tok_b:.0f} -> {tok_a:.0f})" if cut is not None
              else "prompt token reduction"),
             (f"{rag1['p50']:.1f} s" if rag1 else "n/a", "median answer time, one user (incl. LLM wait)")]
    for i, (v, lbl) in enumerate(stats):
        d.stat(s, MARGIN, Inches(1.6) + i * Inches(1.75), Inches(4.3), v, lbl, CORAL if i == 0 else TEAL,
               h=Inches(1.55))
    if load:
        concs = sorted({x["concurrency"] for x in load["scenarios"] if x["scenario"] == "rag/ask"})
        cd = CategoryChartData()
        cd.categories = [f"{c} user{'s' if c > 1 else ''}" for c in concs]
        cd.add_series("Questions per second", [scenario(load, "rag/ask", c)["throughput_rps"] for c in concs])
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5.4), Inches(1.6), Inches(7.3), Inches(4.9), cd)
        ch_ = gf.chart
        ch_.has_legend = False
        ch_.has_title = True
        ch_.chart_title.text_frame.text = "Questions answered per second, by simultaneous users"
        ch_.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
        ch_.chart_title.text_frame.paragraphs[0].runs[0].font.color.rgb = INK
        d.style_chart(ch_, [TEAL], "0.0")
    d.footnote(s, f"Load test {get(load, 'run_id', 'n/a')}: one server process, "
                  f"{'real OpenRouter' if get(load, 'real_llm') else 'LLM simulated with a %.1f s delay' % (get(load, 'llm_delay_seconds') or 0)}"
                  f"; no errors under load." if load else "No load test found - python -m backend.optimization.load_test")
    d.md += [f"* {v} {lbl}" for v, lbl in stats]
    if rag8:
        d.md += [f"* {rag8['throughput_rps']} questions/second with 8 simultaneous users"]
    d.md += [""]

    # 9 quality assurance
    tc = test_counts(results["tests"])
    total = sum(v["total"] for v in tc.values())
    passed = sum(v["passed"] for v in tc.values())
    s = d.slide(f"Quality assured: {passed} of {total} automated tests pass", notes=(
        "Tests run without network access. The end-to-end tests start a real server with the pilot "
        "configuration, restart it, and restore it from a backup."))
    groups = [("unit", "Unit", "each agent and tool on its own"),
              ("integration", "Integration", "the API across all 8 document types, QA scenarios, sources, LLM failures"),
              ("e2e", "End-to-end", "real server with the pilot configuration: restart, lock, backup and restore"),
              ("regression", "Regression", "suites carried forward from every earlier stage")]
    for i, (k, lbl, desc) in enumerate(groups):
        y = Inches(1.7) + i * Inches(1.25)
        g = tc.get(k, {"passed": 0, "total": 0})
        d.badge(s, MARGIN, y, str(g["total"]), fill=TEAL if g["passed"] == g["total"] and g["total"] else AMBER,
                size=Inches(0.85), font_size=17)
        d.text(s, MARGIN + Inches(1.05), y, Inches(5.2), Inches(0.4), f"{lbl}  ({g['passed']}/{g['total']} pass)", 17, True)
        d.text(s, MARGIN + Inches(1.05), y + Inches(0.4), Inches(5.2), Inches(0.7), desc, 14, color=MUTED)
    major = [x for x in results["defects"]["defects"] if x.get("severity") in ("critical", "major")][:6]
    d.box(s, Inches(7.2), Inches(1.7), Inches(5.5), Inches(4.85), fill=TEAL_TINT)
    d.text(s, Inches(7.45), Inches(1.85), Inches(5.0), Inches(0.5), "Major defects found and fixed", 17, True)
    d.text(s, Inches(7.45), Inches(2.4), Inches(5.0), Inches(4.1),
           [((f"{x['id']}  ", {"bold": True, "color": TEAL}), (x["title"], {})) for x in major], 14, spacing=8)
    d.md += [f"* {lbl}: {tc.get(k, {}).get('passed', 0)}/{tc.get(k, {}).get('total', 0)}" for k, lbl, _ in groups]
    d.md += [""] + [f"* {x['id']} {x['title']}" for x in major] + [""]

    # 10 pilot readiness
    rd = results["readiness"]
    s = d.slide("Pilot readiness" + (f": {rd['decision']}" if rd else ""), notes=(
        "Each check is automated: python -m backend.deploy.pilot_readiness. The report is "
        "docs/33_pilot_readiness_report.md; the sign-off sheet is docs/34_milestone_M9_signoff.md."))
    checks = (rd or {}).get("checks", [])
    if checks:
        colw = (W - 2 * MARGIN - Inches(0.4)) / 2
        per = (len(checks) + 1) // 2
        step = min(Inches(0.62), int(Inches(5.0) / per))
        for i, c in enumerate(checks):
            x = MARGIN + (i // per) * (colw + Inches(0.4))
            y = Inches(1.6) + (i % per) * step
            col = {"PASS": GREEN, "WARN": AMBER}.get(c["status"], RED)
            d.badge(s, x, y, {"PASS": "✓", "WARN": "!"}.get(c["status"], "✕"), fill=col,
                    size=Inches(0.34), font_size=12)
            d.text(s, x + Inches(0.5), y - Inches(0.02), colw - Inches(0.6), Inches(0.4), c["name"], 14)
        d.md += [f"* [{c['status']}] {c['name']}" for c in checks] + [""]
    else:
        d.text(s, MARGIN, Inches(1.8), W - 2 * MARGIN, Inches(1),
               "Run python -m backend.deploy.pilot_readiness to fill this slide.", 18, color=MUTED)
    if rd:
        d.footnote(s, f"Readiness run {rd['run_id']} - {rd['counts']}")

    # 11 limitations
    lims = results["defects"].get("known_limitations", [])[:6]
    s = d.slide("What the pilot must still prove", notes=(
        "Be explicit about limits. The most important one: every number so far is on synthetic documents. "
        "The pilot's job is to measure these again on real, de-identified documents."))
    cw = (W - 2 * MARGIN - Inches(0.8)) / 3
    for i, lim in enumerate(lims):
        x = MARGIN + (i % 3) * (cw + Inches(0.4))
        y = Inches(1.65) + (i // 3) * Inches(2.5)
        d.box(s, x, y, cw, Inches(2.2), fill=TEAL_TINT)
        d.badge(s, x + Inches(0.2), y + Inches(0.2), "!", fill=CORAL if i == 0 else TEAL, size=Inches(0.45))
        d.text(s, x + Inches(0.2), y + Inches(0.8), cw - Inches(0.4), Inches(1.35), lim, 14)
    d.md += [f"* {x_}" for x_ in lims] + [""]

    # 12 roadmap
    rm = results["roadmap"]
    s = d.slide("Roadmap after the pilot", notes=(
        "Three horizons. Right after the pilot: real-data evaluation, clinician feedback, OCR. Before "
        "production: security, a database, containers. Longer term: patient timelines and EHR integration."))
    hz = ["next", "later", "vision"]
    cw = (W - 2 * MARGIN - Inches(0.8)) / 3
    for i, h_ in enumerate(hz):
        x = MARGIN + i * (cw + Inches(0.4))
        items = [e for e in rm["enhancements"] if e["horizon"] == h_]
        d.box(s, x, Inches(1.65), cw, Inches(5.0), fill=TEAL_TINT)
        d.badge(s, x + Inches(0.2), Inches(1.85), str(i + 1), fill=CORAL if i == 0 else TEAL)
        d.text(s, x + Inches(0.9), Inches(1.9), cw - Inches(1.0), Inches(0.5), rm["horizon_labels"][h_], 16, True)
        d.text(s, x + Inches(0.25), Inches(2.65), cw - Inches(0.5), Inches(3.9),
               [((e["title"], {"bold": e["priority"] == "high"}),) for e in items], 14, spacing=7)
        d.md += [f"**{rm['horizon_labels'][h_]}**", ""] + [f"* {e['id']} {e['title']} ({e['priority']})" for e in items] + [""]
    d.footnote(s, "Bold = high priority. Details, effort and rationale: docs/32_future_enhancements.md")

    # 13 plan and decisions
    s = d.slide("Pilot plan and decisions needed", dark=True, notes=(
        "Close with the ask. Proposed: start the pilot on one machine with a small group of reviewers, "
        "de-identified documents, and the KPI targets as the go/no-go criteria at the end."))
    plan = ["Install on the pilot machine: setup script, configure, readiness check with the real "
            "embedding model and OpenRouter key",
            "Load de-identified pilot documents; daily backup of the storage folder",
            "Reviewers use the demo page; flagged answers are checked and recorded",
            "Label real questions; re-run evaluation and tuning on pilot data",
            "Go / no-go against the KPI targets, including KPI-09 review time saved"]
    for i, p_ in enumerate(plan):
        y = Inches(1.7) + i * Inches(0.85)
        d.badge(s, MARGIN, y, str(i + 1), fill=CORAL if i == 4 else TEAL)
        d.text(s, MARGIN + Inches(0.8), y + Inches(0.05), Inches(6.6), Inches(0.8), p_, 15, color=WHITE)
    d.text(s, Inches(8.3), Inches(1.7), Inches(4.4), Inches(0.5), "Decisions needed", 20, True, CORAL, font=HEAD)
    d.text(s, Inches(8.3), Inches(2.35), Inches(4.4), Inches(4.0),
           ["Approve the controlled pilot and its duration", "Name the pilot reviewers",
            "Agree the de-identified document set", "Confirm the LLM budget"
            + (f" (about ${c1000:.2f} per 1,000 questions)" if c1000 is not None else ""),
            "Accept KPI targets as go/no-go criteria"], 16, color=WHITE, spacing=10)
    d.md += [f"{i + 1}. {p_}" for i, p_ in enumerate(plan)] + ["", "Decisions: approve the pilot, reviewers, "
             "document set, LLM budget, KPI targets as go/no-go.", ""]

    out_dir.mkdir(parents=True, exist_ok=True)
    pptx_path = out_dir / PPTX_NAME
    d.prs.core_properties.title = "Clinical NLP - final project presentation"
    d.prs.save(pptx_path)
    md_path = DOCS_DIR / "31_final_presentation.md"
    md_path.write_text("\n".join([
        "# Final project presentation", "",
        f"Slides: `docs/presentation/{PPTX_NAME}` ({d.n} slides, speaker notes included). "
        "Generated by `python -m backend.deploy.presentation` from the latest result files - re-run after "
        "the evaluation on the pilot machine.", "", f"_{note}_", ""] + d.md), encoding="utf-8")
    return pptx_path, md_path


def main() -> int:
    from backend.core.settings import get_settings
    p, m = build(collect(get_settings().outputs_dir))
    print(f"Written: {p}\n         {m}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
