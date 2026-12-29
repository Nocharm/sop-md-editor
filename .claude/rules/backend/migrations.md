---
paths:
  - "backend/alembic/**"
  - "backend/alembic.ini"
  - "backend/app/models.py"
  - "backend/app/*/models.py"
  - "backend/tests/**/test_migration*.py"
---

# 표와 리비전 — `alembic/`

경로는 `backend/` 기준.

- 모델을 바꾸면 리비전 하나 — `--rev-id 000N`(다음 번호), 생성물을 직접 읽는다. 다른 브랜치의 리비전과 번호가 겹치면 합칠 때 다시 매긴다. 불리언 `server_default`는 `sa.false()` · `sa.true()`.
- 운영 자료를 지우거나 바꾸는 리비전은 사용자 승인을 받는다.
- `Base`(`app/models.py`)는 제약 이름 규칙을 못 박아 둔다 — sqlite의 배치 ALTER가 이름 없는 제약을 못 고친다.
- **CHECK 목록을 넓히는 리비전 둘을 잇댈 때는 뒤의 것이 앞의 값을 품는지 본다** — `tests/imports/test_migration_0015.py`가 모델의 값을 모두 넣어 본다.
- `alembic.ini`에는 한글을 쓰지 않는다 — 한국어 윈도우의 Alembic이 cp949로 읽어 backend가 뜨지 못한다.
- `batch_job_runs`는 백업 사이드카의 계약 표다(`backups.md`).

## 리비전마다 남길 것

내렸을 때 무엇을 잃는지와, 코드만 봐서는 까닭을 모르는 것만.

- `0007` 둘째 언어(`documents.created_lang` — 첫 판 첫 원문의 언어로 채움).
- `0008` 보관본 판마다 하나(`revision_pdfs.lang`을 빼고 `revision_id` 유일 — 판에 여럿이면 id가 가장 작은 것만 남김, 내리면 `lang` = 'en').
- `0010` HR 동기화(`hr_sync_runs` · `departments.source` 기본 hr — dev 시드 코드의 행만 dev. 코드를 리비전에 적어 둬 내렸다 다시 올려도 HR 부서는 hr, 내리면 둘 다 뺀다).
- `0012` 검토 표 다섯 + CHECK 넓히기(사건 `review_round` · `review_accept` · `review_unaccept`, 저장 기록 `review` — 내리면 그 기록은 `restore`로 남긴다). `0014` 저장 기록 `ai_draft`도 같다.
- `0015` Word 들여오기(`word_imports` · `word_import_images` · `icon_aliases` · `assets.width_mm` + CHECK 넓히기: 사건 `import` · `import_confirm`, 저장 기록 `import` — 내리면 저장 기록은 `restore`, 만든 사건은 `created`로 남기고, **원래 Word와 보고 · 만들지 않은 들여오기 · 아이콘 별칭 · 그림의 폭 · 확정 사건은 잃는다**).
- `0017` 들여오기를 판에 넣은 때와 갈음된 때(`word_imports.applied_at` · `superseded_at` + 지금 것은 판마다 하나인 색인 — 전에 만든 것은 판을 만든 때로 채우고 파일은 건드리지 않는다. 내리면 두 칸을 잃어, 올린 차례와 다르게 다시 들여온 판은 옛 앱이 마지막에 올린 것을 본다).
- `0018` EQUIS 조회 결과(`equis_lookups` — 받아 둔 사본이라 내렸다 다시 올리면 고리가 다시 묻는다).
- `0019` 원본의 출력물 PDF(`word_imports.print_data` · `print_name` · `print_size` — 내리면 **올린 PDF를 잃는다**, 원래 Word는 남는다).
- `0020` 사용량(`usage_days` — 내리면 **센 수를 모두 잃는다**, 지난 날을 다시 셀 길은 없다).
- `0021` 사람마다의 설정(`user_preferences` — 내리면 모두 기본값으로 돌아가, **메일을 꺼 둔 사람에게 다시 메일이 간다**). 설정의 칸은 JSON 하나라 칸을 더하는 데는 리비전이 없다(`app/preferences.py`).
- `0022` 연습 문서(`documents.practice_of` — 사람마다 하나인 유일 제약. 내리면 **연습 문서를 문서째 지운다** — 칸만 빼면 옛 앱의 목록에 회사의 문서로 나타난다).
- `0023` 버전마다 이 서버에서 처음 켜진 때(`app_versions` — 내리면 **올라온 날을 모두 잃는다**, 다시 올리면 그때 버전부터 남는다).
