"""EQUIS 판정 — 번호 꼴 · 행 읽기 · 현행 · 다음 · 폐기 · Rev. 대조. 순수 함수라 HTTP도 DB도 없다. 행은 모두 합성이다."""

from datetime import date
from typing import Any

import pytest

from app.equis.models import EquisLookup
from app.equis.rules import (
    MAX_TEXT_CHARS,
    DocFacts,
    VersionFact,
    build_facts,
    dump_facts,
    is_same_version,
    load_facts,
    match_rev,
    parse_row,
    read_day,
    read_number,
)
from tests.equis import AUTHOR, OWNER, make_effective, make_raw

NUMBER = "SOP-EQ-0001"
INHERITED = {"DOC_APPROVED_DATE_KST": "2025-08-20T00:00:00.000Z", "DOC_EFFECTIVE_DATE_KST": "2025-09-17T00:00:00.000Z"}


def judge(*raws: dict[str, Any]) -> DocFacts:
    rows = [parse_row(raw) for raw in raws]
    assert all(row is not None for row in rows)
    return build_facts(rows)  # type: ignore[arg-type]


def list_versions(facts: DocFacts) -> tuple[str | None, list[str], str | None, str | None]:
    """(현행, 진행 중, 다음, 폐기)의 버전 글자."""
    current, coming, retired = facts.current, facts.next_version, facts.retired
    return current and current.version, [fact.version for fact in facts.in_progress], coming and coming.version, retired and retired.version


# --- 읽기 ---


@pytest.mark.parametrize(("text", "number"), [(" sop-qa-0044 ", "SOP-QA-0044"), ("FRM-ABC-2047-02", "FRM-ABC-2047-02"), ("WI 12/3_a.b", "WI 12/3_A.B"), ("A" * 100, "A" * 100)])
def test_a_document_number_is_trimmed_and_uppercased(text: str, number: str) -> None:
    assert read_number(text) == number


@pytest.mark.parametrize("text", [None, "", "   ", "A", "문서-001", "SOP'; DROP TABLE X--", "SOP-QA-0044;", "SOP-QA-0044\nX", "-SOP", "SOP" + chr(0), "A" * 101])
def test_a_text_that_is_not_a_document_number_is_not_asked(text: str | None) -> None:
    assert read_number(text) is None


def test_the_longest_number_fits_the_key_column() -> None:
    assert EquisLookup.__table__.c.doc_number.type.length == 100


def test_a_row_keeps_only_the_columns_we_use() -> None:
    row = parse_row(make_effective(NUMBER, "4.0"))

    assert row is not None
    assert OWNER not in repr(row) and AUTHOR not in repr(row)
    assert (row.number, row.version, row.version_text, row.status) == (NUMBER, (4, 0), "4.0", "Effective")
    assert (row.approved_on, row.effective_on, row.retired_on) == (date(2025, 2, 20), date(2025, 3, 2), None)


def test_a_row_takes_numbers_nulls_and_odd_values() -> None:
    row = parse_row(make_raw(NUMBER.lower() + " ", 2, "Effective", DOC_DOCUMENT_ID=900001, DOC_OWNING_DEPARTMENT=None, DOC_DOCUMENT_NAME={"a": 1}, DOC_LIFECYCLE=None))  # type: ignore[arg-type]

    assert row is not None
    assert (row.number, row.doc_id, row.version, row.version_text, row.department, row.title) == (NUMBER, "900001", (2, 0), "2", "", "")


@pytest.mark.parametrize("column", ["DOC_DOCUMENT_NUMBER", "DOC_DOCUMENT_ID", "DOC_VERSION", "DOC_DOCUMENT_STATUS"])
def test_a_row_without_a_needed_column_is_not_read(column: str) -> None:
    assert parse_row({**make_effective(NUMBER), column: ""}) is None
    assert parse_row({key: value for key, value in make_effective(NUMBER).items() if key != column}) is None
    assert parse_row([column]) is None


def test_a_text_that_cannot_be_stored_or_sent_is_dropped_and_a_long_one_cut() -> None:
    broken = parse_row(make_effective(NUMBER, DOC_DOCUMENT_NAME="제목" + chr(0xD800), DOC_OWNING_DEPARTMENT="A" * 1000))

    assert broken is not None and (broken.title, len(broken.department)) == ("", MAX_TEXT_CHARS)


@pytest.mark.parametrize(
    ("value", "day"),
    [("2025-09-17T00:00:00.000Z", date(2025, 9, 17)), ("2025-09-17", date(2025, 9, 17)), ("2025-09-17 23:59:00", date(2025, 9, 17)), ("2025-13-40", None), ("N/A", None), ("", None), (None, None), (20250917, None)],
)
def test_a_kst_date_is_read_as_written(value: object, day: date | None) -> None:
    assert read_day(value) == day  # 자정 Z를 UTC로 보고 옮기면 하루가 밀린다


# --- 문서 하나 ---


def test_the_current_version_comes_from_the_status_not_the_latest_flag() -> None:
    """실제 표의 모양 — 최신 표시는 여러 행이 참이고, 남은 초안에도 앞 버전의 날짜가 적혀 있다."""
    facts = judge(
        make_raw(NUMBER, "13.0", "Superseded"),
        make_raw(NUMBER, "13.4", "In Review", **INHERITED),
        make_effective(NUMBER, "14.0", "2025-08-20", "2025-09-17"),
        make_raw(NUMBER, "14.1", "Draft", **INHERITED),
        make_raw(NUMBER, "14.2", "In Review", **INHERITED),
        make_raw(NUMBER, "15.0", "Authorized", DOC_APPROVED_DATE_KST="2026-12-23T00:00:00.000Z", DOC_EFFECTIVE_DATE_KST="2027-01-04T00:00:00.000Z"),
    )

    assert list_versions(facts) == ("14.0", ["14.1", "14.2", "15.0"], "15.0", None)  # 13.4는 14.0에 밀려 남은 초안
    assert facts.current == VersionFact("14.0", "Effective", date(2025, 8, 20), date(2025, 9, 17))
    assert facts.in_progress[1] == VersionFact("14.2", "In Review")  # 물려받은 날짜는 그 버전의 것이 아니다
    assert facts.in_progress[2] == VersionFact("15.0", "Authorized", date(2026, 12, 23), date(2027, 1, 4))


@pytest.mark.parametrize(
    ("lifecycle", "status", "is_current"),
    [
        ("Draft to Effective Lifecycle", "Effective", True),
        ("Draft to Effective Lifecycle", "Approved", False),
        ("Draft to Approved Lifecycle", "Approved", True),
        ("DRAFT TO APPROVED LIFECYCLE", "approved", True),
        ("Initial to Final Lifecycle", "Final", True),
        ("Initial to Final Lifecycle", "Initial", False),
        ("Some Other Lifecycle", "Approved", True),
        ("", "Effective", True),
        ("", "Draft", False),
    ],
)
def test_the_end_status_follows_the_lifecycle(lifecycle: str, status: str, is_current: bool) -> None:
    facts = judge(make_raw(NUMBER, "1.0", status, DOC_LIFECYCLE=lifecycle))

    assert (facts.current is not None) is is_current


def test_each_version_is_judged_by_its_own_lifecycle() -> None:
    facts = judge(make_raw(NUMBER, "1.0", "Final", DOC_LIFECYCLE="Initial to Final Lifecycle"), make_raw(NUMBER, "2.0", "Draft"))

    assert list_versions(facts) == ("1.0", ["2.0"], "2.0", None)


def test_versions_are_ordered_by_number_not_by_text() -> None:
    facts = judge(make_effective(NUMBER, "10.0"), make_raw(NUMBER, "9.0", "Superseded"), make_raw(NUMBER, "10.2", "Draft"), make_raw(NUMBER, "10.10", "In Review"))

    assert list_versions(facts) == ("10.0", ["10.2", "10.10"], "10.10", None)


def test_the_highest_version_is_next_when_nothing_is_in_use_yet() -> None:
    facts = judge(make_raw(NUMBER, "0.1", "Draft"), make_raw(NUMBER, "1.0", "In Approval", DOC_DOCUMENT_NAME="New Procedure"))

    assert list_versions(facts) == (None, ["0.1", "1.0"], "1.0", None)
    assert facts.title == "New Procedure"  # 쓰는 버전이 없으면 가장 높은 버전의 이름


@pytest.mark.parametrize(("status", "column"), [("Obsolete", "DOC_OBSOLETE_DATE_KST"), ("Withdrawn", "DOC_WITHDRAWN_DATE_KST")])
def test_a_retired_document_has_no_next_version(status: str, column: str) -> None:
    facts = judge(make_raw(NUMBER, "2.0", "Superseded"), make_raw(NUMBER, "3.0", status, **{column: "2018-11-21T00:00:00.000Z"}, **INHERITED))

    assert list_versions(facts) == (None, [], None, "3.0")
    assert facts.retired == VersionFact("3.0", status, retired_on=date(2018, 11, 21))


def test_a_withdrawn_top_leaves_the_version_in_use_visible() -> None:
    facts = judge(make_effective(NUMBER, "3.0"), make_raw(NUMBER, "3.1", "Draft"), make_raw(NUMBER, "4.0", "Withdrawn"))

    assert list_versions(facts) == ("3.0", [], None, "4.0")


def test_a_superseded_version_is_never_next() -> None:
    assert list_versions(judge(make_raw(NUMBER, "1.0", "Superseded"), make_raw(NUMBER, "2.0", "Superseded"))) == (None, [], None, None)


def test_the_title_and_department_are_the_ones_in_use() -> None:
    facts = judge(make_effective(NUMBER, "4.0"), make_raw(NUMBER, "5.0", "In Review", DOC_DOCUMENT_NAME="Renamed", DOC_OWNING_DEPARTMENT="Other"))

    assert (facts.title, facts.department) == ("Weighing of Raw Materials", "QA Team 1")


def test_two_documents_with_one_number_are_not_mixed() -> None:
    old = [make_raw(NUMBER, "1.0", "Superseded"), make_raw(NUMBER, "7.0", "Obsolete")]
    new = [make_effective(NUMBER, "1.0", DOC_DOCUMENT_ID="900002"), make_raw(NUMBER, "2.0", "Draft", DOC_DOCUMENT_ID="900002")]

    facts = judge(*old, *new)

    assert (facts.doc_id, list_versions(facts)) == ("900002", ("1.0", ["2.0"], "2.0", None))


def test_facts_survive_the_json_column() -> None:
    facts = judge(make_effective(NUMBER, "4.0"), make_raw(NUMBER, "5.0", "In Review"))

    stored = dump_facts(facts)

    assert load_facts(stored) == facts
    assert stored["current"] == {"version": "4.0", "status": "Effective", "approved_on": "2025-02-20", "effective_on": "2025-03-02", "retired_on": None}
    assert OWNER not in repr(stored) and AUTHOR not in repr(stored)


@pytest.mark.parametrize("stored", [None, {}, [], "x", {"doc_id": "1"}, {"doc_id": "1", "title": "t", "department": "d", "current": {"version": 4}}])
def test_facts_in_another_shape_are_unknown_not_an_error(stored: object) -> None:
    assert load_facts(stored) is None


def test_facts_stored_before_a_new_column_are_still_read() -> None:
    assert load_facts({"doc_id": "1", "title": "t", "department": "d", "dropped_later": 1}) == DocFacts("1", "t", "d")


# --- Rev. 대조 ---


@pytest.mark.parametrize("rev", ["5", "5.0", "Rev. 5.0", " v5 ", "Ver.05", "5.0 (초안)"])
def test_a_rev_written_by_a_person_is_the_same_version(rev: str) -> None:
    assert is_same_version(rev, "5.0") and is_same_version(rev, "5")


@pytest.mark.parametrize("rev", [None, "", "초안", "50", "5.1", "0.5", "5.0.1", "5-0", "2026-12-23", "20261223", "5.0 / 6.0"])
def test_another_or_an_unclear_rev_is_not(rev: str | None) -> None:
    assert not is_same_version(rev, "5.0")


def test_match_tells_the_version_in_use_from_one_on_its_way() -> None:
    facts = judge(
        make_raw(NUMBER, "3.0", "Superseded"),
        make_effective(NUMBER, "4.0"),
        make_raw(NUMBER, "4.1", "In Review", **INHERITED),
        make_raw(NUMBER, "5.0", "Authorized", DOC_APPROVED_DATE_KST="2026-12-23"),
    )

    found = {rev: match_rev(facts, rev) for rev in ("3.0", "Rev. 4", "4.1", "5", "6.0", None)}

    assert {rev: match and (match.state, match.fact.approved_on, match.fact.effective_on) for rev, match in found.items()} == {
        "3.0": None,
        "Rev. 4": ("current", date(2025, 2, 20), date(2025, 3, 2)),
        "4.1": ("in_progress", None, None),
        "5": ("in_progress", date(2026, 12, 23), None),
        "6.0": None,
        None: None,
    }
