# 4단계 — 흐름도 (계획)

> 2026-12-22 · 설계 [`../specs/2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md) §5.5 · §6.7(흐름도 — U8 · U11) · §6.2(방언) · §6.4(두 언어) · §6.8(PDF) · §9 D5 · D6 · §10 D24를 만든다. 결정 D42~D51은 추천이다 — 답이 없으면 추천대로 간다. 스텝마다 브랜치 하나 → 브랜치 diff 검토 한 번(opus) → main에 `--no-ff` → 브랜치 지우기. 하위 에이전트는 서버 · 브라우저 · docker를 띄우지 않는다(단위 시험 · lint · tsc까지) — 스모크 · 화면 확인은 메인 세션. 3단계가 끝난 main에서 시작한다(3단계 코드에 기대는 것은 F8뿐). DB 리비전 · env · PyPI 의존성은 없다. npm은 `@xyflow/react` 하나.
>
> 시제품: main 작업 폴더의 `.dev/drafts/phase4/`(git 밖) — `flowchart/`(순수 모듈 1,300줄, 저장소 ruff 통과) · `tools/`(SVG 쓰개 · Typst · 검사 스크립트) · `ref/`(Mermaid 공식 문법 사본) · `out/`(그림). F1 · F2가 가져다 옮긴다.

## 1. 목표 · 하지 않는 것 · 실패 조건

**목표**
- 작성자가 흐름도를 끌어 그리거나 키보드만으로 만들고 고친다(U11). 원문은 편집기 없이도 읽히는 `mermaid` 울타리 글이다.
- 미리보기 · PDF · 짝 보기 · 판 비교에 같은 그림이 나오고, 흐름도가 든 판을 얼릴 수 있다.
- 두 언어는 상자 id와 모양이 같고 글만 다르다 — 한쪽 모양을 고치면 다른 쪽 검사가 막고, 고치기 한 번으로 모양을 맞춘다(그 언어 글은 그대로).
- 검토자가 상자 글에 의견 · 고침 제안을 단다. 판 비교는 바뀐 상자 · 화살표를 그림에 표시한다.

**하지 않는 것**: 다른 Mermaid 그림 · 다른 도형 · 점선과 굵은 선 · 색 · subgraph(부서별 레인), 상자 안 굵게 · 링크 · 아이콘, 선을 손으로 꺾기, 긴 흐름도를 여러 쪽에 나눠 찍기, Word 도형 → 흐름도(5단계 — F1의 쓰개를 그대로 쓴다), 상자 글 번역(6단계), mermaid npm.

**실패 조건**: 화면에서 본 그림과 PDF가 다르다 · 글만 고쳤는데(또는 다른 언어에서) 상자 자리가 달라진다 · 사람이 둔 자리가 저장이나 다시 열기에서 사라진다 · 원문이 진짜 Mermaid에서 안 읽히거나 다른 그림이 된다 · 선이 상자를 가로지르거나 "예"와 "아니오"가 어느 선인지 모른다 · 읽지 못한 줄을 조용히 버린다 · 그리기 창에서 그린 것이나 그사이 친 글을 잃는다.

## 2. 알아낸 것 (2026-12-22)

**지금 코드**
- 울타리는 표지를 갖는 블록이고(D1), 나무 노드는 `{"t": "flowchart", line, id, v}` — HTML은 `<pre class="md-flowchart">`, PDF는 "[flowchart — 4단계]" 상자, 검사는 `flowchart_pending`(막음). 짝 검사는 흐름도의 수 · 같은 글을 보지 않는다(`_UNREAD_KINDS`), 판 비교는 원문 낱말 비교 + `<pre>`.
- `tests/dialect/test_parse.py`의 순수 검사는 `app/dialect/*.py`만 본다(하위 폴더는 안 봄 → `rglob`), 허용 목록에 `functools` · `heapq`가 없다. `tests/test_invariants.py`는 `Issue("코드", …)` 첫 인자를 글자 그대로 모은다 — 시제품의 `FlowIssue`는 `Issue`로 바꿔 옮긴다.
- 표 격자 창의 흐름(보인 미리보기의 블록 줄 → 지금 글 범위 → parse → 고침 → format → 그 줄만 바꿈, `EditTracker.mapRange`가 그사이 고침을 잡음)은 그대로 쓸 수 있다.
- 3단계 R1(작업 중)의 블록 글 지도는 "글 덩이마다 원문 자리"(`positions.py` `TracedText`)라 상자 글을 덩이로 더하면 된다. 검토 화면은 DOM `Range`로 고르고 칠한다.

**Mermaid 공식 문서 · 문법** (13.0.0, npm 2026-12-16 · 저장소 `packages/diagram-flowchart/grammar/flowchart.ebnf` · `packages/docs/syntax/flowchart.md` · `grid-layout.md`)
- 주석은 줄 전체가 `%%`로 시작할 때만(`%%{`는 지시문). 문장 뒤 `%%`는 글이다 → 자리는 따로 한 줄에.
- 따옴표 글 안에서는 `"`만 못 쓴다(`#quot;`). 괄호 · `|` · `;` · `-->` · 한글 · `end` 같은 낱말은 그대로 된다. `#이름;` · `#숫자;`는 글자 코드, 빈 따옴표 `""`는 문법 오류, 글자로 적은 `\n`도 줄바꿈으로 읽는다.
- id는 `end` · `style` · `class` 같은 낱말로 시작해 끊기면 못 쓴다(`end-1` ✗, `end1` · `end_1` ✓).
- 13판에 격자 배치(`layout: grid`, `A@{ row: 1, column: 1 }` — 정수 행 · 열, 빈 행 · 열은 접음)가 생겼다. 따로 까는 꾸러미가 있어야 듣고, `@{ }`는 11.3판에 생긴 문법이라 그 앞 판은 그림 전체를 못 읽는다.
- **우리 쓰개가 쓴 글을 공식 문법 파일의 렉서 규칙 107개로 읽혀 봤다**: 까다로운 글(따옴표 · `#3;` · `<b>` · `&lt;` · 괄호 · `-->`) 20,000개 + 무작위 흐름도 300개가 모두 같은 상자 · 모양 · 글 · 화살표로 읽혔다(`tools/check_ebnf.py`).
- npm `mermaid` 13.0.0은 풀면 16.7 MB, 의존 꾸러미 37개. 배치 엔진 `elkjs`는 EPL/GPL · 8.2 MB.

**React Flow** `@xyflow/react` 13.1.0(2026-12-10, MIT, 풀면 1.3 MB + `@xyflow/system` 0.9 MB, React 18 이상, 의존 zustand · classcat · react-compiler-runtime(MIT) · d3-drag/zoom/selection/interpolate(ISC)). 13판은 11-16에 나와 12판 예제와 다르다: `onNodesChange`는 배열이 아니라 `changes.applyTo()`, CSS는 `@layer xyflow`(순서를 `globals.css` 맨 위에 `@layer theme, base, xyflow, components, utilities;`로 적는다), 색 모드는 자동이라 `forceColorMode="light"`. Tab · Enter · 화살표 키 · Delete는 되지만 접근성 문서에 **키보드로 잇기는 없다**. jsdom에서는 상자 크기를 못 재 공식 문서도 Playwright를 권한다.

**글꼴 · PDF · 화면** (저장소 글꼴로 잼)
- Pretendard Regular의 한글은 모두 0.8643 em. 화면 글꼴(`PretendardVariable.woff2`, wght 400)과 PDF 글꼴(OTF)은 글자 14,336개의 폭이 하나도 다르지 않다 → 폭 표 하나로 화면과 PDF를 함께 정할 수 있다.
- Typst에 SVG를 끼우면(`image(bytes(…))`) 글이 저장소 글꼴의 진짜 글로 찍힌다 — 찾기 · 긁기 되고 ≒ ㎎ ①도 나온다(21 KB · 9 ms, 도형을 직접 그리면 20 KB · 8 ms). 목록 · 상자 안 · 쪽 끝 · 쪽보다 큰 그림도 맞다(`out/edge.png`). 제어 글자(U+0001 등)는 XML이 깨져 PDF 전체가 실패하므로 대체 글자로 바꾼다. 줄 끝 빈칸은 그림이 같다(화소까지).
- DOMPurify 3.5.2에 태그 다섯(svg · g · path · rect · text)과 속성 열넷만 더하면 우리 SVG는 그대로 남고 script · foreignObject · image · use · on* 은 사라진다(`tools/try_purify.mjs`). `fill="url(…)"`은 남으므로 값도 본다.

**배치 시제품** (`out/six.png` · `out/two-langs.png` · `out/fold.png`)
- SOP 꼴 여섯(한 줄 여섯 상자 · 두 갈래 합치기 · 되돌아가기 · 판단 셋 · 긴 한글 · 상자 25개): 겹침 · 가로지름 · 글 넘침 0, 5 ms 안.
- 무작위 1,300개(짜임 있는 것 600 · 사람이 흩어 놓은 것 400 · 아무렇게나 이은 것 300)를 실제 글꼴 폭으로 검사: **선이 상자를 가로지른 것 0 · 글이 상자를 넘은 것 0**. 짜임 있는 600개는 다른 화살표와 겹침 0, 화살표 글이 상자나 선에 닿은 것 4. 흩어 놓은 짜임 200개에서 겹친 것 1개.
- 같은 짜임에 글만 바꾼 300쌍의 칸 · 길이 모두 같고, 자동 배치를 자리 줄로 적어도 300개 그림이 그대로다.
- 상자 60 · 화살표 120을 아무렇게나 이어도 0.35초(보통 흐름도는 0.03초 안).

## 3. 결정 (D42~D51, 추천)

| # | 결정 | 까닭 |
|---|---|---|
| D42 | **그림은 서버가 그리고 그리개는 하나다.** 순수 모듈 `app/dialect/flowchart/`가 원문 → 그래프 → 칸 → 길 → 좌표 → SVG 글까지 만들어 나무 노드에 싣는다. 미리보기 HTML은 그 SVG를 그대로 넣고, Typst는 같은 SVG를 `image(bytes(…), format: "svg")`로 끼운다. 색은 `currentColor`, 글꼴 이름은 PDF 것(화면은 CSS가 덮음). mermaid npm · 브라우저가 만든 그림 자산은 없다 | 설계 §6.7의 "미리보기는 mermaid, PDF용은 저장 때 브라우저가"는 두 길이라 D6과 어긋나고 낡은 그림이 생긴다. `lib.typ`에 도형을 따로 그려도 됐지만(시험함) 그리개가 둘이 된다 — SVG 하나면 화면과 PDF가 다를 수 없다 |
| D43 | **부분 집합**(§3.1): 방향 TD · LR, 상자 셋(처리 `["글"]` · 판단 `{"글"}` · 시작/끝 `(["글"])`), 화살표 `-->` · `-->\|"글"\|`. **쓰는 꼴은 하나, 읽는 꼴은 조금 넓다** — `A[글] --> B` · 이어 쓰기 · `&` · `-- 글 -->` · `;` · `graph` · `TB`는 이슈 없이 읽고 적용할 때 쓰는 꼴로 바꾼다. 다른 도형 · 선은 처리 상자 · 보통 화살표로 읽되 막음, 읽지 못한 줄(subgraph · style · click …)은 건너뛰고 막음 | 손으로 쓰거나 AI에게 받은 Mermaid는 거의 이 꼴이다. 읽은 만큼 그려 주면 무엇이 빠졌는지 보인다. 막지 않으면 얼린 PDF에 빠진 채 찍힌다 |
| D44 | **글은 늘 따옴표로, 이스케이프는 Mermaid가 다르게 읽는 자리만**(§3.1 표) — `pH < 7` · `(25℃)` · `A\|B`는 원문에 그대로 보인다 | 공식 문법으로 확인. 모두 바꾸면 원문을 사람이 못 읽는다 |
| D45 | **자리의 단위는 칸(행, 열)이다.** 원문에는 한 줄 `%% grid n1:1,1 n2:2,1 n3:2,2`(1부터, 위 · 왼쪽에서). 줄이 없으면 자동 배치. 있으면 적힌 상자는 그 칸에 그대로 두고, **적히지 않은 상자는 적힌 차례로** 들어오는 화살표의 상자 바로 아래(LR은 오른쪽) → 없으면 나가는 화살표의 상자 바로 위 → 둘 다 없으면 맨 아래 새 행에, 그 칸이 차 있으면 같은 행의 가까운 빈 칸(오른쪽 먼저)에 놓는다. 같은 칸을 둘이 쓰면 먼저 적힌 것이 지키고, 빈 행 · 열은 접는다. 그리기 창에서 하나라도 옮기면 모든 상자의 칸을 적고, `자동 배치` 단추가 그 줄을 지운다 | 화소 자리는 언어마다 글 길이가 달라 겹친다. 칸이면 글이 바뀌어도 자리가 같고 상자가 겹칠 수 없다. Mermaid 13의 격자 배치와 뜻이 같아(정수 행 · 열, 빈 줄 접음) 나중에 옮기기 쉽지만, 지금 `@{ }`로 적으면 11.3 앞 판이 그림 전체를 못 읽는다 |
| D46 | **자동 배치 = 본줄 + 옆 갈래**: 가장 긴 길을 첫 열에 아래로 세우고(LR은 첫 행에 오른쪽으로), 갈래는 판단과 같은 행의 오른쪽 열에서(차 있으면 왼쪽) 시작한다. 화살표는 칸 사이 통로로만 꺾어 가고 통로가 겹치면 차선을 나눈다. 같은 상자로 가는 선은 한 줄로 합류하고, 판단의 답은 빈 꼭짓점이 있는 한 서로 다른 꼭짓점에서 나간다. **글은 보지 않는다** — 상자 차례와 화살표만 | Word SOP 흐름도의 꼴이고 세로로 짧다. 층마다 좌우로 벌리는 배치(dagre · ELK 꼴)는 갈래마다 양옆으로 폭을 쓰고 본줄이 흔들린다. 글 크기를 넣으면 언어마다 달라진다. 알고리즘이 바뀌면 옛 초안 그림이 달라지므로 여섯 장의 칸을 골든 시험으로 못 박는다 |
| D47 | **크기 · 인쇄**: 글 9 pt(본문 10 pt), 상자 폭은 한 그림에서 모두 같게 64~156 pt(글이 세 줄 안에 드는 가장 좁은 폭, 열이 많으면 A4 본문 폭에 맞춤), 줄 나누기는 서버가 끝낸다(띄어쓰기에서, 낱말이 폭보다 길 때만 글자에서). 글 폭은 재지 않고 폭 표로 — ASCII 95자 + 한글 0.865 em + 그 밖은 넉넉하게. 쪽보다 크면 **통째로 줄여 한 쪽에** 찍고, 글이 7 pt보다 작아지면 경고 | 상자 25개 자동 배치는 6.6 pt가 된다. 뒤 절반을 옆 열로 옮기면 9 pt 그대로다(`out/fold.png`) — 나눠 찍기보다 사람이 접는 편이 읽기 좋다 |
| D48 | **검사 · 얼림**(§3.2): `flowchart_pending`을 없앤다. 막음은 읽지 못한 줄 · 상자 없음 · 한도(상자 60 · 화살표 120 · 원문 20,000자) · 글꼴에 없는 글자, 경고는 글 없는 상자 · 이어지지 않은 상자 · 판단 갈래(둘보다 적거나 글이 없음) · 작은 글 | 막음은 인쇄에서 내용이 빠지는 것만. 나머지는 그런 그림이 맞을 때도 있다 |
| D49 | **짝 검사**(§3.2): 상자(id · 종류)나 화살표가 다르면 막음, 방향 · 칸이 다르면 경고 — 셋 모두 **"다른 언어의 모양으로" 고침 하나**(모양은 다른 쪽, 글은 이쪽, 이쪽에 없던 상자만 다른 쪽 글). **흐름도의 숫자도 본다**(상자 · 화살표 글을 모아 `pair_numbers` 경고). 같은 글은 블록 통째가 아니라 **상자마다** 견줘 번역하지 않은 상자를 알린다. 코드 블록은 지금처럼 안 본다 | D24와 같은 결(모양은 막음, 글은 경고). 표처럼 셀 수 있는 글이 됐고 "30분" ↔ "45분"은 흐름도에서도 가장 위험하다. 고침이 다른 언어 글을 들여오므로 상자마다 보지 않으면 조용히 남는다 |
| D50 | **그리기 창**: 큰 창 하나 — 왼쪽 그림(React Flow: 끌기 · 변에서 끌어 잇기 · 고르기 · 확대), 오른쪽 고른 상자 칸(종류 · 글 · 나가는 화살표 목록 · 다음 상자 · 지움). 그림의 자리 · 선은 늘 서버가 준 값을 그린다. 끌어 놓으면 가까운 칸에 붙고, 행 사이에 놓으면 새 행이 끼고, 상자 위에 놓으면 둘이 자리를 바꾼다. **키보드만으로** Tab으로 상자 고르기 · 화살표 키로 한 칸씩 옮기기 · Delete · 오른쪽 칸에서 더하기와 잇기. 창 안 Ctrl/Cmd+Z · Shift+Z. 고친 뒤 닫으면 한 번 묻는다. 여는 길: 넣기 메뉴 `흐름도`(커서가 흐름도 안이면 그것을 고침) · `/flowchart` · 미리보기 흐름도 두 번 누름. **목록 · 인용 · 상자 안 흐름도도 고친다** | 설계 §6.7 · §6.12. 표 창과 같은 흐름이라 원문은 그 줄만 바뀐다. 표와 달리 울타리는 줄 머리만 지키면 안에 든 것도 안전하게 다시 쓸 수 있다(일곱 꼴 시험함) |
| D51 | **검토 · 비교**: 상자 의견은 새 칸 없이 단다 — 흐름도의 블록 글을 "상자 글을 적힌 차례로 한 줄씩, 그 뒤에 화살표 글"로 바꾸면 3단계의 닻(고른 글 + 문맥)과 고침 제안 받기를 그대로 쓴다(더할 것은 글 자리 지도와 상자 글 이스케이프 — F8). 상자를 누르면 그 글 전체가 골라진다. 모양에 대한 의견은 블록 전체 의견으로. **판 비교**는 두 그림에 더함 · 지움 · 바뀜을 테두리로 표시하고 원문 낱말 비교를 함께 둔다. 자리만 바뀌었으면 그렇게 적는다 | 상자 id를 닻에 넣으면 표 · API · 화면이 모두 늘고 고침 제안은 따로 만들어야 한다. 대가: 상자 글이 바뀌면 다른 블록처럼 "낡음"이 된다 |

### 3.1 부분 집합과 이스케이프

쓰는 꼴(상자 줄과 화살표 줄을 갈라 번역자는 상자 줄만 고친다):

````
```mermaid
flowchart TD
    %% grid n1:1,1 n2:2,1 n3:3,1 n4:3,2
    n1(["시작"])
    n2["온도 25℃ (±2℃) 확인"]
    n3{"기준에 적합한가?"}
    n4["격리"]
    n1 --> n2
    n2 --> n3
    n3 -->|"아니오"| n4
```
````

| 글에 든 것 | 원문 | 언제 |
|---|---|---|
| 줄바꿈 | `<br>` | 늘 |
| `"` | `#quot;` | 늘 |
| `#` | `#35;` | `#3;`처럼 코드로 읽힐 때만 |
| `&` | `#amp;` | `&lt;` · `&copy`처럼 글자 참조로 읽힐 때만 |
| `<` | `#lt;` | 뒤가 글자 · `/` · `!` · `?`일 때만 |
| `\` | `#92;` | `\n` · `\N`일 때만 |
| `` ` `` | `#96;` | 맨 앞일 때만(마크다운 글로 읽힌다) |
| `direction TB` | `#100;irection TB` | 방향 낱말이 이어질 때 — 글 속에서도 줄째 방향 지시로 읽힌다 |
| `%%{` | `#37;%{` | 늘 — 설정 지시로 떼어 낸다 |
| `:` | `#58;` | 그 줄에 `style` · `classDef`가 있고 `:` 뒤에 빈칸 없이 위의 코드가 이어질 때만 — 색을 적는 줄로 보고 줄의 마지막 `;`를 뗀다 |
| 빈 글 | `" "` | 늘 |

- 새 상자 id는 `n1`, `n2` …(가장 큰 번호 + 1). 읽는 id는 영문 · 숫자 · `_` · 사이의 `-`, Mermaid 낱말은 거절.
- 자리 줄이 아닌 `%%` 줄은 지우지 않고 머리 아래로 모아 되쓴다.

### 3.2 검사 (문구는 F0에서 en · ko 함께)

| 코드 | 무게 | args | 언제 |
|---|---|---|---|
| `flowchart_syntax` | block | `text` | 부분 집합 밖 — 줄마다 하나, 그 줄을 가리킨다 |
| `flowchart_empty` | block | — | 상자가 하나도 없음(머리를 못 읽음 포함) |
| `flowchart_too_big` | block | `boxes` · `arrows` | 한도를 넘음 — 그리지 않고 원문을 보인다 |
| `flowchart_box_empty` | warn | `count` | 글 없는 상자 |
| `flowchart_unlinked` | warn | `box` | 상자가 둘 이상인데 화살표가 없는 상자 |
| `flowchart_branch` | warn | `box` | 판단에서 나가는 화살표가 둘보다 적거나 글이 없는 갈래 |
| `flowchart_small` | warn | `size` | 인쇄 글이 7 pt보다 작음(`app/pdf/` — 쪽 크기는 인쇄 꼴의 일) |
| `pair_flowchart_boxes` | block | `mine` · `other` | 상자 id나 종류가 다름 — 다른 것만 Mermaid 꼴로 셋까지(`{적합?}`, `[격리]`) |
| `pair_flowchart_arrows` | block | `mine` · `other` | 상자는 같은데 화살표(어디서 → 어디로)가 다름 |
| `pair_flowchart_layout` | warn | — | 짜임은 같은데 방향이나 칸이 다름 |
| `pair_flowchart_text` | warn | `boxes` | 두 언어 글이 같은 상자(글자 둘 이상 낱말이 있을 때) |

기존 `glyph_missing`은 그려지는 글만 본다. 한쪽이라도 못 읽은 흐름도면 짝 검사는 쉰다(`flowchart_syntax`가 이미 막는다).

## 4. 구조

**backend `app/dialect/flowchart/`** (순수 — 시제품을 옮긴다)

| 파일 | 시제품 | 하는 일 |
|---|---|---|
| `types.py` | `flowchart/types.py` 44줄 | `Flowchart` · `Box` · `Arrow`(글의 원문 자리 `span` 포함) |
| `mermaid.py` | `flowchart/mermaid.py` 272줄 | `read_flowchart` · `format_flowchart` · `escape_label` · `trace_label`(푼 글 조각 ↔ 원문 자리) + 울타리 가르기(`tools/try_nested.py` `read_fence_prefix`) |
| `change.py` | `flowchart/change.py` 53줄 | `align_flowchart`(짝 고침) · `diff_flowchart`(비교 표시) |
| `cells.py` | `flowchart/cells.py` 230줄 | 자동 배치 · 자리 없는 상자 채우기 |
| `routes.py` | `flowchart/routes.py` 329줄 | 통로 격자의 가장 싼 길 · 차선 · 겹치면 다시 찾기(네 번까지) |
| `text.py` | `flowchart/text.py` 90줄 | 폭 표 · 줄 나누기(줄을 이으면 원래 글) |
| `draw.py` | `flowchart/draw.py` 283줄 | 상자 폭 · 행 높이 · 화살표 글 자리 → 그림 값 |
| `svg.py` | `tools/svg.py` 45줄 | 그림 값 → SVG 글(비교 표시 클래스 포함) |

- 바깥에 내는 것: `read_flowchart_block(content) → FlowchartView(chart, issues, drawing, svg)` — 울타리 글을 열쇠로 `lru_cache(128)`(타자마다 도는 미리보기에서 고친 그림만 다시 계산). 캐시가 돌려준 값은 고치지 않는다 — 비교 표시는 SVG를 새로 쓴다.
- 파서는 표처럼 `token.meta["flowchart"]`에 그래프를, 이슈는 원문 줄로 옮겨 `parsed.issues`에. 나무 노드에 `svg` · `w` · `h`(못 읽으면 null) · `boxes` · `arrows`(글 · 원문 줄)를 더하고 `v`는 둔다. `iter_text_nodes`는 그려지는 글만 낸다.
- HTML: `<figure class="md-flow-figure" data-line data-block-id>` + SVG, svg가 없으면 지금의 `<pre>`. 상자는 `<g class="md-flow-box" data-box-id>`, 줄마다 `<text>`.
- PDF(`lib.typ`):

```typst
#let render-flowchart(b) = layout(size => {
  let s = calc.min(1, size.width / (b.w * 1pt), size.height / (b.h * 1pt)) // 쪽 · 칸보다 크면 통째로 줄인다
  align(center, block(above: 1.2em, below: 1.2em, breakable: false, image(bytes(b.svg), format: "svg", width: b.w * s * 1pt)))
})
```

**API** — F0에서 `docs/architecture/flowchart-api.md`로 굳힌다. 로그인한 누구나, 저장하지 않는다(표 격자 API와 같게).

```ts
type FlowKind = "process" | "decision" | "terminal";
interface FlowGraph {
  direction: "TD" | "LR";
  boxes: { id: string; kind: FlowKind; text: string; row: number | null; col: number | null }[];  // null = 자리를 적지 않음
  arrows: { source: string; target: string; text: string }[];
  comments: string[];                                   // 그대로 돌려보낸다
}
interface FlowLine { v: string; x: number; y: number }  // y = 글자 밑줄
interface FlowDrawing {                                 // 단위 pt
  w: number; h: number; size: number;
  boxes: { id: string; kind: FlowKind; row: number; col: number; x: number; y: number; w: number; h: number; lines: FlowLine[] }[];
  arrows: { points: [number, number][]; head: [number, number][]; label: { x: number; y: number; w: number; h: number; lines: FlowLine[] } | null }[];  // graph.arrows 차례
  rows: [number, number][]; cols: [number, number][];   // 행 · 열의 처음과 끝 — 끌어 놓은 자리 → 칸
}
```

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `POST /api/dialect/flowcharts/parse` | `{markdown}` — 블록 줄 그대로(목록 · 인용 머리째) | `{graph, drawing, issues}`(하나도 못 읽으면 빈 그래프 + 이슈) | 422 `not_a_flowchart` |
| `POST /api/dialect/flowcharts/draw` | `{graph}` | `{drawing, issues}` | 422 `flowchart_invalid {reason}` |
| `POST /api/dialect/flowcharts/format` | `{graph, markdown: string \| null}` — 고치던 블록 줄, 새것이면 null | `{markdown}` — 여닫는 울타리 줄은 그대로, 안쪽 줄만 새로 | 위 둘 |

**프런트**: `lib/api-flowchart.ts` · `lib/flow-model.ts`(순수 — 더하기 · 화살표에 끼우기 · 옮기기 · 잇기 · 지우기 · 방향 바꾸기(칸도 뒤집음) · 좌표 → 칸 · 되돌리기 기록) · `lib/use-flow-drawing.ts`(조용해지면 150 ms 뒤 draw, 늦은 답은 버림) · `components/editor/flow-dialog.tsx` · `flow-inspector.tsx` · `flow-canvas.tsx`(React Flow는 이 파일에만, `next/dynamic` `ssr: false` — 창을 열 때만 받는다) · `ui/modal.tsx` `size="full"` · `insert-model.ts` 항목 · `findTableRange`를 블록 종류를 받는 `findBlockRange`로 · `preview-html.ts` 허용 목록(`fill` · `stroke`는 `none` · `currentColor` · `#fff`만) · `preview.css`(`.md-flow` 폭 100%까지 · 글꼴 `inherit`).

## 5. 스텝

F0 → F1 ∥ F2 ∥ F5 → F3 ∥ F4(∥ F5) → F6 ∥ F7 ∥ F8 → F9. F5는 F0의 계약만 보고 먼저 시작하고, 실제로 여는 것은 F3 · F4 뒤다. 겹치는 것은 폴더 `CLAUDE.md` 구조 줄 · `PROGRESS.md` · 문구 파일의 다른 묶음뿐.

| 스텝 | 브랜치 | 맡김 | 한 문장 |
|---|---|---|---|
| F0 | `feat/flowchart-contract` | 메인 세션 | API 계약 · 검사와 거절 문구(en · ko) · 자료형 파일을 먼저 |
| F1 | `feat/flowchart-mermaid` | sonnet | Mermaid 글 ↔ 그래프, 두 그래프 견주기(순수) |
| F2 | `feat/flowchart-layout` | sonnet | 그래프 → 칸 · 길 · 그림 값 · SVG(순수) |
| F3 | `feat/flowchart-render` | sonnet | 미리보기 · PDF에 그림을 그리고 얼림 막음을 새 검사로 바꾼다 |
| F4 | `feat/flowchart-api` | sonnet | parse · draw · format API |
| F5 | `feat/flowchart-dialog` | opus | 그리기 창과 여는 길 |
| F6 | `feat/flowchart-pairs` | opus | 두 언어 흐름도 짝 검사와 모양 맞추기 고침 |
| F7 | `feat/flowchart-compare` | sonnet | 판 비교 그림에 바뀐 상자 · 화살표 표시 |
| F8 | `feat/flowchart-review` | opus | 상자 글에 의견 · 고침 제안 |
| F9 | `feat/flowchart-finish` | sonnet | 스모크 18~22 · 설계와 구조 줄 |

### F0 `feat/flowchart-contract` (메인 세션)
- `docs/architecture/flowchart-api.md`(4절 API), `app/dialect/flowchart/types.py`, §3.2 검사와 거절 코드(`not_a_flowchart` · `flowchart_invalid`) 문구 en · ko. 문구에 `{ }`는 변수로 읽히니 상자 꼴을 글자로 적지 않는다("처리 · 판단 · 시작/끝 상자").
- 끝: pytest `tests/test_invariants.py` · vitest `i18n-messages`.

### F1 `feat/flowchart-mermaid` (sonnet)
- 시제품 `mermaid.py` · `change.py`를 옮기고 `FlowIssue` → `Issue`. 울타리 가르기: 여는 줄의 머리(인용 `>`는 그대로, 목록 표시는 같은 폭의 빈칸)를 떼고 읽고, 쓸 때 안쪽 줄에 다시 붙인다. 닫는 줄이 없는 울타리도.
- 시험: §3.1의 읽는 꼴 · 거절 꼴마다, 까다로운 글 되돌리기(`tools/try_change.py`), id 규칙, 목록 · 인용 · 상자 안 일곱 꼴(`tools/try_nested.py`), `trace_label` 이어 붙이기 = 푼 글. **공식 문법 대조**: `tools/check_ebnf.py`와 문법 파일(출처 · MIT 머리말)을 `tests/dialect/flowchart/`에 두고 고정 씨앗으로.
- 끝: pytest · ruff.

### F2 `feat/flowchart-layout` (sonnet)
- 시제품 `cells.py` · `routes.py` · `text.py` · `draw.py` · `tools/svg.py`. 모양을 바꾸지 않는다 — 고칠 것이 보이면 적고 메인 세션에 묻는다.
- 시험: `tools/check_geometry.py`를 시험 도우미로(짜임 있는 60 · 사람이 놓은 20 · 상자 60개 하나, 고정 씨앗) — 상자를 지나는 선 0 · 글 넘침 0(글꼴 파일로 다시 잼, fontTools는 dev에 있다) · 짜임 있는 것은 다른 화살표와 겹침 0. 여섯 장의 칸 골든. 글만 바꾼 쌍은 칸 · 길이 같음, 자동 = 자리 줄로 적은 것, 자리 없는 상자를 더해도 있던 상자의 차례가 그대로, 자기 자신으로 가는 화살표, 같은 둘 사이 화살표 둘, 이어지지 않은 덩이. SVG는 XML로 읽히고 제어 글자가 없다.
- 끝: pytest · ruff.

### F3 `feat/flowchart-render` (sonnet)
- 파서 · 나무 · HTML · `lib.typ` · `check_dialect` · `iter_text_nodes` · `app/pdf/` `flowchart_small`, 프런트 허용 목록과 CSS, `flowchart_pending` 문구 지움, 설계 §6.2 표 · D5(루트 CLAUDE.md "방언을 바꾸면 같은 커밋에서" 가운데 편집기 넣기 도움만 F5에서).
- 고칠 시험(판정이 바뀐 것 — 기대를 낮추는 것이 아니다): `test_parse.py` 노드 꼴과 순수 검사(`rglob` · `functools` · `heapq`), `test_check_dialect.py` `flowchart_pending` → `flowchart_empty`, `test_pdf_build.py` "[flowchart — 4단계]" → 상자 글.
- 시험: 미리보기 HTML의 SVG와 PDF에 들어간 SVG가 같은 글, PDF에서 상자 글 · 화살표 글을 뽑음(목록 · 상자 안 포함), 쪽보다 큰 흐름도가 한 쪽, 제어 글자가 든 상자가 있어도 PDF가 나옴, 못 읽은 흐름도는 `<pre>` + 막음, 흐름도가 든 판 얼림. 프런트: 서버 SVG 견본이 정화 뒤 그대로 · 나쁜 SVG는 비움.
- 끝: pytest · ruff · lint · tsc · vitest.

### F4 `feat/flowchart-api` (sonnet)
- `app/checks/router.py`에 셋(커지면 `flowcharts.py`로). 경계에서 id 꼴 · 겹친 id · 없는 상자로 가는 화살표 · 칸 1~99와 겹침 · 글 500자 · 한도를 본다. 계산은 스레드에서.
- 시험: 되돌리기(parse → format이 같은 그래프), 목록 안 블록, 못 읽은 울타리, 코드 울타리 422, 꼴 거절마다.
- 끝: pytest · ruff.

### F5 `feat/flowchart-dialog` (opus)
- D50. 설치 뒤 먼저 `grep -rE "randomUUID|crypto\.subtle|clipboard" node_modules/@xyflow`(서버는 평문 HTTP). React Flow의 자동 선 · 화살표 키 옮기기는 끄고(`disableKeyboardA11y` + 우리 키 처리) 안내 글은 `ariaLabelConfig`로 en · ko.
- 끄는 동안 이어진 선은 곧은 선으로, 놓으면 서버 선으로. 새 흐름도는 시작 → 처리 → 끝으로 시작한다. 읽지 못한 줄이 있으면 "적용하면 이 줄은 사라집니다"와 함께 목록을 보인다. `IN_ITEM_KINDS`에 넣어 목록 항목 안에서는 그 단계에 딸리게.
- 시험: `flow-model`(옮기기 · 새 행 · 자리 바꾸기 · 끼우기 · 방향 · 되돌리기) · 오른쪽 칸만으로 상자 셋을 만들어 잇기 · 늦은 draw 답 버림 · 적용 실패(그사이 원문이 바뀜) · 닫기 물음. 그림 칸은 시험에서 가짜로 두고 스모크가 본다.
- 끝: lint · tsc · vitest.

### F6 `feat/flowchart-pairs` (opus)
- D49. 고침은 안쪽 줄만 바꾸는 TextEdit 하나(줄 머리는 이쪽 것). `_UNREAD_KINDS`에서 흐름도를 빼고 글은 상자 · 화살표 글을 모은 것.
- 시험: 코드마다 두 쪽, 고침을 얹으면 모양 이슈가 사라지고 이쪽 글이 남음, 목록 안 흐름도의 고침, 새로 들어온 상자가 `pair_flowchart_text`로, 숫자 다름, 한쪽을 못 읽으면 쉼. `test_check_pairs.py`의 "흐름도는 수를 보지 않는다"는 D49로 바뀐다.
- **만들며 바꾼 것(2026-12-22)** — 코드 · 값은 설계 §10.1:
  - 이쪽에만 있던 상자의 글은 고침이 지운다. D49에 없던 것이라 값 `lost`로 알리고 검사 판이 그 글을 보이며 한 번 묻는다(조용히 지우지 않는다). 화살표에 상자를 끼우거나 뺀 것이면 판단의 답("Yes")은 새 화살표로 따라간다 — 끼우기는 그리기 창의 흔한 고침인데 답이 매번 사라졌다.
  - 숫자 · 단위는 모아서가 아니라 상자 · 화살표 글마다 견주고 남은 것만 하나로 모은다 — 모으면 두 상자의 값이 서로 바뀐 것을 놓친다.
  - 다른 쪽 상자 · 화살표에 있는 글이 이쪽에 비었으면 빠진 쪽만 막는다(짝 없는 블록과 같은 결) — 판단이 아닌 화살표의 글이 빠지거나, 원문에서 상자 줄만 지워 그림에 "n4"가 찍혀도 아무 검사도 없었다.
  - 배치는 자리 줄이 아니라 놓인 칸으로 견준다. 통째로 같은 흐름도는 `pair_same_text` 하나로, "예" · "끝"처럼 한 글자인 한글도 낱말로, 화살표의 Yes · No는 같아도 조용하게.
- **검토에서 바꾼 것(2026-12-23)** — 규칙은 설계 §10.1:
  - 고침이 "Yes"를 "아니오"의 화살표에 붙였다(양 끝이 같은 화살표를 먼저 이음). 한 판단의 답이 모두 하나로 정해질 때만 물려준다 — 갈 곳이 둘인 것도 같다("Yes → 끝"이 "보류 → 끝"인지, 상자를 끼운 "예 → 서명 → 끝"인지). 새 갈래가 옛 답의 끝으로 다시 모여도 모양이 같아 묻는다.
  - id를 글로 쓴 흐름도(`Weigh --> Dry`)를 빈 글로 보고 묻지 않고 지웠다. 자리 표시 꼴 id만 빈 글이다.
  - 두 언어에서 따로 더해 번호가 엇갈린 상자는 종류 · 이웃으로 가려 묻는다. 종류가 다르면 늘 묻자는 안에서 종류만 바꾼 것(이웃이 모두 같음)은 뺐다 — 모의(합성 흐름도 2만 벌, 그리기 창의 고침 한 번)에서 지울 까닭이 없는 글을 묻는 고침이 22%에서 12%로 줄고(id만 보면 8.5%), 번호가 엇갈린 짝에 남의 글이 남는 것은 10.6%와 11.0%로 거의 같다(id만 보면 100%). 남는 것은 두 쪽의 이웃까지 같아 모양으로는 못 가린다.
  - 울타리는 파서가 본 줄로 가른다 — `>- ` 바로 뒤 · 탭 · 닫지 않은 울타리에서 고침이 뒤 글까지 코드로 만들었고, 그리기 창의 `format`도 같은 길이었다.
- 끝: pytest · ruff.

### F7 `feat/flowchart-compare` (sonnet)
- 짝지은 블록이 둘 다 흐름도면 `diff_flowchart`로 두 SVG에 표시 클래스(`md-flow-added` · `-removed` · `-changed`), `BlockDiff`에 `layout_only`. 색은 비교 화면 CSS에 — `preview.css`는 흑백 시험이 지킨다. 색만이 아니라 선 굵기 · 점선으로도 다르게.
- 시험: 더함 · 지움 · 글 바뀜 · 화살표 글 바뀜 · 자리만 바뀜.
- 끝: pytest · ruff · lint · tsc · vitest.

### F8 `feat/flowchart-review` (opus)
- `positions.py` 블록 글과 자리(`trace_label`을 덩이로) · `anchors.py`(흐름도를 글 그대로 블록에서 빼고, 이스케이프는 `escape_label`, 줄바꿈은 `<br>`, 짜임 비교에 방향 · 상자 · 화살표 · 칸) · 프런트 `block-text.ts`(`<g>`마다 줄바꿈) · 상자 누름 → 글 전체 고르기 · `docs/architecture/review-api.md`의 블록 글 규칙 · `block_text_cases.json`에 흐름도.
- 따옴표 없이 손으로 쓴 상자 글에 괄호가 든 제안은 못 넣는다(`markup`) — 그리기 창이 쓴 글은 늘 따옴표라 된다.
- **만들며 바꾼 것(2026-12-22)**: D51의 "닻은 고른 글 + 문맥 그대로"로는 모자랐다 — "확인" · "예"가 되풀이되는 흐름도에서 고치거나 지운 상자의 의견 4~7%가 똑같은 다른 상자로 옮겨 붙고, 같은 글의 상자를 곁에 더하면 54%를 잃었다(`test_anchor_drift.py` 모의). 칸 · API는 그대로 두고 앞 문맥(`prefix`) 맨 앞에 상자 id를 적어 그 상자의 글에서만 찾는다 — 둘 다 0%(지운 가장 큰 번호를 창을 다시 열어 똑같은 글의 상자에 쓰면 옛 의견이 거기 붙는다 — 같은 글을 되살린 것이라 받아들인다).
- **검토에서 정한 것(2026-12-23)**: 흐름도 전체 의견은 두 화면 모두 그림의 빈 곳을 눌러 단다(글쇠는 그림에 초점이 있을 때 Enter). 손으로 적은 글 가운데 진짜 Mermaid가 다르게 읽는데 우리가 말없이 읽던 것은 `flowchart_syntax`로 막는다 — 맨 앞의 `~~~`, 화살표에 붙은 끝의 `o` · `x`(`-- No-->`), 상자 id `x-->`, `style`이 든 줄의 코드.
- 끝: pytest · ruff · lint · tsc · vitest.

### F9 `feat/flowchart-finish` (sonnet)
- 스모크 18~22, `frontend/scripts/README.md`, 설계 고치기(7절), 폴더 `CLAUDE.md`.
- 메인 확인: build 경고 0 · 스모크 1~22 · 화면(en · ko, 1080 폭) · PDF를 눈으로(여섯 장 + 목록 안 + 큰 것) · 키보드만으로 하나 그려 보기.

## 6. 스모크 18~22 (더함 — 1~17은 그대로, 새 문서 하나로 이어 간다)

- 18 `flowchart-draw` — 한국어 초안에서 흐름도 넣기 → 판단 상자를 더해 한 번은 끌어서, 한 번은 오른쪽 칸에서 잇기 → 적용 → 원문에 `mermaid` 울타리 · 미리보기 상자 수 · **글마다 `getBBox`가 상자 안**(브라우저 글꼴로) → Saved.
- 19 `flowchart-move-pdf` — 미리보기 흐름도 두 번 누름 → 상자를 옆 열로 끌고 하나는 화살표 키로 → 적용 → `%% grid` → 다시 열어 같은 칸 → PDF 받기.
- 20 `flowchart-pair` — `+ English` → 한국어에 상자 하나 더함 → 영어 검사 `pair_flowchart_boxes` → 고치기 → 영어 상자 글은 그대로이고 새 상자만 한국어 → `pair_flowchart_text`가 그 상자를 가리킴.
- 21 `flowchart-review` — 검토자가 상자를 눌러 고침 제안 → 작성자 받기 → 그 상자 글만 바뀌고 모양은 그대로.
- 22 `flowchart-freeze-compare` — 얼림 → PDF → 발행 → 다음 판에서 상자 글 하나 고침 → 비교 화면 새 그림에 바뀐 상자 표시 하나.

## 7. 설계에서 바꾸는 줄

| 곳 | 지금 | 바꿈 |
|---|---|---|
| §6.2 표 "흐름도" · D5 | `mermaid` 울타리(flowchart 부분 집합), 1단계는 상자로 그리고 얼림을 막음 | 부분 집합 · `%% grid` · 이스케이프(D43~D45), 막는 것은 부분 집합 밖뿐 |
| §6.3 미리보기 | 흐름도(mermaid)만 화면에서 그림으로 바꾼다 | 서버가 그린 SVG(D42) |
| §6.4 규칙 검사 | 흐름도 상자 수 다름 | 상자 · 화살표 · 자리 · 번역 안 한 상자 · 숫자(D49) |
| §6.7 배치 · 미리보기 · PDF 줄 | 자리는 빌더, 미리보기는 mermaid SVG, PDF 그림은 저장 때 브라우저가 자산으로 | 칸(D45 · D46), 한 SVG를 화면과 PDF가 함께(D42), 자산 없음 |
| §6.12 더하는 것 | mermaid · @xyflow/react | mermaid를 뺀다 |
| §7 | Mermaid 부분 집합의 범위 · 자리 보관 방식 | 정함 |
| §9 D6 | 한 나무 두 그리개 | 흐름도만은 그리개도 하나(SVG)라고 덧붙임 |
| §9.1 · §10.2 | 흐름도 그리기(4) · 상자 수 검사(4) | 끝남 |
| §10.1 `pair_numbers` · `pair_same_text` | 코드 · 흐름도는 안 봄 | 코드만 안 봄 |

## 8. 사용자가 할 일 (회사)

1. 배포 뒤 개발 스택에서 실제 SOP 흐름도 두세 개를 그려 본다 — 상자 셋으로 되는지, 자동 배치가 원래 그림과 비슷한지, 인쇄한 글이 읽히는지.
2. 부서별 레인(세로 칸으로 담당을 나눈 흐름도)이 얼마나 쓰이는지, 상자가 서른을 넘는 흐름도가 있는지 알려 준다.

## 9. 아직 모르는 것

- **브라우저 실물** — 글 폭은 글꼴 표로 맞췄지만 Chrome에서 그려 보지는 않았다(스모크 18이 잰다). SVG 글을 여러 줄 긁어 고르기, 의견 자리를 `Range`로 칠하기도 — 안 되면 상자 테두리로 칠한다.
- React Flow 13은 나온 지 한 달 남짓이다. 13에서 막히면 그림 칸(`flow-canvas.tsx`)만 12.12.1이나 직접 짠 SVG로 바꾼다 — 자리 · 선을 서버가 주므로 다른 파일은 그대로다. 번들 크기는 재지 않았다.
- 회사 인쇄 꼴(설계 §8-1)의 본문 폭이 A4 − 40 mm와 크게 다르면 `PRINT_WIDTH` · 7 pt 경고의 기준을 함께 바꾼다.
- 사람이 흩어 놓은 큰 흐름도에서는 선이 서로 가로지를 수 있다(상자는 지나지 않는다). 실사용에서 거슬리면 선 다루기를 다시 본다.
