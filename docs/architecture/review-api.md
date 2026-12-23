# 검토 API 계약 (3단계)

3단계 검토의 backend(`app/review/`)와 화면(`frontend/src/lib/api-review.ts`)이 함께 보는 계약. 결정은 설계 §11(D31~D41), 판정은 모두 서버(`app/review/access.py`)가 하고 화면은 `actions`만 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 모두 로그인해야 한다. 시각은 ISO 8601(KST), 날짜는 `YYYY-MM-DD`(KST).
- 글 위치는 UTF-16 code unit(브라우저 문자열), 줄은 0부터.
- 거절은 `{"detail": {"code": …, …}}` — 화면 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`). 칸 하나로 못 가리는 본문(빈 의견 · 고른 글과 같은 제안 등)은 요청 검증 422(코드 없음)다.
- 없는(그사이 남이 버리거나 지운) 차수 · 의견 · 글과 볼 수 없는 초안 차수는 404이고 코드는 `review_round_closed` · `review_thread_closed` · `review_message_locked`를 그대로 쓴다 — 문구가 그대로 맞고, 코드가 있어 화면이 목록을 다시 읽는다.
- **블록 글** = 미리보기에서 그 블록에 보이는 글(`app/review/anchors.py` 머리 주석). 화면은 같은 규칙으로 DOM을 걸어 모은다: 글 노드 그대로(`<pre>` 밖의 `\n`은 빈칸 하나), `<br>`은 `\n`, 표는 칸 사이 `\t` · 줄 사이 `\n`, 울타리 맨 앞 빈 줄은 뺌(HTML 파서가 버린다), `.md-icon-missing` · `.md-missing` · `.md-raw` 안은 건너뜀. 두 쪽 시험이 `backend/tests/review/block_text_cases.json`을 같이 본다.
- **흐름도의 블록 글** = 원문 차례의 상자 글, 이어서 원문 차례의 (글 있는) 화살표 글, 글 하나가 한 줄. 화면은 그림(`.md-flow-figure`)의 `<g class="md-flow-box">` · `<g class="md-flow-label">`마다 앞에 `\n`을 넣고(첫 `<g>` 빼고) 그 안의 글 노드를 그대로 잇는다 — SVG 글의 `\n`은 원문의 `<br>`이고, 서버가 폭에 맞춰 나눈 줄 사이에는 줄바꿈이 없다(빈칸은 앞줄 끝에 남아 있다). 글 없는 상자는 빈 줄이다. **그리지 못한 흐름도**(`<pre class="md-flowchart">` — 부분 집합 밖이라 상자를 하나도 못 읽음 · 한도를 넘음)는 울타리 글 그대로다.

## 꼴

```ts
type DocLang = "en" | "ko";

interface ReviewPerson {
  login_id: string;
  name: string;          // 직원 행이 없으면 아래 넷은 ""
  korean_name: string;
  department: string;
  korean_dept: string;
}

// ── 차수
type RoundState = "draft" | "open" | "closed";
type RoundAction = "edit" | "send" | "discard" | "close" | "done" | "undo_done";

interface ReviewerView {
  person: ReviewPerson;
  requested_at: string | null;   // 검토 요청 메일을 줄에 넣은 때(메일이 꺼졌으면 null)
  done_at: string | null;        // "검토 끝"을 누른 때
}

interface RoundView {
  id: number;
  no: number;                    // 판마다 1, 2, …
  state: RoundState;
  due_on: string | null;         // 초안에서는 비어 있을 수 있다
  message: string;               // 메일에 넣을 글(작성자가 쓴 그대로)
  reviewers: ReviewerView[];     // 넣은 차례
  created_by: ReviewPerson;
  created_at: string;
  sent_by: ReviewPerson | null;
  sent_at: string | null;
  closed_by: ReviewPerson | null;
  closed_at: string | null;
  closed_reason: "closed" | "frozen" | null;
  actions: RoundAction[];
}

type ReviewAction = "open_round" | "comment" | "suggest";   // comment · suggest = 지금 새 의견 · 고침 제안을 남길 수 있다

interface ReviewOverview {
  rounds: RoundView[];           // 새 차수부터. 초안 차수는 여닫을 수 있는 사람(그 판의 작성자 · 관리자)에게만 온다
  actions: ReviewAction[];
  open_counts: Partial<Record<DocLang, number>>;   // 판에 있는 언어마다 열린 의견 수(모든 종류)
  is_mail_on: boolean;
  review_url: string | null;     // APP_PUBLIC_URL이 있을 때 검토 화면 전체 주소 — 메일이 꺼졌을 때 직접 알리려고
}

// RevisionOut(지금의 GET /api/revisions/{id} · /api/documents/{id} 판 목록)에 더하는 칸
interface RevisionReviewSummary {
  round: { no: number; state: "draft" | "open"; due_on: string | null } | null;   // 지금 차수(초안은 여닫을 수 있는 사람에게만)
  open_counts: Partial<Record<DocLang, number>>;
  closed_no: number | null;      // 끝난 차수 가운데 가장 새 것 — 문서 화면의 단계 줄("R1 완료")
}
// RevisionOut.review: RevisionReviewSummary

// ── 의견
type ThreadKind = "comment" | "suggestion" | "follow_up";
type ThreadState = "open" | "accepted" | "rejected" | "resolved";
type ThreadAction = "accept" | "unaccept" | "reject" | "resolve" | "reopen" | "reply";

interface ThreadAnchor {
  state: "ok" | "stale" | "general";                   // general = 문서 전체 의견
  reason: "block_missing" | "text_changed" | null;     // stale일 때만
  block_id: string | null;
  block_line: number | null;                           // 지금 저장된 원문에서 그 블록의 첫 줄, 블록이 없으면 null
  text_start: number | null;                           // 블록 글 안 — 검토 화면이 미리보기에 칠한다. 블록 전체 · 낡음이면 null
  text_end: number | null;
  source_from: number | null;                          // 원문 안 — 편집 화면이 칠한다(블록 전체면 그 글 모두). 못 옮기면 null(블록 줄로 간다)
  source_to: number | null;
}

interface ThreadMessage {
  id: number;
  author: ReviewPerson;
  body: string;                                        // 고침 제안의 첫 글은 빈 글일 수 있다(까닭은 선택)
  created_at: string;
  edited_at: string | null;
  actions: ("edit" | "delete")[];                      // 자기 글이고 뒤에 답글이 없을 때
}

interface ThreadOrigin {                               // follow_up만 — 다른 언어에서 받았거나 반영한 것
  thread_id: number;
  lang: DocLang;
  quote: string;
  suggestion_text: string | null;                      // 받은 제안 글(is_undone이면 받았다가 취소한 글), null = 의견을 "반영함"으로 닫음
  is_undone: boolean;                                  // true = 그 받기가 취소됐다 — "따라 고치세요"가 아니라 "따라 고쳤으면 되돌리세요"
}

interface ThreadView {
  id: number;
  revision_id: number;
  lang: DocLang;
  kind: ThreadKind;
  state: ThreadState;
  round_no: number | null;                             // 의견을 단 때의 차수
  anchor: ThreadAnchor;
  quote: string;                                       // "" = 블록 전체 또는 문서 전체
  suggestion_text: string | null;                      // suggestion만, "" = 지우기
  apply_blocked: "stale" | "markup" | "too_long" | null;   // 열린 제안을 서버가 못 넣는 까닭 — 이때 actions에 accept가 없다. too_long = 원문이 글자 수 한도를 넘게 된다
  is_applied: boolean;                                 // resolved 가운데 "반영함"으로 닫음
  origin: ThreadOrigin | null;
  created_by: ReviewPerson;
  created_at: string;
  closed_by: ReviewPerson | null;                      // accepted · rejected · resolved로 바꾼 사람
  closed_at: string | null;
  messages: ThreadMessage[];                           // 오래된 것부터. follow_up은 비어 있을 수 있다
  actions: ThreadAction[];
}

interface ThreadsView {
  versions: Partial<Record<DocLang, number>>;          // 닻을 푼 원문의 version
  threads: ThreadView[];                               // 원문 차례(언어 → 블록 줄 → 글 자리), 문서 전체는 맨 앞, 낡은 것은 맨 뒤
}

interface AppliedView {                                // 받기 · 받기 취소
  thread: ThreadView;
  version: number;                                     // 새 원문 version
  edits: { start: number; end: number; text: string }[];   // 보낸 version의 저장된 글 기준 — 편집기가 서버 고침으로 얹는다
  saved_at: string;
}

interface AssignedView {                               // 나에게 열린 차수
  revision_id: number;
  document: { id: number; doc_no: string | null; title: string; kind: string };
  seq: number;
  rev: string | null;
  langs: DocLang[];
  round: { id: number; no: number; due_on: string; sent_at: string };
  requested_by: ReviewPerson;
  done_at: string | null;
}
```

## 길

| 길 | 본문 | 답 | 거절(그 밖에 404 · 409 `revision_not_draft` · 403 `not_allowed`) |
|---|---|---|---|
| `GET /api/revisions/{id}/review` | | `ReviewOverview` | |
| `POST /api/revisions/{id}/review/rounds` | `{reviewers: string[], due_on: string \| null, message: string, send: boolean}` | 201 `RoundView` | `review_round_active` 409 · `review_no_reviewers` · `review_due_required` · `review_due_past` · `review_reviewer_invalid {login_id, reason}` 422(보낼 때만 보는 것: 검토자 하나 이상 · 마감일) |
| `PATCH /api/review/rounds/{id}` | `{reviewers?, due_on?, message?}`(reviewers는 전체 목록) | `RoundView` | `review_round_closed` 409 + 위 422(열린 차수는 검토자 · 마감일을 비울 수 없다) |
| `POST /api/review/rounds/{id}/send` | | `RoundView` | `review_round_not_draft` 409 + 위 422 |
| `POST /api/review/rounds/{id}/close` | | `RoundView` | `review_round_closed` 409 |
| `DELETE /api/review/rounds/{id}` | | 204 | `review_round_not_draft` 409(초안만 버린다) |
| `POST /api/review/rounds/{id}/done` | `{done: boolean}` | `RoundView` | `review_round_closed` 409 · `review_not_participant` 403(검토자만) |
| `GET /api/revisions/{id}/review/threads?lang=` | | `ThreadsView`(`lang`이 없으면 모든 언어) | |
| `POST /api/revisions/{id}/review/threads` | `{lang, kind: "comment" \| "suggestion", anchor: {block_id, quote, prefix, suffix, start} \| null, suggestion_text: string \| null, body: string}` | 201 `ThreadView` | `review_round_closed` 409(열린 차수가 없다) · `review_not_participant` 403 · `review_anchor_not_found` 422(그 사이 원문이 바뀌어 고른 글이 없다) |
| `POST /api/review/threads/{id}/messages` | `{body}` | 201 `ThreadView` | `review_not_participant` 403 |
| `PATCH /api/review/messages/{id}` | `{body, suggestion_text?}`(suggestion_text는 제안의 첫 글만) | `ThreadView` | `review_not_participant` 403(차수에서 빠진 검토자도) · `review_message_locked` 409(남의 글 · 답글이 있음 · 닫힌 의견) |
| `DELETE /api/review/messages/{id}` | | `{thread: ThreadView \| null}`(첫 글을 지우면 의견째 — null) | `review_not_participant` 403 · `review_message_locked` 409 |
| `POST /api/review/threads/{id}/accept` | `{version, suggestion_text}` — 작성자가 화면에서 본 제안 글 | `AppliedView` | `review_thread_closed` 409 · `review_suggestion_changed` 409(그 사이 검토자가 제안을 고침) · `review_cannot_apply {reason: stale \| markup \| too_long}` 409 · `version_conflict` 409 · `not_author` 403 |
| `POST /api/review/threads/{id}/unaccept` | `{version}` | `AppliedView` | `review_unaccept_changed` 409 · `review_cannot_apply {reason: too_long}` 409 · `review_thread_closed` 409(받은 의견이 아님) · `version_conflict` · `not_author` |
| `POST /api/review/threads/{id}/reject` | `{body?: string}`(까닭 — 답글로 남는다) | `ThreadView` | `review_thread_closed` 409 |
| `POST /api/review/threads/{id}/resolve` | `{applied: boolean, body?: string}` | `ThreadView` | `review_thread_closed` 409 |
| `POST /api/review/threads/{id}/reopen` | | `ThreadView` | `review_thread_closed` 409(열려 있거나, 받은 글이 원문에 그대로인 의견 — 그것은 받기 취소로 연다) |
| `GET /api/review/assigned` | | `AssignedView[]`(안 끝낸 것 먼저 → 마감 가까운 차례) | |
| `GET /api/directory/employees?q=&dept_code=&limit=` | | 지금 꼴(`dept_code`는 그 부서와 아래 부서 사람만 — 차수 창 "부서에서 고르기", `limit`은 1 ~ 200 · 기본 20) | |

## 규칙

- **새 의견**: 판이 초안이고 차수가 열려 있을 때 그 차수 검토자(의견 · 고침 제안)와 그 판 원문의 작성자들(의견만). 의견에는 글이, 제안에는 고른 글과 다른 글이 있어야 한다(칸 사이 · 줄바꿈은 빈칸과 같다고 본다 — 제안 칸이 한 줄이라).
- **자기 글 고치기 · 지우기**: 참여자이고 자기 글이고 뒤에 글이 없을 때(차수에서 빠진 검토자는 못 고친다), 의견이 열려 있는 동안.
- **답글**: 참여자(작성자들 · 이 판에서 보낸 모든 차수의 검토자 · 관리자), 판이 초안일 때. 거절 · 닫힌 의견에 답글을 달면 다시 열린다(받은 의견은 그대로 받은 채).
- **받기 · 받기 취소**: 그 언어 원문의 작성자만. **거절 · 닫기 · 다시 열기**: 그 판 원문의 작성자 중 하나나 관리자. 거절은 고침 제안에만 있다 — 의견 · 따라 고칠 것은 "반영함"(`applied: true`)이거나 그냥 닫기다.
- **받은 글이 사라진 의견**: 저장 기록으로 되돌리거나 손으로 고쳐 받은 글이 원문에 없으면 취소할 것이 없다 — `actions`에 `unaccept` 대신 `reopen`이 온다(여닫는 사람 — 그 판 원문의 작성자 중 하나나 관리자).
- 받거나 받기를 취소하면 같은 블록에 달린 다른 의견의 닻도 서버가 새 글로 옮긴다 — 한 문단의 제안을 하나씩 받아도 나머지가 낡지 않는다. 같은 글을 고친 다른 제안은 낡고(`apply_blocked: "stale"`), 받기를 취소하면 제자리로 돌아온다. 화면은 그 뒤 목록을 다시 읽는다.
- **따라 고칠 것**: 두 언어 판에서 제안을 받거나 의견을 `applied: true`로 닫으면 다른 언어의 같은 표지 블록에 `follow_up` 의견이 열린다(블록이 없으면 문서 전체). 따라 고칠 것을 닫을 때는 또 만들지 않고, 다시 열린 의견을 또 닫을 때 열린 짝이 있으면 새로 만들지 않는다. 의견이 다시 열려도(다시 열기 · 답글) 짝은 남는다. 받기를 취소하면 아직 열려 있고 글이 없는 짝은 지우고, 글이 달린 짝은 되돌릴 일(`origin.is_undone`)로 바꾸고, 그쪽이 이미 따라 고쳐 `applied: true`로 닫았으면 되돌릴 일을 새로 연다(받은 글이 사라져 `reopen`으로 연 의견도 같되 지우지는 않는다). 짝이 남아 있는 동안 원래 의견의 첫 글은 지울 수 없다.
- **얼림**: 막지 않는다. 열린 차수는 `closed_reason: "frozen"`으로 닫히고, 아직 보내지 않은 초안 차수는 버리고, 얼림 사건 payload에 `open_thread_ids`가 남는다. 화면이 얼리기 전에 열린 의견을 세어 묻는다.
- **문서 안 링크의 번호**: 저장이 링크 이름표를 새 조항 번호로 바꾸면(5.3.9 → 5.3.10) 그 블록에 달린 의견도 같은 저장에서 새 글로 옮긴다 — 낡지 않는다. 고른 글(`quote`)이 그 번호를 품었으면 새 번호가 되고, 열린 제안의 `suggestion_text`에 옮겨 적힌 같은 번호도 함께 바뀐다.
- **흐름도의 상자 글**: 의견은 상자(화살표) 하나에 단다 — 고른 글이 상자 둘에 걸치면 422 `review_anchor_not_found`라 화면은 첫 상자까지만 보낸다. 모양에 대한 의견은 흐름도 전체에(`quote: ""` — 그림의 빈 곳을 누르면 화면이 이것을 보낸다. 고칠 글이 없으니 제안은 못 한다). 서버가 그 상자의 id를 닻에 함께 적어 두므로 상자를 옮기거나 다른 상자를 더하고 고쳐도 의견이 그 상자에 남고, 똑같은 글의 다른 상자로 옮겨 가지 않는다. 그 상자의 글이 바뀌거나 상자가 사라지거나 id가 바뀌면 낡음이다(지운 상자의 번호를 새 상자가 다시 쓰고 글까지 같으면 그 상자를 되살린 것으로 본다 — 그리기 창은 열 때 원문에 있는 번호만 피한다). 화살표의 글은 상자를 끼우거나 끝을 옮겨도 따라간다 — 같은 상자에서 똑같은 글이 둘 나가면 어느 것인지 몰라 낡음이다. 제안을 받으면 그 글만 바뀐다(방향 · 상자 · 화살표 · 칸은 글자까지 그대로, 글은 Mermaid가 읽을 꼴로). 글만 바꿀 수 없으면 `apply_blocked: "markup"` — 따옴표 없이 적은 글에 괄호를 넣거나 `/` · `~~~`로 시작하게 하기, id만 적은 상자, 여러 화살표가 나눠 쓰는 글, 화살표 글을 다 지우기.
- **그리지 못한 흐름도**: 원문이 보이니 의견도 원문 글에 단다 — 그 뒤 그림이 되면 낡음이다. 고쳐서 그림이 되는 제안(머리의 오타 등)도 받을 수 있다: 보이는 글이 아니라 울타리 원문으로 견준다. 받은 뒤에는 넣은 글이 그림의 글이 아니라서 `text_start` 없이 흐름도 전체를 가리키고, 받기 취소는 그대로 된다.
- 한도: 고른 글 2,000자 · 제안 글 4,000자 · 글 4,000자 · 메일 글 2,000자 · 검토자 50명.
