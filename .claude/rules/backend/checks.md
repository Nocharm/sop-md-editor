---
paths:
  - "backend/app/checks/**"
  - "backend/tests/checks/**"
---

# 미리보기 · 검사 API — `app/checks/`

경로는 `backend/` 기준.

- `app/checks/` — 미리보기 · 검사 모음 · 표 격자 API(저장하지 않는다, 로그인한 누구나).
- `collect.py`: `check_icons`(사전에 없음 · 임시 · 합쳐짐 + 고침) · `check_assets` · `collect_checks`(방언 + 템플릿 + 아이콘 + 그림 + 글꼴 `check_glyphs` + 흐름도 인쇄 크기 `check_flowchart_print` + `partner`가 있으면 `check_pairs` + 저장된 번역 확인 결과 `verdicts`가 있으면 의심 `ai_suspect`(무게 suspect), 정렬 줄 → block 먼저 → 코드) · `load_source_context`(규칙은 판의 묶음, `partner` = 다른 언어의 저장 글 `load_partner_side`) · `preview_source`(답은 `router.build_preview_out` — 들여오기 미리보기도 이것).
- `router.py`: `POST /api/revisions/{id}/preview`(답의 `numbers`는 줄마다 센 번호 — 편집기가 그리고, `targets`는 문서 안 링크가 가리킬 수 있는 문단 — `targets.py` `list_targets`, `guides`는 아직 빈 장의 제목 줄과 템플릿의 안내 글 — `templates/rules.py` `list_guides`, `tables`는 표마다의 폭 — 나무의 `shares`를 그대로 낸다: 편집기의 꼬리표와 그린 표가 다른 값을 말하지 않게, `texts`는 보이는 글자의 원문 자리 — `dialect/text_places.py`, 계약 `docs/architecture/preview-api.md`) · `/api/dialect/tables/parse` · `format` · `delimiter`(끌어 고친 폭으로 구분 줄 하나만). 표의 계약은 `docs/architecture/table-api.md`(`tests/checks/test_table_contract.py`가 대조한다).
- `report.py` `load_report`(점검 보고서, 설계 §15 S16 — `GET /api/revisions/{id}/report`, 계약 `docs/architecture/report-api.md`): **막음은 확정이 거절하는 까닭과 같은 것이다** — `documents/freeze_checks.py` `gather_freeze_issues`를 확정과 함께 쓴다. 두 언어가 같은 짝에 함께 받은 것은 항목 하나(짝 검사의 코드는 `pair_`로 시작한다 — 새 짝 검사도 그렇게 짓는다), 줄만 말한 검사(`section_extra` · `glyph_missing` …)는 그 줄의 문단에 세우고, 줄 0은 문서 머리다. 항목은 500개까지 고르게 나눠 싣고 수는 자르기 전의 것. 꼴을 바꾸면 `frontend/src/lib/api-report.ts`도(`tests/checks/test_report_contract.py`).
- `flowcharts.py`(저장하지 않는다 · 로그인한 누구나 · 계산은 스레드에서)
  - `POST /api/dialect/flowcharts/parse`(블록 줄 그대로 → `{graph, drawing, issues}` — 울타리 수를 먼저 보고(mermaid 하나가 아니면 422 `not_a_flowchart`) 그 하나만 그린다. 들여쓴 울타리는 품은 목록이 보낸 글에 없어 코드 블록이 되거나 닫는 줄이 안쪽 글이 되니, 여는 줄 앞 빈칸의 폭만큼 모든 줄에서 떼고 읽고 새로 쓴 안쪽 줄에만 되돌린다. 읽힌 그래프는 늘 draw · format을 지난다 — 읽기가 주석(500자 · 50줄) · 자리 줄을 한도 안으로 맞추고 쓴 글이 2만 자를 넘으면 `flowchart_too_big`)
  - `draw`(`{graph}` → `{drawing, issues}`) · `format`(`{graph, markdown|null}` → `{markdown}`, 안쪽 줄만). 보낸 그래프는 경계에서 `flowchart_invalid {reason}`(`bad_id`는 읽기 모듈로 되읽어 판정 · `duplicate_id` · `unknown_box` · `bad_cell` · `too_big` · `bad_comment` — 주석은 읽는 쪽이 같은 주석으로 되읽는 글만, `too_big`은 길 찾기 예산 초과 포함)로 거르고 같은 칸은 먼저 적힌 상자가 지킨다.
  - 칸 이름은 `tests/checks/test_flowchart_api.py`가 `docs/architecture/flowchart-api.md`와 대조한다. 위치는 요청 글(줄바꿈 `\n`으로 바꾼 뒤) 기준 UTF-16. 시험 자료 `tests/synthetic.py` `build_long_source`.
