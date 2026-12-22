"""Freezing a revision with a flowchart — a drawn one prints, an unreadable one blocks, a small print warns but does not block."""

from fastapi.testclient import TestClient

from tests.documents import post_doc, save_and_read
from tests.documents.test_lifecycle import build_clean_source, get_pdf, get_revision, make_doc_no, post_freeze, read_code
from tests.pdf import read_pdf_text

DRAWN = '```mermaid\nflowchart TD\n    n1(["흐름도 시작"])\n    n2["흐름도 처리"]\n    n1 --> n2\n```\n'
TALL = "```mermaid\nflowchart TD\n" + "\n".join(f'    n{k}["단계 {k} 글이 조금 길어서 두 줄이 된다"]' for k in range(25)) + "\n" + "\n".join(f"    n{k} --> n{k + 1}" for k in range(24)) + "\n```\n"


def test_freeze_prints_a_drawn_flowchart_and_a_small_print_does_not_block(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, build_clean_source(make_doc_no(), body="칭량은 한다.\n\n" + DRAWN + "\n" + TALL))

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert r.status_code == 200, r.text
    text = read_pdf_text(get_pdf(client, ids.revision_id).content)
    assert "흐름도 시작" in text and "흐름도 처리" in text


def test_freeze_is_blocked_by_an_unreadable_flowchart(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, build_clean_source(make_doc_no(), body='```mermaid\nflowchart TD\n    n1["가"]\n    subgraph s\n    end\n```\n'))

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(r) == (409, "checks_blocking")
    assert "flowchart_syntax" in {issue["code"] for issue in r.json()["detail"]["issues"]}
    assert get_revision(client, ids.revision_id)["state"] == "draft"
