---
paths:
  - "frontend/src/components/admin/**"
  - "frontend/src/components/charts/**"
  - "frontend/src/app/admin/**"
  - "frontend/src/lib/{api-admin,admin-model,ai-admin-model,api-usage,usage-model,chart-model,use-backups,use-directory-sync,use-interval,use-abort-on-leave}*"
---

# 관리 화면 · 작은 그래프

경로는 `frontend/` 기준. 응답 꼴은 backend 라우터 그대로이고(`api-admin.ts`) 판정은 서버가 한다.

- 코드를 문구로 바꾸는 목록을 따로 두지 않는다 — `parseHrReason`(`admin.directory.reason.<code>`) · `findMailLabelKey`(`admin.mail.<kind|row|problem>.<값>`) · `findAiLabelKey`(`admin.ai.<problem|code|test|feature>.<값>`)는 **그 문구가 있는 코드만 알고**, 모르면 서버가 준 글자를 그대로 보인다. AI 호출의 까닭은 `findFailureHintKey`가 관리 문구 먼저, 없으면 초안 화면의 `ai.reason.*`를 쓴다.
- **첫 화면은 칸마다 상태 한 줄**(`overview.tsx`, 설계 S19) — 상태(ok · attention · off)와 까닭은 서버 `GET /api/admin/overview`(backend `app/routers/admin_overview.py`) 한 곳이 정하고, 화면은 말과 갈 곳만. 칸의 목록 · 주소 · 그림은 `lib/admin-areas.ts`, 칸은 `/admin?area=<이름>`(templates는 `&kind=`까지).
- 칸은 가 본 것만 `<Activity>`로 그린다 — 다른 칸을 보고 와도 상태(동기화 도중 단추 · 미리 보기)가 남고 숨긴 칸의 효과(Backups 다시 읽기)는 쉰다. 진행 중인 요청은 `use-abort-on-leave.ts`가 칸이 숨을 때도 끊는다.
- **사용량**(설계 S29, 계약 `docs/architecture/usage-api.md`) — `usage-tab` · `usage-persons`. 기간과 부서는 머리에 한 번뿐이고 아래가 모두 그 조각이다(그래프마다 따로 거르지 않는다). 바꾸는 동안 앞의 그림을 두려고 `useKeptResource`의 key를 하나로 두고 `reload()`로 다시 읽는다 — key에 기간을 넣으면 다른 key의 자료는 보이지 않아 화면이 비었다 찬다. 온 답의 `days` · `dept_code`가 고른 것과 다르면 흐리게, 고른 것을 읽지 못했으면 앞의 것도 거둔다(다른 기간의 수를 그 기간인 양 두지 않게). `before`가 null이면 늘고 준 칩이 없다. 쓴 사람이 없으면 그래프 넷 대신 한 줄 `usage-empty`(`data-new` — 막 세기 시작한 서버).
- **작은 그래프** `components/charts/` — `column-chart`(날마다의 막대) · `bar-list` · `sparkline` · `day-strip` · `chart-card`. 관리 밖에서도 쓴다. 색은 포인트 색 하나이고 옅은 단계는 50 · 75%까지다 — 더 옅으면 포인트 색 여섯 가운데 흰 바탕과 갈리지 않는 것이 생긴다. 글자에는 포인트 색을 쓰지 않는다. 말풍선에만 있는 값을 두지 않는다: 그래프는 `ChartCard`에 넣고 같은 값의 표를 함께 준다. 기능 이름 · 단위 같은 글은 부르는 쪽이 넘긴다.
- **템플릿** — `templates-tab`(종류마다 편집 화면을 숨겨 둔다) → `template-editor`(양식 · 글 두 모드, 가져오기 · 내보내기, 옛 버전 불러오기, 확정에 필요한 정보와 번호 목록의 번호 `numbering.steps`) · `template-chapters`(장 표) · `template-preview`(이대로 저장하면 새 문서가 어떻게 시작하는지 서버가 그린 모습 — 안내 글은 `lib/preview-html.ts` `placeGuides`가 넣고, 그릴 수 없으면 앞의 모습과 까닭). 규칙 · 뼈대 ↔ 양식은 `lib/template-form-model.ts` 한 곳: 양식이 모르는 칸은 읽은 그대로 돌려주고, 뼈대의 장 글은 장을 옮기거나 이름을 바꿔도 따라가며, 규칙에 없는 제목(WI의 부분 제목)은 양식에 보이지 않아도 버리지 않는다. 꼭 있어야 하는 장만 새 문서에 들어간다(미리 넣어 둔 글이 있으면 남는다). 규칙이 맞는지는 서버가 본다(422 `rules_invalid`).
- **EQUIS** — `equis-tab`(켜짐 · 빠진 설정 · 번호의 상태마다의 수 · 지금 한 번 조회).
- 관리자가 아니면 한 줄만 보이고, 왼쪽 막대의 `rail-admin`은 `me.is_sysadmin`일 때만. 검정은 주 단추에만. 사람 이름은 `displayPersonNameForLang`.
- 다시 읽다 끊겨도 표를 지우지 않는다(`useKeptResource`, Backups는 `useBackups`가 `error`만 따로 둔다).
- 아이콘 합치기의 대상은 official만(`listMergeTargets`).
- **Backups** — 지금 백업은 서버 state가 ready이고 기다리는 요청이 없을 때만 켜진다. 기다리는 동안만 3초마다 다시 읽고(`useIntervalWhile`), 읽는 중이면 바퀴를 건너뛴다. 받는 동안에는 모든 받기 단추가 꺼진다.
- **Directory sync** — 지금 맞추기는 미리 보기가 없거나 비활성 · 부서 지움이 있으면 확인 창을 거친다(`needsSyncConfirm`). 최근 회차보다 앞선 미리 보기 · 실패한 미리 보기 · 실패한 동기화 뒤의 미리 보기는 없는 것으로 본다(`isPreviewStale`). 맞춘 뒤에는 미리 보기를 지우고, 막힌 때도 상태 · 최근 20회 · 고아 부서를 다시 읽는다.
- **Mail** — 꺼졌으면 빠진 env 이름과 쓸 수 없는 설정의 코드를 보인다. 시험 메일은 그 줄이 첫 시도를 끝낼 때까지만 3초마다 다시 읽는다(다시 시도를 기다리는 줄은 몇 분 뒤라 까닭만). 동작 거절이 읽기 오류보다 앞에 선다.
- **AI** — `components/admin/ai-tab.tsx` · `lib/ai-admin-model.ts` — `GET /api/admin/ai`(켜짐 · 설정 문제 이름 · 모델마다 마지막 성공 · 실패 · 30일 수)와 모델마다 · 모두 `시험`(멈춤은 요청을 끊음) · 글 없는 `수만 복사`. 모델의 글은 보이지 않고 이름 · 코드 · 수만 나온다. 꺼짐이면 모델 표 자리에 "설정을 읽지 않았습니다"(`no_model`일 때만 "모델 이름이 없습니다"), 시험을 멈추면 남은 모델은 부르지 않는다. `buildAiUsageText`는 `AiAdmin`의 칸만 읽어 주소 · 사람 · 글이 들어올 길이 없다.
- testid는 칸마다 `admin-*` · `usage-*` · `template-*` · `equis-*` · `icon-*` · `backups-*` · `directory-*` · `mail-*` · `ai-*`, 상태는 `data-*`로. 스모크 12 · 13이 `backups-*` · `directory-*`를 본다.
