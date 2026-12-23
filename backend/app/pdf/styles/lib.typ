// 문서 나무(D6) 그리개 — 블록 · 인라인 노드를 Typst 요소로. 글은 모두 문자열 자료로 넣어 Typst 문법으로 읽히지 않는다.
// 임시 인쇄 꼴 — 회사 템플릿 원본(설계 §8-1)이 오면 이 파일을 바꾼다

// 코드 글꼴 — 한글은 본문 글꼴로 이어 찍는다(fallback: false라 목록에 없으면 빈 네모)
#let code-fonts = ("DejaVu Sans Mono", "Pretendard", "NanumGothic", "Noto Sans KR") // 덮는 글자 표 하나로 본문 · 코드를 함께 본다 — fonts/의 글꼴은 모두 여기에도
#let rule-stroke = 0.5pt + luma(60%)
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

#let render-inlines(nodes, files) = {
  for node in nodes {
    let t = node.t
    if t == "text" or t == "raw" {
      node.v
    } else if t == "soft" {
      " "
    } else if t == "br" {
      linebreak()
    } else if t == "code" {
      render-code(node.v)
    } else if t == "strong" {
      strong(render-inlines(node.c, files))
    } else if t == "em" {
      emph(render-inlines(node.c, files))
    } else if t == "strike" {
      strike(render-inlines(node.c, files))
    } else if t == "link" {
      if node.href == none { render-inlines(node.c, files) } else { link(node.href, render-inlines(node.c, files)) }
    } else if t == "icon" {
      let file = find-file(files, "icon", node.key)
      if file == none { "[" + node.key + "]" } else { box(height: 1em, baseline: 15%, image(file.path)) }
    } else if t == "img" {
      let file = find-file(files, "asset", node.asset)
      if file == none { "[" + node.alt + "]" } else { box(render-picture(file)) }
    }
  }
}

// 덮인 칸은 나무에 없다 — 남은 칸을 차례로 놓으면 Typst가 위 줄 rowspan이 차지한 자리를 건너뛴다
#let render-cells(rows, files) = {
  rows.map(row => row.cells.map(cell => table.cell(colspan: cell.cs, rowspan: cell.rs, render-inlines(cell.c, files)))).flatten()
}

#let render-table(b, files) = {
  let aligns = b.aligns.map(a => if a == "center" { center } else if a == "right" { right } else { left })
  let split = calc.min(b.header_rows, b.rows.len())
  let head = b.rows.slice(0, split)
  table(
    columns: b.aligns.len(),
    align: (x, _) => aligns.at(x, default: left),
    stroke: 0.5pt,
    ..if head.len() > 0 { (table.header(..render-cells(head, files)),) } else { () },
    ..render-cells(b.rows.slice(split), files),
  )
}

#let flow-gap = 12pt // 그림 위아래 여백 — 새 쪽 맨 위에서도 들어가게 쪽 높이에서 뺀다
#let flow-room = 48pt // 그림 앞 제목 셋까지 그림과 한 쪽에 놓이게 쪽 높이에서 더 빼는 몫 — 제목은 다음 블록과 붙어 다니고 그림은 쪽을 못 쪼개 제목만 홀로 쪽에 남지 않게(flowchart_print.py ROOM_PT와 같은 값)
// 흐름도 — 서버가 그린 SVG를 그대로 끼운다(미리보기와 같은 그림, D42). 못 그린 것(읽지 못함 · 한도)은 원문을 상자에 그대로
#let render-flowchart(b) = {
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
      align(center, block(above: flow-gap, below: flow-gap, breakable: false, image(bytes(b.svg), format: "svg", width: b.w * s * 1pt)))
    })
  }
}

// 인라인 노드들의 첫 글 — 굵게 · 기울임으로 싼 것까지
#let read-first-text(nodes) = {
  let node = nodes.at(0, default: none)
  if node == none { "" } else if node.t in ("text", "raw") { node.v } else if "c" in node { read-first-text(node.c) } else { "" }
}

// 표 위의 제목("표 2. …" · "Table 2. …") — 그림의 제목과 달리 보통 문단이라, 붙여 두지 않으면 앞 쪽 끝에 제목만 남고 표는 다음 쪽에 찍힌다
#let is-table-title(blocks, i) = {
  let following = blocks.at(i + 1, default: none)
  following != none and following.t == "table" and read-first-text(blocks.at(i).c).contains(regex("^\\s*(표|[Tt]able|TABLE)\\s*\\d"))
}

#let render-blocks(blocks, files) = {
  for (i, b) in blocks.enumerate() {
    let t = b.t
    if t == "heading" {
      // 문장으로 된 조항(sentence, D54)은 보통 굵기 — 제목의 굵기는 글자 쪽에서 이기도록 본문을 text(weight)로 싼다
      heading(level: b.level, if b.at("sentence", default: false) { text(weight: "regular", render-inlines(b.c, files)) } else { render-inlines(b.c, files) })
    } else if t == "para" {
      if is-table-title(blocks, i) { block(sticky: true, par(render-inlines(b.c, files))) } else { par(render-inlines(b.c, files)) }
    } else if t == "figure" {
      let file = find-file(files, "asset", b.asset)
      let missing = if b.asset == none { "image" } else { b.asset }
      let body = if file == none {
        block(stroke: rule-stroke, inset: 6pt, "[" + missing + "]")
      } else {
        render-picture(file)
      }
      figure(body, kind: image, numbering: none, caption: if b.c.len() > 0 { render-inlines(b.c, files) })
    } else if t == "list" {
      let items = b.items.map(item => render-blocks(item.blocks, files))
      if b.ordered { enum(start: b.start, ..items) } else { list(marker: list-markers, ..items) }
    } else if t == "quote" {
      // quote 요소는 안에서 show 규칙을 쓴다 — 겹친 인용이 깊으면 Typst 한도에 걸려 block으로 그린다
      block(stroke: (left: 1pt + luma(75%)), inset: (left: 8pt, y: 2pt), render-blocks(b.blocks, files))
    } else if t == "box" {
      block(stroke: (left: 2pt + luma(60%)), inset: 6pt, width: 100%, {
        par(strong(b.label))
        render-blocks(b.blocks, files)
      })
    } else if t == "table" {
      render-table(b, files)
    } else if t == "flowchart" {
      render-flowchart(b)
    } else if t == "code" {
      render-code(b.v, block: true)
    } else if t == "hr" {
      line(length: 100%, stroke: rule-stroke)
    } else if t == "raw" {
      par(b.v)
    }
  }
}
