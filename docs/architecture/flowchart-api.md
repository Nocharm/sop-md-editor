# 흐름도 API 계약 (4단계)

흐름도 그리기 창(`frontend/src/lib/api-flowchart.ts`)과 backend(`app/checks/` · 순수 모듈 `app/dialect/flowchart/`)가 함께 보는 계약. 결정은 설계 §12의 D42~D51. 배치 · 선 · 크기 · Mermaid 글은 모두 서버가 정하고 화면은 받은 값을 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 로그인한 누구나, 저장하지 않는다(표 격자 API와 같게). 계산은 스레드에서.
- 길이의 단위는 pt(인쇄와 같은 값 — 화면은 그대로 CSS px로 써도 비율이 같다), 줄은 0부터.
- 칸(`row` · `col`)은 1부터, 위에서 · 왼쪽에서. LR이어도 행은 위에서 센다.

## 꼴

```ts
type FlowKind = "process" | "decision" | "terminal";   // 처리 · 판단 · 시작/끝
type FlowDirection = "TD" | "LR";

interface FlowBox {
  id: string;                    // 영문 · 숫자 · _ · 사이의 -. 새 상자는 n1, n2 …(가장 큰 번호 + 1)
  kind: FlowKind;
  text: string;                  // 이스케이프를 푼 글, 줄바꿈은 "\n"
  row: number | null;            // null = 자리를 적지 않음(자동 배치)
  col: number | null;
  link: string | null;           // 누르면 갈 블록의 표지(b-xxxx) — 원문에는 click n4 href "#b-xxxx" 줄(S13). 보낼 때 빠지면 null로 읽는다
}
interface FlowArrow { source: string; target: string; text: string }

interface FlowGraph {
  direction: FlowDirection;
  boxes: FlowBox[];              // 적힌 차례 — 자리 없는 상자를 놓는 차례이기도 하다
  arrows: FlowArrow[];
  comments: string[];            // 자리 줄이 아닌 %% 줄 — 그대로 돌려보낸다
}

interface FlowLine { v: string; x: number; y: number }   // y = 글자 밑줄(baseline), x = 상자 글은 가운데 · 화살표 글은 왼쪽 끝
interface FlowDrawnBox {
  id: string; kind: FlowKind;
  row: number; col: number;      // 실제로 놓인 칸(자동 배치 포함)
  x: number; y: number; w: number; h: number;
  lines: FlowLine[];
  link: string | null;           // 위의 link 그대로
  mark: [number, number][][];    // 링크가 있다는 표시 — 오른쪽 위의 작은 화살표를 이루는 꺾은선들, 링크가 없으면 []
}
interface FlowDrawnArrow {       // graph.arrows와 같은 차례
  points: [number, number][];    // 꺾은선
  head: [number, number][];      // 화살촉 세모
  label: { x: number; y: number; w: number; h: number; lines: FlowLine[] } | null;
}
interface FlowDrawing {
  w: number; h: number;          // 그림 전체
  size: number;                  // 글자 크기
  boxes: FlowDrawnBox[];
  arrows: FlowDrawnArrow[];
  rows: [number, number][];      // 행마다 처음과 끝(y) — 끌어 놓은 자리 → 칸
  cols: [number, number][];      // 열마다 처음과 끝(x)
}
```

`issues`는 미리보기 검사와 같은 꼴(`Issue` — 문구 `check.<code>`), 줄은 보낸 `markdown` 기준. `flowchart_branch` · `flowchart_unlinked` · `flowchart_box_empty`는 `args.id`에 그 상자(여럿이면 첫 상자)를 싣는다 — 그리기 창이 그리로 데려간다.

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `POST /api/dialect/flowcharts/parse` | `{markdown}` — 흐름도 블록 줄 그대로(앞의 표지 줄은 있어도 된다, 목록 · 인용 머리째) | `{graph: FlowGraph, drawing: FlowDrawing \| null, issues}` — 하나도 못 읽으면 빈 그래프 + `drawing: null` + 이슈 | 422 `not_a_flowchart` |
| `POST /api/dialect/flowcharts/draw` | `{graph}` | `{drawing: FlowDrawing \| null, issues}`(상자가 없거나 한도를 넘으면 null) | 422 `flowchart_invalid {reason}` |
| `POST /api/dialect/flowcharts/format` | `{graph, markdown: string \| null}` — 고치던 블록 줄, 새것이면 null | `{markdown}` — 여닫는 울타리 줄 · 표지 줄은 그대로, 안쪽 줄만 새로(줄 머리도 그대로). 새것이면 울타리째 | 위 둘 |

`flowchart_invalid`의 `reason`: `bad_id` · `duplicate_id` · `unknown_box`(없는 상자로 가는 화살표) · `bad_cell`(1~99 밖 · 한쪽만 null) · `bad_link`(블록 표지가 아님 — 문서 밖 주소는 달 수 없다) · `too_big`(한도 — 상자 60 · 화살표 120 · 글 500자 · 주석 50줄) · `bad_comment`(주석이 `%%`로 시작하는 한 줄이 아님 — 줄바꿈 · `%%{` · 자리 줄 꼴 · 글 없는 `%%`). 같은 칸을 둘이 쓰면 거절하지 않고 먼저 적힌 것이 지킨다(나머지는 자리 없는 상자로).

## 판 비교의 흐름도 표시 (F7)

`GET /api/compare`의 블록(`BlockDiffOut`)에 칸 셋이 더해졌다 — 둘 다 그릴 수 있는 흐름도 블록이 바뀐 짝에서만 값이 있다.

| 칸 | 꼴 | 뜻 |
|---|---|---|
| `layout_only` | bool | 상자 · 화살표 · 글은 같고 자리(칸) · 방향만 바뀜 — 화면이 "배치만 바뀜" 한 줄을 보인다(상자는 id로, 화살표는 나간 · 들어간 · 몇째 열쇠로 묶어 자리와 그림 크기를 견주므로 적은 차례만 바뀐 것은 아니다). 읽지 못한 줄이 있는 흐름도 · 그림이 같은(주석만 바뀐) 짝은 false. 그 밖에도 늘 false |
| `old_marks` · `new_marks` | `{kind: added \| removed \| changed, part: box \| arrow, text, box_kind: process \| decision \| terminal \| null}[] \| null` | 그 쪽 그림(`old_html` · `new_html`)에 표시한 상자 · 화살표를 말로. 옛 그림에는 지운 것(removed), 새 그림에는 더한 것(added), 글 · 종류가 바뀐 것은 둘 다(changed). 상자의 링크가 바뀐 것도 changed다. 상자 `text`는 이름(글의 첫 줄 30자, 없으면 id)이고 `box_kind`는 그 쪽 상자의 종류(종류만 바뀐 상자는 글이 같아 이것으로 갈린다). 화살표 `text`는 "나간 상자 → 들어간 상자: 글"(상자 이름 · 글 모두 30자까지 — 큰 흐름도에서 응답이 부풀지 않게), `box_kind`는 null. 상대 쪽에만 표시가 있으면 이 쪽은 `[]`(바뀐 것이 없다). 흐름도 짝이 아니거나 한쪽만 그릴 수 있으면 null |

- 그림의 표시는 SVG 클래스 `md-flow-added` · `md-flow-removed` · `md-flow-changed` — 상자는 `<g class="md-flow-box …">`, 화살표는 선 · 화살촉 · 글 상자 셋 모두. 색과 선 모양은 비교 화면 CSS(`frontend/src/app/compare.css`)가 정한다 — `preview.css`와 PDF 그림에는 표시가 없다.
- 상자는 id로, 화살표는 (나간 상자, 들어간 상자, 같은 둘 사이의 몇째)로 짝짓는다(`diff_flowchart`). 화살표 방향이 뒤집히면 옛 그림에 지움, 새 그림에 더함. 한쪽만 그릴 수 있거나 둘 다 못 그리면 지금처럼 글 비교만(`layout_only` false · marks null).

## 규칙

- **상자의 링크**(S13)는 같은 문서의 블록으로만 간다. 서버 그림(SVG)의 상자는 `<g class="md-flow-box" data-box-id="n4" data-ref="b-xxxx">`이고 표시는 그 안의 `md-flow-link` — 화면은 이것을 눌러 그 블록으로 간다(의견을 남길 수 있는 동안에는 누름이 고르기라, 고른 뒤 뜨는 도구에서 간다 — D51. PDF는 상자 자리에 눌리는 칸을 얹는다). `parse`는 블록 하나만 받아 그 표지가 문서에 있는지 모른다 — 없는 곳을 가리킨 상자는 미리보기 검사의 `link_target_missing`(args `label` · `box` = 상자의 글, `id` = 그 상자)이 막는다. 두 언어의 링크가 다르면 빠진 쪽에 `pair_flowchart_links`.
- 한 상자라도 칸이 있으면 쓸 때 `%% grid` 줄에 칸이 있는 상자를 적는다. 그리기 창은 하나를 옮기면 그려진 그림의 칸을 모든 상자에 적어 보낸다. 모두 null이면 자리 줄 없이(자동 배치).
- 읽힌 그래프는 늘 `draw` · `format`을 지난다(읽을 때 주석은 500자 · 50줄 안으로, 자리 줄은 1~99 · 겹치지 않게 맞추고 버린 것은 `flowchart_syntax`로 알린다). **parse가 `flowchart_too_big` 이슈를 주면 그 그래프(빈 그래프일 수 있다)를 창에 적용하지 말고 원문을 그대로 둔다** — 상자 · 화살표 수 · 글자 수 · 쓴 글이 2만 자 · 그림이 너무 커서 그리지 못하는 경우(길 찾기 예산)가 모두 이 이슈다. `draw`가 같은 까닭으로 못 그리면 422 `flowchart_invalid {reason: too_big}`.
- 들여쓴 흐름도(목록 단계 아래 — `10.` 아래 · 두 겹 목록처럼 네 칸 이상이어도)는 도입 줄 없이 보내도 된다 — 여는 줄 앞 빈칸의 폭만큼 모든 줄에서 떼고 읽는다(탭은 다음 4의 배수 칸까지로 센다). `format`은 안쪽 줄만 여는 줄의 들여쓰기로 새로 쓰고 나머지 줄은 보낸 글자 그대로 둔다.
- `format(parse(x).graph, x)`는 같은 그래프다. 부분 집합 밖의 줄(`flowchart_syntax`)은 그래프에 없으니 적용하면 사라진다 — 창이 먼저 알린다.
