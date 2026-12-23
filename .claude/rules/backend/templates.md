---
paths:
  - "backend/app/templates/**"
  - "backend/tests/templates/**"
---

# 문서 종류별 검사 규칙 — `app/templates/`

경로는 `backend/` 기준.

- `app/templates/` — 문서 종류별 검사 규칙(표 `template_rule_sets`, 리비전 `0003`, 활성 = 가장 큰 version).
- `rules.py`(`parse_rules` → `RuleError.path` · 번호 목록이 조항 번호를 잇는지 `numbering.steps` clause | plain, 없으면 clause · `check_template` 장 / 머리 칸 / 번호 판정 — 장 이름은 사람이 적은 번호를 건너뛰어 읽고, 장 이름 자리에 다른 언어의 장 이름이 있으면 `section_extra`에 그 언어 이름으로 바꾸는 고침(이름 글자만, 번호 · 표지는 그대로)이 붙는다(D78 — 그 이름은 `find_section_name`, AI 초안도 같은 것으로 바꾼다). 국문 원문은 본문에 한글이 있고 그 장이 아직 없으면 영어 이름도, 두 이름을 함께 쓴 것("목적 (Purpose)")도 받는다(D69 — 한글이 하나도 없으면 영문을 베낀 직후라 막는다. 영문 원문의 "목적 (Purpose)"는 영어 이름만 남기는 고침) · `build_skeleton` · 장마다의 안내 글 `SectionRule.guide` — 빈 장에만 보이는 글이라 원문 · PDF에는 넣지 않는다. 비운 장 · 템플릿에 없는 장은 `DEFAULT_GUIDE`("여기에 작성하세요." S22)이고 화면도 이 글을 받아 쓴다(`RuleSetOut.default_guide`))
- `numbering.py`(번호는 앱이 세니(`dialect/numbers.py`) 검사는 둘뿐이다 — 단계를 건너뛴 제목 `heading_skip_level`, 사람이 적은 번호 `typed_numbers`(문서에 하나, 고침이 모두 지운다 — 앱이 세는 제목만: 번호 없음 제목과 그 아래에 적은 것은 글이다). **적은 번호인지는 `split_typed_number` 한 곳**: 마디 수가 제목 단계와 같고 단위가 붙은 값이 아닐 때. 제목 글이 정말 그런 수로 시작하면 점을 `\.`로 적어 가린다 — Word에서 들여올 때 그렇게 쓴다)
- `service.py`(판 쌓기 · lifespan `seed_default_rule_sets` — 행이 없는 종류만 v1)
- `router.py`(`/api/doc-kinds` · `/api/templates/{kind}` · `/api/admin/templates`). 저장하지 않고 그려 보는 `POST /api/admin/templates/{kind}/preview`는 그리는 쪽인 `app/checks/router.py`에 있고, 저장과 같은 `parse_rule_set`으로 읽는다
- `defaults/sop.json` · `defaults/wi.json`(임시, 회사 템플릿이 오면 새 판).
