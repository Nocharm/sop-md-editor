# 표 API 계약

표의 열 폭(설계 §6.2 · §15 S28)과 표 격자 창(`frontend/src/components/editor/table-grid-dialog.tsx`)이 쓰는 것. 화면은 `frontend/src/lib/api-preview.ts` · `table-grid-model.ts`(열 경계 끌기는 `components/editor/table-borders.tsx`), backend는 `app/checks/router.py`이고 폭과 격자의 규칙은 순수 모듈 `app/dialect/tables.py` 하나다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 로그인한 누구나, 저장하지 않는다. 줄은 0부터.
- 폭은 모두 서버가 정한다. 화면은 받은 %를 그리고, 끌어 고친 %를 보내 줄표로 받는다 — 줄표를 스스로 세거나 짓지 않는다.

## 꼴

```ts
interface TableWidths {              // 미리보기 답의 tables — 문서 차례, 목록 · 인용 · 상자 안의 표까지
  line: number;                      // 구분 줄(머리 줄 바로 다음)
  shares: number[];                  // 열마다 % — 정수, 합이 100(열이 100을 넘는 표만 모두 1). 미리보기 HTML의 <col style="width:20%">과 PDF의 열이 같은 값이다
  is_auto: boolean;                  // 줄표가 모두 셋이라 내용에 맞춘 것
  min_share: number | null;          // 열 하나를 좁힐 수 있는 끝(%). null이면 그 폭이 다 안 들어갈 만큼 열이 많아 늘 고르게 나눈다 — 끌 수 없다
}

interface TableGrid {
  aligns: ("" | "left" | "center" | "right")[];
  header_rows: number;               // 늘 1 — 머리 없는 표도 빈 머리 줄이 있다
  rows: GridCell[][];
  weights: number[] | null;          // 열마다 폭의 비율 — 적힌 줄표 수가 아니라 같은 폭이 나오는 가장 짧은 줄표 수. null이면 자동
}
interface GridCell {
  text: string;                      // 이스케이프를 푼 글, 줄바꿈은 "\n"
  colspan: number;
  rowspan: number;
  covered: boolean;                  // 다른 칸의 병합에 덮인 칸
}
```

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `POST /api/dialect/tables/parse` | `{markdown}` — 맨 위의 표 하나(앞의 표지 줄은 있어도 된다) | `{grid: TableGrid, issues}` — 병합 표시가 틀린 표는 병합 없이 | 422 `not_a_table`(목록 · 인용 · 상자 안의 표, 들여쓴 표, 표 밖의 글) |
| `POST /api/dialect/tables/format` | `{grids: TableGrid[]}`(50개까지) — `weights`가 빠지면 자동 | `{markdown: string[]}` | 422 `grid_invalid {reason}` — 병합이 직사각형이 아님 · `weights`의 수가 열 수와 다름 · 쓴 글이 원문 한도(50만 자)를 넘음 |
| `POST /api/dialect/tables/delimiter` | `{line, shares: number[] \| null}` — 원문의 구분 줄 하나(목록 · 인용의 줄 머리째)와 열마다 %. null이면 다시 자동 | `{line}` — 줄표만 바뀐 그 줄 | 422 `not_a_table`(구분 줄이 아니거나 열 수가 다름) |

미리보기 답(`POST /api/revisions/{id}/preview` · `GET /api/imports/{id}/preview`)의 `tables`는 `TableWidths[]`다.

## 규칙

- `shares`를 보내면 다시 읽었을 때 바로 그 %가 되는 가장 짧은 줄표가 온다(20 · 45 · 35 → 4 · 9 · 7). 가장 좁은 폭보다 좁은 열은 서버가 올린다.
- 맞춤의 콜론은 세지 않고 그대로 둔다. 빈칸으로 채운 칸은 그 폭을 지켜, 위아래 줄과 세로줄이 맞은 채다.
- 끌어 놓은 폭을 원문에 넣는 것은 그 줄이 그사이 바뀌지 않았을 때만이다(화면 `src/lib/use-table-widths.ts`) — 표의 나머지 줄은 손대지 않으므로 목록 · 인용 · 상자 안의 표에도 된다.
- 격자 창에서 열을 더하거나 지우면 화면이 `weights`를 null로 보낸다(다시 자동). 칸 · 줄을 고치는 것은 폭을 바꾸지 않는다.
- 쓴 표의 줄 맞춤은 빈칸이고, 줄표가 칸 글보다 길면 구분 줄만 길다. 쓸 글자 수는 짓기 전에 센다 — 모든 줄을 가장 긴 칸에 맞춰 채우니 긴 칸 하나와 많은 줄이면 몇백 배가 된다.
