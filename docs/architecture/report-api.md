# 점검 보고서 · 한 문단 보기 API 계약

backend(`app/checks/report.py` · `app/pairs/`)와 화면(`frontend/src/lib/api-report.ts`)이 함께 보는 계약. 결정은 설계 §15 S16(점검 보고서) · S17(AI 초안을 한 문단씩). 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서. 보고서의 AI 도움은 [`ai-api.md`](ai-api.md) "점검 보고서의 도움".

- **보고서의 막음은 확정이 거절하는 까닭과 같은 것이다** — 확정(`POST /api/revisions/{id}/freeze`)과 보고서가 같은 함수로 모은다(`app/documents/freeze_checks.py`). 막음이 0이면 확정된다. 그 위에 경고와 닫지 않은 AI 의심을 더한다.
- 저장된 글로 낸다 — 편집기에서 치는 중인 글은 들지 않는다. 읽기는 로그인한 누구나. 보고서는 판의 상태나 언어 수와 상관없고, 한 문단 보기는 두 언어가 있어야 한다.
- 판정은 모두 서버가 하고 화면은 온 값을 그린다. 검사 문구는 `check.<code>`에 `args`를 끼운 것이다(미리보기와 같다).
- 줄은 0부터, 글 안의 자리(`marks`)는 그 `text` 기준 UTF-16이다. 시각은 ISO 8601(KST).
- 거절은 `{"detail": {"code": …, …}}` — 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`).

## 점검 보고서의 꼴

```ts
type DocLang = "en" | "ko";

interface RevisionReport {
  made_at: string;
  versions: Partial<Record<DocLang, number>>;       // 이 보고서가 본 원문의 version — 그 뒤 저장됐으면 낡은 보고서다
  counts: { block: number; warn: number; suspect: number };   // 묶음들의 count를 더한 것
  pairs: { total: number; both: number } | null;    // 어느 언어에든 있는 문단과 두 언어에 다 있는 문단. 한 언어뿐이면 null
  chapters: ReportChapter[];                        // 1단계 제목 모두(0인 것까지) — 아래 "장과 조항"
  groups: ReportGroup[];                            // 코드마다 하나 — 막음, 경고, 의심의 차례이고 그 안에서는 많은 것부터
}

interface ReportChapter {
  id: string | null;                                // 장 제목의 표지. null은 문서 머리나 첫 장 앞에 선 것을 모은 줄 — 그런 것이 있을 때만 맨 앞에 온다
  number: string;
  names: Partial<Record<DocLang, string>>;
  block: number;
  warn: number;
  suspect: number;
}

interface ReportGroup {
  code: string;
  severity: "block" | "warn" | "suspect";
  count: number;                                    // 항목의 수 — items는 상한에서 잘릴 수 있다
  items: ReportItem[];                              // 문서의 차례
}

interface ReportItem {
  lang: DocLang | null;                             // 이 항목이 선 원문. 두 언어가 같은 짝에 함께 받은 것(항목은 하나)과 AI 의심은 null
  line: number;                                     // lang의 원문에서, null이면 영어 원문에서
  args: Record<string, string | number>;            // 문구에 끼울 값 — lang이 null이면 영어 쪽에서 본 것이다(mine = 영어, other = 한국어)
  block_id: string | null;                          // 문서 머리의 것(머리 칸 · 문서 번호 · 원본 대조)과 문단 밖의 줄(원시 HTML)은 null
  chapter: string | null;                           // ReportChapter.id
  place: { number: string; names: Partial<Record<DocLang, string>> };   // 든 조항 — 바로 위 제목(제목이면 제 자신). 첫 제목 앞이면 "" 와 {}
  en: ReportText | null;                            // 그 문단의 두 언어 글 — 그 언어에 없으면 null
  ko: ReportText | null;
  suspect: { id: number; note_en: string; note_ko: string } | null;     // AI 의심만 — id는 "이상 없음"(PATCH /api/ai/pair-checks/{id})에 보낸다
}

interface ReportText {
  line: number;                                     // 그 문단의 첫 줄
  text: string;                                     // 화면에 보이는 글 한 줄, 300자까지(자른 쪽에 …)
  marks: [number, number][];                        // text 안에서 칠할 곳 — 앞에서부터, 겹치지 않는다
}
```

### 항목

- **두 언어가 함께 받는 짝 검사는 항목 하나다**(`lang: null`) — 숫자가 다르다는 것을 두 원문이 저마다 말하지만 고칠 것은 하나다. 그래서 `counts.block`은 확정이 돌려주는 `issues`의 수보다 적을 수 있다. 두 언어에 따로 선 것(둘 다 문서 번호가 없음, 두 사본에 같은 모르는 아이콘)은 따로 고쳐야 해서 항목도 둘이다.
- **칠하는 것**: `pair_numbers`는 짝을 못 찾은 수(단위는 칠하지 않는다), `pair_units`는 단위가 다른 값(단위까지) — 둘 다 문서 안 링크의 조항 번호는 수로 치지 않는다, `ai_suspect`는 모델이 말한 낱말, `typed_numbers`는 그 원문에 적어 둔 번호, `pair_links`는 다른 언어에 없는 링크의 이름표(있는 쪽에). 나머지는 `marks`가 빈다.
- **표와 흐름도**는 첫 칸들이 아니라 어긋난 칸이 든 줄 · 어긋난 상자를 보인다 — 칸 사이는 ` | `, 줄(상자) 사이는 ` / `. 줄이 300자를 넘으면 어긋난 칸만. 두 언어는 같은 줄을 보인다(모양이 같은 표일 때). 긴 문단은 칠할 곳이 보이게 가운데를 떼어 온다.
- 검사가 줄만 말한 것(템플릿에 없는 장 · 찍지 못하는 글자 · 표의 병합)은 그 줄이 든 문단에 세운다.
- 항목은 모두 500개까지 싣는다 — 큰 묶음 하나가 뒤의 묶음을 밀어내지 않게 고르게 나눈 몫을 먼저 준다. 수(`count` · `counts` · `chapters`)는 자르기 전의 것이다.

### 장과 조항

- 장의 차례는 짝 보기의 행과 같다: 영어 원문의 차례이고, 한국어에만 있는 장은 한국어에서 바로 앞에 있는 짝 뒤에 온다. 한 언어뿐이면 그 원문의 차례.
- **번호는 문서를 만든 언어에서 센 것이다**(그 언어에 없는 제목이면 다른 언어의 것). 번역하는 동안 다른 언어에는 빠진 조항만큼 번호가 당겨져 있어, 그쪽 번호를 섞으면 두 조항이 같은 번호로 보인다.
- `names`에는 그 제목이 있는 언어만 든다. 사람이 제목에 적어 둔 번호는 이름에 들지 않는다.

## 한 문단 보기의 꼴

```ts
type SegmentKind = "heading" | "text" | "cell" | "caption" | "label";   // 제목 · 문단 · 표의 칸 · 그림의 캡션 · 흐름도의 상자나 화살표

interface PairDetail {
  row: PairRow;                                     // GET …/pairs의 그 행과 같다
  place: ReportItem["place"];
  pieces: Partial<Record<DocLang, PairPiece[] | null>>;   // 원문 차례의 글 조각. 그 문단이 없는 언어는 칸이 없고, null은 조각으로 뗄 수 없는 문단(코드 · 읽지 못한 흐름도 · 굳은 줄바꿈 · 문서 머리)
  facts: PairFact[];                                // 숫자, 단위, 용어의 차례 — 숫자와 단위는 어긋난 것이 먼저(저마다 스물까지), 같은 것은 한 번만
}

interface PairPiece {
  kind: SegmentKind;
  text: string;                                     // 한 줄 — 굵게 · 아이콘 같은 인라인 표시는 글에 든 채이고, 칸과 상자 안의 줄바꿈은 <br>
  marks: [number, number][];                        // 숫자마다, 붙은 단위까지 — 아이콘의 키 · 주소 속의 수와 문서 안 링크의 조항 번호는 뺀다
}

interface PairFact {
  kind: "number" | "unit" | "term";
  en: string;                                       // 글에 적힌 그대로("1,000" · "minutes") — 한쪽에만 남은 것이면 다른 쪽은 ""
  ko: string;
  is_same: boolean;
}

interface PiecesInput {                             // PUT …/pieces의 본문
  hash: string;                                     // 화면에서 본 두 글의 해시(행의 두 칸에 있다)
  partner_hash: string | null;                      // 다른 언어에 없는 문단이면 null — 빠뜨리면 422
  texts: string[];                                  // 그 언어의 pieces와 같은 차례로 하나씩 — 고치지 않은 조각도 온 그대로
  confirm: boolean;                                 // 참이면 확인 안 한 AI 초안을 확인까지 한다. 거짓이면 고쳐도 초안으로 남는다
}
```

- **견준 것(`facts`)은 검사가 아니다** — 아무것도 막지 않고, 짝 검사가 견주지 않는 것은 다르다고 하지 않는다(한쪽에서 단위를 읽지 못한 수). 두 쪽의 단위가 다르면 둘을 한 줄에(`"hours"` · `"분"`, `is_same: false`), 숫자가 다르면 쪽마다 한 줄씩이다.
- **용어는 이 문서에서만 온다** — 두 언어에 다 있고 사람이 쓰거나 확인한 짧은 글(제목 · 문단 · 캡션 · 표의 칸, 한국어 30자 · 영어 60자까지, 수가 든 글과 문장은 빼고)의 짝이다. 원문 쪽 글에 그 용어가 있으면(한국어는 조사까지만 이어진 것) 짝이 다른 언어의 글에도 있는지 본다 — 대소문자와 단순한 복수는 접는다. 긴 것부터 여섯까지. 원문 쪽은 한쪽만 확인 안 한 초안이면 다른 쪽, 아니면 문서를 만든 언어다.
- **문서 안 링크는 조각에 적힌 그대로 온다**(`[세척 단계](#b-…)`) — 번역 초안처럼 번호로 바꿔 보내면 다른 낱말을 고친 저장이 사람이 쓴 이름표를 지운다. 링크의 조항 번호는 저장이 맞추고, 갈 곳이 없는 주소로 고친 글은 쓰지 않는다(`links`).
- **조각 고치기는 달라진 조각만 제자리에서 바꾼다.** 두 글 가운데 하나라도 그사이 바뀌었으면 쓰지 않고 그 문단을 `changed`에 적는다(이쪽에서 지워진 문단도). 다시 읽은 원문이 그 문단 밖은 그대로이고, 표 · 상자의 모양과 조각의 수가 같고, 새 막음이 없을 때만 쓴다. 저장과 같은 길이라 기록은 자동 저장(`autosave`)에 든다.

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `GET /api/revisions/{id}/report` | | `RevisionReport` | `revision_not_found` 404 |
| `GET /api/revisions/{id}/pairs/{block_id}` | | `PairDetail` | `pair_block_gone` 404 · `pairs_need_two_langs` 409 |
| `PUT /api/revisions/{id}/sources/{lang}/blocks/{block_id}/pieces` | `PiecesInput` | `{rows: PairRow[], changed: string[], state: AiState}` — 초안 확인(`POST …/drafts`)과 같다. **AI가 꺼져도 된다** | `piece_text_invalid {reason}` 422 · `pieces_changed_shape` 409 · `pairs_need_two_langs` 409 · `revision_not_draft` 409 · `not_author` 403(그 언어 원문의 작성자만) |

## 조각을 쓰지 않는 까닭

`piece_text_invalid`의 `reason`.

| 까닭 | 뜻 |
|---|---|
| `line_break` | 줄바꿈이 들었다 — 조각은 한 줄이다(칸과 상자 안에서는 `<br>`) |
| `hidden` | 보이지 않는 글자가 새로 들었다(`&#x202E;`처럼 글자 참조로 적은 것도) |
| `empty` | 글이 있던 조각을 비웠다 |
| `number` | 제목에 조항 번호를 적었다 — 번호는 앱이 센다 |
| `too_long` | 상자 글이 500자를 넘거나, 원문이 글자 수 한도(50만 자)를 넘는다 |
| `markup` | 그 자리에 쓰면 문서의 짜임이 달라지거나(`^^`로 칸이 합쳐짐, 표지를 적음) 새 막음이 생긴다(HTML 태그 …). 줄 머리의 `- `처럼 문법이 되는 글자는 이스케이프해 친 그대로 보인다 |
| `links` | 문서 안 링크의 갈 곳이 없다 — 주소(`#b-…`)를 고쳤거나 없는 문단을 적었다 |
| `icons` | 아이콘이 다른 언어와 달라진다 |
| `glyph` | PDF 글꼴에 없는 글자다 |

`pieces_changed_shape`는 `texts`의 수가 지금 조각의 수와 다르거나, 조각으로 뗄 수 없는 문단일 때다.
