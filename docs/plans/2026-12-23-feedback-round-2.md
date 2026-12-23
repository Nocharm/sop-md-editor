# 화면 피드백 둘째 묶음 (2026-12-23)

결정은 설계 [§15](../specs/2026-12-21-sop-md-editor-design.md) S7~S19. 스텝 하나가 브랜치 하나이고, 끝나면 이 파일을 지운다.

| 스텝 | 브랜치 | 하는 일 | 기대는 것 |
|---|---|---|---|
| 1 | `feat/template-guide` | 템플릿의 장마다 "무엇을 쓰는지" 안내 글(`sections.items[].guide`) | - |
| 2 | `feat/auto-numbers` | 번호를 서버가 센다 · 들여쓰기 · PDF · Word 가져오기 · 검사(S9 · S10 · S12) | 1 |
| 3 | `feat/original-print` | 원본 출력물 PDF 올리기 · 보기 · 문단 짚기, Word 보기를 쪽 꼴로(S14) | - |
| 4 | `feat/select-and-home` | 고르는 칸 부품 · 아이콘 · 문서 목록(S7 · S8 일부) | EQUIS 조회 |
| 5 | `feat/new-document-page` | 새 문서 화면(S8) | 1 · 4 |
| 6 | `feat/markdown-look` | 편집기의 번호 · 들여쓰기 · 제목 크기 · 표지 숨김(S11) | 2 |
| 7 | `feat/document-links` | 문서 안 링크 — 방언 · 미리보기 · PDF · Word · 흐름도(S13) | 2 |
| 8 | `feat/flow-canvas` | 흐름도 창(S15), 상자 링크 | 7 |
| 9 | `feat/pair-report` | 점검 보고서와 AI 도움(S16) | 2 |
| 10 | `feat/draft-focus` | AI 초안 한 문단씩(S17) | 9 |
| 11 | `feat/publish-steps` | 확정에서 발행까지(S18) | 4 · EQUIS 조회 |
| 12 | `feat/admin-overview` | 관리 첫 화면 · 템플릿 양식 · 가져오기 · 내보내기 · 미리보기(S19) | 1 · 2 |
| 13 | `chore/tour-again` | 흐름 찍기 · 스모크를 새 화면에 맞추고 사용 흐름 페이지를 새로 | 모두 |
