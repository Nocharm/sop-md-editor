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
- 미리보기 · 검사 · 번호 · 표 격자 API(T7): 검사 모음은 방언 + 템플릿 + 아이콘 + 그림을 (줄, block 먼저, 코드)로 정렬한 한 목록이고 화면은 이것만 그린다. 미리보기는 저장하지 않고 판의 규칙 묶음으로 검사하며(옛 판은 옛 규칙), 해석 · UTF-16 변환은 스레드에서 한 번에 해 단일 워커를 막지 않는다(합성 20만 자 0.2초대, 변환은 묶음 함수 하나 — documents도 같은 길).
- 표 격자 API: 칸 글은 이스케이프를 푼 글로 주고받고 쓸 때 `strip`해 `parse(format(grid)) == grid`(칸 안에 직접 쓴 `<br>`은 줄바꿈 — D2). 격자 창은 맨 위 표의 줄 범위만 덮어쓰므로 인용 · 목록 · 상자 · 머리 칸 · 들여쓴 표는 422로 막아 글로 고치게 했고(검토), 쓰기에는 줄 · 열 · 글 총량 한도를 뒀다(보안 점검).
- PDF(T8): 같은 문서 나무(D6)를 `doc.json`으로 두고 종류별 Typst 인쇄 꼴(임시)이 자료로 읽어 그린다 — 글을 Typst 문법으로 바꾸지 않아 `# $ @` 같은 글자가 명령이 되지 않는다. 글꼴은 저장소 Nanum + Noto Sans KR(가변 — Typst 0.15가 굵기를 적용함을 쟀다)만 쓰고, 둘 다 없는 글자는 `glyph_missing`(막음)이 줄을 가리킨다 — 빈칸 · 줄바꿈으로 찍히는 제어 글자(\t \n \v \f \r) 밖의 제어 글자도 Typst가 빈 네모로 찍어 같은 이슈로 알린다(검토). Typst 기본 목록 점 ‣는 글꼴에 없어 빈 네모로, `quote` 요소는 17겹부터 show 규칙 한도로 조판이 멈춰 둘 다 직접 그렸다.
- 초안 PDF는 요청마다 조판(동시 2 · 스레드), 얼린 · 발행 판은 보관본(`revision_pdfs`, 쓰기는 T14 얼림) — 보관본이 없는 얼린 판은 물자국 없이 조판만 하고 저장하지 않는다(가정). Typst 오류 메시지는 원문을 실을 수 있어 로그에는 클래스 이름 · 판 id만, 인쇄 꼴이 없는 종류(관리자가 더한 종류)는 500 대신 422 `pdf_failed`(이름이 `LIB`여도 나무 그리개 `lib.typ`를 인쇄 꼴로 읽지 않는다 — 자체 검토).
- frontend 뼈대(T9): Next 16 + Tailwind 4, dev 사용자 고르기 · API 클라이언트(ApiError · describeApiError) · en/ko 문구 · 상단 막대. effect · 타이머는 공용 훅에만 막는 ESLint 규칙을 기준선 파일 없이 처음부터 걸었고(sop-archivist는 옛 파일 예외 때문에 기준선이 있다), 모달은 네이티브 <dialog>라 effect가 필요 없다. vitest 설정이 ESM이라 package.json에 type: module을 두고 __dirname 대신 import.meta.dirname을 썼다.
- 문서 목록 · 새 문서 · 작성자 넘기기(T10): 언어는 기본값 없이 만드는 사람이 고르게 하고(D21) 검증은 순수 함수로 뺐다. effect를 훅에만 두는 규칙 때문에 API 읽기를 `useApiResource`(key가 읽을 것을 정하고 `useEffectEvent`로 loader를 받음)로 모았다. 사람 이름은 서버가 직원 행이 없으면 ""를 주므로 korean_name || name || login_id로 내려간다. 작성자 넘기기 단추는 지금 작성자나 관리자에게만 보이고 거절은 서버가 한다.
- 원문 편집기 · 자동 저장(T11): CodeMirror 6 + 자동 저장(3초 조용하면 · 한 번에 요청 하나). 보내는 동안 친 글은 ChangeSet으로 쌓아 서버가 단 표지를 그 위로 옮겨 되돌리기 기록 밖에 얹고, 줄 끝 표지 뒤에 친 글은 표지 앞으로 옮긴다(타자로 블록 id가 바뀌면 나중에 두 언어 짝이 끊긴다). 409 충돌은 자동 저장을 멈추고 다시 열기 · 내 글 복사, 403 · draft 아님은 읽기 전용 + 까닭, 0 · 5xx만 10초 뒤 다시 보내고 4xx 거절은 까닭을 보인 채 다음 고침에 다시.
- 편집기 칸을 자식으로 나누고 useImperativeHandle로 view를 넘겨 편집기 · 자동 저장 · 읽기 전용이 서로 기다리는 고리를 끊었다. 거절 · 검사 코드마다 en · ko 문구와 {변수}를 backend `tests/test_invariants.py`가 AST로 대조한다.
- 미리보기 · 검사 칸 · PDF 받기(T12): 미리보기는 열면 바로 · 그 뒤 400ms 조용하면 보내고, 새 요청이 옛 요청을 끊고 늦은 옛 답은 번호로 버린다. 검사 고침 · 번호 다시 매기기는 보낸 글 이후 친 글을 ChangeSet으로 따라가 T11 `mapServerEdits`로 옮겨 얹되 사람 고침(`check.*` userEvent — dirty · 되돌리기 한 번, 줄 끝 표지 옮기기 밖)으로, 읽기 전용이면 막는다(CodeMirror readOnly는 사람 입력만 막아서).
- 서버 HTML은 DOMPurify 전용 인스턴스로 한 번 더 거른다(태그 · 속성 허용 목록, href는 http · https · mailto, style은 글 맞춤, 클래스는 `md-`만, src 없음 — 그림 · 아이콘은 인증 헤더로 받아 object URL을 주소마다 한 번). PDF object URL을 1초 뒤 놓는 타이머 때문에 저장을 `useFileSave` 훅으로 옮겼다(타이머는 공용 훅에만).
