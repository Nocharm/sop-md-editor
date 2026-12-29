# docs

| 폴더 | 무엇 |
|---|---|
| `specs/` | 설계 — [`2026-12-21-sop-md-editor-design.md`](specs/2026-12-21-sop-md-editor-design.md) (승인 2026-12-21, U1~U16) |
| `plans/` | 구현 계획 — 새 단계를 시작하면 하나씩, 끝나면 결정을 설계로 옮기고 지운다. 지금은 없다 |
| `architecture/` | 두 쪽이 함께 보는 API 계약 — 검토 [`review-api.md`](architecture/review-api.md) · 흐름도 [`flowchart-api.md`](architecture/flowchart-api.md) · Word 들여오기 [`word-import-api.md`](architecture/word-import-api.md) · AI [`ai-api.md`](architecture/ai-api.md) · 점검 보고서와 한 문단 보기 [`report-api.md`](architecture/report-api.md) · EQUIS 조회 [`equis-api.md`](architecture/equis-api.md) · 표의 폭 [`table-api.md`](architecture/table-api.md) · 미리보기의 글자 자리 [`preview-api.md`](architecture/preview-api.md) · 나와 설정 [`me-api.md`](architecture/me-api.md) · 사용량 [`usage-api.md`](architecture/usage-api.md) · 관리 첫 화면 [`admin-overview-api.md`](architecture/admin-overview-api.md) · 연습 문서 [`practice-api.md`](architecture/practice-api.md) · 버전 기록 [`versions-api.md`](architecture/versions-api.md) |
| `deploy/` | 서버 배포 — 첫 배포 차례 [`first-deploy.html`](deploy/first-deploy.html) · 칸마다의 설명 [`setup-once.md`](deploy/setup-once.md) · 백업 [`backup.md`](deploy/backup.md) |
| `qa/` | 검증 · 미룬 것 |

생길 폴더: `lessons/`(시행착오).

## 문서 정리 정책

- 새 문서는 위 폴더 하나에 넣고 이 표나 아래 목록에 한 줄.
- 설계 문서는 코드 · 계획이 `§X` · `U번호`로 참조하니 옮기거나 이름을 바꾸지 않는다. 결정이 바뀌면 그 행을 날짜와 함께 고친다(지우지 않는다).
- 단계가 끝나면 그 계획에서 남길 결정을 설계 문서로 옮기고 계획 파일은 지운다(git 기록에 남는다).

## 목록

- [specs/2026-12-21-sop-md-editor-design.md](specs/2026-12-21-sop-md-editor-design.md) — 설계(목적 · 결정 · 방언 · 화면 · 두 언어 · 검토 · PDF · 차례 · 1단계 결정 D1~D22 · 2단계 결정 D23~D30 · 3단계 결정 D31~D41 · 4단계 결정 D42~D51 · 5단계 결정 D52~D70과 짝의 한계 · 6단계 결정 D71~D85)
- [specs/2026-12-22-desktop-app-design.md](specs/2026-12-22-desktop-app-design.md) — 윈도우 앱(B안 — 회사 서버를 여는 설치형 exe, 로그인 한 번) 설계, 결정 W1~W13 · 계획에서 옮긴 것 §9
- [specs/2026-12-22-pilot-prep-design.md](specs/2026-12-22-pilot-prep-design.md) — 시범 준비 1(HR 동기화 · 일간 백업) 설계, 결정 S1~S12 (2026-12-22 구현 끝)
- [architecture/review-api.md](architecture/review-api.md) — 검토(3단계) API 계약: 차수 · 의견 · 닻의 꼴, 길, 거절 코드
- [architecture/ai-api.md](architecture/ai-api.md) — AI(6단계) API 계약: 초안 표지 · 초안 만들기와 확인 · 번역 확인 · 까닭 코드
- [architecture/report-api.md](architecture/report-api.md) — 점검 보고서(설계 §15 S16) · 한 문단 보기(S17) API 계약: 장마다의 수 · 종류마다의 묶음, 글 조각 · 견준 것 · 조각 고치기와 거절 까닭
- [architecture/equis-api.md](architecture/equis-api.md) — EQUIS 조회(설계 §15 S5) API 계약: 문서 번호로 읽은 버전 · 상태 · 날짜, 이 판이 어느 버전인가, 지금 조회 · 관리자 시험
- [architecture/table-api.md](architecture/table-api.md) — 표(설계 §15 S28) API 계약: 격자로 읽기 · 쓰기, 열의 폭과 구분 줄 고쳐 쓰기
- [architecture/preview-api.md](architecture/preview-api.md) — 미리보기 답의 글자 자리(설계 §15 S38): 보이는 글자 ↔ 원문의 글자
- [architecture/me-api.md](architecture/me-api.md) — 로그인한 사람과 설정(설계 §15 S30) API 계약: `/api/me`가 싣는 것, 설정의 칸 · 기본값 · 바꾸는 길, 메일을 껐다 켤 때
- [architecture/usage-api.md](architecture/usage-api.md) — 사용량(설계 §15 S29) API 계약: 무엇을 세는지, 기간마다의 수 · 사람 · 기능
- [architecture/admin-overview-api.md](architecture/admin-overview-api.md) — 관리 첫 화면(설계 §15 S33) API 계약: 칸마다의 수와 확인할 것
- [architecture/practice-api.md](architecture/practice-api.md) — 튜토리얼의 연습 문서(설계 §15 S36) API 계약: 시작과 처음부터 다시, 어디에서 빠지는지
- [architecture/versions-api.md](architecture/versions-api.md) — 관리 화면의 버전 기록(설계 §15 S41) API 계약: 버전마다 바뀐 것과 이 서버에 올라온 때
- [architecture/word-import-api.md](architecture/word-import-api.md) — Word 들여오기(5단계) API 계약: 미리보기 · 배치 · 아이콘 · 만들기 · 원래 Word · 확정
- [architecture/flowchart-api.md](architecture/flowchart-api.md) — 흐름도(4단계) API 계약: 그래프 · 그림 값, parse · draw · format
- [specs/2026-12-21-visual-redesign-design.md](specs/2026-12-21-visual-redesign-design.md) — 화면 모양 개편 설계(배치 C · 모노 아연 · 사람마다 포인트 색 · 흑백 미리보기 · PDF 글꼴 Pretendard, V1~V10)
- [qa/2026-12-21-phase1-deferred.md](qa/2026-12-21-phase1-deferred.md) — 1단계에서 미룬 작은 것(작업별 Minor · 최종 검토 판정)
- [deploy/backup.md](deploy/backup.md) — 일간 DB 백업(06:00 KST · 14일 · 배포 직전 덤프 · `SMDE_PRE_DEPLOY_DUMP`) · 복구 런북 · 오프서버 사본은 운영자 몫
- [deploy/first-deploy.html](deploy/first-deploy.html) — 첫 배포 한 장(서버 · Keycloak · `.env` · GitLab 설정 · 러너 등록 · 푸시 · ▶ · 확인, 환경변수 전체, 막혔을 때). 브라우저로 연다
- [deploy/setup-once.md](deploy/setup-once.md) — 서버 첫 배포 준비(`.env` 칸 · Keycloak 클라이언트 · GitLab 러너 · 첫 배포 확인)
