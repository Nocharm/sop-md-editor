---
paths:
  - "frontend/scripts/**"
  - "backend/scripts/make_import_samples.py"
  - "backend/scripts/fake_ai_server.py"
---

# 브라우저 스모크 — `frontend/scripts/pw-smoke.mjs`

실행법 · 전제 · 단계마다 보는 것은 `frontend/scripts/README.md`. 단계가 보는 testid를 바꾸면 스모크도 같은 커밋에서.

- Word 들여오기 스모크: `scripts/pw-smoke.mjs` 23 `word-import` · 24 `word-import-alias` · 25 `word-original` · 26 `word-import-refused` — 단계 앞에서 `backend/scripts/make_import_samples.py`를 `.dev/smoke/import-samples/`로 돌려 합성 Word 다섯과 SOP의 출력물 PDF(바이트가 늘 같음)를 올린다. 꼭 볼 것 수(`IMPORT_MUST_BEFORE_PNG` · `IMPORT_MUST_AFTER_PNG`)는 `backend/tests/imports/test_samples.py`와 같아야 하고, 보는 testid(`import-*` · `imported-chip` · `import-check-*` · `original-*` · `print-*` · `freeze-blocked-item-*`)를 바꾸면 스모크도 함께. 23 → 24 · 25 이어 가고 26은 독립.
- AI 스모크: `scripts/pw-smoke.mjs` 27 `ai-draft` · 28 `ai-confirm` · 29 `ai-check` · 30 `ai-down` — 가짜 AI `backend/scripts/fake_ai_server.py` :9789와 backend의 `AI_ENABLED` · `AI_BASE_URL` · `AI_MODEL`이 있어야 하고, 없으면 27이 그 까닭을 말하며 멈춘다. 위 testid(`pairs-ai-*` · `pairs-draft-*` · `pairs-chapter-*` · `pairs-suspect-*` · `check-count-suspect` · `freeze-ai`)를 바꾸면 스모크도 함께.
