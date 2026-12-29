# Word 들여오기 API 계약 (5단계)

5단계의 backend(`app/imports/` · `app/word/`)와 화면(`frontend/src/lib/api-imports.ts`)이 함께 보는 계약. 결정은 설계 §13의 D52~D70, 판정은 모두 서버가 하고 화면은 서버가 보낸 칸만 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 모두 로그인해야 한다. 만들기 전의 들여오기는 **올린 사람만** 본다 — 남이면 있는지도 알 수 없게 404 `import_not_found`. 만든 뒤에는 그 판을 읽을 수 있는 사람(D10) 누구나 읽고, 쓰기(확정 · 파일 지움 · 다시 들여오기)는 그 판 원문의 작성자 중 하나나 관리자.
- 시각은 ISO 8601(KST). 줄은 0부터, 글 위치는 UTF-16 code unit.
- 거절은 `{"detail": {"code": …, …}}` — 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`). 보고 문구는 `import.<code>`, 이름은 `import.name.<code>`.
- 원문 글 · 파일 이름 · 보고 글은 로그에 남기지 않는다. Word 파일 · 출력물 PDF · 보기용 사본 · 바꾸기 전 그림은 `Cache-Control: no-store`.

## 꼴

```ts
type DocLang = "en" | "ko";
type ImportLayout = "ko_only" | "en_only" | "sets_ko_en" | "sets_en_ko" | "interleaved" | "columns";
//  한 언어 둘 · 세트 둘(앞이 어느 언어인지) · 문단마다 번갈아 · 국문 | 영문 두 열

type ImportState = "read" | "created";   // read = 미리보기(아직 문서가 없다), created = 문서와 판이 생김
type HeadName = "doc_no" | "title" | "type" | "rev" | "dept";

interface HeadValue {
  value: string;                         // 못 읽었으면 ""
  origin: "header" | "cover" | "title" | "line" | "file_name" | "core" | "";   // 어디서 읽었나 — 칸 옆에 작은 글로
}

interface ReportItem {
  code: string;                          // 문구는 import.<code>(끼우는 값은 text · count와 lang의 이름), 모르는 코드는 코드 글자 그대로
  level: "must" | "note";                // 꼭 볼 것 · 알림
  lang: DocLang | null;                  // 그 블록이 있는 원문, 문서 전체면 null
  block_id: string | null;
  line: number | null;                   // 그 블록의 첫 줄(미리보기가 그리로 굴린다)
  text: string;                          // 짧은 글, 없으면 ""
  count: number;
  block_state: "same" | "edited" | "gone" | null;   // 만든 뒤에만 — 그 블록이 지금 저장된 원문에 그대로인지 · 고쳐졌는지 · 지워졌는지. 자리가 없던 보고와 만들기 전에는 null
}

interface UnknownIcon {                  // 사전에 없는 그림의 아이콘 — 모르는 것과, 전에 누가 이어 둔 것(from_alias)
  sha256: string;
  count: number;                         // 쓰인 수
  url: string;                           // 작은 그림
  choice: IconChoice | null;             // 사람이 고른 것이나 미리 골라진 것, 없으면 null(그대로 두면 임시 아이콘으로 만든다). 전에 이어 둔 그림과 읽은 뒤 사전에 들어온 그림은 그 아이콘에 잇기, 아이콘으로 담기에 큰 그림(512 KiB 넘음)은 보통 그림으로 온다
  from_alias: boolean;                   // choice가 전에 누가 이어 둔 것이고 이 사람은 아직 고르지 않았다 — 화면이 "전에 이은 아이콘 — 그림이 맞는지 보세요"로 보여 준다(만들기를 막지 않는다). 고르면(같은 것이라도) false
}
type IconChoice =
  | { action: "link"; key: string }      // 있는 아이콘에 잇기 — 만들면 별칭이 남아 다음 문서에는 미리 골라져 온다(from_alias)
  | { action: "new"; key: string }       // 새 임시 아이콘
  | { action: "image" }                  // 아이콘이 아니라 보통 그림
  | { action: "drop" };                  // 빼기

interface ImportImage {
  asset_id: string;                      // 원문에 asset:<asset_id>로 들어 있다
  kind: "png" | "jpeg" | "emf" | "wmf" | "gif" | "bmp";
  needs_png: boolean;                    // 브라우저가 PNG로 바꿔 올려야 한다(emf · wmf · gif · bmp이고 아직 안 올림). icons의 그림은 문서에 쓰이지 않아도(잇기 · 빼기) 사람이 보고 견줘야 하니 바꾼다
  width_mm: number;                      // 모르면 0
  url: string;
}

interface PrintFile {                    // 원본의 출력물 — 작성자가 Word에서 PDF로 저장한 파일(S14). 바이트는 GET …/print로만
  name: string;
  size: number;                          // 바이트
}

interface SameFile {                     // 같은 파일을 이미 들여온 문서 — 막지 않고 알린다
  document_id: number;
  doc_no: string | null;
  title: string;
  created_at: string;
}

interface ImportView {
  id: number;
  file_name: string;
  size: number;
  state: ImportState;
  layout: ImportLayout;
  is_layout_pinned: boolean;             // 사람이 고쳤다
  langs: DocLang[];                      // 만들어질 원문
  head: Partial<Record<DocLang, Record<HeadName, HeadValue>>>;   // 언어마다(번호 · 종류 · Rev.는 두 언어가 같다)
  report: ReportItem[];                  // 꼭 볼 것 먼저, 그 안은 문서 차례. 번호가 Word와 달라진 것은 읽은 종류(head의 type)의 번호 규칙으로 센 것이라, 종류를 바꿔 만들면 달라질 수 있다
  icons: UnknownIcon[];
  images: ImportImage[];                 // 화면이 할 일이 있는 것(needs_png)과 보고에 걸린 것만(다시 그린 그림 포함)
  images_pending: number;                // needs_png 가운데 문서에 쓰이는 것의 수 — 0이 아니면 만들 수 없다. 있는 아이콘에 잇거나 뺀 아이콘의 그림은 세지 않는다
  checks: Partial<Record<DocLang, { block: number; warn: number }>>;   // 만들었을 때의 검사 수(미리보기의 검사와 같은 함수). 장 이름 · 번호 규칙은 읽은 종류(head의 type)의 것이라, 화면에서 종류를 바꿔 만들면 달라질 수 있다
  same_file: SameFile[];
  document_id: number | null;            // created일 때 — 다시 들여올 읽기도 적용하기 전에는 null
  revision_id: number | null;
  has_file: boolean;                     // 원래 Word가 남아 있다
  print: PrintFile | null;               // 함께 올린 출력물 — 없으면 null
  counts: Record<string, number>;        // 이름 → 수(글 없음) — "수만 복사"의 재료. read.ms는 읽는 데 걸린 시간. 화면은 아는 머리(pair · table · image …)만 싣는다 — 머리를 더하면 import-model.ts의 COUNT_NAME_PATTERN도
  target: ReimportTarget | null;         // 다시 들여올 읽기면(만들기 대신 apply) — 새 문서를 만들 읽기와 만든 뒤에는 null
}

interface ReimportTarget {               // 다시 들여올 판의 지금 모습 — 화면을 열 때마다 새로 읽는다
  document_id: number;
  revision_id: number;
  doc_no: string | null;
  title: string;
  rev: string | null;
  mode: "replace" | "next";              // replace = 확정 전 초안의 원문을 바꾼다(앞 글은 저장 기록에), next = 발행된 판 다음의 새 판 초안을 열어 넣는다
  refusal: "not_allowed" | "import_not_allowed_now" | "import_no_shared_lang" | null;   // 지금 적용할 수 없는 까닭(문구 rule.<까닭>) — 그 사이 확정 · 검토 · 다음 판이 생겼거나, 이번 Word에 지금 판의 언어가 하나도 없다(배치를 잘못 읽은 것이면 바꿔 풀린다)
  edited_revs: string[];                 // 마지막으로 Word에서 온 판 뒤에 앱에서 고쳐 발행한 판들의 Rev. — 거기서 고친 것은 이번 Word에 없어, 화면이 적용 전에 알린다
  sources: SourceMeta[];                 // 지금 원문들(문서 API의 그 꼴) — apply가 이 version들을 그대로 보낸다
  added_langs: DocLang[];                // 지금 판에 없는데 이번 Word에 있는 언어 — 더한 언어는 뺄 수 없어, 화면이 적용 전에 더할지 넣지 않을지 묻고 apply의 new_lang으로 보낸다. 미리보기 · checks는 더했을 때의 것이다
  kept_langs: DocLang[];                 // 이번 Word에 없어 그대로 두는 언어 — checks에는 이것의 검사 수도 온다
  broken_pairs: number;                  // 그대로 두는 언어에서 짝을 잃는 문단 수 — 두 언어를 함께 바꾸면 0(짝 검사가 센다)
  head: HeadChange[];                    // Word의 값이 지금 판과 다른 머리 칸 — 지금 값을 지킨다
}
interface HeadChange {
  lang: DocLang;
  name: HeadName;
  current: string;
  word: string;
}
// 만든 뒤(created)에는 icons · images · checks가 비고, report는 만들 때의 것이되 줄과 block_state는 지금 저장된 원문의 것이다 — 며칠에 걸쳐 대조하는 확인 목록(W8)이
// 이것을 쓴다. 본 것인지(체크)는 서버에 두지 않는다

// RevisionOut에 더하는 칸 — 들여온 판이 아니면 null
interface RevisionImport {
  import_id: number;                     // 이 판의 지금 들여오기 — 여럿을 다시 들여왔으면 올린 차례가 아니라 마지막에 넣은 것, 저장 기록으로 되돌렸으면 그 글이 온 것
  is_confirmed: boolean;
  confirmed_by: ReviewPerson | null;     // review-api.md의 그 꼴
  confirmed_at: string | null;
  must_count: number;                    // 꼭 볼 것의 수
  has_file: boolean;
  print: PrintFile | null;               // 이 글이 온 Word의 출력물
  actions: ("confirm" | "delete_file" | "change_print")[];   // 지금 이 사람이 할 수 있는 것 — 판정은 app/imports/access.py 한 곳. change_print는 출력물 올리기 · 바꾸기 · 지우기
}
// RevisionOut.imported: RevisionImport | null
// RevisionOut.reimport: "replace" | "next" | null — 이 사람이 지금 이 판에 Word를 다시 들여올 수 있으면 무엇이 되나. 앱에서 고쳐 발행한 판에도 있어 imported와 따로다
```

## 길

| 길 | 본문 | 답 | 거절(그 밖에 404 `import_not_found`) |
|---|---|---|---|
| `POST /api/imports` | multipart `file` | 201 `ImportView` | 422 `import_not_docx {reason}` · `import_protected` · `import_unreadable` · `import_empty` · `import_too_large {reason, max}` · `import_timeout`, 503 `import_busy` |
| `GET /api/imports/{id}` | | `ImportView` | |
| `DELETE /api/imports/{id}` | | 204 — 만들기 전에 버림 | `import_used` 409(이미 만듦) |
| `PUT /api/imports/{id}/layout` | `{layout}` | `ImportView` — 그 배치로 다시 읽는다. 고른 아이콘 · 올린 PNG는 파일이 같으니 남는다 | `import_used` 409 + 읽기의 422 · 503 |
| `GET /api/imports/{id}/preview?lang=` | | 미리보기 답과 같은 꼴(`html` · `checks` · `blocks` · `numbers` · `targets` · `guides` · `tables` · `texts` — 표의 폭은 [`table-api.md`](table-api.md), 글자의 자리는 [`preview-api.md`](preview-api.md)) — 그림 · 아이콘 주소는 들여오기의 것 | `source_not_found` 404(그 언어의 원문이 없음) · `import_used` 409(만든 뒤에는 그 판의 미리보기를 쓴다) |
| `GET /api/imports/{id}/images/{asset_id}` | | 그림 바이트(바꾼 PNG가 있으면 그것). PNG · JPEG가 아닌 원래 바이트는 `application/octet-stream` + `attachment` | `asset_not_found` 404(만든 뒤에도 — 그림은 문서의 자산이 됐다) |
| `PUT /api/imports/{id}/images/{asset_id}` | PNG 바이트 | `ImportView` | `image_invalid` 422 · `file_too_large` 413(지금의 그림 올리기와 같은 검사) · `asset_not_found` 404 · `import_used` 409 |
| `DELETE /api/imports/{id}/images/{asset_id}` | | `ImportView` — 브라우저가 이 그림을 PNG로 바꾸지 못했다고 알린다(W6). 그 자리를 "그림을 넣으세요" 문단으로 두고 꼭 볼 것 `image_unusable`을 더하며, 그 그림은 `needs_png`에서 빠진다. **이미 PNG가 있거나 바꿀 필요가 없는 그림이면 아무것도 바꾸지 않고** 지금의 `ImportView`를 준다 | `asset_not_found` 404 · `import_used` 409 |
| `PUT /api/imports/{id}/icons` | `{choices: {[sha256]: IconChoice}}` — 보낸 것만 바꾼다 | `ImportView` | `icon_not_found` 404 · `icon_key_invalid` 422 · `icon_exists` 409(사전이나 이 들여오기의 다른 아이콘이 쓰는 열쇠) · `file_too_large` 413 — 지금의 아이콘 등록과 같은 코드 · `import_used` 409 |
| `POST /api/imports/{id}/document` | `{kind, dept_code: string \| null, created_lang, layout: ImportLayout, head: Partial<Record<DocLang, {doc_no, title, rev, dept}>>}` — layout은 화면이 본 배치, head에 없는 언어는 읽은 값 그대로 | 201 `{document_id, revision_id}` — 문서 · 판 1 · 원문 · 그림 · 아이콘 · 사건 `import`가 한 번에(중간에 틀리면 아무것도 없다) | `import_used` 409 · `import_changed` 409(다른 탭에서 배치를 바꿨다) · `import_images_pending {count}` 409 · `icon_exists` 409(고른 열쇠를 그 사이 다른 사람이 썼다) · `source_not_found` 404(created_lang의 원문이 없음) · `import_too_large` 422(`source`) · 지금의 문서 만들기 거절 |
| `GET /api/imports/{id}/view?plain=` | | 보기용 사본 docx(자동 번호를 글로 · 변경 추적 받아들임 · 문단마다 책갈피), `no-store`. `plain=true`면 덜 꾸민 사본(아래) | `import_file_gone` 404 + 읽기의 422 · 503(같은 줄에 선다) |
| `GET /api/imports/{id}/marks?lang=` | | `{marks: {[block_id]: number}}` — 블록 표지 → 보기용 사본의 문단 번호(책갈피 `p<n>`). 들여온 때의 것이라 그 뒤 새로 생긴 블록은 없고(화면이 바로 앞 블록의 문단을 보인다), 들여오지 않은 언어면 비어 있다. 배치를 바꾸면 새로 읽은 것이고, 만든 뒤 · 파일을 지운 뒤에도 남는다 | |
| `GET /api/imports/{id}/file` | | 원래 Word, `no-store` | `import_file_gone` 404 |
| `DELETE /api/imports/{id}/file` | | 204 — 그 판에 넣은 Word와 출력물 모두(다시 들여와 갈음된 것까지). 해시 · Word 이름 · 보고 · 표지 표는 남아 대조는 끝낼 수 있다 | `not_allowed` 403 |
| `PUT /api/imports/{id}/print` | PDF 바이트, 머리 `X-File-Name`에 퍼센트 인코딩한 파일 이름(주소에 실으면 접속 로그에 남는다) | `PrintFile` — 앞의 것을 갈음한다 | `print_not_pdf` 422 · `print_too_large {max}` 413(MB) · 만든 뒤에는 `not_allowed` 403 · `import_changed` 409(그 사이 다시 들여왔다) · `import_file_gone` 404(원래 Word가 없다) |
| `GET /api/imports/{id}/print` | | 출력물 `application/pdf` · `inline` · `no-store` | `print_not_found` 404 |
| `DELETE /api/imports/{id}/print` | | 204 — 출력물만, 이미 없으면 그대로 | `not_allowed` 403 · `import_changed` 409 |
| `POST /api/imports/{id}/confirm` | `{versions: Partial<Record<DocLang, number>>}` — 이 사람이 편집 화면에서 본 원문들의 version, 판의 모든 언어. **열어 보지 않은 언어는 0** | `RevisionOut` — 원문은 바뀌지 않는다. 남이 먼저 끝냈으면 그대로 | `revision_not_draft` 409 · `import_changed` 409(그 사이 다시 들여왔다) · `version_conflict {current_version, lang}` 409(열어 보지 않았거나, 본 뒤에 고쳤거나, 언어를 더했다 — `lang`은 그 언어, 화면이 그 글을 열어 보게 한다) · `not_allowed` 403(작성자 · 관리자만, 적용하지 않은 읽기) |
| `POST /api/imports/for-revision/{id}` | multipart `file` | 201 `ImportView` — 그 판에 이어진 읽기(`target`). 만들기 대신 아래 apply | `not_allowed` 403 · `import_not_allowed_now` 409(파일을 읽기 전에) · `revision_not_found` 404 + 읽기의 거절 |
| `POST /api/imports/{id}/apply` | `{versions: Partial<Record<DocLang, number>>, layout: ImportLayout, mode: "replace" \| "next", new_lang: "add" \| "leave_out" \| null}` — 화면이 본 지금 원문들의 version(`target.sources`) · 배치 · 갈래(`target.mode`) · 지금 판에 없는 언어(`target.added_langs`)를 더할지 넣지 않을지. 그런 언어가 없으면 `new_lang`은 뜻이 없다 | `{document_id, revision_id}` — `replace`면 그 판, `next`면 새로 연 판 초안 | `import_not_allowed_now` 409(때가 지났거나, 새 문서를 만들 읽기) · `import_no_shared_lang` 409(지금 판의 언어가 하나도 없는 Word) · `import_new_lang` 409(지금 판에 없는 언어가 있는데 `new_lang`을 보내지 않았다 — 묻지 않고 더하지 않는다) · `not_allowed` 403 · `import_changed` 409(배치를 바꿨거나, 그 사이 발행돼 갈래가 달라졌다) · `version_conflict {current_version, lang}` 409(그 사이 고쳤다) · `import_used` · `import_images_pending` 409 · `import_too_large` 422(`source`) |

## 규칙

- **미리보기 HTML의 그림**은 `<img data-asset-id="…">`로 오고, 화면이 `GET /api/imports/{id}/images/{asset_id}`로 받아 채운다(만든 뒤의 `/api/assets/…`가 아니다). **모르는 아이콘도** `<img class="md-icon" data-icon-key="…" data-asset-id="…">`로 와서 같은 길로 채운다 — `data-asset-id`가 있으면 그쪽이 먼저다. 아직 PNG로 바꾸지 않은 emf · wmf · gif · bmp는 그 길이 원래 바이트를 주므로 깨진 그림으로 보인다 — 화면은 바꾼 뒤에 미리보기를 다시 읽는다.
- **브라우저가 바꾸지 못한 그림**(`needs_png`)은 `DELETE …/images/{asset_id}`로 포기한다 — 만들기(`document`)는 `images_pending`이 0이어야 하므로, 포기하지 않으면 계속할 길이 없다. 포기한 그림은 배치를 바꿔 다시 읽어도 포기한 채고 올린 PNG도 남는다(파일이 같으니 그림도 같다). 나중에 PNG를 올리면(`PUT`) 다시 쓴다.
- **브라우저가 다시 그린 그림**(emf · wmf · gif · bmp → PNG)은 원래와 다르게 그려졌을 수 있고 그것은 사람만 안다 — 문서에 쓰인 그런 그림마다 꼭 볼 것 `image_redrawn`이 하나씩 온다(`lang` · `block_id`는 처음 놓인 자리, 두 언어가 함께 쓰면 국문, `count`는 그 언어에 쓰인 수). 새로 만드는 아이콘과 보통 그림으로 둔 아이콘도 같고, 이은 아이콘은 사전의 그림이 찍히니 아니다. PNG를 올린 뒤부터 오고, 만든 뒤에도 보고에 남아 확인 목록(W8)이 이것을 쓴다. 그런 그림은 `images`에도 `needs_png: false`로 남는다.
- **서버가 쓰지 못하는 그림**(깨짐 · 10 MiB나 화소 한도를 넘음 · 바꿀 그림이 32 MiB를 넘음)은 읽을 때부터 포기한 것과 같다 — 문서를 거절하지 않고 자리와 `image_unusable`을 남긴다.
- **아이콘을 아는 길은 둘이다.** 사전의 그림과 바이트가 같으면 바로 그 아이콘이고 `icons`에 오지 않는다. 사람이 전에 이어 둔 그림(별칭)은 사전의 그림과 다른 그림이라 틀렸을 수 있으니, **말없이 쓰지 않고** `icons`에 미리 골라진 채로 온다(`from_alias`). 별칭은 문서를 만들 때 남고 **마지막에 고른 것**이 앞의 것을 갈음한다(누가 · 언제를 행에). `image` · `drop`은 그 문서에만이고 별칭은 그대로다. 별칭이 가리키는 아이콘이 합쳐졌으면 모르는 아이콘으로 온다. 별칭은 파일을 읽은 때의 것이다 — 화면을 연 뒤에 남이 이은 것은 다음 들여오기(와 다시 읽기)부터 온다.
- **조항 번호는 원문에 적지 않는다**(설계 S9) — 앱이 세므로 Word에서 건너뛰거나 겹친 번호는 다른 번호가 된다. **Word에서 번호가 없던 제목**(부록 · WI의 부분 제목)은 그 언어의 같은 단계에 번호가 있는 제목이 하나라도 있으면 표지에 `.no-number`를 달아 세지 않는다 — WI의 첫 장이 Word처럼 1이다. 하나도 없으면 회사 양식대로 세고 알림 `number_added`(`text`는 첫 제목, `count`는 제목 수). 그 아래에 조항이 이어지면 그 번호를 따른다: 앞 조항을 잇는 번호면(1 뒤의 제목과 1.1) 1.1과 같은 단계로 내려 1.1이 번호를 지키고, 아니면(1 뒤의 "절차"와 2.1) 제 번호를 잃은 조항이라 센다(이것도 `number_added`). 번호가 달라진 조항은 꼭 볼 것 `clause_renumbered`(`text`는 `"5.3.4 → 5.3.3"` 꼴의 첫 조항, 번호를 잃었으면 `"5.1.1 → —"`, `count`는 조항 수): 한 곳에서 밀린 것은 한 줄이고 — 잇달아 밀린 같은 층의 조항과, 위 조항을 따라 번호가 바뀐 그 아래 조항까지 — 두 언어면 원문마다 온다. 번호 목록이 조항 번호를 이은 것("1) → 5.3.1.1")과 꼴만 바뀐 번호("Chapter 1. → 1")는 알림 `number_restyled`(`text`는 꼴마다 보기 하나씩 다섯까지). 두 언어를 맞추는 것은 Word의 번호로 한다.
- **문서 안 링크**(설계 S13) — Word의 하이퍼링크(`w:anchor` · `HYPERLINK \l`)와 상호 참조(`REF`)는 그 책갈피가 든 블록(제목 · 문단 · 목록 항목 · 표 · 캡션이 붙은 그림)으로 가는 링크 `[글](#b-xxxx)`가 된다. 블록의 표지는 원문을 쓰기 전에 뽑아 두므로(번역 짝이 같은 표지를 쓰려고) 저장을 기다리지 않는다. 이름표는 Word의 글 그대로이고 맨 앞의 조항 번호만 앱이 센 것으로 바꾼다 — 번호만 보이는 참조(`REF`의 `\r` · `\n` · `\w`)는 통째로("2)" → "5.3.2.2"). **손으로 적은 번호**는 두 마디 이상이고, 같은 언어에 그 조항이 하나뿐이고, 참조로 쓴 것이 확실할 때만("5.3.2항" · "5.3.2 참조" · "5.3.2에 따라" · "section 5.3.2" · "see 5.3.2") 잇고 알림 `reference_linked`(`count` = 이은 수, `text` = 첫 보기)로 알린다. 단위가 붙은 값, 그림 · 표 · 판의 번호, 같은 문장이나 표의 같은 줄에 딴 문서 · 규격의 이름이 있는 것은 글로 둔다. 갈 곳이 그 언어의 원문에 없는 링크와 쪽 번호 참조(`PAGEREF`)도 글로 두고 알림 `link_plain`(`count`)으로 센다. 다시 들여오면 물려받은 표지로 링크도 함께 옮기고, 링크의 번호만 밀린 문단은 같은 문단으로 본다.
- **`why`에 이은 그림**은 표시가 아니라 상자가 된다 — 번호 목록 항목 안이나 바로 뒤에서 그 그림으로 시작하는 문단이 `:::why` 상자로 온다(처음부터 아는 아이콘이었을 때와 같다). 미리 골라진 것(`from_alias`)과 열쇠를 `why`로 새로 만드는 것도 같다. 상자는 미리보기 HTML의 `<div class="md-box md-box-why">`이고, 번호 항목 밖의 그림은 아이콘 그대로다.
- **뺀 아이콘**은 알림 `icon_dropped`(count = 쓰인 수)로 남는다. 아이콘뿐이던 문단은 통째로 빠지고, 빼면 번호가 밀리거나 조항이 사라지는 자리(목록 항목 · 제목)에는 "—"가 남는다.
- **읽기와 보기용 사본 만들기는 격리 자식 하나에서**(D70) — 동시에 하나, 30초까지 줄을 서고 그 뒤 503 `import_busy`(`detail.code`가 있다 — 답이 끊긴 것과 가른다). 60초를 넘으면 `import_timeout`. 어떤 파일도 backend를 멈추거나 메모리를 다 쓰지 못한다.
- **`import_not_docx`의 까닭**: `doc`(옛 .doc) · `pdf` · `other`. **`import_protected`**: 암호나 DRM. **`import_unreadable`**: 깨진 파일 · 안전하지 않은 zip · 읽을 수 없는 XML. **`import_empty`**: 글이 없음. **`import_too_large`의 까닭**: `file`(MB) · `content`(풀린 크기 · 요소 수) · `source`(원문 글자 수) — `max`는 그 단위의 수.
- **만들지 않은 들여오기**는 7일 뒤 지운다(파일째). **원래 Word**(바이트)는 그 판이 발행될 때 그 문서에 넣은 것 모두를 발행과 한 트랜잭션에서 지운다(D67) — 다시 들여와 갈음된 것도 그때까지는 둔다: 저장 기록으로 되돌리면 다시 견줄 것이다. 이름 · 해시 · 보고 · 표지 표는 남는다. 작성자 · 관리자는 먼저 지울 수 있다(`DELETE …/file`). 출력물도 같다.
- **출력물 PDF(S14)** — 작성자가 Word에서 PDF로 저장해 함께 올린 파일이다. 종이 그대로 보며 대조하려는 것이라 서버는 열어 보지 않고(`%PDF-`로 시작하고 끝 2 KB에 `%%EOF`가 있는지만) 담았다 내준다 — 그리고 문단을 짚는 것은 화면이다.
  - **원래 Word와 같이 살고 같이 지워진다**: 발행(그 문서에 넣은 것 모두, 한 트랜잭션) · `DELETE …/file` · 만들기 전에 버리기 · 7일 규칙. 이름도 함께 지운다. Word가 없으면 올릴 수 없다. 로그 · 저장 기록 · 사건에는 이름도 남기지 않는다.
  - 올리고 지우는 것은 문서를 만들기 전에는 올린 사람, 만든 뒤에는 원래 Word를 지울 수 있는 사람(`actions`의 `change_print`)이고 그 판의 지금 들여오기에만. 보는 것은 원래 Word와 같다.
  - **문단의 자리는 화면이 찾는다**(`src/lib/print-match.ts`) — pdf.js가 읽은 종이의 글을 **보기용 사본의 문단 글**(자동 번호까지)과 차례대로 맞춘다. 지금 원문이 아니라 같은 파일에서 나온 글이라, 들여온 뒤에 고친 블록도 표지 표를 거쳐 제자리를 찾는다. 찾지 못한 문단은 바로 앞 문단의 자리를 점선으로 보이고, 사본을 못 받으면 종이만 보인다.
  - **다시 들여온 Word는 앞 출력물을 물려받지 않는다** — 다른 글의 종이를 대조하게 된다. 갈음된 Word의 것은 그 Word와 함께 발행까지 남아, 저장 기록으로 되돌리면 함께 돌아온다. 배치를 바꿔 다시 읽는 것은 같은 파일이라 남는다.
- **확정 전에는 얼릴 수 없다** — 얼림 검사 `import_not_confirmed`(막음, 판 전체라 첫 원문에 한 번 · 줄 0). 확정은 원문을 바꾸지 않는다. 다음 판 열기로 연 판은 앞 판의 글을 베낀 것이라 확정이 없다.
- **저장 기록으로 되돌리면 들여오기도 그 글의 것으로** — 되돌린 글이 지금 글과 다른 Word에서 왔으면 그 Word를 다시 적용한 것으로 한다: `imported`(보고 · 원래 Word · 표지 표)가 그것이 되고 확정 전이다. 들여오기 전의 글이면 지금 것의 확정만 풀린다. 같은 Word의 글끼리면 사람이 고친 것과 같아 아무것도 바뀌지 않는다. 사건 `restore`의 payload에 그 들여오기의 id(`payload.import_id`, 들여오기 전의 글이면 null)와 `versions`가 더 온다. 언어마다 따로 되돌리므로 한쪽만 되돌린 동안에도 확정은 풀린 채이고, 다른 언어의 블록 가운데 그 Word에 없던 것은 표지 표에 없다(화면이 바로 앞 블록의 자리를 보인다).
- **다시 들여오기**(D66, 판정 `app/imports/access.py`) — 확정 전 초안이고 **열린 검토 차수가 없을 때**(원문이 통째로 바뀌면 의견의 닻이 한꺼번에 떨어진다) 그 판 원문의 작성자 · 관리자가, 마지막 판이 발행됐고 그 문서가 한 번이라도 Word에서 온 것이면(그 사이 앱에서 고쳐 발행한 판이 있어도 — `edited_revs`) 다음 판 열기와 같이 로그인한 누구나. 그 밖의 때는 `import_not_allowed_now`. 새 문서를 만들 읽기는 apply하지 못하고, 이 읽기는 document를 만들지 못한다.
  - **글이 같은 블록은 앞 표지를 물려받는다**(판 비교 · 의견의 닻 · 짝이 이어지게) — 글은 화면에 보이는 블록의 글이고(앱이 센 번호는 들지 않아 번호가 밀려도 그대로다), 글 없는 그림은 같은 파일일 때만. **두 언어의 글이 모두 그대로인 짝이 먼저다** — "확인한다."처럼 되풀이되는 글은 다른 언어의 글이 가르고, 그래도 모르면 자리로. 앞에서 한 짝이던 두 글을 새로 읽은 것이 갈라 놓았거나 엇갈려 이었으면, 짝 없는 문단이 늘지 않는 한 앞의 짝을 지킨다(사람이 이어 둔 것이다). 확인하지 않은 AI 초안과 글이 같으면 초안 표시도 남고, 글이 비슷하기만 한 사람의 번역에는 달지 않는다. 번호 없음 표시는 물려받지 않는다 — 이번 Word의 것이고, 앱에서 켜고 끈 것은 고친 글처럼 바뀐다. 새로 뽑은 표지가 우연히 앞 표지와 같으면 다시 뽑는다.
  - **문서 머리는 지금 판의 것을 글자 그대로**(사람이 더한 칸까지) — Word의 Rev.로 되돌아가지 않는다. 번호가 다르면 꼭 볼 것 `head_kept_doc_no`(다른 문서의 파일일 수 있다), 제목 · 부서는 알림 `head_kept_title` · `head_kept_dept`. 처음 생기는 언어는 번호 · Rev.를 지금 판에서, 제목 · 부서를 Word에서 가져온다.
  - **이번 Word에 없는 언어의 원문은 지우지 않는다** — 그대로 두고 꼭 볼 것 `lang_kept`를 남긴다. 처음 생기는 언어는 더한 사람이 작성자다.
  - 문서에 이미 있는 그림(바이트와 폭이 같음)은 그것을 쓴다. 앞 글은 저장 기록 `import`(replace)나 앞 판(next)에 있고, 들여온 글 그대로도 바로 뒤의 저장에 덮이지 않는 기록으로 남는다. 확정은 새 Word로 다시 한다.
  - **겹치는 언어가 하나도 없으면 넣지 않는다**(`import_no_shared_lang`) — 국문 판에 영문만 든 Word를 넣으면 국문은 그대로인 채 영문만 늘고, 더한 언어는 뺄 수 없다.
  - **지금 판에 없는 언어도 든 Word는 그 언어를 더할지 넣지 않을지 사람이 고른다**(`new_lang`) — `leave_out`이면 지금 판에 있는 언어만 바꾸고, 넣지 않은 언어는 글도 표지 표도 `head`도 없다. 보고에는 알림 `lang_left_out`(`lang` = 그 언어) 하나가 남고 그 언어에만 걸린 다른 항목은 빠진다 — 두 언어가 함께 쓰는 블록의 것은 남는 언어로 옮기고, 알림과 어느 언어의 것인지 모르는 잃은 글은 자리 없이 남긴다. 배치 "한 언어"(`ko_only` · `en_only`)와 다르다: 그것은 Word를 통째로 그 언어로 읽는 것이라 다른 언어의 글까지 그 원문에 들어간다.
- **보기용 사본**(D67 — `app/word/view_copy.py`가 부를 때마다 만들고 저장하지 않는다, 화면 `src/lib/original-render.ts`가 docx-preview로 그린다). 두 쪽이 함께 아는 것:
  - 본문의 문단마다 책갈피 `p<n>` 하나(표 칸 · 글상자 · 도형 안까지, 머리말 · 꼬리말 · 각주에는 없다). 자동 번호는 문단 앞의 글이다.
  - 표 스타일 `smde-box`는 글상자, `smde-shape`는 그리지 못하는 도형 · 차트(안의 글과 사진만 — "Word에서 보기"라는 말은 화면이 얹는다). 도형마다 한 줄이고 알 수 있는 바탕색은 칸의 음영이다.
  - 문단 스타일 `smde-host`는 책갈피만 쓰고 화면이 감추는 문단 — 상자만 든 문단(그 상자 맨 앞에 있다)과 Word에 줄째 숨긴 문단. 통째로 숨긴 표 행은 사본에도 원문에도 없다.
  - **모양은 서버가 Word의 차례대로 겹쳐 적는다**(`app/word/view_cascade.py`) — 문서의 스타일은 사본에 없다. 문단마다의 모양은 우리가 지은 문단 스타일 `smde-p<n>`(같은 모양끼리 하나)에, 칸의 네 변 · 바탕 · 안쪽 여백은 칸에 직접 있다. 줄 간격은 글꼴이 정한 높이를 곱한 값이다(`view_lines.py`).
  - **표는 Word가 쪽을 나눈 행에서 나뉘어 있다** — 사이에 쪽만 넘기는 `smde-host` 문단이 있고, 다음 쪽의 표는 머리 행(반복하도록 정한 행)을 다시 적고 시작한다. 다시 적은 행에는 책갈피가 없다.
  - 글자 스타일 `smde-tab-<기본 간격>-<자리><맞춤><채움>…`은 탭 하나와 그 문단의 탭 자리(twip, 맞춤 `l · c · r · d`, 채움 없음 `n` · 점 `d` · 줄표 `h` · 밑줄 `u` · 가운뎃점 `m`) — 그리개가 빈칸 하나로 그려, 화면이 배치된 뒤에 벌린다(`src/lib/original-tabs.ts`). 자동 번호와 글 사이도 탭이다.
  - 글자 스타일 `smde-note`는 각주를 가리키는 표시 — 그리개가 쪽마다 1부터 다시 세므로 감춘다(맞는 번호는 바로 앞에 글로 있다). `smde-altered`는 Word에서 자르거나 돌린 그림(그 전 그림이 그대로 있고, 화면이 그 말을 적는다), `smde-dots`는 강조점이 찍힌 글(그리개가 모르는 서식이라 화면이 찍는다).
  - 머리말 · 꼬리말의 쪽 번호는 "#"이다 — 파일에는 마지막에 저장한 쪽의 수 하나뿐이다. 전체 쪽 수는 그대로다.
  - 흰 글이 흰 종이에 묻히거나 검은 글이 짙은 바탕에 묻히면(바탕을 모르는 도형 · 그리개가 칠하지 못한 것) 화면이 그 글의 색만 바꾼다.
  - **`plain=true`** — 화면이 그리다 멈췄을 때 한 번 더 받는 사본. 글 · 번호 · 표 · 그림 · 책갈피는 같고, 수식은 글로 적고 문서의 스타일이 주는 모양 · 테마를 뺐다. 문서 하나 때문에 칸 전체가 비지 않게.
  - 그림의 형식은 내용으로 정한다. `image/x-emf` · `image/x-wmf`는 바이트가 있으나 브라우저가 그리지 못하고, `application/octet-stream`은 쓸 수 없는 그림의 자리다 — 화면이 같은 크기의 상자로 바꾸고, 앞의 둘은 들여오기와 같은 그리개로 그려 그 상자에 넣는다(다르게 그려졌을 수 있어 "다시 그린 그림 — Word에서 견주기"를 붙인다). 서버는 들여올 때 올라온 PNG를 사본에 넣지 않는다 — 만든 뒤에는 어느 그림의 것인지 모른다.
  - 스크립트 · 매크로 · 붙은 개체 · 바깥 그림 · 글꼴 파일은 없고 링크는 `http(s)` · `mailto`만. 받은 요소는 하나도 그대로 넣지 않는다 — 아는 요소 · 속성 · 값(색은 여섯 자리 수, 글꼴은 이름 글자만)만 새로 짓고, 문서의 스타일 id와 이름은 넣지 않는다. 그래도 화면은 그리개가 만든 CSS와 요소를 한 번 더 거르고, 스크립트와 바깥 요청이 막힌 틀 안에만 그린다.
- **짝은 억지로 짓지 않는다**(D59) — 짝을 못 찾은 블록이 있는 조항은 보고 `pair_check`로, 블록은 짝 검사 `pair_missing`으로 보인다.
- 한도: 파일 25 MB(출력물 PDF도) · 풀린 합 200 MiB · 원문 50만 자(언어마다). nginx `location /api/imports`만 `client_max_body_size 26m` · 기한 150초(줄 서기 30 + 읽기 60 + 그림 검사 20 + 여유).
