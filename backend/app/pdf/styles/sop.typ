// SOP 인쇄 꼴 — doc.json(세트마다 문서 나무 · 초안 여부 · 그림 파일 자리)을 읽어 세트마다 쪽 틀을 두고 lib.typ가 본문을 그린다.
// 세트는 받은 차례로(두 언어면 영어 → 한국어, D28) — 세트마다 새 쪽 · 그 세트 머리의 머리말 · 쪽 번호 1부터 · "쪽 / 그 세트의 쪽 수", DRAFT 물자국은 모든 쪽.
// 임시 인쇄 꼴 — 회사 템플릿 원본(설계 §8-1)이 오면 이 파일을 바꾼다

#import "lib.typ": begin-set, count-set-pages, end-set, pick-lang, render-blocks

#let data = json("doc.json")
#let field(tree, key) = tree.meta.at(key, default: "")

#set document(title: field(data.sets.first().tree, "title")) // 문서 제목은 첫 세트의 제목
#set text(font: ("Pretendard", "NanumGothic", "Noto Sans KR"), fallback: false, size: 10pt)
#set page(
  paper: "a4",
  margin: (top: 30mm, rest: 20mm),
  background: if data.draft { rotate(-45deg, text(72pt, fill: luma(88%))[DRAFT]) },
)

#for (i, s) in data.sets.enumerate() {
  let tree = s.tree
  set text(lang: pick-lang(tree))
  set page(
    header: table(
      columns: (auto, 1fr, auto),
      stroke: 0.5pt,
      inset: 5pt,
      align: horizon,
      field(tree, "doc_no"), field(tree, "title"), "Rev. " + field(tree, "rev"),
    ),
    footer: context align(center, [#counter(page).display() / #count-set-pages(i)]),
  )
  begin-set()
  render-blocks(tree.blocks, (files: data.files, index: i, targets: s.targets))
  end-set(i)
}
