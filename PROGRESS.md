# PROGRESS

커밋마다 무엇을 · 왜를 1–3줄, 맥락 · 결정 위주(WHAT은 커밋 메시지). 규칙은 `rules/common/git.md`.

## 2026-12-21

- 설계 승인(U1~U16 — sop-archivist 세션의 브레인스토밍, 결정 페이지는 설계 머리에). 저장소 시작: 규칙 · CLAUDE.md · README를 sop-archivist에서 옮겨 이 프로젝트에 맞게 고쳤다(sop-archivist는 읽기만).
- 미리보기도 서버 파서로 그리게 설계 §6.3 · §6.12를 고쳤다 — 미리보기 · 검사 · PDF가 한 해석을 따라야 "화면에서 본 것 = PDF"가 된다(sop-archivist의 "판정은 한 곳에").
- 1단계 구현 계획(T1~T18, 브랜치 · model 표). 라이브러리를 직접 재 보고 정했다: GFM은 표 바로 아래 줄을 행으로 읽어 표 · 울타리 표지는 위 줄에(D1), NanumGothic에 ㎖ ㎎ ℃ μ ①가 없고 Typst는 경고 없이 빈 글자를 찍어 Noto Sans KR 보조 + 글자 검사(D7), PDF는 같은 JSON 나무를 Typst가 자료로 읽는다(D6 — 이스케이프 사고 없음).
- 계획 승인(가정 D10 권한 · D15 아이콘 합치기 · D17 화면 언어 · D1/D2 방언 꼴 그대로, 실행은 Subagent-driven).
- backend 뼈대(T1): FastAPI + Alembic 기준선(표 없음) + 시험 틀. sop-archivist의 settings · db · main · alembic · conftest를 복사해 v1 스키마 가드 · AI · 인증을 빼고 고쳤다. 제약 이름 규칙을 처음부터 고정해(sqlite 배치 ALTER) 뒤 리비전이 이름 없는 제약에 걸리지 않게 했다. dev 의존성에 `httpx2`(TestClient용, Starlette이 httpx를 폐기 예정)를 2.3.0으로 고정.
- 인증 · 직원 · `/api/me`(T2): sop-archivist `auth.py`를 그대로 옮기되 활동 기록용 `request.state` 줄만 뺐다. Keycloak은 realm을 다른 앱과 나눠 쓰므로 `azp` 대조를 유지(다른 앱 토큰 거절 · exp/iat/iss 필수 · typ Bearer만 · 신원은 preferred_username만). 권한 표 없이 `APP_SYSADMINS`만(관리자 판정 한 곳), 직원 · 부서 표는 sop-archivist 칸의 부분 집합이고 dev 모드에서만 시드한다.
- 방언 핵심(T3, `app/dialect` 순수): 표지 줄은 파싱 전에 글자만 지워 줄 번호를 지키고, 병합 표시는 markdown-it 표 규칙을 감싸 날 줄에서 읽는다. 외톨이 표지 줄은 두 문단이 붙는 자리면 빈 줄로 남겨 `ensure_block_ids`가 한 번에 고정점이 된다. 표 칸 글은 `\|` · `<br>`을 풀어 읽어 격자 창을 열고 닫아도 `\`가 쌓이지 않게 했고, 설계 §6.2에 D1~D5를 적었다.
- 템플릿 규칙(T4): 종류마다 규칙 판을 쌓는 표(활성 = 가장 큰 version)와 장 · 머리 칸 · 조항 번호 판정, 틀린 규칙 JSON은 `RuleError.path`로 칸을 알린다. 번호는 틀린 자리에서 이어 세 오류가 번지지 않게 하고, 다시 매기기는 앞 마디가 모자란 7마디 문단을 줄이지 않고 그대로 둔다(검토에서 조항이 조용히 사라지던 것을 막음). SOP · WI 규칙은 회사 템플릿 전까지 임시 시드.
- 문서 · 판 · 원문 · 저장 기록(T5): 저장 차례 하나가 판정이다 — 판 → 원문을 잠그고(PG FOR UPDATE) draft · 작성자 · version을 본 뒤 서버가 표지를 달고 조건부 UPDATE로 쓴다. 자동 저장 기록은 처음 만든 때부터 10분 창 안에서만 덮는다(`window_started_at` — 미끄러지는 창이면 쉬지 않고 쓰는 동안 기록이 하나뿐이라 검토 전에 고정 창으로 바꿈), 만들기 · 되돌리기 · 작성자 넘기기는 늘 새 기록. 규칙 묶음 FK만 CASCADE를 뺐다(참조일 뿐 — 지우면 판이 사라진다).
- 아이콘 사전 · 그림 자산(T6): 그림 종류는 올린 사람의 말이 아니라 바이트 머리로 판별하고(SVG는 DOCTYPE · ENTITY를 거절), 응답에는 늘 sandbox CSP + nosniff를 붙인다. 합칠 때 옛 별칭도 새 official로 옮겨 사슬이 없게 했고, 그림 올리기는 `can_write_source`를 다시 써 "draft 판 작성자만" 판정이 한 곳에 남는다.
- 미리보기 · 검사 · 번호 · 표 격자 API(T7): 검사 모음은 방언 + 템플릿 + 아이콘 + 그림을 (줄, block 먼저, 코드)로 정렬해 한 목록으로 낸다 — 화면은 이 목록만 그린다. 미리보기는 저장하지 않고 판의 규칙 묶음으로 검사하며(옛 판은 옛 규칙), 긴 문서의 해석은 스레드에서 돌려 다른 요청을 막지 않는다(합성 20만 자 0.2초대).
- 표 격자 API: 칸 글은 이스케이프를 푼 글로 주고받고, 쓸 때 칸 글을 `strip`해 `parse(format(grid)) == grid`가 되게 했다(칸 글 안에 직접 쓴 `<br>`은 다시 읽으면 줄바꿈 — D2).
