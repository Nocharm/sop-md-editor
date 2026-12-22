# AI API 계약 (6단계)

6단계의 backend(`app/ai/` · `app/pairs/`)와 화면(`frontend/src/lib/api-ai.ts`)이 함께 보는 계약. 결정은 계획의 D71~D85, 판정은 모두 서버가 하고 화면은 서버가 보낸 칸만 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **모델은 사내 것뿐이고 사람이 누를 때만 부른다.** 저절로 도는 번역 · 확인은 없다. AI가 꺼져도(또는 답하지 않아도) 저장 · 검토 · 초안 확인과 버리기 · PDF · 얼림은 그대로 돈다.
- 읽기는 로그인한 누구나(D10). 초안 만들기 · 확인 · 버리기는 **그 언어 원문의 작성자**, 번역 확인 · 문제없음은 그 판 원문의 작성자 중 하나나 관리자, 모두 초안 판에서만.
- 시각은 ISO 8601(KST). 원문 글 · 프롬프트 · 답 · 토큰 · 모델 주소는 로그에 남기지 않는다 — 기능 · 모델 이름 · 걸린 시간 · 수 · 까닭 코드만.
- 거절은 `{"detail": {"code": …, …}}` — 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`).

## 표지

원문의 블록 표지 안에 산다: `{#b-x7k2 .ai-draft}` — AI가 쓰고 사람이 아직 확인하지 않은 블록(D73). 이 클래스 하나만 받고 다른 클래스가 든 것은 지금처럼 글로 본다. 표시는 사람이 **확인**할 때만 지워진다(글을 고쳐도 남는다 — 낱말 하나를 고친 것이 문단을 다 읽었다는 뜻은 아니다). 표시가 남은 판은 얼리지 못한다(`ai_draft`, 막음). 미리보기는 점선과 "AI" 꼬리표, PDF에는 찍히지 않는다.

표시는 표지가 아니라 **글을 따라간다.** 편집하다 표지가 글에서 떨어지면(가르기 · 글만 잘라 옮기기 · 되돌리기) 저장이 앞에 저장된 글과 견줘 그 글에 표시를 다시 단다 — 그래서 저장의 답(`id_edits`)에 표시가 들 수 있고, 원문을 쓰는 길은 모두 `write_source`를 지나며 답의 원문을 쓴다. 같은 표지가 표시 없이 남은 블록은 사람이 확인하거나 버린 것으로 본다.

## 꼴

```ts
type DocLang = "en" | "ko";

interface AiState {                                   // GET /api/ai/revisions/{id}
  is_on: boolean;                                     // 거짓이면 만들기 · 번역 확인을 그리지 않는다(초안 확인 · 문제없음은 그대로)
  can_check: boolean;                                 // 번역 확인 · 문제없음을 누를 수 있다
  drafts: { lang: DocLang; blocks: number; batches: string[][] }[];   // 내가 쓸 수 있는 언어만 — 번역 안 한 블록과 그 묶음(블록 표지)
  check: { seen: number; suspects: number; batches: string[][] };     // 묶음은 아직 안 본 짝
}

type DraftFailure = "no_reply" | "empty" | "same" | "language" | "long" | "marks" | "icons" | "links" | "shape" | "too_long" | "changed";

interface AiRunResult {                               // draft · check의 답
  rows: PairRow[];                                    // 바뀐 행만 — 짝 보기가 그 행을 바꿔 끼운다(GET …/pairs의 행과 같은 꼴)
  failed: { block_id: string; reason: DraftFailure }[];
  state: AiState;                                     // 남은 수와 묶음 — 화면이 세지 않는다
}

interface PairSuspect {
  id: number;
  verdict: "meaning" | "missing";
  en: string;                                         // 다른 낱말, 없으면 ""
  ko: string;
  note_en: string;                                    // 까닭 한 문장 — 화면 언어의 것을 보인다. 글로만 그린다(HTML 아님)
  note_ko: string;
  dismissed_by: Person | null;                        // "문제없음"을 누른 사람
}

// GET /api/revisions/{id}/pairs의 행(PairRow)에 더하는 칸
interface PairRowAi {
  chapter: string | null;                             // 윗 1단계 제목의 표지 — "이 장 확인"
  suspect: PairSuspect | null;                        // 지금 두 글의 해시에 남은 의심
}
// 행의 en · ko(PairCell)에 더하는 칸: hash: string(그 블록 글의 해시) · is_draft: boolean · can_draft: boolean(번역 안 한 블록이고 내가 쓸 수 있다)
```

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `GET /api/ai/revisions/{id}` | | `AiState` | |
| `POST /api/ai/revisions/{id}/draft` | `{lang, block_ids: string[], run: string}` — 한 묶음(서버가 나눠 준 것). 같은 `run`(화면이 만든 임의 글, 40자까지)의 첫 쓰기만 저장 기록 `ai_draft`(넣기 전 글)를 남긴다 | `AiRunResult` | `ai_off` 409 · `ai_busy` 503 · `ai_unavailable {reason: timeout \| refused \| bad_reply}` 503 · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_author` 403 |
| `POST /api/ai/revisions/{id}/check` | `{block_ids: string[]}` | `AiRunResult` | 위와 같고 `not_allowed` 403(작성자 · 관리자가 아님) |
| `PATCH /api/ai/pair-checks/{id}` | `{dismissed: boolean}` | `{rows: PairRow[], state: AiState}` | `pair_check_not_found` 404 · `not_allowed` 403 |
| `POST /api/revisions/{id}/sources/{lang}/drafts` | `{action: "confirm" \| "discard", blocks: {block_id, hash}[]}` — 화면에서 본 글의 해시 | `{rows: PairRow[], changed: string[], state: AiState}` — 그사이 바뀐 블록은 건너뛰고 `changed`에 | `revision_not_draft` 409 · `not_author` 403. **AI가 꺼져도 된다** |
| `GET /api/admin/ai` | | `{is_on, problems: string[], models: {name, last_ok_at, last_failed_at, last_code}[], days: 30, uses: {feature, calls, items, failed: {[reason]: number}, median_ms, tokens}[]}` | `not_admin` 403 |
| `POST /api/admin/ai/test` | `{model: string \| null}` | `{ok, code, model, latency_ms}` | `not_admin` 403 |

## 규칙

- **대상은 번역 안 한 블록뿐**(D78): 그 언어에 없는 블록, 문서를 만든 언어가 아닌 쪽에서 글이 똑같고 번역할 글자가 있는 블록, `pair_wrong_lang`에 걸리고 글자의 절반 넘게 다른 언어인 블록. 사람이 쓴(반쯤 옮긴 것까지) 글은 건드리지 않는다. 장 이름은 AI 없이 템플릿의 그 언어 이름으로(표시 없이).
- **모델과는 글 조각만 오간다**(D76) — 표 모양 · 병합 · 조항 번호 · 목록 머리 · 아이콘 자리 · 상자 id는 서버가 지킨다. 걸린 조각만 까닭과 함께 한 번 더 묻고, 그래도 걸리면 그 블록은 넣지 않고 `failed`에. 블록은 통째로 넣거나 안 넣는다. 숫자만 다른 것은 넣고 짝 검사 `pair_numbers` 경고로 보인다.
- **한 요청 = 한 묶음**(D79 — 2,000자 · 40조각, 큰 블록 하나는 서버가 나눠 묻고 다 모였을 때만 넣는다). 화면은 묶음을 둘씩 차례로 보내고, `ai_busy`면 10초 뒤 다시, `ai_unavailable`이면 멈추고 까닭을 보인다. 화면이 끊으면(멈춤 · 떠남) 서버도 1초 안에 모델 연결을 끊는다.
- **번역 확인의 결과는 두 글의 해시에 붙는다**(D80) — 어느 한쪽이라도 바뀌면 그 결과는 저절로 안 쓰이고 "안 본 짝"이 된다. 열쇠가 (문서, 해시)라 다음 판에서 글이 그대로면 다시 묻지 않는다. 의심이 없는 짝에는 아무 표시도 하지 않는다.
- **의심은 셋째 무게 `suspect`**(D81) — 얼림을 막지 않고 경고 수에도 들지 않는다. 검사 알약의 수도 따로.
- nginx `location /api/ai/`는 270초, 나머지는 `/api/`와 같다.

## 까닭 코드

| 코드 | 뜻 |
|---|---|
| `no_reply` | 모델의 답에 그 조각이 없다 |
| `empty` · `same` | 빈 답 · 원문을 그대로 돌려줌 |
| `language` | 옮긴 글이 그 언어가 아니다 |
| `long` | 원문의 4배 + 80자를 넘는다 |
| `marks` | 원문에 없던 목록 · 제목 표시 · HTML · 코드 글 · 표지 |
| `icons` · `links` | 아이콘의 열쇠나 차례 · 링크 주소가 다르다 |
| `shape` | 넣었더니 다른 블록이 바뀌거나 새 막음이 생긴다 |
| `too_long` | 블록 하나가 8,000자를 넘는다 |
| `changed` | 그사이 두 글 가운데 하나가 바뀌었다 — 다시 누르면 된다 |
