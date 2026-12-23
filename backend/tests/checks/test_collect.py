"""Check collection tests — icon and asset checks, and how every source of issues is merged and ordered."""

from app.checks.collect import check_assets, check_icons, collect_checks
from app.dialect import IconView, apply_edits, build_doc_tree, parse_document
from app.templates.rules import parse_rules

SRC = ":icon[old] 와 :icon[old]\n"
RULES = parse_rules({
    "kind": "SOP",
    "front_matter": {"required": [], "severity": "block"},
    "sections": {"severity": "block", "items": [{"key": "purpose", "names": {"en": "Purpose", "ko": "목적"}, "required": True}]},
    "numbering": {"severity": "warn"},
})


def tree_of(src: str) -> dict:
    return build_doc_tree(parse_document(src), steps="clause")


def test_icon_checks() -> None:
    issues = check_icons(tree_of(SRC), {"old": IconView("old", "new", "merged", "옛")}, SRC)

    assert [(i.code, i.severity, i.line, dict(i.args)) for i in issues] == [("icon_merged", "warn", 0, {"key": "old", "into": "new"})]
    assert apply_edits(SRC, issues[0].fix) == ":icon[new] 와 :icon[new]\n"


def test_icon_unknown_and_provisional_report_the_first_spot_once_per_key() -> None:
    src = "첫 줄\n\n:icon[nope] :icon[tmp] :icon[nope]\n\n:icon[nope]\n"
    icons = {"tmp": IconView("tmp", "tmp", "provisional", "임시")}

    issues = check_icons(tree_of(src), icons, src)

    assert [(i.code, i.severity, i.line, dict(i.args)) for i in issues] == [
        ("icon_unknown", "block", 2, {"key": "nope"}),
        ("icon_provisional", "warn", 2, {"key": "tmp"}),
    ]


def test_icon_checks_find_icons_in_table_cells_and_keep_official_ones_quiet() -> None:
    src = "| a |\n|---|\n| :icon[ok] :icon[gone] |\n"
    icons = {"ok": IconView("ok", "ok", "official", "확인")}

    issues = check_icons(tree_of(src), icons, src)

    assert [(i.code, i.line) for i in issues] == [("icon_unknown", 2)]


def test_asset_missing() -> None:
    src = "![x](asset:a-zzzzzzzz)\n\n문단 ![y](asset:a-abcd1234)\n"

    issues = check_assets(tree_of(src), {"a-abcd1234"})

    assert [(i.code, i.severity, i.line, dict(i.args)) for i in issues] == [("asset_missing", "block", 0, {"asset": "a-zzzzzzzz"})]
    assert check_assets(tree_of(src), {"a-abcd1234", "a-zzzzzzzz"}) == []


def test_collect_orders_and_combines() -> None:
    src = "<div>x</div>\n\n# 개요\n\n:icon[nope] :icon[tmp]\n"
    icons = {"tmp": IconView("tmp", "tmp", "provisional", "임시")}
    parsed = parse_document(src)

    issues = collect_checks(parsed, build_doc_tree(parsed, steps="clause"), lang="ko", kind="SOP", rules=RULES, icons=icons, asset_ids=set())

    assert [(i.code, i.severity, i.line) for i in issues] == [
        ("raw_html", "block", 0),
        ("section_missing", "block", 0),
        ("section_extra", "warn", 2),
        ("icon_unknown", "block", 4),
        ("icon_provisional", "warn", 4),
    ]
