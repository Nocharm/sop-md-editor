---
paths:
  - "frontend/src/components/admin/**"
  - "frontend/src/components/charts/**"
  - "frontend/src/app/admin/**"
  - "frontend/src/lib/{api-admin,admin-areas,admin-model,ai-admin-model,api-usage,usage-model,chart-model,use-backups,use-directory-sync,use-interval,use-abort-on-leave}*"
---

# 관리 화면 · 작은 그래프

경로는 `frontend/` 기준. 응답 꼴은 backend 라우터 그대로이고(`api-admin.ts`) 판정은 서버가 한다.

- 코드를 문구로 바꾸는 목록을 따로 두지 않는다 — `parseHrReason`(`admin.directory.reason.<code>`) · `findMailLabelKey`(`admin.mail.<kind|row|reason|problem>.<값>`) · `findAiLabelKey`(`admin.ai.<problem|code|test|feature>.<값>`)는 **그 문구가 있는 코드만 알고**, 모르면 서버가 준 글자를 그대로 보인다. AI 호출의 까닭은 `findFailureHintKey`가 관리 문구 먼저, 없으면 초안 화면의 `ai.reason.*`를 쓴다.
- **첫 화면은 칸마다 카드 하나**(`overview.tsx` · `overview-cards.tsx`, 설계 S19 · S33) — 상태(ok · attention · off)와 까닭은 서버 `GET /api/admin/overview`(계약 `docs/architecture/admin-overview-api.md`) 한 곳이 정하고, 화면은 까닭마다의 말과 색(`readAreaFlags` — 멈추거나 실패한 것은 bad, 사람을 기다리는 것은 warn)과 갈 곳만. 서버에 까닭을 더하면 `admin.attention.<칸>.<까닭>`(맨 위 줄) · `admin.flag.<칸>.<까닭>`(카드의 칩)도. 카드는 모두 머리 · 그림 · 아랫줄 세 줄이다 — 하나만 네 줄이 되면 그 줄의 카드가 모두 아래가 빈다. 카드에서 바로 하는 일(지금 백업 · 시험 메일)은 시킨 뒤 그 칸으로 간다: 어떻게 됐는지가 거기서 보인다. 칸의 목록 · 주소 · 그림은 `lib/admin-areas.ts`, 칸은 `/admin?area=<이름>`(templates는 `&kind=`까지).
- **칸의 꼴은 하나다** — 머리 `area-header.tsx`(할 일의 단추는 여기서 늘 보인다) → 사실 카드 `facts.tsx`(`FactGrid` · `FactCard`) → 칩으로 다 말하지 못하는 까닭 `Notice` · `SettingsNotice` → 표나 타일. 칩 · 수 · 막대가 말한 것은 문장으로 되풀이하지 않고, 오류와 그 까닭 · 무엇을 고칠지는 온전한 문장으로 남긴다. 줄마다의 단추는 `reveal`(S25). 답을 알리는 `role="status"` 자리는 비어 있을 때도 화면에 있어야 읽힌다(`empty:hidden`을 쓰지 않는다).
- 칸은 가 본 것만 `<Activity>`로 그린다 — 다른 칸을 보고 와도 상태(동기화 도중 단추 · 미리 보기)가 남고 숨긴 칸의 효과(Backups 다시 읽기)는 쉰다. 진행 중인 요청은 `use-abort-on-leave.ts`가 칸이 숨을 때도 끊는다.
- **사용량**(설계 S29, 계약 `docs/architecture/usage-api.md`) — `usage-tab` · `usage-persons`. 기간과 부서는 머리에 한 번뿐이고 아래가 모두 그 조각이다(그래프마다 따로 거르지 않는다). 바꾸는 동안 앞의 그림을 두려고 `useKeptResource`의 key를 하나로 두고 `reload()`로 다시 읽는다 — key에 기간을 넣으면 다른 key의 자료는 보이지 않아 화면이 비었다 찬다. 온 답의 `days` · `dept_code`가 고른 것과 다르면 흐리게, 고른 것을 읽지 못했으면 앞의 것도 거둔다(다른 기간의 수를 그 기간인 양 두지 않게). `before`가 null이면 늘고 준 칩이 없다. 쓴 사람이 없으면 그래프 넷 대신 한 줄 `usage-empty`(`data-new` — 막 세기 시작한 서버).
- **작은 그래프** `components/charts/` — `column-chart`(날마다의 막대) · `mini-bars`(큰 수 곁의 작은 막대 — 진한 것이 오늘) · `bar-list` · `sparkline` · `day-strip`(활동의 진하기 `DayStrip` · 됐나 안 됐나 `StateStrip` — 빠진 날은 색만이 아니라 속이 빈 칸) · `chart-card`. 관리 밖에서도 쓴다. 축이 없는 것(`mini-bars` · `sparkline` · 띠)은 값을 모두 말하는 `label`을 받는다. 색은 포인트 색 하나이고 옅은 단계는 50 · 75%까지다 — 더 옅으면 포인트 색 여섯 가운데 흰 바탕과 갈리지 않는 것이 생긴다. 글자에는 포인트 색을 쓰지 않는다. 말풍선에만 있는 값을 두지 않는다: 그래프는 `ChartCard`에 넣고 같은 값의 표를 함께 준다. 기능 이름 · 단위 같은 글은 부르는 쪽이 넘긴다.
- **템플릿** — `templates-tab`(종류마다 편집 화면을 숨겨 둔다) → `template-editor`(양식 · 글 두 모드, 가져오기 · 내보내기, 옛 버전 불러오기, 확정에 필요한 정보와 번호 목록의 번호 `numbering.steps`) · `template-chapters`(장 표) · `template-preview`(이대로 저장하면 새 문서가 어떻게 시작하는지 서버가 그린 모습 — 안내 글은 `lib/preview-html.ts` `placeGuides`가 넣고, 그릴 수 없으면 앞의 모습과 까닭). 규칙 · 뼈대 ↔ 양식은 `lib/template-form-model.ts` 한 곳: 양식이 모르는 칸은 읽은 그대로 돌려주고, 뼈대의 장 글은 장을 옮기거나 이름을 바꿔도 따라가며, 규칙에 없는 제목(WI의 부분 제목)은 양식에 보이지 않아도 버리지 않는다. 꼭 있어야 하는 장만 새 문서에 들어간다(미리 넣어 둔 글이 있으면 남는다). 연 버전이 지금 쓰는 것인지는 버전 번호로 견준다 — 칸에 돌아오면 목록을 다시 읽어 객체가 새것이다. 규칙이 맞는지는 서버가 본다(422 `rules_invalid`).
- **EQUIS** — `equis-tab`(켜짐 · 마지막 조회 · 번호마다 어디에 있는지의 칩, 머리에서 번호 하나로 연결 시험). 현행이 있으면서 다음 버전이 올라가는 번호는 현행과 진행 중 둘 다에 든다 — 칩의 수를 더하면 문서 수가 되지 않는다.
- **아이콘** — `icons-tab` · `icon-entry`(타일) · `icon-merge-modal`. 정식이 보통이라 칩은 임시에만 둔다. 올렸을 때의 것(누가 · 몇 문서 · 정하는 단추)은 **타일 안에서만** 바뀐다 — 아래로 펼치면 다음 줄의 타일을 덮어 마우스로 내려갈 수 없다. 숨은 단추는 `opacity`로 숨긴다(`visibility`로 숨기면 병합 창을 닫을 때 포커스가 돌아올 곳이 없다). 문서 수(`GET /api/admin/icons/uses`)는 서버가 원문을 모두 훑어 따로 읽는다 — 목록은 기다리지 않는다.
- **버전 기록** — `versions-tab`(설계 S41, 계약 `docs/architecture/versions-api.md`). 첫 화면에 카드가 없고 제목 옆의 버전으로 연다. 첫 화면의 번호는 빌드 때 넣은 것(`APP_VERSION`), 칸의 번호는 서버의 것이라, 둘이 다르면 frontend와 backend가 다른 버전으로 떠 있는 것이다.
- 관리자가 아니면 한 줄만 보이고, 왼쪽 막대의 `rail-admin`은 `me.is_sysadmin`일 때만. 검정은 주 단추에만. 사람 이름은 `displayPersonNameForLang`.
- 다시 읽다 끊겨도 표를 지우지 않는다(`useKeptResource`, Backups는 `useBackups`가 `error`만 따로 둔다).
- 아이콘 합치기의 대상은 official만(`listMergeTargets`).
- **Backups** — 14일 띠와 다음 때는 서버가 정한다(`days` · `next_at`). 며칠 보관하는지는 사이드카의 설정이라 앱이 모른다 — 보관 카드는 남은 파일의 수와 크기만. 표에는 파일과 함께 마지막 실패 한 줄이 선다(서버에는 마지막 것만 남는다). 지금 백업은 서버 state가 ready이고 기다리는 요청이 없을 때만 켜진다. 기다리는 동안만 3초마다 다시 읽고(`useIntervalWhile`), 읽는 중이면 바퀴를 건너뛴다. 받는 동안에는 모든 받기 단추가 꺼진다.
- **Directory sync** — `directory-tab` · `directory-changes`(미리 보기와 결과가 같은 수 상자 · 이름 칩) · `directory-history`(지난 회차 · 부서가 없어진 문서). "연결됨"은 직원 명단을 정말 받은 뒤에만 말한다(`readSourceState`) — 설정만 있으면 "설정됨", 마지막에 답이 없었으면 "응답 없음". 지금 맞추기는 미리 보기가 없거나 비활성 · 부서 지움이 있으면 확인 창을 거친다(`needsSyncConfirm`). 최근 회차보다 앞선 미리 보기 · 실패한 미리 보기 · 실패한 동기화 뒤의 미리 보기는 없는 것으로 본다(`isPreviewStale`). 맞춘 뒤에는 미리 보기를 지우고, 막힌 때도 상태 · 최근 20회 · 고아 부서를 다시 읽는다.
- **Mail** — 꺼졌으면 빠진 env 이름과 쓸 수 없는 설정의 코드를 보인다. 첫 시도를 끝내지 않은 줄(`isStillSending`)이 있는 동안만 3초마다 다시 읽는다 — 시험 메일은 첫 화면에서도 보내므로 이 화면이 시킨 줄만 보지 않는다. 다시 시도를 기다리는 줄은 서버의 queued에서 갈라 "다시 보내는 중 2/5"로 보이고 다시 읽지 않는다(몇 분 뒤의 일이다). 문서는 서버가 제목에서 읽어 준 것이고, 못 찾았으면 `about`을 글로 보인다. 동작 거절이 읽기 오류보다 앞에 선다.
- **AI**(화면의 말은 "자동 번역") — `ai-tab` · `ai-models`(모델 줄 · 시험의 답) · `ai-uses`(기능마다의 막대 · 통계만 복사) · `lib/ai-admin-model.ts` — `GET /api/admin/ai`(켜짐 · 설정 문제 이름 · 모델마다 가장 최근 결과 · 보통 걸리는 시간 · 마지막 성공 · 실패 · 30일 수)와 연결 시험(머리의 단추가 모두 차례로, 모델이 여럿이면 줄마다도. 멈춤은 요청을 끊고 포커스를 시험 단추로 돌린다) · 글 없는 `통계만 복사`. "사내 전용" 칩은 `is_private_only`일 때만 — 공인 주소를 허락한 서버에서 하면 틀린 말이다. 모델의 글은 보이지 않고 이름 · 코드 · 수만 나온다. 꺼짐이면 모델 표 자리에 "모델 설정을 읽지 않음"(`no_model`일 때만 "설정된 모델 없음"), 시험을 멈추면 남은 모델은 부르지 않는다. `buildAiUsageText`는 `AiAdmin`의 칸만 읽어 주소 · 사람 · 글이 들어올 길이 없다.
- testid는 칸마다 `admin-*` · `usage-*` · `template-*` · `equis-*` · `icon-*` · `backups-*` · `directory-*` · `mail-*` · `ai-*`, 상태는 `data-*`로. 스모크 12 · 13이 `backups-*` · `directory-*`를 본다.
