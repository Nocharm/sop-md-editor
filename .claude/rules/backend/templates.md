---
paths:
  - "backend/app/templates/**"
  - "backend/tests/templates/**"
---

# 문서 종류별 검사 규칙 — `app/templates/`

경로는 `backend/` 기준.

- `app/templates/` — 문서 종류별 검사 규칙(표 `template_rule_sets`, 리비전 `0003`, 활성 = 가장 큰 version).
- `rules.py`(`parse_rules` → `RuleError.path` · 번호 목록이 조항 번호를 잇는지 `numbering.steps` clause | plain, 없으면 clause · `check_template` 장 / 머리 칸 / 번호 판정 — 장 이름 자리에 다른 언어의 장 이름이 있으면 `section_extra`에 그 언어 이름으로 바꾸는 고침(이름 글자만, 번호 · 표지는 그대로)이 붙는다(D78 — 그 이름은 `find_section_name`, AI 초안도 같은 것으로 바꾼다). 국문 원문은 본문에 한글이 있고 그 장이 아직 없으면 영어 이름도, 두 이름을 함께 쓴 것("목적 (Purpose)")도 받는다(D69 — 한글이 하나도 없으면 영문을 베낀 직후라 막는다. 영문 원문의 "목적 (Purpose)"는 영어 이름만 남기는 고침) · `build_skeleton` · 장마다의 안내 글 `SectionRule.guide` — 빈 장에만 보이는 글이라 원문 · PDF에는 넣지 않는다)
- `numbering.py`(`read_clause_number` · `check_numbering` · `renumber_clauses`, 제목 + 7마디 번호 문단이 한 줄로 이어 센다)
- `service.py`(판 쌓기 · lifespan `seed_default_rule_sets` — 행이 없는 종류만 v1)
- `router.py`(`/api/doc-kinds` · `/api/templates/{kind}` · `/api/admin/templates`)
- `defaults/sop.json` · `defaults/wi.json`(임시, 회사 템플릿이 오면 새 판).
