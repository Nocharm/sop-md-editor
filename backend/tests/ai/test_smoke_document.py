"""브라우저 스모크 27~30단계의 문서 — 가짜 AI(scripts/fake_ai_server.py)가 아는 낱말로만 쓴 한 문서(문단 · 목록과 아이콘 · 병합 표 · 흐름도)가 초안에서 빠짐없이 들어오고, 확인 · 번역 확인 · PDF까지 가는지.
frontend/scripts/pw-smoke.mjs의 AI_BODIES와 같은 글이어야 한다(그쪽을 고치면 여기도) — 브라우저를 띄우기 전에 이 문서가 가짜 AI에 맞는지 먼저 본다."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai import llm
from app.settings import settings
from tests.ai.test_drafts import FRONT, get_pair_rows, get_state, list_failed, list_reasons, post_draft
from tests.ai.test_fake_server import fake_ai, set_mode
from tests.documents import DocIds, as_user, get_source, post_doc
from tests.documents.test_languages import post_source, save_text
from tests.documents.test_lifecycle import make_doc_no, post_freeze
from tests.media import post_icon
from tests.pdf import read_pdf_text

__all__ = ["fake_ai"]  # 고정물을 들인다

SKELETON = "# 1 목적\n\n# 2 적용 범위\n\n# 3 책임\n\n# 4 절차\n"
BODIES = {
    "# 1 목적": "원료를 30분 동안 칭량한다.",
    "# 2 적용 범위": "- :icon[goggles] 보안경을 착용한다.\n- 장갑을 착용한다.",
    "# 3 책임": "| 목적 | 범위 | 책임 |\n|---|---|---|\n| 원료 || 장갑 |\n| 전원 | 설치 | 칭량 |",
    "# 4 절차": '전원을 끈다.\n\n```mermaid\nflowchart TD\n    n1(["절차"])\n    n2["원료 칭량"]\n    n3(["기록한다"])\n    n1 --> n2\n    n2 --> n3\n```',
}
FIRST = "원료를 30분 동안 칭량한다."
EDITED = "원료를 20분 동안 칭량한다."  # 영어 사본을 만든 뒤 한국어 문단 하나를 고친다 — 영어 쪽에 옛 한국어가 남는 구멍
DRAFT_COUNT = 6  # 문단 · 목록 둘 · 표 · 문단 · 흐름도 — 장 제목 넷은 AI 없이 이름만 바뀌고 표시가 없다
HEADINGS = ["Purpose", "Scope", "Responsibilities", "Procedures"]


@pytest.fixture
def company_model(fake_ai: Callable[[str], str], monkeypatch: pytest.MonkeyPatch) -> str:
    base = fake_ai("normal")
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_base_url", f"{base}/v1")
    monkeypatch.setattr(settings, "ai_model", "fake")
    monkeypatch.setattr(llm, "RETRY_PAUSE_SECONDS", 0.01)
    return base


def build_source() -> str:
    text = SKELETON
    for heading, body in BODIES.items():
        text = text.replace(heading, heading + "\n\n" + body, 1)
    return FRONT % "ko" + text


def read_rows(client: TestClient, ids: DocIds) -> dict[str, dict[str, Any]]:
    return get_pair_rows(client, ids)


def list_drafts(client: TestClient, ids: DocIds) -> list[str]:
    return [block_id for block_id, row in read_rows(client, ids).items() if row["en"] and row["en"]["is_draft"]]


def make_two_languages(client: TestClient) -> DocIds:
    """한국어를 쓰고 + English, 그다음 한국어 문단 하나를 고친다 — 스모크 27단계의 앞부분(스모크는 머리의 문서 번호 · 판을 채워 둔다)."""
    ids = post_doc(client, "qa.member")
    save_text(client, ids, build_source().replace("SOP-AI-001", make_doc_no()))
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    ko = get_source(client, ids, "qa.member", "ko")["source"]
    save_text(client, ids, ko.replace(FIRST, EDITED), lang="ko")
    return ids


def draft_everything(client: TestClient, ids: DocIds) -> None:
    batches = next(entry["batches"] for entry in get_state(client, ids)["drafts"] if entry["lang"] == "en")
    assert len(batches) == 1, "the smoke document is small: one batch"
    assert list_failed(post_draft(client, ids, batches[0])) == {}


def confirm_all(client: TestClient, ids: DocIds) -> dict[str, Any]:
    blocks = [
        {"block_id": block_id, "hash": row["en"]["hash"], "partner_hash": row["ko"]["hash"] if row["ko"] else None}
        for block_id, row in read_rows(client, ids).items()
        if row["en"] and row["en"]["is_draft"]
    ]
    response = client.post(f"/api/revisions/{ids.revision_id}/sources/en/drafts", headers=as_user("qa.member"), json={"action": "confirm", "blocks": blocks})
    assert response.status_code == 200, response.text
    return response.json()


def shape_of_tables(source: str) -> list[str]:
    """표 줄마다 칸의 모양 — 글은 T로, 병합 `||` · `^^`와 구분선은 그대로."""
    shapes = []
    for line in source.split("\n"):
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.split("|")]
            shapes.append("|".join(cell if cell in ("", "^^") or re.fullmatch(r":?-{3,}:?", cell) else "T" for cell in cells))
    return shapes


def test_the_wrong_language_leftover_is_warned_before_any_draft(client: TestClient, company_model: str) -> None:
    ids = make_two_languages(client)

    first = next(row for row in read_rows(client, ids).values() if row["ko"] and EDITED in re.sub("<[^>]+>", "", row["ko"]["html"]))

    assert "pair_wrong_lang" in {issue["code"] for issue in first["issues"]}


def test_every_block_of_the_smoke_document_gets_a_draft_that_keeps_its_shape(client: TestClient, company_model: str) -> None:
    ids = make_two_languages(client)
    before = get_state(client, ids)

    draft_everything(client, ids)

    en = get_source(client, ids, "qa.member", "en")["source"]
    ko = get_source(client, ids, "qa.member", "ko")["source"]
    assert next(entry for entry in before["drafts"] if entry["lang"] == "en")["blocks"] == DRAFT_COUNT + len(HEADINGS)  # the button says "Make drafts 10 → English"
    assert len(list_drafts(client, ids)) == DRAFT_COUNT and en.count(".ai-draft}") == DRAFT_COUNT
    assert re.findall(r"^# \d+ (.+?) \{#", en, re.M) == HEADINGS and not [line for line in en.split("\n") if line.startswith("# ") and ".ai-draft" in line]
    assert "raw material를 20 minutes for weighingDo." in en
    assert re.findall(r":icon\[[a-z-]+\]", en) == re.findall(r":icon\[[a-z-]+\]", ko) == [":icon[goggles]"]
    assert shape_of_tables(en) == shape_of_tables(ko) and "| raw material || gloves |" in en
    assert re.findall(r"\{#(b-[a-z0-9]+)", en) == re.findall(r"\{#(b-[a-z0-9]+)", ko)  # the flowchart and every other block keep their marks
    assert re.findall(r"^\s+(n\d)", en, re.M) == re.findall(r"^\s+(n\d)", ko, re.M) and not re.search("[가-힣]{2,}", en.split("\n---\n", 1)[1])  # no Korean word is left in the English body (the header is not translated)
    assert next(entry for entry in get_state(client, ids)["drafts"] if entry["lang"] == "en")["blocks"] == 0
    assert list_reasons(client, ids).count("ai_draft") == 1  # one run, one record


def test_confirming_clears_every_mark_and_the_pdf_never_shows_one(client: TestClient, company_model: str) -> None:
    ids = make_two_languages(client)
    draft_everything(client, ids)
    draft_pdf = client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("prod.member"))

    settled = confirm_all(client, ids)

    assert settled["changed"] == [] and list_drafts(client, ids) == []
    assert ".ai-draft" not in get_source(client, ids, "qa.member", "en")["source"]
    text = read_pdf_text(draft_pdf.content)
    assert "ai-draft" not in text and "weighing" in text, text


def test_a_changed_unit_is_warned_without_ai_then_the_check_marks_it_and_a_changed_text_is_unseen_again(client: TestClient, company_model: str) -> None:
    ids = make_two_languages(client)
    draft_everything(client, ids)
    confirm_all(client, ids)
    save_text(client, ids, get_source(client, ids, "qa.member", "en")["source"].replace("20 minutes", "20 hours"), lang="en")
    codes = {issue["code"] for row in read_rows(client, ids).values() for issue in row["issues"]}
    before = get_state(client, ids)

    reply = client.post(f"/api/ai/revisions/{ids.revision_id}/check", headers=as_user("qa.member"), json={"block_ids": before["check"]["batches"][0]})
    marked = get_state(client, ids)
    suspect = next(row["suspect"] for row in read_rows(client, ids).values() if row["suspect"])
    closed = client.patch(f"/api/ai/pair-checks/{suspect['id']}", headers=as_user("qa.member"), json={"dismissed": True})
    after_close = get_state(client, ids)
    save_text(client, ids, get_source(client, ids, "qa.member", "ko")["source"].replace("동안", "안에"), lang="ko")
    again = get_state(client, ids)

    assert "pair_units" in codes and before["check"]["suspects"] == 0 and before["check"]["seen"] == 0
    assert reply.status_code == 200 and list_failed(reply) == {}, reply.text
    assert (marked["check"]["suspects"], marked["check"]["unseen"]) == (1, 0)
    assert closed.status_code == 200 and (after_close["check"]["suspects"], after_close["check"]["seen"]) == (0, marked["check"]["seen"])
    assert again["check"]["unseen"] == 1 and again["check"]["seen"] == marked["check"]["seen"] - 1  # the closed pair is asked again once its Korean text changed


def test_with_the_model_down_a_draft_refuses_but_the_drafts_already_in_are_confirmed(client: TestClient, company_model: str) -> None:
    ids = make_two_languages(client)
    rows = read_rows(client, ids)
    paragraph = next(block_id for block_id, row in rows.items() if row["ko"] and "20분" in row["ko"]["html"])
    assert list_failed(post_draft(client, ids, [paragraph])) == {}
    assert set_mode(company_model, "503") == 200
    asked = next(block_id for block_id, row in rows.items() if row["ko"] and "전원을 끈다" in row["ko"]["html"])

    down = post_draft(client, ids, [asked], run="run-2")
    settled = confirm_all(client, ids)
    assert set_mode(company_model, "normal") == 200

    assert (down.status_code, down.json()["detail"]["code"]) == (503, "ai_unavailable")
    assert settled["changed"] == [] and list_drafts(client, ids) == []
    assert read_rows(client, ids)[asked]["en"]["is_draft"] is False


def test_only_the_marks_block_the_freeze_and_confirming_them_lets_it_through(client: TestClient, company_model: str, sysadmin: None) -> None:
    """스모크에서는 2 · 8단계가 아이콘 goggles를 등록해 정식으로 올려 둔 채다."""
    assert post_icon(client, "goggles").status_code in (201, 409)
    assert client.post("/api/admin/icons/goggles/promote", headers=as_user("dev.admin")).status_code == 200
    ids = make_two_languages(client)
    draft_everything(client, ids)

    blocked = post_freeze(client, ids.revision_id, "qa.member")
    confirm_all(client, ids)
    frozen = post_freeze(client, ids.revision_id, "qa.member")

    assert blocked.status_code == 409 and [issue["code"] for issue in blocked.json()["detail"]["issues"]] == ["ai_draft"] * DRAFT_COUNT, blocked.text
    assert frozen.status_code == 200, frozen.text
