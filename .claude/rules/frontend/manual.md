---
paths:
  - "frontend/public/manual/**"
  - "frontend/src/app/manual/**"
  - "frontend/src/components/manual/**"
  - "frontend/src/lib/manual*"
---

# 매뉴얼 (`/manual`, 설계 §15 S35)

경로는 `frontend/` 기준.

- 글은 `public/manual/user-manual.md` 한 벌, 한국어만이다. `#`은 차례의 묶음, `## 제목 {#자리}`가 절 하나, 그 안의 작은 제목은 `###`. 쓸 수 있는 꼴은 문단 · 목록 · 표 · 그림 · 알림(`> `) · 굵게 · 절로 가는 링크(`[글](#자리)`)뿐이고 한 덩이는 한 줄에 쓴다 — 읽는 곳은 `lib/manual.ts` `parseBlocks`, 그리는 곳은 `components/manual/manual-text.tsx`. HTML을 거치지 않는다.
- **굵은 글씨는 화면의 라벨이다** — 한국어 화면 문구 그대로만. `manual-content.test.ts`가 문구와 대조하니 라벨을 바꾸면 여기서 걸린다. 동작이 바뀐 것은 시험이 모른다 — 화면 · 동작을 바꾼 커밋에서 그 절을 다시 읽는다. 변수({n})가 든 문구는 굵게 쓰지 않고 풀어 쓴다.
- 글의 꼴: 첫 줄에 무엇을 하는지, 그다음 번호 줄로 할 일, 막혔을 때는 표. 문장은 짧은 "합니다"체(화면 글의 명사형 S34와 다르다). "AI" · "초안" · 긴 대시는 여기서도 쓰지 않는다.
- 그림은 `![이름](img/<장면>.webp)` 한 줄 — `MANUAL=1 node frontend/scripts/pw-tour.mjs`가 흐름 찍기에서 크게 볼 부분만 `public/manual/img/`로 옮기고 쓰지 않는 것은 지운다(`scripts/README.md`). 손으로 넣지 않는다. 화면이 바뀔 때마다가 아니라 배포할 묶음을 마칠 때 한 번 다시 찍는다. 없는 그림 · 남은 그림은 시험이 잡는다. 저장소에 드는 것이라 합성 자료의 화면만.
- 왼쪽 막대의 물음표 메뉴에서 **매뉴얼**이 그 화면을 설명하는 절로 연다 — `lib/manual.ts` `SCREEN_SECTIONS`. 화면을 더하면 줄도. 새 탭으로 여는데, 윈도우 앱은 창이 하나라 그 창에서 연다(`use-is-desktop.ts`). Keycloak 로그인은 탭마다라 새 탭은 로그인 화면을 한 번 거치고 `next`가 #자리까지 들고 돌아온다.
- 관리 절(`admin`)은 관리자의 차례에만 있다. 가리는 것일 뿐 비밀은 아니다 — 이 파일은 로그인 없이도 받을 수 있으니 서버 주소 · 사람 이름을 적지 않는다.
