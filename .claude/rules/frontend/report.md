---
paths:
  - "frontend/src/components/report/**"
  - "frontend/src/app/documents/*/revisions/*/report/**"
  - "frontend/src/lib/{report-model,report-help-store,api-report}*"
---

# 점검 보고서

경로는 `frontend/` 기준(설계 §15 S16). 무엇이 남았는지 · 수 · 차례 · 칠할 자리는 서버(backend `app/checks/report.py`)가 정하고 화면은 그리기만 한다 — 막음은 확정이 거절하는 까닭과 같은 판정이다.

- `app/documents/[id]/revisions/[rid]/report/page.tsx` — 언어 탭의 `lang-tab-report`(한 언어뿐이어도 있다). 편집 화면에서 올 때는 먼저 저장(`runSwitch`)하고 온다 — 보고서는 저장된 글로 낸다. 탭으로 돌아오면 다시 점검하고(`useOnVisible`), 다시 읽다 끊겨도 앞의 보고서를 둔다(`useKeptResource`).
- `components/report/` — `report-summary`(확정하려면 무엇이 남았는지 한 줄 · 세 수) · `report-chapters`(장 표 — 장을 누르면 아래가 그 장의 것만) · `report-group`(검사 종류마다 한 묶음 — 짝을 견준 것은 조항 | English | 한국어 표, 한 언어의 것은 까닭 한 줄) · `report-text`(다른 곳을 칠한 글, 누르면 그 언어 편집 화면의 그 줄 · 없는 번역이면 나란히 보기의 그 문단).
- `report-help`(AI 도움 — AI가 켜졌고 물을 수 있는 사람(`can_check`)에게만) — 눌러야 묻고, 답은 탭에 남긴다(`lib/report-help-store.ts`: 1~2분이 걸려 편집 화면에 다녀와도 다시 묻지 않게. 저장소에는 두지 않는다). 수정안을 넣는 길은 `savePieces` 하나이고 `confirm: false`다 — 넣은 것을 사람의 확인으로 치지 않는다. 문제가 다른 길로 풀렸으면 "해결됨"으로 접는다. 바뀐 낱말은 `components/diff-text.tsx`(의견의 수정 제안과 같은 꼴).
- **검사 코드를 더하면 `report.group.<code>`(en · ko)도** — 묶음의 이름이다. `report-model.test.ts`가 빠진 것을 찾는다. 글만 봐서는 다른 점이 보이지 않는 코드면 `report-model.ts`의 `VALUE_CODES`에도.
- **인쇄가 곧 PDF다** — 접힌 항목도 그려 두고 `hidden print:table-row`로 숨긴다(수를 줄여 그리지 않는다). 단추 · 탭 · 왼쪽 막대는 `print:hidden`, 줄과 제목은 쪽 사이에서 나뉘지 않게.
- testid `report-*`.
