---
paths:
  - "frontend/src/components/admin/**"
  - "frontend/src/app/admin/**"
  - "frontend/src/lib/{api-admin,admin-model,ai-admin-model,use-backups,use-directory-sync,use-interval,use-abort-on-leave}*"
---

# 관리 화면

경로는 `frontend/` 기준. 응답 꼴은 backend 라우터 그대로이고(`api-admin.ts`) 판정은 서버가 한다.

- 코드를 문구로 바꾸는 목록을 따로 두지 않는다 — `parseHrReason`(`admin.directory.reason.<code>`) · `findMailLabelKey`(`admin.mail.<kind|row|problem>.<값>`) · `findAiLabelKey`(`admin.ai.<problem|code|test|feature>.<값>`)는 **그 문구가 있는 코드만 알고**, 모르면 서버가 준 글자를 그대로 보인다. AI 호출의 까닭은 `findFailureHintKey`가 관리 문구 먼저, 없으면 초안 화면의 `ai.reason.*`를 쓴다.
- 탭은 가 본 것만 `<Activity>`로 그린다 — 옮겨도 상태(동기화 도중 단추 · 미리 보기)가 남고 숨긴 탭의 효과(Backups 다시 읽기)는 쉰다. 진행 중인 요청은 `use-abort-on-leave.ts`가 탭이 숨을 때도 끊는다.
- 관리자가 아니면 한 줄만 보이고, 왼쪽 막대의 `rail-admin`은 `me.is_sysadmin`일 때만. 고른 탭 · 고른 판은 accent-soft, 검정은 주 단추에만. 사람 이름은 `displayPersonNameForLang`.
- 다시 읽다 끊겨도 표를 지우지 않는다(`useKeptResource`, Backups는 `useBackups`가 `error`만 따로 둔다).
- 아이콘 합치기의 대상은 official만(`listMergeTargets`), 규칙 JSON은 객체만 받는다(`parseRulesJson`).
- **Backups** — 지금 백업은 서버 state가 ready이고 기다리는 요청이 없을 때만 켜진다. 기다리는 동안만 3초마다 다시 읽고(`useIntervalWhile`), 읽는 중이면 바퀴를 건너뛴다. 받는 동안에는 모든 받기 단추가 꺼진다.
- **Directory sync** — 지금 맞추기는 미리 보기가 없거나 비활성 · 부서 지움이 있으면 확인 창을 거친다(`needsSyncConfirm`). 최근 회차보다 앞선 미리 보기 · 실패한 미리 보기 · 실패한 동기화 뒤의 미리 보기는 없는 것으로 본다(`isPreviewStale`). 맞춘 뒤에는 미리 보기를 지우고, 막힌 때도 상태 · 최근 20회 · 고아 부서를 다시 읽는다.
- **Mail** — 꺼졌으면 빠진 env 이름과 쓸 수 없는 설정의 코드를 보인다. 시험 메일은 그 줄이 첫 시도를 끝낼 때까지만 3초마다 다시 읽는다(다시 시도를 기다리는 줄은 몇 분 뒤라 까닭만). 동작 거절이 읽기 오류보다 앞에 선다.
- **AI** — `components/admin/ai-tab.tsx` · `lib/ai-admin-model.ts` — `GET /api/admin/ai`(켜짐 · 설정 문제 이름 · 모델마다 마지막 성공 · 실패 · 30일 수)와 모델마다 · 모두 `시험`(멈춤은 요청을 끊음) · 글 없는 `수만 복사`. 모델의 글은 보이지 않고 이름 · 코드 · 수만 나온다. 꺼짐이면 모델 표 자리에 "설정을 읽지 않았습니다"(`no_model`일 때만 "모델 이름이 없습니다"), 시험을 멈추면 남은 모델은 부르지 않는다. `buildAiUsageText`는 `AiAdmin`의 칸만 읽어 주소 · 사람 · 글이 들어올 길이 없다.
- testid는 탭마다 `admin-*` · `icon-*` · `backups-*` · `directory-*` · `mail-*` · `ai-*`, 상태는 `data-*`로. 스모크 12 · 13이 `backups-*` · `directory-*`를 본다.
