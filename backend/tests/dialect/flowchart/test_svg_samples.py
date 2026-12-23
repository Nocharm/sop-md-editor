"""SVG samples file — the server's SVGs written to a JSON file that the frontend's sanitizer test (src/lib/preview-html.test.ts) reads too.

The file is checked in; this test fails when the drawing changed without rewriting it. Rewrite: SMDE_UPDATE_SVG_SAMPLES=1 pytest tests/dialect/flowchart/test_svg_samples.py
"""

import json
import os
from dataclasses import replace
from pathlib import Path

from app.dialect.flowchart.draw import draw_flowchart
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.svg import FlowMarks, render_svg
from tests.dialect.flowchart.mermaid_samples import CASES

SAMPLES_PATH = Path(__file__).with_name("svg_samples.json")
MARKUP_SOURCE = 'flowchart TD\n    n1["pH #lt;script#gt; & #quot;따옴표#quot; (괄호)"] -->|"예 | 아니오"| n2["끝"]'


def build_samples() -> dict[str, str]:
    samples: dict[str, str] = {}
    for name, source in CASES.items():
        chart, _ = read_flowchart(source)
        assert chart is not None
        samples[name] = render_svg(draw_flowchart(chart))
    chart, _ = read_flowchart(MARKUP_SOURCE)
    assert chart is not None
    samples["markup-text"] = render_svg(draw_flowchart(chart))
    chart, _ = read_flowchart(CASES["2-branch-merge"])
    assert chart is not None
    marks = FlowMarks(boxes={chart.boxes[0].id: "added", chart.boxes[1].id: "changed", chart.boxes[2].id: "removed"}, arrows={0: "changed"})
    samples["marked"] = render_svg(draw_flowchart(chart), marks)
    linked = replace(chart, boxes=tuple(replace(box, link=f"b-a1b{n}") for n, box in enumerate(chart.boxes)))
    samples["linked"] = render_svg(draw_flowchart(linked))
    return samples


def test_svg_samples_file_is_current() -> None:
    samples = build_samples()
    if os.environ.get("SMDE_UPDATE_SVG_SAMPLES") == "1":
        SAMPLES_PATH.write_text(json.dumps(samples, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    stored = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))

    assert stored == samples, "the drawing changed — rewrite the file with SMDE_UPDATE_SVG_SAMPLES=1 and run the frontend tests"


def test_samples_use_only_what_the_preview_sanitizer_allows() -> None:
    allowed_tags = {"svg", "g", "path", "rect", "text"}
    for name, svg in build_samples().items():
        assert {tag for tag in ("<script", "<image", "<use", "<foreignObject", "<style", "<a ") if tag in svg} == set(), name
        assert svg.count("<svg") == 1 and allowed_tags >= {part.split(" ")[0].split(">")[0].lstrip("<") for part in svg.split("<")[1:] if not part.startswith("/")}, name
