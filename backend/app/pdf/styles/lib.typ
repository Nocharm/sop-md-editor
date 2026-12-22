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

#let find-file(files, kind, id) = if id == none { none } else { files.at(kind + ":" + id, default: none) }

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
      let path = find-file(files, "icon", node.key)
      if path == none { "[" + node.key + "]" } else { box(height: 1em, baseline: 15%, image(path)) }
    } else if t == "img" {
      let path = find-file(files, "asset", node.asset)
      if path == none { "[" + node.alt + "]" } else { box(image(path, width: 80%)) }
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

#let render-blocks(blocks, files) = {
  for b in blocks {
    let t = b.t
    if t == "heading" {
      heading(level: b.level, render-inlines(b.c, files))
    } else if t == "para" {
      par(render-inlines(b.c, files))
    } else if t == "figure" {
      let path = find-file(files, "asset", b.asset)
      let missing = if b.asset == none { "image" } else { b.asset }
      let body = if path == none {
        block(stroke: rule-stroke, inset: 6pt, "[" + missing + "]")
      } else {
        image(path, width: 80%)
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
      // 흐름도 그리기는 4단계 — 그때까지 원문을 상자에 그대로
      block(stroke: rule-stroke, inset: 6pt, width: 100%, {
        par(strong("[flowchart — 4단계]"))
        render-code(b.v, block: true)
      })
    } else if t == "code" {
      render-code(b.v, block: true)
    } else if t == "hr" {
      line(length: 100%, stroke: rule-stroke)
    } else if t == "raw" {
      par(b.v)
    }
  }
}
