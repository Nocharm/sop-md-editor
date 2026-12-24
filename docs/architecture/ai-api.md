# AI API 계약 (6단계)

6단계의 backend(`app/ai/` · `app/pairs/`)와 화면(`frontend/src/lib/api-ai.ts`)이 함께 보는 계약. 결정은 계획의 D71~D85, 판정은 모두 서버가 하고 화면은 서버가 보낸 칸만 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **모델은 사내 것뿐이고 사람이 누를 때만 부른다.** 저절로 도는 번역 · 확인은 없다. AI가 꺼져도(또는 답하지 않아도) 저장 · 검토 · 초안 확인과 버리기 · PDF · 얼림은 그대로 돈다.
- 읽기는 로그인한 누구나(D10). 초안 만들기 · 확인 · 버리기는 **그 언어 원문의 작성자**, 번역 확인 · 문제없음 · 점검 보고서의 도움은 그 판 원문의 작성자 중 하나나 관리자, 모두 초안 판에서만.
- 시각은 ISO 8601(KST). 원문 글 · 프롬프트 · 답 · 토큰 · 모델 주소는 로그에 남기지 않는다 — 기능 · 모델 이름 · 걸린 시간 · 수 · 까닭 코드만.
- 거절은 `{"detail": {"code": …, …}}` — 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`).

## 표지

원문의 블록 표지 안에 산다: `{#b-x7k2 .ai-draft}` — AI가 쓰고 사람이 아직 확인하지 않은 블록(D73). 표지가 받는 클래스는 이것과 제목의 `.no-number`(번호 없음, 설계 S9) 둘뿐이고 — 함께 있으면 차례는 상관없다 — 다른 클래스가 든 것은 글로 본다. 초안을 넣고 확인하고 버려도 `.no-number`는 그대로다. 표시는 사람이 **확인**할 때만 지워진다(글을 고쳐도 남는다 — 낱말 하나를 고친 것이 문단을 다 읽었다는 뜻은 아니다). 표시가 남은 판은 얼리지 못한다(`ai_draft`, 막음). 미리보기는 점선과 "AI" 꼬리표, PDF에는 찍히지 않는다.

표시는 표지가 아니라 **글을 따라간다.** 편집하다 표지가 글에서 떨어지면(가르기 · 글만 잘라 옮기기 · 되돌리기) 저장이 앞에 저장된 글과 견줘 그 글에 표시를 다시 단다 — 그래서 저장의 답(`id_edits`)에 표시가 들 수 있고, 원문을 쓰는 길은 모두 `write_source`를 지나며 답의 원문을 쓴다. 같은 표지가 표시 없이 남은 블록은 사람이 확인하거나 버린 것으로 본다.

## 꼴

```ts
type DocLang = "en" | "ko";

interface AiState {                                   // GET /api/ai/revisions/{id}
  is_on: boolean;                                     // 거짓이면 만들기 · 번역 확인을 그리지 않는다(초안 확인 · 문제없음은 그대로)
  can_check: boolean;                                 // 번역 확인 · 문제없음을 누를 수 있다
  drafts: { lang: DocLang; blocks: number; batches: string[][] }[];   // 내가 쓸 수 있는 언어만 — 번역 안 한 블록과 그 묶음(블록 표지). 아래 "남은 일"
  check: AiCheckState;
}

interface AiCheckState {                              // 모든 수는 권한과 상관없이 센 값이다 — 본 짝 + 안 본 짝 + 못 묻는 짝의 합 = 두 원문의 블록 짝 모두
  seen: number;                                       // 본 짝(의심이 없는 것도)
  suspects: number;                                   // 닫지 않은 의심
  unseen: number;                                     // 안 본 짝 — 글이 바뀐 것 · 지금보다 옛 프롬프트 판의 ok도. batches가 비어도 이것으로 "다 봤다"(0)와 "이제 물을 수 없다"(0보다 큼)를 가른다
  skipped: Record<string, number>;                    // 묻지 않는 짝 — missing · same_text · other_kind · other_shape · draft · too_long, 0인 까닭은 없다
  batches: string[][];                                // 물을 수 있는 사람(can_check)에게만 — 안 본 짝의 묶음(블록 표지)
}

type DraftFailure = "no_reply" | "empty" | "same" | "language" | "long" | "marks" | "icons" | "links" | "shape" | "too_long" | "changed";

interface AiRunResult {                               // draft · check의 답
  rows: PairRow[];                                    // 바뀐 행만 — 짝 보기가 그 행을 바꿔 끼운다(GET …/pairs의 행과 같은 꼴). 까닭이 changed인 행도 지금 글로 온다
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
  dismissed_by: Person | null;                        // "이상 없음"을 누른 사람 — 닫은 의심도 행에 남아 되돌릴 수 있다
  dismissed_at: string | null;                        // 닫은 때(ISO, KST)
}

interface ReportHelp {                                // POST /api/ai/revisions/{id}/report — 제안만 한다. 아래 "점검 보고서의 도움"
  summary: { ko: string; en: string } | null;         // 어디에 어떤 할 일이 몰려 있는지 한두 문장
  fixes: ReportFix[];                                 // 열둘까지, 문단마다 하나
  terms: ReportTerm[];                                // 여섯까지
  failed: "timeout" | "refused" | "bad_reply" | null; // 두 물음 가운데 하나를 못 받은 까닭 — 나머지는 들어 있다
}

interface ReportFix {
  block_id: string;
  lang: DocLang;                                      // 고칠 쪽
  hash: string;                                       // 물을 때의 두 글 — 그 뒤 바뀌었으면 조각 고치기가 쓰지 않는다
  partner_hash: string;
  note: { ko: string; en: string };                   // 까닭 한 문장 — 글로만 그린다. 모델이 그 언어로 쓰지 않았으면 ""
  before: string[];                                   // 그 쪽 문단의 글 조각 모두(지금 글)
  texts: string[];                                    // 고친 뒤의 조각 모두 — PUT /api/revisions/{id}/sources/{lang}/blocks/{block_id}/pieces에 그대로 보낸다
}

interface ReportTerm {
  ko: string;
  en: string[];                                       // 이 문서에서 쓴 영어 이름들, 많이 쓴 것부터
  places: { block_id: string; en: string; number: string }[];   // 그 용어가 선 문단과 거기서 쓴 이름, 조항 번호 — 스물까지
}

// GET /api/revisions/{id}/pairs의 행(PairRow)에 더하는 칸
interface PairRowAi {
  chapter: string | null;                             // 이 행이 든 장 제목의 블록 표지 — 바로 위 1단계 제목, 장 제목 행은 제 자신. 머리 행과 첫 장 앞은 null. "이 장 확인"
  suspect: PairSuspect | null;                        // 지금 두 글의 해시에 남은 의심
}
// 행의 en · ko(PairCell)에 더하는 칸: hash: string(그 블록 글의 해시) · is_draft: boolean · can_draft: boolean(번역 안 한 블록이고 내가 쓸 수 있다)
```

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `GET /api/ai/revisions/{id}` | | `AiState` | |
| `POST /api/ai/revisions/{id}/draft` | `{lang, block_ids: string[], run: string}` — 한 묶음(서버가 나눠 준 것). 같은 `run`(화면이 만든 임의 글, 40자까지)의 첫 쓰기만 저장 기록 `ai_draft`(바꾸기 전 글)를 남긴다 | `AiRunResult` | `ai_off` 409 · `ai_busy` 503 · `ai_unavailable {reason: timeout \| refused \| bad_reply}` 503 · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_author` 403 |
| `POST /api/ai/revisions/{id}/check` | `{block_ids: string[]}` — `state.check.batches`의 한 묶음(20개까지) | `AiRunResult` — `failed`의 까닭은 `no_reply`(답에 없어 안 본 채) · `changed`(그사이 글이 바뀌었거나 이제 물을 짝이 아님) · `too_long`(짝 하나가 8,000자를 넘음)뿐. 묻는 사이 판이 얼면 결과는 남기고 답은 `revision_not_draft` | `ai_off` 409 · `ai_busy` 503 · `ai_unavailable {reason}` 503 · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_allowed` 403(그 판 원문의 작성자도 관리자도 아님) |
| `POST /api/ai/revisions/{id}/report` | | `ReportHelp` — 아무것도 쓰지 않는다 | `ai_off` 409 · `ai_busy` 503 · `ai_unavailable {reason}` 503(물은 것이 모두 안 됐을 때만) · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_allowed` 403 |
| `PATCH /api/ai/pair-checks/{id}` | `{dismissed: boolean}` — `suspect.id` | `{rows: PairRow[], state: AiState}` — 그 의심이 선 행 모두 | `pair_check_not_found` 404(없거나 의심이 아닌 줄) · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_allowed` 403. **AI가 꺼져도 된다** |
| `POST /api/revisions/{id}/sources/{lang}/drafts` | `{action: "confirm" \| "discard", blocks: {block_id, hash, partner_hash}[]}` — 화면에서 나란히 본 두 글의 해시(행의 두 칸에 있다), 2,000개까지. `partner_hash`는 다른 언어의 칸, 그 칸이 `null`이면 `null` — **빠뜨리면 422** | `{rows: PairRow[], changed: string[], state: AiState}` — 그사이 바뀐 블록은 건너뛰고 `changed`에. rows는 보낸 블록 모두의 지금 행(건너뛴 것도, 지워진 블록은 빠진다) | `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_author` 403. **AI가 꺼져도 된다** |
| `GET /api/admin/ai` | | `{is_on, is_private_only: boolean, problems: string[], models: {name, state: "ok" \| "failed" \| "unused", median_ms, last_ok_at, last_failed_at, last_code}[], days: 30, uses: {feature, calls, items, failed: {[reason]: number}, median_ms, tokens}[]}` | `not_admin` 403 |
| `POST /api/admin/ai/test` | `{model: string \| null}` | `{ok, code, model, latency_ms}` | `not_admin` 403 |

## 남은 일 · 행의 AI 칸

- `drafts`에는 **내가 쓸 수 있는 언어가 모두** 온다 — 남은 블록이 0이어도, AI가 꺼져도. 화면은 이 목록에 있는 언어에만 확인 · 버리기를 보인다. 한 언어뿐인 판과 초안이 아닌 판은 빈 목록이고, 관리자라도 남의 원문의 언어는 오지 않는다.
- `batches`는 남은 블록을 **모두** 담는다(`blocks` = 그 합). 답의 `state`에서 빠진 블록은 끝난 것이다 — 이 묶음이 넣었거나, 다른 묶음 · 다른 탭 · 사람이 옮겼다. 못 만든 블록은 남아 있어 다시 누를 수 있다. 다른 묶음이 아직 답을 기다리는 블록도 남은 것으로 온다.
- 그 언어에 **없는 블록**의 칸은 지금처럼 `null`이라 `can_draft`를 실을 곳이 없다 — 그 표지가 `drafts[].batches`에 있으면 초안을 만들 수 있다. 있는 블록은 두 곳이 늘 같다.
- `hash`는 화면에 보이는 블록 **글**의 것이다(표는 칸을 가르고, 흐름도는 상자 · 화살표 글). 조항 번호는 들지 않아 위에 조항이 생겨 번호가 밀려도 그대로고, 두 언어의 같은 글은 해시도 같다. 문서 안 링크의 이름표가 따라가는 번호는 가리킨 표지로 든다 — 번호만 밀리면 그대로고, 다른 조항을 가리키게 고치면 달라진다. **글이 아닌 것은 들지 않는다** — 아이콘, 합쳐진 칸의 모양(칸 수가 같으면), 화살표가 잇는 상자와 상자의 종류 · 자리, 제목 단계, 그림 파일, 링크 주소, 굵게. 그래서 그것만 바뀐 글은 확인 · 버리기가 막지 않고 번역 확인의 결과도 그대로다(그것은 짝 검사가 본다).
- 초안이 들어가면 그 아래 행들의 `line`이 밀린다. 그 행들은 `rows`에 싣지 않으니(긴 문서에서 묶음마다 수백 행이다), 줄로 옮겨 가기 전에 짝 보기를 다시 읽는다.
- `ai_busy` · `ai_unavailable`은 503이지만 `detail.code`가 늘 있다 — 코드가 없는 503은 앞단(nginx)의 것이고 서버가 했는지 모른다.

## 번역 확인 (A6)

- **`state.check`** — 수 넷(`seen` · `suspects` · `unseen` · `skipped`)은 누가 읽어도 같고, `batches`(안 본 짝의 묶음, 블록 표지, 두 쪽 4,000자 · 20짝씩)는 **물을 수 있는 사람(`can_check`)에게만** 온다. 얼림 확인 창의 "의심 n · 안 본 짝 n"은 `GET /api/ai/revisions/{id}`의 `check.suspects` · `check.unseen`으로 그린다(얼림은 이 수로 막히지 않는다). **지금 글을 AI가 본 짝이 하나도 없으면(`check.seen`이 0이면) 안 본 짝은 알리지 않는다 — 번역 확인을 쓰지 않는 사람의 얼림마다 창이 하나 더 뜨지 않게. 의심이 있으면 그것은 늘 알린다.** 얼림 응답에는 경고 목록이 없어 따로 길을 만들지 않았다. 서버는 보낸 묶음의 크기도 다시 본다 — 4,000자 · 20짝을 넘으면 나눠 차례로 묻는다.
- **행의 `suspect`** — 지금 두 글의 해시에 남은 의심(닫은 것 포함). 의심이 없는 짝에는 `null`이고 아무 표시도 하지 않는다(머리에 "본 짝 n"만). 두 글 가운데 하나라도 바뀌면 다른 열쇠가 되어 의심이 저절로 사라지고 그 짝은 "안 본 짝"이 된다. 다음 판에서 글이 그대로면 결과도 그대로다.
- **묻지 않는 짝**(`skipped`): `missing`(짝 없음 — 한쪽에만 있는 블록) · `same_text`(글이 같음) · `other_kind`(종류가 다름, 번역이 아닌 코드 글도) · `other_shape`(표 모양이 다름) · `draft`(확인 안 한 초안) · `too_long`(두 쪽 합이 8,000자를 넘음). 이 짝들은 `batches` · `seen` · `unseen`에 들지 않는다. 한쪽 글이 빈 짝은 묻는다.
- **프롬프트 판**: 지금(`llm.PROMPT_VERSIONS`)보다 낮은 판으로 얻은 `ok`는 안 본 짝(`unseen`)으로 센다 — 프롬프트를 고친 뒤 같은 문서로 다시 잴 수 있고, 다시 물으면 새 판으로 덮는다. 옛 판의 의심은 다시 물을 때까지 그대로 보인다. 모델 이름이 바뀐 것은 따지지 않는다.
- **미리보기 · 검사 모음**에는 무게 `suspect`인 `ai_suspect`(`args`: `mine` · `other` = 다른 낱말, 없으면 `—`)가 든다. 친 글의 해시로 보니 글을 고치면 사라지고, 닫은 의심은 내지 않으며, 얼림을 막지 않고 경고 수에도 들지 않는다. `severity`는 이제 `"block" | "warn" | "suspect"`다 — 알약 · `groupChecks`가 셋으로 가른다.
- **닫기 · 되돌리기**는 그 판(문서의 마지막 판, 초안)의 원문 작성자 중 하나나 관리자가 한다. 얼린 · 발행된 판에서는 새로 닫을 수 없다(읽기만). 이미 닫힌 것을 또 닫아도 처음 닫은 사람 · 때가 남는다. 글이 같은 짝이 여러 블록이면 한 번의 닫기가 그 블록들에 모두 선다(`rows`가 모두 온다).
- 모델이 말한 다른 낱말(`en` · `ko`)이 그 글에 없으면 낱말만 빈 글로 버리고 의심은 남는다. 까닭 글(`note_en` · `note_ko`)은 HTML · 링크 · 보이지 않는 글자를 걷고 300자에서 자른 글로만 온다.
- 답의 열쇠가 모르는 것이거나 겹치거나, 말한 낱말이 제 짝의 글에 없고 빠진 열쇠가 있거나 다른 짝의 글에 있으면(판정이 한 칸 밀린 답) 그 답을 하나도 쓰지 않고 새 열쇠로 모두 한 번 더 묻는다. 그래도 그러면 모두 `no_reply`다. 답에 빠진 짝은 `no_reply`로 안 본 채 남아 다시 누르면 다시 묻는다.

## 점검 보고서의 도움 (설계 §15 S16)

- **사람이 누를 때만 묻고 제안만 한다.** 넣는 것은 사람이 조각 고치기(`PUT …/pieces`)로 하고, 거기서 두 글의 해시와 문서의 짜임을 다시 본다. 관리 화면의 사용량에는 물음마다 한 줄 — `report` · `report_terms`.
- 물음은 둘이고 차례로 묻는다(한 사람의 한 번이 사내 모델의 자리를 하나만 쓴다). 첫째는 요약과 수정안(`prompts/correct.md`), 둘째는 용어(`prompts/terms.md`)다. 요청 전체는 240초이고, 첫째가 늦어도 둘째를 물을 시간(80초)은 남겨 둔다. **하나가 안 되면** 그 까닭을 `failed`에 적고 나머지를 준다. 첫 물음의 차례가 오지 않으면 `ai_busy`다.
- **수정안은 앱이 얹어 본 것만 온다.** 보내는 것은 `pair_numbers` · `pair_units` · 닫지 않은 의심에서 고른 조각 24개까지(종류를 번갈아)와 같은 장에서 그 값이 선 다른 문단 셋까지다. 모델은 어느 쪽을 고칠지와 그 조각의 새 글을 말하고(모르면 `none`), 앱은 초안과 같은 확인(표시 · 아이콘 · 링크 · 언어 · 길이)을 지난 글을 그 자리에 넣어 그 행의 짝 검사를 다시 돌린다(문서 안 링크는 두 언어의 이름표가 적힌 그대로 오간다 — 옮기는 것이 아니라 그 언어의 글을 고치는 것이라 번호로 바꾸지 않는다) — 알린 문제가 사라지고 새 문제가 없을 때만 싣는다. 의심은 글이 조금만 바뀌어도 사라지니, 모델이 짚었던 그 낱말이 없어졌는지로 본다. 표의 두 칸이 틀렸으면 둘을 함께 고친 것이 수정안 하나다.
- **요약은 보낸 데이터에 있는 수만 말할 때 온다** — 없는 장이나 수를 말하면 `null`이다.
- **용어는 문서에 정말 있는 것만 온다** — 한국어 용어가 짝 둘 이상에 서고(조사는 떼고 본다), 영어 이름마다 그 용어가 든 짝의 영어에 있고, 그런 이름이 둘 이상일 때. 단수와 복수 · 대소문자만 다른 것은 한 이름이고, 더 긴 이름 속에 든 것은 세지 않는다. 묻는 짝은 짧은 글(언어마다 200자)로 8,000자까지이며, 긴 문서에서는 옮긴 말이 갈린 듯한 낱말이 든 것부터 고른다. `places`는 묻지 않은 짝까지 문서 전체에서 찾는다.
- 남은 것이 하나도 없는 보고서는 첫 물음을, 짝이 둘이 안 되는 문서는 둘째 물음을 하지 않는다.

## 규칙

- **대상은 번역 안 한 블록뿐**(D78): 그 언어에 없는 블록, 그리고 문서를 만든 언어가 아닌 쪽에서 글이 똑같고 번역할 글자가 있는 블록과 `pair_wrong_lang`에 걸리고 글자의 절반 넘게 다른 언어인 블록. **문서를 만든 언어 쪽은 없는 블록뿐이다** — 원본에 든 다른 언어 문장(지침서 제목)을 덮을 길을 두지 않는다. 사람이 쓴(반쯤 옮긴 것까지) 글은 건드리지 않는다. **표의 칸 · 흐름도의 글은 하나하나 본다** — 바꾸는 것은 셋뿐이다: 빈 칸, 다른 언어와 글이 똑같은 칸, 그 언어의 글자는 하나도 없이 다른 언어로만 적힌 칸(옛 사본). 그 밖은 `N/A` · `5 L`이든 수만 다른 칸이든 사람이 쓴 것으로 보고 그대로 둔다(수가 다르면 `pair_numbers`가 그 행에 알린다). 장 이름은 AI 없이 템플릿의 그 언어 이름으로, 옮길 글자가 없는 블록("10 mg" · 캡션 없는 그림)은 다른 언어의 글 그대로(둘 다 표시 없이). 확인하지 않은 초안에서는 옮기지 않는다. 대상은 요청마다 서버가 지금 글로 다시 고른다 — 보낸 블록이 이제 대상이 아니면 `changed`.
- **확인 · 버리기는 화면에서 나란히 본 두 글에만 한다**(D74). 이쪽이든 다른 언어든 해시가 다르면 `changed`로 건너뛴다 — 초안을 읽는 사이 원문이 "끈다"에서 "끄지 않는다"로 바뀌었을 수 있다. 버리기 전 글은 그때마다 저장 기록 `ai_draft`로 남는다(사람이 고친 초안일 수 있다). 되돌리면 다른 블록이 바뀌는 블록과 다른 언어에서 사라진 블록의 버리기도 `changed`. 버리기는 다른 언어의 사본으로 돌아가고 표시도 없어진다 — 이쪽 언어에 없던 블록이었어도 지우지 않고 사본이 남는다. **이미 확인된 블록의 버리기는 해시가 같아도 `changed`**(다른 탭에서 확인한 글을 버리지 않게), 이미 확인된 블록의 확인은 된 것으로 본다.
- **모델과는 글 조각만 오간다**(D76) — 표 모양 · 병합 · 조항 번호 · 목록 머리 · 아이콘 자리 · 상자 id는 서버가 지킨다. 걸린 조각만 까닭과 함께 한 번 더 묻고, 그래도 걸리면 그 블록은 넣지 않고 `failed`에. 블록은 통째로 넣거나 안 넣는다. 숫자나 단위만 다른 것은 한 번 더 물은 뒤 넣고 짝 검사 `pair_numbers` · `pair_units` 경고로 보인다. 문서 안 링크는 아이콘처럼 통째로 한 조각이다 — 이름표를 가리킨 조항의 번호로 바꿔 보내고(`[세척 단계](#b-…)` → `[5.3.2](#b-…)`), 초안에도 그 꼴로 들어간다. 번역 확인에 보내는 글에서도 두 언어 모두 그 번호로 보인다. 번호가 없는 곳(표 · 그림)을 가리킨 링크는 이름표를 옮긴다.
- **한 요청 = 한 묶음**(D79 — 2,000자 · 40조각이라 `block_ids`는 40개까지, 큰 블록 하나는 서버가 나눠 묻고 다 모였을 때만 넣는다). 화면은 묶음을 둘씩 차례로 보내고, `ai_busy`면 10초 뒤 다시, `ai_unavailable`이면 멈추고 까닭을 보인다. 화면이 끊으면(멈춤 · 떠남) 서버도 1초 안에 모델 연결을 끊는다.
- **번역 확인의 결과는 두 글의 해시에 붙는다**(D80) — 어느 한쪽이라도 바뀌면 그 결과는 저절로 안 쓰이고 "안 본 짝"이 된다. 열쇠가 (문서, 해시)라 다음 판에서 글이 그대로면 다시 묻지 않는다. 의심이 없는 짝에는 아무 표시도 하지 않는다.
- **의심은 셋째 무게 `suspect`**(D81) — 얼림을 막지 않고 경고 수에도 들지 않는다. 검사 알약의 수도 따로.
- nginx `location /api/ai/`는 270초, 나머지는 `/api/`와 같다.

## 까닭 코드

| 코드 | 뜻 |
|---|---|
| `no_reply` | 모델의 답에 그 조각이 없다 — 또는 답의 항목들이 뒤섞여(보내지 않은 열쇠 · 같은 열쇠 둘 · 빠진 것이 있는데 다른 조각도 안 맞음) 어느 조각의 것인지 믿을 수 없다 |
| `empty` · `same` | 빈 답(`&nbsp;`뿐인 것도) · 원문을 그대로 돌려줌 |
| `language` | 옮긴 글이 그 언어가 아니다 — 그 언어의 글자가 하나도 없거나, 다른 언어가 남았거나, 원문에 없던 한자 · 가나 · 키릴 글자가 들었다 |
| `long` | 원문의 4배 + 80자를 넘는다 |
| `marks` | 원문에 없던 목록 · 제목 표시 · HTML · 코드 글 · 표지 · 보이지 않는 글자(`&#x202E;`처럼 글자 참조로 적은 것도 — 화면에 보일 글자로 푼 뒤에 본다) |
| `icons` · `links` | 아이콘의 열쇠나 차례 · 링크 주소가 다르다(번호가 이름표인 문서 안 링크는 그 번호까지, 보이지 않는 링크 제목을 새로 붙인 것, 참조식 링크 `[기준서][std]`를 빠뜨리거나 다른 이름으로 바꾼 것도) |
| `shape` | 넣었더니 다른 블록이 바뀌거나 새 막음이 생긴다 — 참조식 링크의 정의(`[std]: 주소`)가 이쪽 원문에 없어 글자로 남는 것도 |
| `too_long` | 블록 하나가 8,000자를 넘거나, 나눠 물어도 한 요청의 시간(240초) 안에 다 모이지 않거나, 넣으면 원문이 글자 수 한도(50만 자)를 넘는다 |
| `changed` | 그사이 두 글 가운데 하나가 바뀌었다 — 다시 누르면 된다. 드물게는 여러 블록이 서로 얽혀 한 요청에서 다 가려내지 못했을 때도(원문을 다시 해석하는 횟수에 상한이 있다) |