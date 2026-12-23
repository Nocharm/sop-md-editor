# TypeScript · React

- named export만(Next가 요구하는 페이지 · 레이아웃 제외), 파일 이름은 kebab-case. 객체 꼴은 `interface`.
- `any` · `@ts-ignore`로 타입 오류를 덮지 않는다 — 모르는 값은 `unknown`으로 받아 좁힌다.
- 이벤트는 부르는 쪽 `handle…`, prop은 `on…`.
- 이펙트 안에서 최신 값을 읽을 때는 ref 미러가 아니라 `useEffectEvent`(sop-archivist `docs/lessons/react-ts-patterns.md` §7). `<Activity mode="hidden">`은 숨은 동안 이펙트를 멈춘다 — 쓰기 전에 §8의 함정 셋을 본다.
