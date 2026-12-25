# frontend/scripts

## pw-smoke.mjs — 한 언어 한 바퀴 + 두 언어 + 관리의 백업 · 직원 동기화 + 검토 + 흐름도 + Word 들여오기 + AI 스모크

브라우저(시스템 Chrome + playwright-core)로 1단계 한 바퀴(1~8)와 2단계 두 언어(9~11), 관리의 백업(12) · 직원 동기화(13), 3단계 검토(14~17), 4단계 흐름도(18~22), 5단계 Word 들여오기(23~26), 6단계 AI(27~30), 튜토리얼(31 · 32)을 서른두 단계로 돈다. 단계마다 `ok <번호> <이름>` 또는 `FAIL <번호> <이름>: <까닭>`을 찍고, 실패하면 그 화면을 `.dev/smoke/<번호>-<이름>.png`(저장소 루트 기준, git이 무시)에 남기고 멈춘다(종료 코드 1).

1. new-document — qa.member로 새 SOP 문서(ko) 만들기 → 편집 화면
2. insert-blocks — 장 `# Records` · 조항 `## General rules` · Why 상자(안에 글과 아이콘 `:icon[goggles]`, 임시 등록) · 병합 표 · 그림 삽입 → Saved · 미리보기에 `colspan` · 아이콘 · 그림, 표와 그림은 상자 밖
3. numbers — 끝에 조항을 더하면 미리보기의 번호가 5.2 → `+ Insert` → 문서 안 링크 창에서 낱말로 찾아 Enter로 5.1에 잇기 → 가운데에 조항을 넣으면 뒤의 번호가 5.2 · 5.3으로 밀리고(원문에는 번호가 없다) 링크의 이름표도 5.2 → 미리보기의 링크를 누르면 원문의 커서가 그 조항으로 → 제목에 `9.9`를 직접 쓰면 `typed_numbers` → 그 검사의 고침이 번호를 지우고 5.4가 됨, 저장된 원문에 번호 없음
4. conflict — 둘째 탭이 먼저 저장 → 첫 탭 충돌 막대 → 작성 내용 복사 · 다시 열기
5. read-only-other-user — prod.member는 읽기 전용 + 까닭
6. pdf-draft — PDF 다운로드(`%PDF` · 파일 이름 `_DRAFT`)
7. freeze-publish-next-compare — 얼림(막히면 머리 칸을 채우고 다시) → 읽기 전용 → 발행 → 참고용 띠 · 그림과 아이콘이 그대로 보임 → 다음 판 → 판 1과 비교(같음 접힘)
8. admin-promote-icon — dev.admin이 아이콘 goggles의 타일에 마우스를 올려 정식 등록 → "정식"으로 거르면 그 타일(`data-status` official)
9. add-language — 7단계가 연 판 2(ko)에 `+ English` → `lang=en` · 영어 원문의 블록 표지 차례가 한국어와 같음 → 첫 장 제목에서 `Alt+L` → 한국어 편집기가 짝 줄(API `pair-line`과 같음)로, 글자는 들어가지 않음
10. pair-view — 영어 문단에만 수 하나(` 30 min`) → 나란히 보기 → 확인할 행 수 ≥ 1 → `Next`로 숫자 다름 행까지 → 그 행 영어 칸 두 번 누름 → 영어 편집기가 그 줄로
11. two-set-pdf — 두 언어 글에 이미 Rev. 2(7단계가 다음 개정을 열 때 넣은 번호) · 영어 장 이름 번역 · 영어에만 문단 하나 → 얼림이 한국어 `pair_missing` 하나로 막힘 → 그 줄 누름 → 한국어 검사 알약의 자동 수정 → 얼림 → PDF 이름 `_en-ko.pdf` · API로 받은 PDF가 `%PDF`
12. admin-backups — 스크립트가 `backend/smoke-backups/`에 새 심장박동 파일 `.alive-sop-md-editor`와 알려진 바이트의 `sop-md-editor_20261222-060000.dump`를 만든다 → dev.admin 관리 → Backups → 상태 돎 · 그 파일 줄 → 다운로드 바이트가 같음 → 지금 백업 → 기다리는 줄(사이드카가 없어 집히지 않음) · API `pending`이 waiting
13. admin-directory-sync — dev.admin 관리 → 직원 동기화(Directory sync) → 설정됨 · 자동 꺼짐 → 미리보기(가짜 HR의 normal 장면: 새 직원 8 · 새 부서 4) → 지금 동기화(새 DB · normal 장면은 비활성 · 부서 지움이 없어 확인 창이 뜨지 않아야 한다) → 만든 수 8 · 기록 맨 위 줄이 수동(manual) · 성공 → API `/api/directory/employees?q=hr.alpha`가 hr.alpha를 찾음 → 동기화 뒤 사라진 부서 응답이 빈 목록 · 빈 상태
14. review-round — dev.admin이 새 문서(ko)를 만들어 머리 칸(doc_no · rev)을 채우고 문단 둘을 쓴다(한 문장 안에 굵게가 있다) → ⋯ 메뉴 "Request a review" → 차수 창에서 qa.member를 이름으로 찾아 넣고 마감일(오늘 + 3일) → 초안 저장 → 차수 칩이 초안 → 의견 칸의 "Send" → 칩 R1 · 열림, API 차수가 열림 · 검토자 qa.member → 가짜 SMTP 폴더(`backend/smoke-mail`)에 qa.member 앞 요청 메일 한 통(제목에 이 문서 제목, 본문에 그 검토 화면 링크와 마감일 — 메일 고리가 15초라 최대 40초 기다린다)
15. review-comment — qa.member로 홈의 "Review requests" 줄 → 검토 화면 → 진짜 마우스 끌기로 굵게가 든 문장에서 낱말 하나(`gowning`)를 골라 수정 제안(→ `dressing`) · 다른 문단의 낱말(`logbook`)에 의견 · 문서 전체 의견 → 카드 셋(API도 제안 · 의견 · 문서 전체 셋, 닻 ok)
16. review-accept — dev.admin 편집 화면 → 의견 3 → 원문 끝에 한 글자(`Z`)를 친 뒤 바로 제안 반영 → 편집기 글에 제안한 낱말과 친 글자가 다 있고 Saved, 서버 원문도 같음 · 카드 accepted → 반영 취소 → 원래 낱말 · 카드 open → 다시 반영 → 의견 하나 닫기(resolved)
17. review-freeze-warning — 얼림 → 확인 창의 열린 의견 수 1 → 그대로 확정 → frozen · API 사건 `freeze`의 `open_thread_ids`가 남은 의견 하나 · 차수 닫힘(`closed_reason` frozen)
18. flowchart-draw — dev.admin이 새 문서(ko)를 만들어 머리 칸을 채우고, 제목 줄 끝에서 + Insert의 `흐름도` → 시작 · 처리 · 끝(`n1` ~ `n3`)으로 열림 → 처리 상자 글 · 판단 상자 추가(`n4`) → 처리 상자 왼쪽 점에서 판단 상자로 마우스로 끌어 잇기(선이 하나 늘어남) · 오른쪽 칸의 "연결할 상자" 목록과 연결 버튼로 판단의 두 답(예 → 끝, 아니오 → 처리) → 적용 → 창이 닫히고 원문에 `mermaid` 울타리(자리 줄은 아직 없음) · API parse가 상자 4 · 화살표 5를 읽음 · 미리보기 그림의 상자 4개 · 글마다 브라우저의 `getBBox`가 상자 안
19. flowchart-move-pdf — 미리보기 그림의 빈 곳을 두 번 누름 → 판단 상자를 맨 왼쪽 밖으로 끌어 새 열(놓일 자리 표시 `flow-drop-mark`) · 시작 상자는 화살표 키로 한 칸 → 적용 → 원문에 `%% grid` 줄(API parse의 칸이 창의 칸과 같음) · 글이 상자 안 → 다시 열면 같은 칸 → 닫기 → PDF 다운로드(`_DRAFT` · `%PDF`)
20. flowchart-pair — `+ English` → 영어 사본의 상자 · 답 · 장 이름을 번역 → 한국어에서 그리기 창으로 상자 하나 더함 → 영어 검사에 `pair_flowchart_boxes` 막음 → 자동 수정 → 영어 상자 글은 그대로이고 새 상자만 한국어 글 · 모양은 한국어와 같음 → 검사가 `pair_flowchart_text`로 그 상자만 가리킴
21. flowchart-review — dev.admin이 차수를 열고 qa.member를 검토자로 → 검토 화면에서 처리 상자를 누르면 상자 글 전체가 골라지고(`getSelection()`) 수정 제안 → API 의견이 제안 · 닻 ok → dev.admin 편집 화면에서 반영 → 그 상자 글만 바뀌고 모양(칸 · 화살표)과 울타리의 다른 줄은 그대로
22. flowchart-freeze-compare — 얼림(영어 쪽에 남은 함께 수정할 항목을 알리는 확인 창을 지나) → 두 세트 PDF · 발행 → 다음 판에서 상자 글 하나 고침 → API compare가 바뀐 상자 하나(옛 · 새 쪽 모두, 더함 · 뺌 없음, 배치만 아님) → 비교 화면의 미리보기에서 두 그림에 `md-flow-changed` 상자가 하나씩
23. word-import — dev.admin이 새 문서 화면의 `Word 가져오기`로 합성 SOP(국문 세트 뒤 영문 세트 · 띠 표 · 단계 표 · 표 안의 표 · 진짜로 그려지는 EMF 하나 · 모르는 아이콘 하나)를 올림 → 미리보기: 언어 구성 "두 세트"(자동으로 추정) · 두 언어 모두 문서를 만들면 오류 0 · 브라우저가 EMF를 PNG로 바꿔 올림(만들기가 기다림) → 필수 확인 7개(단계 표 머리 6 + 다시 그린 그림 1, 서버 시험 `tests/imports/test_samples.py`와 같은 수) · 미리보기의 모든 그림이 `naturalWidth > 0` → 언어 구성을 `한 언어: 국문`으로(언어 탭 하나 · "직접 선택함") → 두 세트로 되돌리면 탭 둘, 필수 확인 7개 그대로 → 모르는 아이콘을 2 · 8단계의 `goggles`에 이어 적용(서버에도 link) → 만들기 → 편집 화면에 `가져온 초안` 칩 · ko/en 탭 · 두 원문 모두 API 검사 막음 0 · 원문에 `:icon[goggles]`와 번호 없는 `### 장비 상태 확인`, 미리보기에는 앱이 센 5.1.1
24. word-import-alias — 같은 아이콘이 든 합성 WI(부분 제목 `Instruction` · `Chapter 1` 표 · 줄 글자 A · A-1 · B)를 올림 → 한 언어로 읽힘 · 그 아이콘이 `goggles`로 미리 골라져 "이전에 연결한 아이콘" 칸에 "Linked before - check the picture" 안내와 함께 보임(`from_alias`, 서버도 같음) → 만들기 → 원문이 번호 없는 부분 제목 `# Instruction`(표지에 `.no-number`)과 `# 준비`로 시작하고, 미리보기의 첫 장이 Word와 같은 1 · `A` · `B`가 1. · 2. 목록, `A-1`이 그 안의 둘째 단 목록
25. word-original — 새 브라우저로 23이 만든 문서의 한국어 원문을 열고 `원본 Word` 칸 → 원문 5.1.1 줄을 눌러 커서를 두면 칸 안에서 그 문단이 `.original-picked`로 표시되고 틀 안에 보임 → 틀 안의 다른 문단을 진짜 마우스로 누르면 원문의 그 줄이 활성 줄 → `출력물(PDF)`로 바꿔 합성 SOP의 PDF를 올리면 첫 쪽이 그려지고(캔버스에 검은 글이 있음) 5.1.1의 문단이 둘째 쪽에 표시됨 · 종이의 그 자리를 누르면 커서가 그 줄로 → `크게 대조`: 원본과 미리보기가 나란히 보이고 원문 칸 · 삽입은 쉼, 미리보기의 문단을 누르면 두 쪽에 표시, 종이를 굴리면 미리보기도 따라 구름 → `편집으로`로 되돌림 → 얼림이 `import_not_confirmed`("not compared with the original")로 막힘 · 그 항목을 누르면 확인 목록이 펼쳐짐(`aria-expanded`) → `Check finished`: 하나도 표시하지 않았으니 한 번 묻고(`계속 확인`으로 한 번 돌아갔다가 다시), `Finish anyway` → 영문은 이 브라우저에서 연 적이 없어 거절(API도 아직 확정 아님) → 거절 옆의 단추로 영문을 열고(목록은 펼친 채) 다시 끝냄 → 칩이 사라지고 API `imported.is_confirmed`가 참 · `confirmed_by` 있음 → API로 얼림(이 문서는 25에서 얼린 판으로 끝난다)
26. word-import-refused — 거절 셋을 차례로: 옛 `.doc` 머리 바이트에 이름만 `.docx`(서버 `import_not_docx`/doc, 화면 "Old Word file (.doc)") · 글이 하나도 없는 docx(`import_empty`, "No text in the file") · 26 MiB 넘는 파일(화면이 올리기 전에 "larger than 25 MB"로 막고 읽기 단추가 꺼짐, API 직접 `import_too_large`/file/25) — 세 화면 글이 서로 다르고, 새 문서 창이 닫히지 않아 `빈 문서`로 바꿔 문서를 만든다
27. ai-draft — dev.admin이 새 문서(ko)를 만들어 머리 칸을 채우고, **가짜 AI가 아는 낱말로만 쓴** 본문을 넣는다(장마다 하나: 문단 · 목록 둘(하나는 아이콘 `:icon[goggles]`) · 병합 표(`원료 || 장갑`) · 문단 · 흐름도 상자 셋) → `+ English` → 한국어 문단 하나(`30분` → `20분`)를 고침 → 영어 검사에 `pair_wrong_lang` 경고(AI를 한 번도 안 부른 채 — API `check.seen` 0) → `lang-tab-pairs` → `pairs-ai-draft-en`("Make drafts 10 → English")을 눌러 `pairs-ai-progress`가 "Drafts 10 / 10 · Finished"이고 `pairs-ai-failed`는 없음 → 영어 원문: 표지가 **여섯 블록에만** `.ai-draft`(장 제목 넷은 템플릿 이름으로 바뀌고 표시 없음) · 두 언어의 블록 표지 차례 · 표 줄의 모양(칸은 T, `||` · `^^` 그대로) · 아이콘 차례 · 흐름도 상자 id · 종류 · 화살표(API parse)가 짝과 같고 상자 글에 한글 낱말이 없음 · API 행의 초안 6 · 남은 만들기 0 → 영어 편집 화면의 검사 알약 `check-count-block`이 "Blocking 6"이고 막음 여섯이 모두 `ai_draft`("AI wrote this text …") → 얼림을 누르면 **창 없이**(번역 확인을 쓴 적 없는 판은 AI 안내 창이 없다) `freeze-blocked`의 항목 여섯이 모두 그것
28. ai-confirm — 나란히 보기를 새로 열어 `pairs-ai-next`("Drafts to confirm 6")를 누름 → 첫 초안 행이 고르고 포커스됨(이때 표시가 든 채로 PDF를 읽어 `ai-draft`가 없고 `weighing`이 있음) → 0.5초 뒤(포커스가 온 0.4초 안의 Enter는 일부러 안 듣는다) Enter **한 번** → `pairs-draft-<i>-en`이 그 행에서만 사라지고(API 초안 5) 고른 행이 다음 초안 행(포커스째) → 장 제목 행의 `pairs-chapter-<i>`("Confirm chapter (n)")를 누르고 `pairs-ask-yes-<i>`로 그 장의 n개만(API 수로 대조) 확인, 남은 장이 없을 때까지 → `pairs-ai-next`가 없고 API 초안 0 · 영어 원문에 `ai-draft` 없음 → 영어 원문의 저장 기록(`/sources/en/snapshots`)에 `ai_draft` **하나**(한 번 돌린 만들기) → PDF(`/pdf`)를 backend 가상환경의 pypdf로 읽어 `ai-draft` 글자가 없고 영어 초안 낱말(`weighing`)이 있음
29. ai-check — 영어 문단의 `20 minutes`를 `20 hours`로 → 영어 검사에 `pair_units`("Unit mismatch") 경고(AI 없이 — `check.seen` 0 · `check-count-suspect` 없음) → 나란히 보기의 `pairs-ai-check`("Check translations n", n은 서버의 안 본 짝 수) → "Checked n / n · Finished" → `data-suspect="open"` 행이 **하나**(`pairs-suspect-<i>` `data-verdict="meaning"` · 까닭 줄이 있음 · `pairs-ai-check-summary`의 `data-suspects` 1 · `pairs-ai-check-note`) → 영어 편집 화면의 알약에 `check-count-suspect`("Suspect 1") → 나란히 보기의 `pairs-suspect-dismiss-<i>`("No issue") → 행이 `dismissed` · API 의심 0 · 본 짝 수는 그대로 · 편집 화면 알약에서 의심이 사라짐 → 한국어 문단을 고치면(`동안` → `안에`) API 안 본 짝 +1 · 본 짝 −1, 나란히 보기 요약이 "Not checked n"
30. ai-down — 한국어 끝에 문단 둘을 더함(영어에 없음) → 첫 문단의 `pairs-make-<i>`로 초안 하나(가짜 AI 정상) → 가짜 AI를 `503`으로 → 둘째 문단의 `pairs-make-<i>` → `pairs-ai-error`가 "The company AI model …"이고 `pairs-ai-stop`이 없음(멈춤), 영어에 아무것도 안 들어감 → 모델이 꺼진 채로 점검 보고서(`lang-tab-report` — 막음 2: 영어에 없는 문단과 확인 안 한 초안)에서 `report-open-drafts`로 초안 확인 화면에 가, 두 언어의 글을 크게 보고 0.5초 뒤 Enter로 첫 초안 확인 → `drafts-done`(API 초안 0 · 만들 블록 1) → 영어 편집 화면에서 그 글을 고쳐 저장(서버 원문에 반영) · PDF 다운로드(`ai-draft` 없음) → 영어 검사의 "Missing here" 자동 수정으로 둘째 문단의 사본을 넣고 → 얼림(창은 AI 안내 하나뿐이고 "Pairs AI has not looked at: 2" — 수를 못 읽었다는 창 · 저장하지 못한 글 · 열린 의견이 뜨면 실패) → frozen. **끝에서 가짜 AI의 장면을 `normal`로 되돌린다**(실패해도 되돌린다)
31. tutorial-author — qa.lead가 첫 화면의 카드로 작성자 연습을 시작해 열 장면을 진짜 편집기에서 끝까지 한다: 안내 줄에 문장 · 조항 추가(뒤 번호가 밀림) · 표와 열 경계 끌기(카드가 열린 창 안에 있음) · 5.1로 링크 · 직접 입력한 번호의 자동 수정 · `Alt+L`로 건너가 숫자 고치기와 "Copy here" · 제안된 번역 셋을 Enter로 · 수정 제안 반영과 답글 후 닫기 · 확정 · PDF(`_en-ko.pdf`). 할 일이 되면 카드가 저절로 넘어가야 하고, 끝나면 카드가 다시 나오지 않으며 연습 문서가 문서 목록 API에 없다
32. tutorial-reviewer — prod.member가 물음표 메뉴로 검토자 연습을 시작해 검토 화면에서 의견 · 수정 제안(진짜 마우스 끌기) · 흐름도 상자의 의견 · 검토 완료 → 내 할 일 API와 가짜 SMTP의 메일 어디에도 연습 문서가 없다

### 돌리기 (처음 한 번 + 매번)

**새 DB**로 시작한다 — 아이콘 키 `goggles`와 문서 번호가 겹치면 2 · 7 · 8단계가 실패한다. 터미널 여섯 — 가짜 HR 서버(13단계), 가짜 SMTP 서버(14~17단계), 가짜 AI 서버(27~30단계), backend, frontend, 스모크(23~26단계는 스모크가 직접 합성 Word를 만든다 — 아래 "알아 둘 것").

```bash
# 터미널 1 — 가짜 HR 서버 :9787(13단계, backend/ 에서 — 합성 직원 · 부서, 표준 라이브러리만)
cd backend
.venv/bin/python -m scripts.fake_hr_server --port 9787

# 터미널 2 — 가짜 SMTP 서버 :9788(14~17단계, backend/ 에서 — 받은 메일을 ./smoke-mail/<n>.eml로, 표준 라이브러리만)
cd backend
rm -rf smoke-mail   # 지난 판의 메일이 남지 않게(스크립트는 이 판의 문서 제목으로 메일을 고르니 남아도 틀리진 않는다)
.venv/bin/python -m scripts.fake_smtp_server --out ./smoke-mail --port 9788

# 터미널 2b — 가짜 AI 서버 :9789(27~30단계, backend/ 에서 — 사내 AI를 흉내 낸 OpenAI 호환 서버, 표준 라이브러리만. 단계가 장면을 /_mode로 바꾸고 끝에 normal로 되돌린다)
cd backend
.venv/bin/python -m scripts.fake_ai_server --port 9789

# 터미널 3 — backend :8787, 새 sqlite 파일
cd backend
rm -f smoke.db
rm -rf smoke-backups   # 12단계가 폴더를 새로 만든다 — 지난 요청 줄은 DB와 함께 사라진다
DATABASE_URL=sqlite+aiosqlite:///./smoke.db AUTH_MODE=dev APP_SYSADMINS=dev.admin APP_BACKUP_DIR=./smoke-backups N8N_HR_URL=http://127.0.0.1:9787/webhook/hr N8N_HR_TOKEN=fake-hr-token SMTP_HOST=127.0.0.1 SMTP_PORT=9788 MAIL_FROM=sop@example.test MAIL_DOMAIN=example.test APP_PUBLIC_URL=http://localhost:3787 AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake .venv/bin/uvicorn app.main:app --port 8787

# 터미널 4 — frontend :3787
cd frontend
npm install && npm run dev

# 터미널 5 — 스모크(처음 한 번 playwright-core를 저장소에 기록 없이 설치)
cd frontend
npm i --no-save playwright-core@1.66.1
cd ..
node frontend/scripts/pw-smoke.mjs
```

```powershell
# 터미널 1 — 가짜 HR 서버 :9787(13단계, backend\ 에서)
cd backend
.venv\Scripts\python -m scripts.fake_hr_server --port 9787

# 터미널 2 — 가짜 SMTP 서버 :9788(14~17단계, backend\ 에서)
cd backend
Remove-Item -Recurse -ErrorAction SilentlyContinue smoke-mail
.venv\Scripts\python -m scripts.fake_smtp_server --out .\smoke-mail --port 9788

# 터미널 2b — 가짜 AI 서버 :9789(27~30단계, backend\ 에서)
cd backend
.venv\Scripts\python -m scripts.fake_ai_server --port 9789

# 터미널 3 — backend :8787, 새 sqlite 파일
cd backend
Remove-Item -ErrorAction SilentlyContinue smoke.db
Remove-Item -Recurse -ErrorAction SilentlyContinue smoke-backups   # 12단계가 폴더를 새로 만든다
$env:DATABASE_URL = "sqlite+aiosqlite:///./smoke.db"; $env:AUTH_MODE = "dev"; $env:APP_SYSADMINS = "dev.admin"; $env:APP_BACKUP_DIR = "./smoke-backups"
$env:N8N_HR_URL = "http://127.0.0.1:9787/webhook/hr"; $env:N8N_HR_TOKEN = "fake-hr-token"   # 13단계 — HR_SYNC_ENABLED는 켜지 않는다
$env:SMTP_HOST = "127.0.0.1"; $env:SMTP_PORT = "9788"; $env:MAIL_FROM = "sop@example.test"; $env:MAIL_DOMAIN = "example.test"; $env:APP_PUBLIC_URL = "http://localhost:3787"   # 14~17단계 — 메일이 켜진다
$env:AI_ENABLED = "true"; $env:AI_BASE_URL = "http://127.0.0.1:9789/v1"; $env:AI_MODEL = "fake"   # 27~30단계 — AI가 가짜 서버로 켜진다(토큰은 없어도 된다)
.venv\Scripts\uvicorn app.main:app --port 8787

# 터미널 4 — frontend :3787
cd frontend
npm install; npm run dev

# 터미널 5 — 스모크
cd frontend
npm i --no-save playwright-core@1.66.1
cd ..
node frontend/scripts/pw-smoke.mjs
```

### 옵션

| 환경 변수 | 뜻 |
|---|---|
| `BASE_URL` | 프런트 주소(기본 `http://localhost:3787`) — `/api`도 이 주소로 간다(Next 프록시) |
| `HEADED=1` | 창을 띄워 본다(기본은 headless) |
| `ONLY=31,32` | 그 단계만 — 앞 단계에 기대지 않는 것(1 · 26 · 31 · 32)에만 쓴다 |
| `FAKE_AI_URL` | 가짜 AI 서버 주소(기본 `http://127.0.0.1:9789`) — 단계가 장면을 바꾸러 `/_mode`만 부른다. backend의 `AI_BASE_URL`은 그쪽 `/v1`이어야 한다 |
| `SMOKE_PYTHON` | 28단계가 PDF 글을 읽고 23 · 26단계가 합성 Word를 만들 파이썬(기본 `backend/.venv`의 것 — pypdf가 든다) |
| `SHOTS=1` | 통과한 단계의 화면도 `.dev/smoke/shots/`에 남긴다(보고용 — 4a 충돌 막대 · 5a 다른 사람 읽기 전용 · 7a 얼림 막힘 · 7b 발행 화면 · 10a 나란히 보기 숫자 다름 행 · 11a 두 언어 얼림 막힘 · 14a 차수 초안 · 15a 카드 셋 · 16a 받은 뒤 · 17a 얼림 확인 창 포함, 11단계의 PDF는 `11-two-set.pdf`, 18a 그리기 창 · 18b 미리보기 그림 · 19a 놓일 자리 표시 · 19b 초안 PDF `19b-flowchart-draft.pdf` · 20a 상자 짝 막음 · 20b 같은 글 경고 · 21a 상자를 골라 제안 · 21b 받은 뒤 · 22a 두 세트 PDF `22a-flowchart-two-set.pdf` · 22b 비교 화면의 표시 · 23a 들여오기 미리보기 · 23b 아이콘을 이은 뒤 · 24a 전에 이어 둔 아이콘 · 25a 원본 Word에서 표시된 문단 · 25b 대조 전 얼림 막힘 · 25c 열지 않은 언어 때문에 거절된 대조 완료 · 25d 출력물에서 표시된 문단 · 25e 크게 대조 · 26a 거절된 옛 .doc · 26b 너무 큰 파일 · 27a 초안이 든 나란히 보기 · 27b 초안 때문에 얼림이 막힘 · 28a Enter 한 번 · 28b 초안이 다 확인됨 · 29a 의심 행 · 29b 알약의 의심 · 30a 모델이 거절한 까닭 · 30b 모델이 꺼진 채 얼림) |

```bash
HEADED=1 BASE_URL=http://localhost:3787 node frontend/scripts/pw-smoke.mjs
```

```powershell
$env:HEADED = "1"; $env:BASE_URL = "http://localhost:3787"; node frontend/scripts/pw-smoke.mjs
```

### 알아 둘 것

- 시스템에 Chrome이 있어야 한다(`channel: "chrome"`). 3 · 4단계는 자동 저장 3초를 기다려 한 번 도는 데 1~2분 걸린다.
- 6 · 7 · 11단계는 서버가 Typst로 PDF를 조판한다 — backend 의존성이 깔려 있어야 한다.
- 9~11단계는 7단계가 연 판 2에서 이어 간다 — 한 단계만 따로 돌릴 수 없다. 12단계는 다른 단계와 독립이지만 backend에 `APP_BACKUP_DIR=./smoke-backups`가 있어야 한다(없으면 상태가 `off`로 실패). 14~17단계는 이어 간다(14가 만든 문서를 15~17이 쓴다). 18~22단계도 이어 간다 — 18이 새 문서를 만들고 19~22가 그것을 쓰며(19는 18의 그림, 20은 19의 그림을 쓴다) 따로 설정할 것은 없다. 18~22는 서버가 SVG를 그리고 Typst가 PDF를 조판하므로 backend 의존성이 깔려 있어야 하고, 21 · 22는 14~17과 같은 가짜 SMTP 설정에서 돈다 — 14가 서 있어야 한다. 가짜 SMTP 서버가 `backend/smoke-mail`에 쓰고(폴더가 다르면 `SMOKE_MAIL_DIR`), backend의 `SMTP_*` · `MAIL_*` · `APP_PUBLIC_URL`이 없으면 메일이 꺼져 14단계가 메일을 못 찾아 실패한다(메일 고리가 15초라 최대 40초 기다린다). 13단계도 독립이지만 가짜 HR 서버와 backend `N8N_HR_URL` · `N8N_HR_TOKEN`이 있어야 하고(없으면 설정됨이 거짓이라 실패), `HR_SYNC_ENABLED`는 켜지 않는다(꺼짐을 확인한다). 새 DB여야 새 직원 8 · 새 부서 4가 맞는다 — 같은 DB에 두 번 돌리면 미리 보기 수가 달라 실패한다.
- 27~30단계는 AI를 쓴다 — **backend에 `AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake`와 가짜 AI 서버가 없으면 27단계가 그 까닭을 말하며 실패하고 멈춘다**(그 앞 26단계는 AI 없이 설정해도 그대로 돈다). 28~29는 27이 만든 문서를 잇고(27 → 28 → 29 → 30), 27은 2 · 8단계가 만든 아이콘 `goggles`(정식 — 없으면 얼림이 `icon_unknown`으로 막힌다)와 흐름도 해석 호출에 18단계의 dev.admin 연결을 쓴다. 문서는 가짜 AI가 아는 한글 낱말(`backend/scripts/fake_ai_server.py`의 `KO_TO_EN`)만으로 썼다 — 모르는 낱말이 남은 답은 `language`로 걸러져 초안이 안 들어간다. 같은 문서를 backend 시험(`backend/tests/ai/test_smoke_document.py`)도 같은 API로 돌리니, 문서 글을 고치면 그쪽도 함께. 가짜 AI는 배선 확인용이라 번역 품질의 근거가 아니다. 29단계의 의심은 가짜 AI의 규칙(숫자 · 단위가 다르면 meaning)이 낸 것이다. 30단계는 얼린 판으로 끝난다.
- 23~26단계는 5단계 Word 들여오기다 — 새 설정은 없지만 **스모크가 단계 앞에서 `backend/.venv`의 파이썬으로 `python -m scripts.make_import_samples --out .dev/smoke/import-samples`를 한 번 돌려** 합성 Word 다섯(SOP · WI · 거절 셋)과 SOP의 출력물 PDF를 만든다. 파이썬은 `SMOKE_PYTHON`으로 바꾼다. 거절 파일 하나가 27 MB라 `.dev/smoke/`(git이 무시)에 남는다. 23은 2 · 8단계의 아이콘 `goggles`에 잇고, 24는 23이 남긴 별칭을 보고, 25는 23이 만든 문서를 잇는다(23 → 24 · 25 → 26 — 26만 앞 단계 없이 돌 수 있다). 23의 EMF는 브라우저(Web Worker의 `emf-converter`)가 진짜로 그려 PNG로 올리므로 시스템 Chrome이 그릴 수 있어야 하고, 25의 `원본 Word` 칸은 서버가 만든 보기용 사본을 docx-preview로, 출력물은 pdf.js로 그린다. AI 서버는 있어도 없어도 통과한다. 필수 확인의 수(6 · 7)는 `backend/tests/imports/test_samples.py`가 먼저 못 박은 수라, 합성 Word를 고치면 그 시험과 이 단계의 `IMPORT_MUST_*`를 함께 고친다.
- 스크립트는 로그인 대신 dev 모드(`smde.devUser` · `X-Dev-User`)를 쓴다 — `AUTH_MODE=dev`가 아닌 서버에는 돌리지 않는다. 운영 · 개발 서버 DB에 돌리지 않는다(문서 · 아이콘이 남는다).
- 화면 문구는 영어(`smde.lang=en`)로 맞춰 읽는다. 언어를 고른 적이 없는 사람이면 그 값이 그대로 그 사람의 설정이 된다 — 서버에 한국어를 고른 사람이 있는 DB로 돌리면 서버의 것이 이겨 글을 못 찾는다(그래서도 새 DB).

## pw-tour.mjs — 사용 흐름 화면 찍기

문서 하나(합성 Word "합성 탱크 운전")가 들어와 발행되고 다음 판이 열릴 때까지를 열두 장면으로 돌며 화면을 찍는다. 사용 흐름을 설명하는 페이지가 쓸 그림이고 시험이 아니다 — 시험은 `pw-smoke.mjs`.

```bash
node frontend/scripts/pw-tour.mjs                                          # 처음부터, 약 4분
MANUAL=1 node frontend/scripts/pw-tour.mjs                                 # 앱 안 매뉴얼의 그림(frontend/public/manual/img)도 새것으로
TOUR_WORK=/tmp/tour FROM=review UNTIL=freeze node frontend/scripts/pw-tour.mjs   # 그 장면만 — 같은 TOUR_WORK로 처음부터 한 번 돌린 뒤에
```

```powershell
node frontend/scripts/pw-tour.mjs
$env:MANUAL = "1"; node frontend/scripts/pw-tour.mjs; Remove-Item Env:MANUAL
$env:TOUR_WORK = "$env:TEMP\tour"; $env:FROM = "review"; $env:UNTIL = "freeze"; node frontend/scripts/pw-tour.mjs
```

- **서버를 직접 띄운다** — 가짜 HR · SMTP · EQUIS · backend(새 sqlite) · frontend를 띄우고 끝나면 제가 띄운 것만 끈다. 포트(3787 · 8787 · 9787~9790)를 누가 쓰고 있으면 끄지 않고 멈춘다. 미리 할 것은 `backend/.venv` · `npm install` · playwright-core(위 스모크와 같음) · Chrome · Node 22.13 이상(`node:sqlite`).
- **번역은 예시다** — AI는 이 스크립트 안의 작은 서버가 문장째 돌려준다(`TRANSLATIONS`). 이야기의 글을 바꾸면 그 표에도 — 없는 문장이 있으면 그 문장을 말하며 멈춘다.
- 낼 것은 `.dev/tour/`(git이 무시): `page/img/<이름>.webp` 화면 전체 · `<이름>.part.webp` 크게 볼 부분 · `page/shots.js` 크기와 번호 자리(CSS 화소) · `raw/` 원본. 지어 둔 `page/index.html`이 있으면 그 안의 `<script id="shots">`도 새것으로 바꾼다. 멈추면 그때의 화면이 `raw/FAIL-<장면>-<사람>.png`에 남는다.
- 사용량과 백업은 하루에 생기지 않아 관리 장면이 DB와 백업 폴더에 직접 심는다(`seedUsage` · `seedBackups`). 번역 점검의 진행은 가짜 답을 잠깐 붙들고 찍는다(`holdChecksAfter`).
- 장면이 끝날 때마다 DB를 `TOUR_WORK`에 남겨 `FROM`이 거기서 잇는다(기본은 매번 새 임시 폴더). 장면: `home` · `start` · `compare` · `write` · `flow` · `links` · `langs` · `ai` · `review` · `freeze` · `publish` · `admin`. `KEEP=1`이면 끝나도 서버를 켜 둔다, `HEADED=1`이면 창이 보인다.
