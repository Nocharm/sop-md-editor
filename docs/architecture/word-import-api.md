# Word 들여오기 API 계약 (5단계)

5단계의 backend(`app/imports/` · `app/word/`)와 화면(`frontend/src/lib/api-imports.ts`)이 함께 보는 계약. 결정은 계획의 D52~D70, 판정은 모두 서버가 하고 화면은 서버가 보낸 칸만 그린다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 모두 로그인해야 한다. 만들기 전의 들여오기는 **올린 사람만** 본다 — 남이면 있는지도 알 수 없게 404 `import_not_found`. 만든 뒤에는 그 판을 읽을 수 있는 사람(D10) 누구나 읽고, 쓰기(확정 · 파일 지움 · 다시 들여오기)는 그 판 원문의 작성자 중 하나나 관리자.
- 시각은 ISO 8601(KST). 줄은 0부터, 글 위치는 UTF-16 code unit.
- 거절은 `{"detail": {"code": …, …}}` — 문구는 `rule.<code>`(까닭이 있으면 `rule.<code>.<reason>`). 보고 문구는 `import.<code>`, 이름은 `import.name.<code>`.
- 원문 글 · 파일 이름 · 보고 글은 로그에 남기지 않는다. Word 파일 · 보기용 사본 · 바꾸기 전 그림은 `Cache-Control: no-store`.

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
  code: string;                          // 문구는 import.<code>, 모르는 코드는 코드 글자 그대로
  level: "must" | "note";                // 꼭 볼 것 · 알림
  lang: DocLang | null;                  // 그 블록이 있는 원문, 문서 전체면 null
  block_id: string | null;
  line: number | null;                   // 그 블록의 첫 줄(미리보기가 그리로 굴린다)
  text: string;                          // 짧은 글, 없으면 ""
  count: number;
}

interface UnknownIcon {
  sha256: string;
  count: number;                         // 쓰인 수
  url: string;                           // 작은 그림
  choice: IconChoice | null;             // 사람이 고른 것, 아직이면 null(그대로 두면 임시 아이콘으로 만든다)
}
type IconChoice =
  | { action: "link"; key: string }      // 있는 아이콘에 잇기 — 별칭이 남아 다음 문서부터 저절로
  | { action: "new"; key: string }       // 새 임시 아이콘
  | { action: "image" }                  // 아이콘이 아니라 보통 그림
  | { action: "drop" };                  // 빼기

interface ImportImage {
  asset_id: string;                      // 원문에 asset:<asset_id>로 들어 있다
  kind: "png" | "jpeg" | "emf" | "wmf" | "gif" | "bmp";
  needs_png: boolean;                    // 브라우저가 PNG로 바꿔 올려야 한다(emf · wmf · gif · bmp이고 아직 안 올림)
  width_mm: number;                      // 모르면 0
  url: string;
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
  report: ReportItem[];                  // 꼭 볼 것 먼저, 그 안은 문서 차례
  icons: UnknownIcon[];
  images: ImportImage[];                 // 화면이 할 일이 있는 것(needs_png)과 보고에 걸린 것만
  images_pending: number;                // needs_png의 수 — 0이 아니면 만들 수 없다
  checks: Partial<Record<DocLang, { block: number; warn: number }>>;   // 만들었을 때의 검사 수(미리보기의 검사와 같은 함수)
  same_file: SameFile[];
  document_id: number | null;            // created일 때
  revision_id: number | null;
  has_file: boolean;                     // 원래 Word가 남아 있다
  counts: Record<string, number>;        // 이름 → 수(글 없음) — "수만 복사"의 재료
}

// RevisionOut에 더하는 칸 — 들여온 판이 아니면 null
interface RevisionImport {
  import_id: number;
  is_confirmed: boolean;
  confirmed_by: Person | null;
  confirmed_at: string | null;
  must_count: number;                    // 꼭 볼 것의 수
  has_file: boolean;
  actions: ("confirm" | "delete_file" | "reimport")[];   // 지금 이 사람이 할 수 있는 것
}
// RevisionOut.imported: RevisionImport | null
```

## 길

| 길 | 본문 | 답 | 거절(그 밖에 404 `import_not_found`) |
|---|---|---|---|
| `POST /api/imports` | multipart `file` | 201 `ImportView` | 422 `import_not_docx {reason}` · `import_protected` · `import_unreadable` · `import_empty` · `import_too_large {reason, max}` · `import_timeout`, 503 `import_busy` |
| `GET /api/imports/{id}` | | `ImportView` | |
| `DELETE /api/imports/{id}` | | 204 — 만들기 전에 버림 | `import_used` 409(이미 만듦) |
| `PUT /api/imports/{id}/layout` | `{layout}` | `ImportView` — 그 배치로 다시 읽는다. 고른 아이콘 · 올린 PNG는 파일이 같으니 남는다 | `import_used` 409 + 읽기의 422 · 503 |
| `GET /api/imports/{id}/preview?lang=` | | 미리보기 답과 같은 꼴(`html` · `issues` …) — 그림 · 아이콘 주소는 들여오기의 것 | |
| `GET /api/imports/{id}/images/{asset_id}` | | 그림 바이트(바꾼 PNG가 있으면 그것) | |
| `PUT /api/imports/{id}/images/{asset_id}` | PNG 바이트 | `ImportView` | `image_invalid` 422(지금의 그림 올리기와 같은 검사) · `import_used` 409 |
| `PUT /api/imports/{id}/icons` | `{choices: {[sha256]: IconChoice}}` — 보낸 것만 바꾼다 | `ImportView` | `icon_not_found` 404 · `icon_key_invalid` · `icon_key_taken`(지금의 아이콘 등록과 같다) · `import_used` 409 |
| `POST /api/imports/{id}/document` | `{kind, dept_code: string \| null, created_lang, head: Partial<Record<DocLang, {doc_no, title, rev, dept}>>}` | 201 `{document_id, revision_id}` — 문서 · 판 1 · 원문 · 그림 · 아이콘 · 사건 `import`가 한 번에(중간에 틀리면 아무것도 없다) | `import_used` 409 · `import_images_pending {count}` 409 · 지금의 문서 만들기 거절 |
| `GET /api/imports/{id}/view?plain=` | | 보기용 사본 docx(자동 번호를 글로 · 변경 추적 받아들임 · 문단마다 책갈피), `no-store`. `plain=true`면 덜 꾸민 사본(아래) | `import_file_gone` 404 |
| `GET /api/imports/{id}/marks?lang=` | | `{marks: {[block_id]: number}}` — 블록 표지 → 보기용 사본의 문단 번호(책갈피 `p<n>`). 들여온 때의 것이라 그 뒤 새로 생긴 블록은 없고, 들여오지 않은 언어면 비어 있다 | |
| `GET /api/imports/{id}/file` | | 원래 Word, `no-store` | `import_file_gone` 404 |
| `DELETE /api/imports/{id}/file` | | 204 — 해시 · 이름 · 보고는 남는다 | `not_allowed` 403 |
| `POST /api/imports/{id}/confirm` | `{version: Partial<Record<DocLang, number>>}` — 작성자가 본 원문들의 version | `RevisionOut` | `revision_not_draft` 409 · `version_conflict` 409 · `not_allowed` 403 |
| `POST /api/revisions/{id}/reimport` | multipart `file` | 201 `ImportView`(그 판에 이어진 읽기 — 만들기 대신 아래 apply) | `import_not_allowed_now` 409 + 읽기의 거절 |
| `POST /api/imports/{id}/apply` | `{versions}` | `{document_id, revision_id}` — 확정 전이면 같은 판의 원문을 바꾸고(앞 글은 저장 기록 `import`), 마지막 판이 발행됐으면 새 판 초안 | `import_used` · `import_images_pending` · `version_conflict` 409 |

## 규칙

- **읽기는 격리 자식 하나에서**(D70) — 동시에 하나, 30초까지 줄을 서고 그 뒤 `import_busy`. 60초를 넘으면 `import_timeout`. 어떤 파일도 backend를 멈추거나 메모리를 다 쓰지 못한다.
- **`import_not_docx`의 까닭**: `doc`(옛 .doc) · `pdf` · `other`. **`import_protected`**: 암호나 DRM. **`import_unreadable`**: 깨진 파일 · 안전하지 않은 zip · 읽을 수 없는 XML. **`import_empty`**: 글이 없음. **`import_too_large`의 까닭**: `file`(MB) · `content`(풀린 크기 · 요소 수) · `source`(원문 글자 수) — `max`는 그 단위의 수.
- **만들지 않은 들여오기**는 7일 뒤 지운다(파일째). **원래 Word**는 그 문서가 처음 발행될 때 지운다.
- **확정 전에는 얼릴 수 없다** — 얼림 검사 `import_not_confirmed`(막음, 판 전체라 줄 0). 확정은 원문을 바꾸지 않는다.
- **보기용 사본**(D67 — `app/word/view_copy.py`가 부를 때마다 만들고 저장하지 않는다, 화면 `src/lib/original-render.ts`가 docx-preview로 그린다). 두 쪽이 함께 아는 것:
  - 본문의 문단마다 책갈피 `p<n>` 하나(표 칸 · 글상자 · 도형 안까지, 머리말 · 꼬리말 · 각주에는 없다). 자동 번호는 문단 앞의 글이다.
  - 표 스타일 `smde-box`는 글상자, `smde-shape`는 그리지 못하는 도형 · 차트(안의 글과 사진만 — "Word에서 보기"라는 말은 화면이 얹는다). 도형마다 한 줄이고 알 수 있는 바탕색은 칸의 음영이다.
  - 문단 스타일 `smde-host`는 책갈피만 쓰고 화면이 감추는 문단 — 상자만 든 문단(그 상자 맨 앞에 있다)과 Word에 줄째 숨긴 문단.
  - 글자 스타일 `smde-note`는 각주를 가리키는 표시 — 그리개가 쪽마다 1부터 다시 세므로 감춘다(맞는 번호는 바로 앞에 글로 있다). `smde-altered`는 Word에서 자르거나 돌린 그림(그 전 그림이 그대로 있고, 화면이 그 말을 적는다), `smde-dots`는 강조점이 찍힌 글(그리개가 모르는 서식이라 화면이 찍는다).
  - 머리말 · 꼬리말의 쪽 번호는 "#"이다 — 파일에는 마지막에 저장한 쪽의 수 하나뿐이다. 전체 쪽 수는 그대로다.
  - 흰 글이 흰 종이에 묻히거나 검은 글이 짙은 바탕에 묻히면(바탕을 모르는 도형 · 그리개가 칠하지 못한 것) 화면이 그 글의 색만 바꾼다.
  - **`plain=true`** — 화면이 그리다 멈췄을 때 한 번 더 받는 사본. 글 · 번호 · 표 · 그림 · 책갈피는 같고, 수식은 글로 적고 스타일 · 테마를 뺐다. 문서 하나 때문에 칸 전체가 비지 않게.
  - 그림의 형식은 내용으로 정한다. `image/x-emf` · `image/x-wmf`는 바이트가 있으나 브라우저가 그리지 못하고, `application/octet-stream`은 쓸 수 없는 그림의 자리다 — 화면이 같은 크기의 상자로 바꾼다.
  - 스크립트 · 매크로 · 붙은 개체 · 바깥 그림 · 글꼴 파일은 없고 링크는 `http(s)` · `mailto`만. 받은 요소는 하나도 그대로 넣지 않는다 — 아는 요소 · 속성 · 값(색은 여섯 자리 수, 글꼴은 이름 글자만)만 새로 짓고, 문서의 스타일 id는 `s<n>`으로 바뀐다. 그래도 화면은 그리개가 만든 CSS와 요소를 한 번 더 거르고, 스크립트와 바깥 요청이 막힌 틀 안에만 그린다.
- **짝은 억지로 짓지 않는다**(D59) — 짝을 못 찾은 블록이 있는 조항은 보고 `pair_check`로, 블록은 짝 검사 `pair_missing`으로 보인다.
- 한도: 파일 25 MB · 풀린 합 200 MiB · 원문 50만 자(언어마다). nginx `location /api/imports`만 `client_max_body_size 26m`.
