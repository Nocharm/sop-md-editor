// 문서 나무(D6) 그리개 — 블록 · 인라인 노드를 Typst 요소로. 글은 모두 문자열 자료로 넣어 Typst 문법으로 읽히지 않는다.
// 임시 인쇄 꼴 — 회사 템플릿 원본(설계 §8-1)이 오면 이 파일을 바꾼다

// 코드 글꼴 — 한글은 본문 글꼴로 이어 찍는다(fallback: false라 목록에 없으면 빈 네모)
#let code-fonts = ("DejaVu Sans Mono", "Pretendard", "NanumGothic", "Noto Sans KR") // 덮는 글자 표 하나로 본문 · 코드를 함께 본다 — fonts/의 글꼴은 모두 여기에도
#let rule-stroke = 0.5pt + luma(60%)
// 들여쓰기(S12) — 화면(preview.css)과 같은 규칙이고 한 걸음이 여기서는 5 mm다. flowchart_print.py의 INDENT_PT · MAX_INDENT_PT와 같은 값
#let indent-step = 5mm
#let max-indent = 5 * indent-step // 6단계 제목 아래의 글 — 더 깊은 단계는 더 들이지 않아 글이 폭을 잃지 않는다
#let number-gap = 0.5em // 번호와 글 사이
// 깊이 d인 절의 내용이 시작하는 자리 — 제목은 한 걸음 앞에서, 1단계와 2단계 제목은 왼쪽 끝에서 시작한다. 첫 제목 앞(0)의 글은 들이지 않는다
#let get-indent(depth) = if depth == 0 { 0pt } else { indent-step * calc.max(calc.min(depth, 6) - 1, 1) }
// 겹친 목록의 점 — Typst 기본의 ‣(U+2023)는 저장소 글꼴에 없어 빈 네모로 찍힌다
#let list-markers = ([•], [◦], [–])

#let render-code(v, block: false) = {
  show raw: set text(font: code-fonts)
  raw(v, block: block)
}

// 그림 파일 하나 — {path, width}: width는 Word에 놓였던 폭(mm), 모르면 none
#let find-file(files, kind, id) = if id == none { none } else { files.at(kind + ":" + id, default: none) }

// 폭을 아는 그림은 그 폭으로(칸보다 넓으면 칸에 맞춤), 모르면 칸의 80% — layout은 상자 안에서도 남은 칸 폭을 준다
#let render-picture(file) = if file.width == none { image(file.path, width: 80%) } else {
  layout(size => image(file.path, width: calc.min(file.width * 1mm, size.width)))
}

// 머리의 lang은 사람이 쓴 글이다 — Typst가 모르는 값이면 조판이 멈추므로 아는 언어만 넘긴다
#let pick-lang(tree) = if tree.lang in ("ko", "en") { tree.lang } else { "en" }

// 세트(한 언어의 문서 — D28)의 처음 · 끝. 인쇄 꼴이 세트마다 쪽 틀(set page)을 다시 두면 Typst가 그 세트를 새 쪽에서 연다
#let begin-set() = {
  pagebreak(weak: true) // 쪽 틀이 바뀌어 이미 새 쪽이다 — 빈 쪽은 만들지 않고 "세트마다 새 쪽"을 적어 둔다
  counter(page).update(1)
  place(top + left, []) // 보이지 않는 자리 하나 — 표지 · 쪽 번호만 있으면 Typst가 쪽을 만들지 않아 글이 빈 세트의 머리말 쪽이 빠진다
}
// 끝 표지 — 바닥글이 그 세트의 쪽 수(끝 표지가 놓인 쪽의 쪽 번호)를 읽는다. 세트마다 하나라 i번째 표지가 i번째 세트의 끝
#let end-set(i) = [#metadata(i) <set-end>]
#let count-set-pages(i) = counter(page).at(query(<set-end>).at(i).location()).first() // context 안에서 부른다

// env는 세트 하나가 그리는 데 쓰는 것 — files(그림 파일) · index(몇째 세트) · targets(문서 안 링크가 가리키는 블록 표지 → 그 블록의 줄). 두 언어의 세트가 같은 표지를 쓰니 자리의
// 이름에는 세트를 붙인다(한국어 세트의 링크가 영어 세트로 가지 않게). targets에는 정말 찍히는 블록만 있다 — 없는 자리로 잇는 링크가 하나라도 있으면 조판이 통째로 멈춘다
#let name-anchor(env, id) = label("set-" + str(env.index) + "-" + id)
#let put-anchor(b, env) = if b.id != none and env.targets.at(b.id, default: none) == b.line { [#metadata(none)#name-anchor(env, b.id)] }

// 표 칸 안의 글 — Typst는 낱말을 끊지 않고 옆 칸 위에 겹쳐 찍는다. 칸(room)에 다 들어가지 않는 낱말만 글자 사이에서 줄이 바뀌게 틈을 넣는다. 틈은 글자(U+200B)가 아니라 보이지 않을 만큼 좁은
// 빈칸이라, PDF에서 그 낱말을 찾고 복사해도 그대로다. 한글은 원래 글자마다 바뀌므로 로마자 · 숫자 덩이만 본다. draw는 글을 그리는 법(굵게면 그만큼 넓다)
#let hair = h(0.001pt)
#let solid-run = regex("[^\\s\\p{Hangul}\\p{Han}]{2,}")
#let break-long(v, room, draw) = {
  let at = 0
  for run in v.matches(solid-run) {
    let letters = run.text.clusters()
    if letters.len() * text.size <= room or measure(draw(run.text)).width <= room { continue } // 글자 하나는 글자 크기보다 넓지 않다 — 짧은 낱말은 재 보지 않는다
    draw(v.slice(at, run.start))
    letters.map(draw).join(hair)
    at = run.end
  }
  if at < v.len() { draw(v.slice(at)) }
}

#let render-inlines(nodes, env) = {
  for node in nodes {
    let t = node.t
    if t == "text" or t == "raw" {
      if "room" in env { break-long(node.v, env.room, letters => text(weight: env.at("weight", default: "regular"), letters)) } else { node.v }
    } else if t == "soft" {
      " "
    } else if t == "br" {
      linebreak()
    } else if t == "code" {
      if "room" in env { break-long(node.v, env.room, render-code) } else { render-code(node.v) }
    } else if t == "strong" {
      strong(render-inlines(node.c, env + (weight: "bold")))
    } else if t == "em" {
      emph(render-inlines(node.c, env))
    } else if t == "strike" {
      strike(render-inlines(node.c, env))
    } else if t == "link" {
      let body = render-inlines(node.c, env)
      if "ref" in node and node.ref in env.targets { // 색을 쓰지 않고 가는 밑줄만 — 둘레 글처럼 읽힌다
        link(name-anchor(env, node.ref), underline(stroke: 0.4pt + luma(50%), offset: 1.5pt, body))
      } else if node.href == none { body } else { link(node.href, body) }
    } else if t == "icon" {
      let file = find-file(env.files, "icon", node.key)
      if file == none { "[" + node.key + "]" } else { box(height: 0.7em, align(horizon, image(file.path, height: 1em))) } // 자리는 글자 높이만큼만 — 아이콘이 줄을 키우면 옆 칸의 번호와 글이 어긋난다
    } else if t == "img" {
      let file = find-file(env.files, "asset", node.asset)
      if file == none { "[" + node.alt + "]" } else { box(render-picture(file)) }
    }
  }
}

// 덮인 칸은 나무에 없다 — 남은 칸을 차례로 놓으면 Typst가 위 줄 rowspan이 차지한 자리를 건너뛴다. 칸 글은 제 칸의 폭을 알아야 넘칠 낱말을 끊는다
#let render-cells(rows, env) = {
  rows.map(row => row.cells.map(cell => table.cell(colspan: cell.cs, rowspan: cell.rs, layout(size => render-inlines(cell.c, env + (room: size.width)))))).flatten()
}

// 표는 놓인 자리의 폭을 다 쓰고, 열의 몫은 서버가 정한 %다(app/dialect/tables.py — 미리보기도 같은 값)
#let render-table(b, env) = {
  let aligns = b.aligns.map(a => if a == "center" { center } else if a == "right" { right } else { left })
  let split = calc.min(b.header_rows, b.rows.len())
  let head = b.rows.slice(0, split)
  table(
    columns: b.shares.map(share => share * 1fr),
    align: (x, _) => aligns.at(x, default: left),
    stroke: 0.5pt,
    ..if head.len() > 0 { (table.header(..render-cells(head, env)),) } else { () },
    ..render-cells(b.rows.slice(split), env),
  )
}

#let flow-gap = 12pt // 그림 위아래 여백 — 새 쪽 맨 위에서도 들어가게 쪽 높이에서 뺀다
#let flow-room = 48pt // 그림 앞 제목 셋까지 그림과 한 쪽에 놓이게 쪽 높이에서 더 빼는 몫 — 제목은 다음 블록과 붙어 다니고 그림은 쪽을 못 쪼개 제목만 홀로 쪽에 남지 않게(flowchart_print.py ROOM_PT와 같은 값)
// 흐름도 — 서버가 그린 SVG를 그대로 끼운다(미리보기와 같은 그림, D42). 못 그린 것(읽지 못함 · 한도)은 원문을 상자에 그대로
#let render-flowchart(b, env) = {
  if b.svg == none {
    block(stroke: rule-stroke, inset: 6pt, width: 100%, {
      par(strong("[flowchart]"))
      render-code(b.v, block: true)
    })
  } else {
    // 칸 폭 · 쪽 높이(위아래 여백 몫을 뺀)보다 크면 통째로 줄인다 — layout이 주는 높이는 남은 높이가 아니라 쪽 전체라서 앞 글이 있어도 같은 배율이고,
    // 자리가 모자라면 그림이 다음 쪽 맨 위로 넘어간다(첫 쪽을 비우지 않는다). 식은 app/pdf/flowchart_print.py `calc_print_scale`와 같다
    layout(size => {
      let s = calc.min(1, size.width / (b.w * 1pt), (size.height - 2 * flow-gap - flow-room) / (b.h * 1pt))
      align(center, block(above: flow-gap, below: flow-gap, breakable: false, {
        image(bytes(b.svg), format: "svg", width: b.w * s * 1pt)
        for flow-box in b.boxes { // 그림은 한 장이라 눌리지 않는다 — 링크가 있는 상자마다 빈 칸을 얹어 누르게 한다
          if "ref" in flow-box and flow-box.ref in env.targets {
            place(top + left, dx: flow-box.x * s * 1pt, dy: flow-box.y * s * 1pt, link(name-anchor(env, flow-box.ref), box(width: flow-box.w * s * 1pt, height: flow-box.h * s * 1pt)))
          }
        }
      }))
    })
  }
}

// 제목 — 번호는 자료의 글 그대로 찍고(numbering이라 PDF 책갈피에도 실린다), 줄이 넘치면 번호가 아니라 글에 맞춘다. 번호 없음 제목(WI의 부분 제목 · 부록)도 같은 단계의 제목과 한
// 자리에서 시작한다. 문장으로 된 조항(sentence, D54)은 번호까지 보통 굵기
#let render-heading(b, env) = {
  let body = put-anchor(b, env) + render-inlines(b.c, env)
  let weight = if b.at("sentence", default: false) { (weight: "regular") } else { (:) }
  let number = b.at("number", default: none)
  if "depth" not in b { // 목록 · 인용 · 상자 안의 제목
    heading(level: b.level, text(..weight, body))
  } else {
    show heading: it => block(sticky: true, width: 100%, inset: (left: get-indent(b.depth) - indent-step), {
      set text(..weight)
      if number == none { it.body } else { grid(columns: (auto, 1fr), column-gutter: number-gap, number, it.body) }
    })
    heading(level: b.level, numbering: if number != none { (..) => number }, body)
  }
}

// 조항 번호를 잇는 목록 — 번호는 자료의 글 그대로 찍는다(enum은 제 번호를 센다). 안쪽 목록은 바깥 글이 아니라 바깥 번호에서 한 걸음 들인 자리에 놓으므로 글과 같은 칸에 두지
// 않는다. indent는 이 목록이 놓인 자리(max-indent를 넘지 않게)
#let render-steps(b, env, indent, render) = {
  let cells = ()
  for item in b.items {
    let number = item.number
    let run = ()
    for part in item.blocks + (none,) {
      let is-steps = part != none and part.at("steps", default: false)
      if part != none and not is-steps {
        run.push(part)
        continue
      }
      if run.len() > 0 or number != none and (is-steps or part == none) {
        cells += (number, render(run, env))
        (number, run) = (none, ())
      }
      if is-steps {
        let inner = calc.min(indent + indent-step, max-indent)
        cells.push(grid.cell(colspan: 2, pad(left: inner - indent, render-steps(part, env, inner, render))))
      }
    }
  }
  grid(columns: (auto, 1fr), column-gutter: number-gap, row-gutter: 0.8em, ..cells)
}

// 들인 자리(폭 room)에 다 들어가지 않는 그림 · 흐름도인가 — 표는 아니다: 제 폭이 없어 늘 놓인 자리에 맞고, 낱말이 넘치면 칸 안에서 끊는다(render-table)
#let is-wide(b, env, room) = if b.t == "flowchart" { b.w != none and b.w * 1pt > room } else {
  let file = find-file(env.files, "asset", b.asset)
  file != none and file.width != none and file.width * 1mm > room
}

// 블록 하나를 절을 따라 들인 자리에 놓는다 — 넓은 그림 · 흐름도만 왼쪽 끝부터라 깊은 절에서도 작아지지 않는다. 표는 화면처럼 절의 글과 같은 자리에서 시작해 오른쪽 끝까지다. title은 바로 위의
// 표 제목: 붙여 두지 않으면(sticky) 앞 쪽 끝에 제목만 남고 표는 다음 쪽에 찍힌다
#let place-block(b, env, indent, body, title: none) = {
  let place(left) = {
    if title != none { block(sticky: true, inset: (left: left), par(title)) }
    if left == 0pt { body } else { pad(left: left, body) }
  }
  if indent == 0pt or b.t not in ("figure", "flowchart") { place(indent) } else {
    layout(size => place(if is-wide(b, env, size.width - indent) { 0pt } else { indent }))
  }
}

#let render-blocks(blocks, env) = {
  let title = none
  for b in blocks {
    let t = b.t
    let indent = get-indent(b.at("depth", default: 0)) // 맨 위 블록만 깊이가 있다 — 안에 든 블록은 바깥을 따라간다
    if t == "heading" {
      render-heading(b, env)
    } else if b.at("table_title", default: false) {
      title = put-anchor(b, env) + render-inlines(b.c, env) // 바로 뒤의 표가 함께 놓는다
    } else {
      place-block(b, env, indent, title: title, {
        if t == "para" {
          par(put-anchor(b, env) + render-inlines(b.c, env))
        } else if t == "figure" {
          put-anchor(b, env)
          let file = find-file(env.files, "asset", b.asset)
          let missing = if b.asset == none { "image" } else { b.asset }
          let body = if file == none {
            block(stroke: rule-stroke, inset: 6pt, "[" + missing + "]")
          } else {
            render-picture(file)
          }
          figure(body, kind: image, numbering: none, caption: if b.c.len() > 0 { render-inlines(b.c, env) })
        } else if t == "list" and b.at("steps", default: false) {
          render-steps(b, env, indent, render-blocks)
        } else if t == "list" {
          let items = b.items.map(item => render-blocks(item.blocks, env))
          if b.ordered { enum(start: b.start, ..items) } else { list(marker: list-markers, ..items) }
        } else if t == "quote" {
          // quote 요소는 안에서 show 규칙을 쓴다 — 겹친 인용이 깊으면 Typst 한도에 걸려 block으로 그린다
          block(stroke: (left: 1pt + luma(75%)), inset: (left: 8pt, y: 2pt), render-blocks(b.blocks, env))
        } else if t == "box" {
          block(stroke: (left: 2pt + luma(60%)), inset: 6pt, width: 100%, {
            par(strong(b.label))
            render-blocks(b.blocks, env)
          })
        } else if t == "table" {
          put-anchor(b, env)
          render-table(b, env)
        } else if t == "flowchart" {
          put-anchor(b, env)
          render-flowchart(b, env)
        } else if t == "code" {
          put-anchor(b, env)
          render-code(b.v, block: true)
        } else if t == "hr" {
          line(length: 100%, stroke: rule-stroke)
        } else if t == "raw" {
          par(b.v)
        }
      })
      title = none
    }
  }
}
