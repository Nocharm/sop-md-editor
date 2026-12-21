// SOP 인쇄 꼴 — doc.json(문서 나무 · 초안 여부 · 그림 파일 자리)을 읽어 쪽 틀을 두고 lib.typ가 본문을 그린다.
// 임시 인쇄 꼴 — 회사 템플릿 원본(설계 §8-1)이 오면 이 파일을 바꾼다

#import "lib.typ": render-blocks

#let data = json("doc.json")
#let tree = data.tree
#let field(key) = tree.meta.at(key, default: "")
// 머리의 lang은 사람이 쓴 글이다 — Typst가 모르는 값이면 조판이 멈추므로 아는 언어만 넘긴다
#let lang = if tree.lang in ("ko", "en") { tree.lang } else { "en" }

#set document(title: field("title"))
#set text(font: ("Pretendard", "NanumGothic", "Noto Sans KR"), fallback: false, size: 10pt, lang: lang)
#set page(
  paper: "a4",
  margin: (top: 30mm, rest: 20mm),
  header: table(
    columns: (auto, 1fr, auto),
    stroke: 0.5pt,
    inset: 5pt,
    align: horizon,
    field("doc_no"), field("title"), "Rev. " + field("rev"),
  ),
  footer: context align(center, [#counter(page).display() / #counter(page).final().first()]),
  background: if data.draft { rotate(-45deg, text(72pt, fill: luma(88%))[DRAFT]) },
)

#render-blocks(tree.blocks, data.files)
