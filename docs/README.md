# docs

| 폴더 | 무엇 |
|---|---|
| `specs/` | 설계 — [`2026-12-21-sop-md-editor-design.md`](specs/2026-12-21-sop-md-editor-design.md) (승인 2026-12-21, U1~U16) |
| `plans/` | 구현 계획 — 설계 §6.13의 단계마다 하나 |
| `deploy/` | 서버 배포 — [`setup-once.md`](deploy/setup-once.md) |
| `qa/` | 검증 · 미룬 것 |

생길 폴더: `lessons/`(시행착오), `architecture/`(API 계약 · 모듈 설명).

## 문서 정리 정책

- 새 문서는 위 폴더 하나에 넣고 이 표나 아래 목록에 한 줄.
- 설계 문서는 코드 · 계획이 `§X` · `U번호`로 참조하니 옮기거나 이름을 바꾸지 않는다. 결정이 바뀌면 그 행을 날짜와 함께 고친다(지우지 않는다).
- 단계가 끝나면 그 계획에서 남길 결정을 설계 문서로 옮기고 계획 파일은 지운다(git 기록에 남는다).

## 목록

- [specs/2026-12-21-sop-md-editor-design.md](specs/2026-12-21-sop-md-editor-design.md) — 설계(목적 · 결정 · 방언 · 화면 · 두 언어 · 검토 · PDF · 차례 · 1단계 결정 D1~D22)
- [specs/2026-12-22-desktop-app-design.md](specs/2026-12-22-desktop-app-design.md) — 윈도우 앱(B안 — 회사 서버를 여는 설치형 exe, 로그인 한 번) 설계, 결정 W1~W13
- [specs/2026-12-21-visual-redesign-design.md](specs/2026-12-21-visual-redesign-design.md) — 화면 모양 개편 설계(배치 C · 모노 아연 · 사람마다 포인트 색 · 흑백 미리보기 · PDF 글꼴 Pretendard, V1~V10)
- [plans/2026-12-22-desktop-app.md](plans/2026-12-22-desktop-app.md) — 윈도우 앱(B안) 구현 계획 DT1~DT4
- [plans/2026-12-22-phase2-two-languages.md](plans/2026-12-22-phase2-two-languages.md) — 2단계(두 언어) 구현 계획 T1~T8 · 결정 D23~D30
- [qa/2026-12-21-phase1-deferred.md](qa/2026-12-21-phase1-deferred.md) — 1단계에서 미룬 작은 것(작업별 Minor · 최종 검토 판정)
- [deploy/setup-once.md](deploy/setup-once.md) — 서버 첫 배포 준비(`.env` 칸 · Keycloak 클라이언트 · GitLab 러너 · 첫 배포 확인)
