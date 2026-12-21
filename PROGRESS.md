# PROGRESS

커밋마다 무엇을 · 왜를 1–3줄, 맥락 · 결정 위주(WHAT은 커밋 메시지). 규칙은 `rules/common/git.md`.

## 2026-12-21

- 설계 승인(U1~U16 — sop-archivist 세션의 브레인스토밍, 결정 페이지는 설계 머리에). 저장소 시작: 규칙 · CLAUDE.md · README를 sop-archivist에서 옮겨 이 프로젝트에 맞게 고쳤다(sop-archivist는 읽기만).
- 미리보기도 서버 파서로 그리게 설계 §6.3 · §6.12를 고쳤다 — 미리보기 · 검사 · PDF가 한 해석을 따라야 "화면에서 본 것 = PDF"가 된다(sop-archivist의 "판정은 한 곳에").
- 1단계 구현 계획(T1~T18, 브랜치 · model 표). 라이브러리를 직접 재 보고 정했다: GFM은 표 바로 아래 줄을 행으로 읽어 표 · 울타리 표지는 위 줄에(D1), NanumGothic에 ㎖ ㎎ ℃ μ ①가 없고 Typst는 경고 없이 빈 글자를 찍어 Noto Sans KR 보조 + 글자 검사(D7), PDF는 같은 JSON 나무를 Typst가 자료로 읽는다(D6 — 이스케이프 사고 없음).
- 계획 승인(가정 D10 권한 · D15 아이콘 합치기 · D17 화면 언어 · D1/D2 방언 꼴 그대로, 실행은 Subagent-driven).
- backend 뼈대(T1): FastAPI + Alembic 기준선(표 없음) + 시험 틀. sop-archivist의 settings · db · main · alembic · conftest를 복사해 v1 스키마 가드 · AI · 인증을 빼고 고쳤다. 제약 이름 규칙을 처음부터 고정해(sqlite 배치 ALTER) 뒤 리비전이 이름 없는 제약에 걸리지 않게 했다. dev 의존성에 `httpx2`(TestClient용, Starlette이 httpx를 폐기 예정)를 2.3.0으로 고정.
- 인증 · 직원 · `/api/me`(T2): sop-archivist `auth.py`를 그대로 옮기되 활동 기록용 `request.state` 줄만 뺐다. Keycloak은 realm을 다른 앱과 나눠 쓰므로 `azp` 대조를 유지(다른 앱 토큰 거절 · exp/iat/iss 필수 · typ Bearer만 · 신원은 preferred_username만). 권한 표 없이 `APP_SYSADMINS`만(관리자 판정 한 곳), 직원 · 부서 표는 sop-archivist 칸의 부분 집합이고 dev 모드에서만 시드한다.
