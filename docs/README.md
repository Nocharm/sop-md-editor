# docs

| 폴더 | 무엇 |
|---|---|
| `specs/` | 설계 — [`2026-12-21-sop-md-editor-design.md`](specs/2026-12-21-sop-md-editor-design.md) (승인 2026-12-21, U1~U16) |
| `plans/` | 구현 계획 — 설계 §6.13의 단계마다 하나(지금: 4단계 흐름도 · 5단계 Word 들여오기 · 6단계 AI) |
| `architecture/` | 두 쪽이 함께 보는 API 계약 — 검토 [`review-api.md`](architecture/review-api.md) · 흐름도 [`flowchart-api.md`](architecture/flowchart-api.md) · Word 들여오기 [`word-import-api.md`](architecture/word-import-api.md) · AI [`ai-api.md`](architecture/ai-api.md) |
| `deploy/` | 서버 배포 — [`setup-once.md`](deploy/setup-once.md) · 백업 [`backup.md`](deploy/backup.md) |
| `qa/` | 검증 · 미룬 것 |

생길 폴더: `lessons/`(시행착오).

## 문서 정리 정책

- 새 문서는 위 폴더 하나에 넣고 이 표나 아래 목록에 한 줄.
- 설계 문서는 코드 · 계획이 `§X` · `U번호`로 참조하니 옮기거나 이름을 바꾸지 않는다. 결정이 바뀌면 그 행을 날짜와 함께 고친다(지우지 않는다).
- 단계가 끝나면 그 계획에서 남길 결정을 설계 문서로 옮기고 계획 파일은 지운다(git 기록에 남는다).

## 목록

- [specs/2026-12-21-sop-md-editor-design.md](specs/2026-12-21-sop-md-editor-design.md) — 설계(목적 · 결정 · 방언 · 화면 · 두 언어 · 검토 · PDF · 차례 · 1단계 결정 D1~D22 · 2단계 결정 D23~D30 · 3단계 결정 D31~D41)
- [specs/2026-12-22-desktop-app-design.md](specs/2026-12-22-desktop-app-design.md) — 윈도우 앱(B안 — 회사 서버를 여는 설치형 exe, 로그인 한 번) 설계, 결정 W1~W13 · 계획에서 옮긴 것 §9
- [specs/2026-12-22-pilot-prep-design.md](specs/2026-12-22-pilot-prep-design.md) — 시범 준비 1(HR 동기화 · 일간 백업) 설계, 결정 S1~S12 (2026-12-22 구현 끝)
- [architecture/review-api.md](architecture/review-api.md) — 검토(3단계) API 계약: 차수 · 의견 · 닻의 꼴, 길, 거절 코드
- [architecture/ai-api.md](architecture/ai-api.md) — AI(6단계) API 계약: 초안 표지 · 초안 만들기와 확인 · 번역 확인 · 까닭 코드
- [architecture/word-import-api.md](architecture/word-import-api.md) — Word 들여오기(5단계) API 계약: 미리보기 · 배치 · 아이콘 · 만들기 · 원래 Word · 확정
- [architecture/flowchart-api.md](architecture/flowchart-api.md) — 흐름도(4단계) API 계약: 그래프 · 그림 값, parse · draw · format
- [plans/2026-12-22-phase6-ai.md](plans/2026-12-22-phase6-ai.md) — 6단계 AI 번역 확인 · 초안 계획(결정 D71~D85 추천 · 스텝 A0~A8)
- [plans/2026-12-22-phase5-word-import.md](plans/2026-12-22-phase5-word-import.md) — 5단계 Word 들여오기 계획(결정 D52~D70 추천 · 스텝 W0~W9)
- [plans/2026-12-22-phase4-flowchart.md](plans/2026-12-22-phase4-flowchart.md) — 4단계 흐름도 계획(결정 D42~D51 추천 · 스텝 F0~F9 · 스모크 18~22)
- [specs/2026-12-21-visual-redesign-design.md](specs/2026-12-21-visual-redesign-design.md) — 화면 모양 개편 설계(배치 C · 모노 아연 · 사람마다 포인트 색 · 흑백 미리보기 · PDF 글꼴 Pretendard, V1~V10)
- [qa/2026-12-21-phase1-deferred.md](qa/2026-12-21-phase1-deferred.md) — 1단계에서 미룬 작은 것(작업별 Minor · 최종 검토 판정)
- [deploy/backup.md](deploy/backup.md) — 일간 DB 백업(06:00 KST · 14일 · 배포 직전 덤프 · `SMDE_PRE_DEPLOY_DUMP`) · 복구 런북 · 오프서버 사본은 운영자 몫
- [deploy/setup-once.md](deploy/setup-once.md) — 서버 첫 배포 준비(`.env` 칸 · Keycloak 클라이언트 · GitLab 러너 · 첫 배포 확인)
