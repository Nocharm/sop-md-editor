"""Parser tests — trailing and line markers, strays, front matter, icon tokens, purity."""

import ast
import pathlib

from app.dialect import (
    build_doc_tree,
    normalize_source,
    parse_document,
    read_front_matter,
)

TABLE_FENCE_SRC = (
    "{#b-tab1}\n"
    "| a | b |\n"
    "|---|---|\n"
    "| 1 | 2 |\n"
    "\n"
    "1. 단계 {#b-l001}\n"
    "\n"
    "   {#b-fen1}\n"
    "   ```mermaid\n"
    "   flowchart TD\n"
    "   ```\n"
    "\n"
    "> {#b-qt01}\n"
    "> | q |\n"
    "> |---|\n"
    "> | x |\n"
)


def test_parse_reads_trailing_markers() -> None:
    p = parse_document("## 원료 칭량 {#b-x7k2}\n\n칭량은 ±0.5% 이내로 한다. {#b-q81m}\n")

    assert [(b.kind, b.id, b.line_start) for b in p.blocks] == [("heading", "b-x7k2", 0), ("paragraph", "b-q81m", 2)]
    assert build_doc_tree(p, steps="clause")["blocks"][0]["c"] == [{"t": "text", "v": "원료 칭량"}]
    assert p.blocks[0].marker == (len("## 원료 칭량"), len("## 원료 칭량 {#b-x7k2}"))
    assert p.strays == ()


def test_parse_reads_marker_line_before_table_and_fence() -> None:
    p = parse_document(TABLE_FENCE_SRC)

    assert {b.id: b.kind for b in p.blocks} == {"b-tab1": "table", "b-l001": "paragraph", "b-fen1": "fence", "b-qt01": "table"}
    table = p.blocks[0]
    assert (table.line_start, table.line_end, table.marker) == (1, 4, (0, len("{#b-tab1}\n")))
    assert p.strays == ()


def test_parse_keeps_line_marker_text_out_of_the_tree() -> None:
    tree = build_doc_tree(parse_document(TABLE_FENCE_SRC), steps="clause")

    assert "{#b-" not in str(tree)
    assert tree["blocks"][1]["items"][0]["blocks"][1] == {  # 상자가 없어 못 그린 흐름도 — 원문(v)만 있고 그림 칸은 비어 있다
        "t": "flowchart", "line": 8, "id": "b-fen1", "v": "flowchart TD", "svg": None, "w": None, "h": None, "over_budget": False, "boxes": [], "arrows": []}


def test_parse_reads_setext_heading_and_atx_closing_sequence() -> None:
    p = parse_document("제목 {#b-set1}\n=====\n\n## 닫힘 {#b-atx1} ##\n")

    assert [(b.kind, b.id, b.line_start, b.line_end) for b in p.blocks] == [("heading", "b-set1", 0, 2), ("heading", "b-atx1", 3, 4)]
    assert [b["c"] for b in build_doc_tree(p, steps="clause")["blocks"]] == [[{"t": "text", "v": "제목"}], [{"t": "text", "v": "닫힘"}]]


def test_parse_finds_strays() -> None:
    src = "앞 {#b-aaaa}\n뒤 {#b-bbbb}\n\n{#b-cccc}\n\n| a |\n|---|\n"
    p = parse_document(src)

    assert [(s.id, s.line, src[s.span[0]:s.span[1]]) for s in p.strays] == [
        ("b-aaaa", 0, " {#b-aaaa}"), ("b-cccc", 3, "{#b-cccc}\n")]
    assert [b.id for b in p.blocks] == ["b-bbbb", None]
    assert build_doc_tree(p, steps="clause")["blocks"][0]["c"] == [{"t": "text", "v": "앞"}, {"t": "soft"}, {"t": "text", "v": "뒤"}]


def test_parse_keeps_marker_lines_inside_a_fence_as_code() -> None:
    p = parse_document("```text\n{#b-aaaa}\n```\n")

    assert p.strays == () and [(b.kind, b.id) for b in p.blocks] == [("fence", None)]
    assert build_doc_tree(p, steps="clause")["blocks"][0]["v"] == "{#b-aaaa}"


def test_front_matter_keeps_strings() -> None:
    assert parse_document("---\ndoc_no: 001\nrev: 04\n---\n").front_matter == {"doc_no": "001", "rev": "04"}
    assert parse_document("---\na:\n  b: 1\n---\n").issues[0].code == "front_matter_invalid"


def test_read_front_matter_rejects_non_string_maps() -> None:
    for text in ["- a\n- b\n", "a: [1, 2]\n", "a: b: c\n", "a: !!python/object/apply:os.system [echo]\n"]:
        values, issue = read_front_matter(text)
        assert values == {} and issue is not None and (issue.code, issue.severity, issue.line) == ("front_matter_invalid", "block", 0)

    assert read_front_matter("") == ({}, None)
    assert read_front_matter("a: !!python/object:os.system x\n") == ({"a": "x"}, None)   # 태그가 객체를 만들지 않는다


def test_parse_splits_icon_tokens() -> None:
    p = parse_document("보안경 :icon[goggles]을 쓴다 `:icon[code]`\n")

    assert build_doc_tree(p, steps="clause")["blocks"][0]["c"] == [
        {"t": "text", "v": "보안경 "}, {"t": "icon", "key": "goggles"}, {"t": "text", "v": "을 쓴다 "},
        {"t": "code", "v": ":icon[code]"}]


def test_normalize_source_and_line_starts() -> None:
    assert normalize_source("a\r\nb\rc\n") == "a\nb\nc\n"

    p = parse_document("가\r\n나\n")
    assert (p.source, p.lines, p.line_starts) == ("가\n나\n", ("가", "나", ""), (0, 2, 4))


def test_dialect_is_pure() -> None:
    allowed = {"markdown_it", "mdit_py_plugins", "yaml", "app"}
    stdlib_ok = {"__future__", "bisect", "collections", "dataclasses", "functools", "heapq", "html", "math", "re", "secrets", "threading", "types", "typing", "unicodedata"}
    root = pathlib.Path(__file__).resolve().parents[2] / "app" / "dialect"
    for path in root.rglob("*.py"):  # 흐름도 하위 폴더까지 — 거기는 test_pure가 더 좁게도 본다
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                top = name.split(".")[0]
                assert top in allowed | stdlib_ok, f"{path.name} imports {name} — app/dialect stays pure (stdlib · markdown-it · PyYAML)"
                if top == "app":
                    assert name.startswith("app.dialect"), f"{path.name} imports {name} — app/dialect must not use the DB, FastAPI or settings"
