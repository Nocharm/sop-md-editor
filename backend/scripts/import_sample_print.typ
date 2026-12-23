// 합성 SOP의 출력물 — import_sample_print.py가 Word 표본에서 읽은 덩이(doc.json)를 A4에 놓는다. 글은 모두 자료로 넣어 Typst 문법으로 읽히지 않는다.
// 회사 양식을 닮은 정도만: 머리말 표 · 테두리 있는 표 · 회색 머리 행. 앱이 내는 PDF의 인쇄 꼴(app/pdf/styles)과는 상관없다

#let data = json("doc.json")
#set document(title: data.title, date: none) // 만든 때를 적지 않는다 — 매번 같은 바이트
#set text(font: ("Pretendard", "NanumGothic", "Noto Sans KR"), fallback: false, size: 10pt)
#set par(leading: 0.6em)

#let is-dark(fill) = fill == "1F497D" // 장 번호 칸 — Word는 짙은 바탕의 "자동" 색 글을 희게 찍는다

#let render-run(run, is-head) = {
  if "image" in run { return box(image(run.image, width: run.width * 1mm)) }
  let body = if run.field == "page" { context counter(page).display() } else { run.text } // 전체 쪽 수는 Word가 저장한 글 그대로다
  text(size: run.size * 1pt, weight: if run.bold or is-head { "bold" } else { "regular" }, body)
}

#let render-blocks(blocks, is-head: false) = {
  for block-data in blocks {
    if block-data.t == "para" {
      let body = block-data.runs.map(run => render-run(run, is-head)).join()
      let inner = if block-data.label == "" { body } else { grid(columns: (block-data.hanging * 1pt, 1fr), block-data.label, body) } // 점은 내어쓰고 글은 둘째 줄과 나란히
      block(above: 5pt, below: 5pt, width: 100%, inset: (left: (block-data.left - block-data.hanging) * 1pt), align(if block-data.align == "center" { center } else { left }, inner))
    } else {
      let cells = block-data.rows.flatten().map(cell => table.cell(
        colspan: cell.span,
        stroke: if block-data.is_bordered { (left: 0.5pt, right: 0.5pt, top: if cell.goes_on { none } else { 0.5pt }, bottom: if cell.goes_down { none } else { 0.5pt }) },
        fill: if cell.fill != none { rgb("#" + cell.fill) },
        align: if cell.is_head { horizon } else { top },
        text(fill: if is-dark(cell.fill) { white } else { black }, render-blocks(cell.blocks, is-head: cell.is_head)),
      ))
      block(above: 6pt, below: 6pt, table(columns: block-data.columns.map(width => width * 1pt), stroke: none, inset: (x: 5.4pt, y: 3.5pt), ..cells))
    }
  }
}

#set page(
  paper: "a4",
  margin: (top: 38mm, bottom: 23mm, x: 20mm),
  header-ascent: 6mm,
  header: align(bottom, render-blocks(data.header)),
  footer: render-blocks(data.footer),
)

#for (index, blocks) in data.pages.enumerate() {
  if index > 0 { pagebreak() }
  render-blocks(blocks)
}
