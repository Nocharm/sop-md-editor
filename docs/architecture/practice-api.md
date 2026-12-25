# 연습 문서 API 계약

backend(`app/practice/`)와 화면(튜토리얼)이 함께 보는 계약. 결정은 설계 §15 S36. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 연습 문서는 **한 사람에 하나**이고(`documents.practice_of`) 부른 사람의 것만 만든다. 여느 문서와 같은 표 · 같은 API · 같은 화면을 쓴다.
- 시작과 "처음부터 다시"는 같은 길이다 — 앞의 연습 문서는 사라지고 **새 id**가 온다. 열려 있던 옛 화면은 404를 받는다.
- 작성자 연습은 그 사람이 두 언어의 작성자이고 연습 동료가 의견 둘(수정 제안 · 의견)을 남긴 열린 차수가 있다. 검토자 연습은 연습 동료가 작성자이고 그 사람이 검토자다. 연습 동료(`practice:partner`)는 직원이 아니다.

## 꼴

```ts
type PracticeRole = "author" | "reviewer";

// RevisionOut에 더하는 칸 — 부른 사람의 연습 문서일 때만, 남의 것이거나 회사의 문서면 null
// RevisionOut.practice: Practice | null
interface Practice {
  role: PracticeRole;
  lang: "ko" | "en";             // 주로 쓰는 언어 — 의견과 직접 입력한 번호는 이 언어에, 제안된 번역과 다른 수는 다른 언어에 있다
}
```

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `POST /api/practice` | `{role: PracticeRole, lang: "ko" \| "en"}` | 201 `{document_id: number, revision_id: number}` | 422(맞지 않는 값) |

## 빠지는 곳

- 문서 목록 · 번호로 찾기 · 내 할 일 · 나에게 온 검토
- 사용량 — 표에서 읽는 수(새 문서 · 확정 · 멈춘 문서 · 사람마다의 문서)와 세는 기능 모두. 문서가 길에 적히지 않는 흐름도 그리기와 앱을 연 것은 세어진다
- 메일 — 알림도 쌓지 않는다
- EQUIS — 묻지 않고 `equis` · `equis_match`는 null이다
- 문서 번호의 겹침 — 모두 같은 번호(`SOP-PRACTICE`)를 쓰고, 회사의 번호와 견주지 않는다
- 아이콘을 쓰는 문서의 수

연습 문서에는 다른 사람을 들일 수 없다 — 검토자를 더하거나 작성자를 바꾸면 409 `practice_only`.
