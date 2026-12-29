# 미리보기 답의 글자 자리

미리보기에서 누른 글자로 원문의 커서를 옮기고, 커서의 낱말을 두 칸에 표시하는 데 쓰는 `texts`(설계 §15 S38). 미리보기 답(`POST /api/revisions/{id}/preview` · 들여오기 미리보기)의 나머지 칸은 `app/checks/router.py` `PreviewOut`과 `frontend/src/lib/api-preview.ts`에, 표의 폭은 [`table-api.md`](table-api.md)에 있다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

```ts
interface TextPlace {                // 답의 texts — 글이 있는 블록마다 하나, 문서 차례(목록 · 인용 · 상자 안까지)
  line: number;                      // 블록의 첫 줄(0부터) — 그린 요소의 data-line
  length: number;                    // 보이는 글의 길이
  spans: [at, size, from, to][];     // 보이는 글의 자리 · 길이 → 원문의 처음 · 끝
}
```

- 자리는 모두 UTF-16이고, 원문은 그 요청에 보낸 글이다. 그 뒤 친 글은 화면이 따라가 옮긴다(`use-preview.ts`).
- **보이는 글**은 검토의 블록 글과 같은 규칙이다([`review-api.md`](review-api.md) — 표의 칸 사이 `\t`, 줄 사이 `\n`, `<br>`은 `\n`). 화면은 `block-text.ts`로 같은 글을 읽는다.
- `size === to - from`이면 글자마다 맞고, 다르면(`&amp;` · 풀어 쓴 주소) 양 끝만 맞는다. 어느 조각에도 들지 않는 원문은 보이지 않는 표시(`**` · 링크의 주소 · 표지)다.
- 서버가 자리를 모르는 블록과 흐름도는 답에 없다. 화면이 그린 글의 길이가 `length`와 다르면(이름표의 번호가 새로 매겨진 링크) 그 블록은 쓰지 않는다. 두 경우 모두 화면은 그 줄의 머리로 간다.
