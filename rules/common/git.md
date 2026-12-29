# Git Conventions

```
type(scope): English summary — 한국어 요약

# Types: feat, fix, docs, refactor, test, chore, perf
# Scope: optional, module or feature name
```

- 커밋 메시지는 **왜**를 적는다. 한 커밋에 한 가지. `git add <파일>`로 골라 담는다(`.` · `-A` 말고).
- 올린 커밋을 요청 없이 amend하지 않고, main에 강제 푸시하지 않는다.
- 커밋 · PR 글 끝에 Claude 서명 줄(Co-Authored-By · Generated with)을 붙이지 않는다.
- **원격 `origin`은 GitHub 공개 저장소다(`Nocharm/sop-md-editor`, 2026-12-27).** 누구나 이력까지 볼 수 있으니 실서버 IP · 사내 호스트명 · 시크릿 · 실문서는 커밋 자체를 하지 않는다(나중에 지워도 이력에 남는다). 푸시는 사용자가 말할 때만. 사내 GitLab(`gitlab`) push와 파이프라인 배포는 사용자가 PC에서 한다.

## 브랜치

- 지금은 `main`이 기준이다. 일은 브랜치 하나(한 문장으로 말할 수 있는 일 — 루트 CLAUDE.md "일 크기에 맞는 절차")에서 하고 `main`에 합친다.
- 개발 · 운영 배포 스택이 생기면 sop-archivist처럼 `dev`(개발 스택) · `main`(운영)으로 나누고 이 절을 고친다.

## 커밋 직전 (같은 커밋에 담는다)

1. **`PROGRESS.md`** — 무엇을 · 왜 바꿨는지 커밋당 1–3줄, 맥락 · 결정 위주(WHAT은 커밋 메시지). 같은 작업의 중간 단계 · 되돌린 시도는 요약으로 합친다.
2. **README** — 이번 커밋이 README가 설명하는 것(명령 · 구조 · 설정 · 사용법)을 바꿨을 때만 그 절을 고친다.
3. **진행 중인 계획**(`docs/plans/`)의 체크박스가 있으면 같은 커밋에서.

브랜치를 `main`에 합칠 때는 그 브랜치의 `PROGRESS.md` 항목을 목적 · 결과 · 주요 결정만 남긴 요약 하나로 합친다.

## 서비스 버전

- 단일 소스는 `frontend/package.json` `version` — `frontend/`에서 `npm version <x.y.z> --no-git-tag-version`. `0.x`로 시작하고 한 부서 시범 배포 때 `1.0.0`.
- **앱 동작이 바뀌는 푸시 한 번에 번호 하나** — 운영에 올린 뒤 첫 푸시는 MINOR, 그다음은 PATCH. 문서 · 시험만의 푸시는 그대로. 같은 커밋에서 `backend/CHANGELOG.md` 맨 위에 그 버전의 절을 쓴다(꼴은 그 파일 머리, 관리 화면이 그대로 보인다 — 설계 §15 S41). `backend/tests/test_versions.py`가 번호와 꼴을 대조한다. 서버에 올라온 날은 적지 않는다 — 서버가 남긴다.
