# Documentation Rules

- 루트 `README.md`는 지금 프로젝트를 설명한다(무엇 · 누가 · 설치 · 주요 명령 · 폴더). 커밋 때는 그 커밋이 어긋나게 만든 절만 고친다.
- **로컬 명령은 bash와 PowerShell을 늘 병기**한다 — 회사 로컬 검증 PC가 Windows다. 서버(리눅스) 전용 절차는 bash만.
- 설계 `docs/specs/2026-12-21-sop-md-editor-design.md`는 코드 · 계획이 `§X` · `U번호`로 참조하니 **옮기거나 이름을 바꾸지 않는다**. 결정이 바뀌면 그 행을 날짜와 함께 고친다.
- 소스 주석이 문서 경로를 참조하면(`// 설계: docs/…`) 그 문서를 옮기거나 지울 때 `git grep`으로 참조도 함께 고친다.
- 새 문서는 `docs/`의 카테고리 폴더에 넣고 `docs/README.md`에 한 줄. 끝난 계획 정리는 `docs/README.md` "문서 정리 정책".
