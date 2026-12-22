# 2단계 — 두 언어 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 한 판에 영어 · 한국어 원문 두 벌을 두고, 같은 블록 표지로 짝을 지어 규칙 검사 · 같은 자리 전환 · 짝 보기 · PDF 한 파일 두 세트(영어 → 한국어)까지 돈다.

**Architecture:** 원문 표(`revision_sources`)는 이미 언어마다 한 줄이고 얼림 · 기록 · 작성자도 언어마다 돈다. 새로 더하는 것은 (1) 둘째 언어 원문을 지금 원문의 복사로 만드는 API, (2) 짝 판정 한 곳 `app/pairs/`(순수 함수 — 짝 검사 · 넣을 자리 · 짝 줄 · 짝 행), (3) 미리보기 · 얼림이 다른 언어의 저장된 글과 짝 검사를 함께 돌리기, (4) Typst 한 번에 세트 여럿을 찍는 인쇄 꼴, (5) 화면의 언어 탭 · 같은 자리 전환 · 짝 보기 화면. 판정은 모두 서버, 화면은 서버 값을 그린다.

**Tech Stack:** FastAPI · SQLAlchemy(async) · Alembic · markdown-it-py(기존 방언) · PyPI `typst` · pypdf(시험) / Next.js 16 · React 19.2 · CodeMirror 6 · vitest 4 + jsdom · playwright-core(스모크).

**Spec:** [`docs/specs/2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md) — U7 · U13 · U16, §5.2, §6.4, §6.8, §6.13-2. 화면 틀은 [`2026-12-21-visual-redesign-design.md`](../specs/2026-12-21-visual-redesign-design.md).

## Global Constraints

- 참고 저장소 `~/Documents/sop-archivist`는 읽기만 한다.
- 커밋은 로컬에만, 원격 붙이기 · 푸시 없음(사용자 2026-12-22 "우선은 로컬에서만"). 태스크마다 적힌 브랜치에서 일하고 커밋한 뒤 `main`에 `--no-ff`로 합치고 브랜치를 지운다.
- `git add <파일>`로만 담는다. 커밋에 Claude 서명 줄을 넣지 않는다. 메시지는 `type(scope): English summary — 한국어 요약`, 까닭을 적는다. 커밋마다 `PROGRESS.md`에 1–3줄(같은 커밋).
- 배포 런타임 Python 3.11(`ruff` `target-version = "py311"`), 단일 워커. 모델을 바꾸면 Alembic 리비전(`--rev-id 000N`, 생성물을 직접 읽는다). 운영 자료가 아직 없다(배포 전) — 리비전이 로컬 개발 자료를 바꾸는 것은 된다.
- 판정은 서버 한 곳 — 화면은 서버가 보낸 값(`actions` · `addable_langs` · 검사 · 짝 행 · 짝 줄)만 그린다.
- `raise_rule` 코드는 `rule.<code>`, `Issue` 코드는 `check.<code>` 문구를 en · ko 둘 다 같은 커밋에(`tests/test_invariants.py`가 {변수}까지 본다). 화면 문구도 en · ko 짝.
- effect · 타이머 · 창 듣기는 `frontend/src/lib/use-*.ts`에만(ESLint). 모달은 네이티브 `<dialog>`.
- 원문 글자를 로그에 남기지 않는다. 오류를 조용히 삼키지 않는다.
- API 글 위치는 UTF-16, 줄은 0부터, 원문 줄바꿈은 `\n`.
- 문서 언어는 `en` · `ko` 둘뿐. **인쇄 · 탭 · 짝 행의 차례는 영어 → 한국어**(U13).
- 스모크 기대값을 낮추거나 단계를 빼지 않는다 — 1~8단계는 그대로 두고 9~11단계를 더한다. 스모크는 testid로만 찾는다.
- 하위 에이전트를 쓰면 model을 적고 서버 · 브라우저를 띄우게 하지 않는다. 프로그램은 내가 띄운 것만 끈다.
- 모듈을 더하거나 바꾸면 `backend/CLAUDE.md` · `frontend/CLAUDE.md` 구조 줄을 같은 커밋에서.
- 실서버 IP · 시크릿 · `.env`를 넣지 않는다. 시험 자료는 합성.

## 이 계획에서 정하는 것 (D23~)

1단계 D1~D22에 이어 번호를 붙인다 — 코드 주석이 `D번호`로 가리킨다. **확인 필요**는 계획 검토 때 사용자가 볼 것(받아들이면 끝난 뒤 설계 §9로 옮긴다).

| # | 결정 | 까닭 |
|---|---|---|
| D23 | **둘째 언어 더하기 = 지금 원문을 표지째 복사**, 머리 `lang`만 새 언어로. 작성자 = 더한 사람(넘기기는 1단계 그대로). draft 판에서만, 그 판 원문의 작성자 중 하나나 관리자. 언어 빼기는 없다. 새 문서는 지금처럼 한 언어로 만들고(D21) 둘째 언어는 만든 뒤 더한다. **확인 필요** | 표 모양 · 병합 · 번호 · 아이콘 · 그림이 처음부터 짝과 같아 "뼈대 맞춤"(U7)이 저절로 되고, 번역자는 블록마다 글만 바꾼다. 템플릿 뼈대로 시작하면 블록마다 "번역 없음"을 하나씩 넣어야 한다. 대가: 복사한 장 이름이 템플릿 검사(그 언어 장 이름)에 걸려 번역 전까지 막음으로 보인다 — 할 일 목록으로 읽힌다 |
| D24 | **짝 검사 코드 · 무게**(아래 표). 막음: 짝 없음 · 종류 다름 · 제목 번호 다름 · 표 크기 · 병합 다름 · 아이콘 다름 · 차례 다름 · 머리(doc_no · type · rev) 다름. **경고: 숫자 다름 · 같은 글(번역 안 한 듯)**. 흐름도 상자 수는 4단계(mermaid를 그릴 때). **확인 필요** | 숫자는 "1만" ↔ "10,000", "half an hour" ↔ "30분"처럼 맞는 번역도 걸린다 — 막으면 얼림에서 빠져나갈 길이 없다. 같은 글은 "N/A" · 문서 번호만인 블록이 정말 같을 수 있다 |
| D25 | 짝 검사가 보는 다른 언어 글은 **서버에 저장된 글**. 미리보기 = 이쪽 친 글 + 저쪽 저장 글, 얼림 = 둘 다 저장 글. 한 언어만이면 짝 검사를 돌리지 않는다 | 두 사람이 두 언어를 동시에 써도 서로의 친 글을 기다리지 않는다 |
| D26 | **같은 자리 전환**: 화면 머리 메타 줄 오른쪽 탭 `[English | 한국어 | 짝 보기]`(있는 언어만, 더할 수 있으면 `+ 한국어`). 단축키 **Alt+L** = 두 언어 사이 오가기(`event.code === "KeyL"`, Ctrl · Meta 없이). 전환 = 자동 저장 flush → 서버가 커서 줄의 블록 짝 줄을 준다 → 새 언어 편집기를 그 줄에서 열고 커서 줄이 있던 높이(편집기 위에서 px)에 세운다. URL `?lang&line&top`. **확인 필요(단축키)** | U16. Alt+L은 Chrome · CodeMirror 기본에 묶이지 않았다. 한국어 자판에서도 `code`는 KeyL |
| D27 | **짝 보기**는 새 화면 `/documents/[id]/revisions/[rid]/pairs`(읽기만). 서버가 행 목록을 준다 — 문서 머리 행 + 짝 블록 행, 차례는 영어 차례이고 한국어에만 있는 블록은 한국어에서 바로 앞 짝 블록 뒤에. 행마다 두 쪽 블록 HTML(판 비교의 `render_block_html`) · 줄 · 그 짝의 검사. 한 행 = CSS grid 한 줄이라 긴 쪽에 맞춰 높이가 같다. 누르면 행이 밝아지고 검사가 붙는다, 두 번 누르면 그 언어 편집기의 그 줄로, 위 막대에 어긋난 행 수 · 이전 · 다음 | U16 "확인하기 쉬워야". 판 비교(compare)와 같은 짝짓기 · 그리기를 다시 쓴다 |
| D28 | **PDF 한 파일**: 두 언어면 영어 세트 → 한국어 세트를 Typst 한 번에(세트마다 새 쪽 · 그 언어 머리말 · 쪽 번호 1부터 · "쪽 / 세트 쪽 수"), 한 언어면 한 세트. 보관본은 판마다 하나(`revision_pdfs`에서 `lang`을 뺀다, 리비전 `0008`). 받기 `GET /api/revisions/{id}/pdf`(lang 없음), 이름 `SOP-QA-001_Rev4_en-ko.pdf` · 한 언어는 지금처럼 `…_ko.pdf`. 사건 `pdf_sha256`은 글 하나 | U13. 세트를 따로 찍어 붙이면 PDF 합치기 의존성이 는다 |
| D29 | 문서 목록의 번호 · 제목 · 판 Rev. 사본(D3)은 **문서를 만든 언어**(`documents.created_lang`, 리비전 `0007`)의 원문을 저장할 때만 고친다. **확인 필요** | 둘째 언어 저장마다 목록 제목이 영어 ↔ 한국어로 바뀌지 않게. 두 언어의 doc_no · rev가 다르면 D24 머리 검사가 막는다 |
| D30 | 짝 검사의 다른 언어 해석은 `(원문 id, version)` 열쇠로 프로세스 안에 `PARTNER_CACHE_SIZE = 8`개까지 둔다 | 미리보기는 타자 400ms마다 온다 — 50만 자 원문 해석 ≈ 0.25초를 매번 더하지 않게 |

### D24 짝 검사 — 코드 · 무게 · 값

`check_pairs`가 낸다. 짝 없음만 빠진 쪽에, 나머지는 두 쪽 모두에(줄 · block_id는 그쪽 것). 문구는 `check.<code>` en · ko.

| 코드 | 무게 | args | 언제 |
|---|---|---|---|
| `pair_missing` | block | `lang`(블록이 있는 언어) | 다른 언어에만 있는 표지 블록. 줄 = 넣을 자리, `fix` = 그 블록 원문(표지 포함)을 넣을 자리에 넣는 TextEdit 하나 |
| `pair_kind` | block | `mine` · `other`(나무 노드 종류 `heading` · `para` · `figure` · `table` · `code` · `flowchart`) | 같은 표지인데 종류가 다름 |
| `pair_heading` | block | `mine` · `other`(예 `## 6.2`) | 제목 단계나 조항 번호가 다름 — 7마디 이상 번호 문단(`PARAGRAPH_CLAUSE_MIN_DEPTH`)도 번호를 본다 |
| `pair_table_size` | block | `mine` · `other`(예 `4×3`) | 행 수 · 열 수 · 머리 행 수 중 하나가 다름(머리 행이 다르면 `4×3 (1)` 꼴) |
| `pair_table_merge` | block | — | 크기는 같은데 칸마다 (colspan, rowspan, covered)가 다름 |
| `pair_icons` | block | `mine` · `other`(키를 `, `로) | 블록 안 아이콘 키의 차례가 다름 |
| `pair_order` | block | — | 짝인데 차례가 다름 — 영어 차례에 놓은 한국어 자리의 가장 긴 증가 부분열 밖(두 쪽이 같은 블록을 고르게 늘 영어 기준) |
| `pair_front_matter` | block | `field` · `mine` · `other` | 머리 `doc_no` · `type` · `rev` 가운데 다른 칸마다 하나, 줄 0. `title` · `dept` · `lang`은 언어마다 다르다 |
| `pair_numbers` | warn | `mine` · `other`(짝을 못 찾은 수, 각 5개까지 `, `로) | 블록 글의 수를 ±0.5%로 짝지어 남는 수가 있음(표는 모든 칸) — 코드 · 흐름도 블록은 보지 않는다 |
| `pair_same_text` | warn | — | 공백을 모은 블록 글이 두 언어에서 같고 글자 두 개 이상 이어진 낱말(`[^\W\d_]{2,}`)이 있음 — 코드 · 흐름도 블록은 보지 않는다 |

## Review Focus

시험이 따로 붙잡지 않으면 사람이 먼저 겪을 것 — 각 줄의 시험은 그 코드를 가진 태스크에 넣었다.

1. **커서가 블록 밖일 때 전환** — 문서 머리 · 빈 줄 · 첫 블록 앞 · 끝에 있을 때 Alt+L. 머리 · 첫 블록 앞은 상대 줄 0, 빈 줄은 바로 앞 블록의 짝으로 가야 한다(T4 `test_find_pair_line_off_block`).
2. **목록 · 상자 안 블록** — 목록 항목 문단의 짝 없음을 넣으면 목록 머리(`- `)까지 들어가고, 짝 보기 행은 `<li>` 감싸개로 그려져야 한다(T2 `test_pair_missing_fix_inside_a_list`, T4 `test_pair_rows_wrap_list_blocks`).
3. **수 읽기** — 날짜(`2026-12-22` ↔ `2026년 12월 22일`) · 범위(`2–8 ℃` ↔ `2-8 °C`) · 유니코드 빼기(`−20`) · 천 단위 쉼표 · `6.2항` ↔ `section 6.2`가 맞는 번역으로 읽혀야 한다(T2 `test_extract_numbers_*`).
4. **머리가 없거나 깨진 원문에 언어 더하기** — `lang:` 줄이 없으면 더하고, 머리가 없으면 만들고, YAML이 깨졌으면 그대로 복사해 템플릿 검사가 알리게(T1 `test_set_front_matter_value`).
5. **한 세트에만 있는 그림 · 아이콘** — 한국어 세트만 쓰는 그림도 PDF에 박혀야 한다(T5 `test_pdf_two_sets_embed_media_of_either_set`).

## 시작 전

- [ ] `main`이 깨끗한지(`git status --short` 빈 줄), 포트 8787 · 3787이 비었는지(`lsof -nP -iTCP:8787 -sTCP:LISTEN`) 본다.
- [ ] 지금 `main`으로 새 sqlite DB에서 스모크를 `SHOTS=1`로 돌려 그림을 `.dev/smoke/before-p2/`에 둔다(마지막 보고의 "지금" 그림). 8/8이어야 한다.

## 파일 지도

| 파일 | 맡은 일 | 태스크 |
|---|---|---|
| `backend/alembic/versions/0007_two_languages.py` | `documents.created_lang` 칸(채우기 포함) · 사건 종류 `language` | T1 |
| `backend/app/dialect/front_matter.py` | `set_front_matter_value` 더함 | T1 |
| `backend/app/documents/{models,service,lifecycle,schemas,router}.py` | 언어 더하기 · `addable_langs` · 목록 사본 언어 | T1, T3, T5 |
| `backend/app/pairs/__init__.py` · `numbers.py` · `check.py` | 짝 판정 한 곳(순수) — 수 읽기 · `check_pairs` · 넣을 자리 | T2 |
| `backend/app/pairs/partner.py` | 다른 언어 저장 글 해석 + 캐시(D30) | T3 |
| `backend/app/checks/collect.py` | 미리보기 검사에 짝 검사 | T3 |
| `backend/app/pairs/rows.py` · `router.py` | 짝 줄 · 짝 행 · API | T4 |
| `backend/app/pdf/{build,service,router,models}.py` · `styles/sop.typ` · `wi.typ` · `alembic/versions/0008_one_pdf_per_revision.py` | 세트 여럿 PDF · 보관본 판마다 하나 | T5 |
| `frontend/src/lib/api-pairs.ts` · `lang-switch-model.ts` · `use-lang-shortcut.ts` | 짝 API · 탭 차례 · Alt+L | T6 |
| `frontend/src/components/editor/lang-tabs.tsx` | 언어 탭 · 더하기 단추 | T6 |
| `frontend/src/components/editor/source-editor.tsx` · `app/documents/[id]/revisions/[rid]/page.tsx` · `lib/use-codemirror.ts` | 전환 흐름 · `top` 세우기 | T6 |
| `frontend/src/app/documents/[id]/revisions/[rid]/pairs/page.tsx` · `components/pairs/pair-table.tsx` · `lib/pairs-model.ts` | 짝 보기 | T7 |
| `frontend/scripts/pw-smoke.mjs` · `scripts/README.md` | 스모크 9~11단계 | T8 |

---

### Task 1: 둘째 언어 더하기 (backend)

브랜치 `feat/p2-1-add-language`.

**Files:**
- Create: `backend/alembic/versions/0007_two_languages.py`
- Modify: `backend/app/documents/models.py`(`Document.created_lang` · `EventKind`에 `"language"`), `service.py`, `lifecycle.py`, `schemas.py`, `router.py`, `backend/app/dialect/front_matter.py`, `backend/app/dialect/__init__.py`(내보내기)
- Modify: `frontend/src/lib/i18n-messages.ts`(`rule.lang_exists` en · ko, 사건 종류 문구가 있으면 `language`도 — `rg -n "event\\." frontend/src`로 먼저 본다)
- Test: `backend/tests/documents/test_languages.py`(새), `backend/tests/dialect/test_front_matter.py`(새)

**Interfaces:**
- Produces: `set_front_matter_value(source: str, key: str, value: str) -> str`(`app.dialect`) · `service.add_source(session, *, revision_id: int, lang: Lang, actor: str) -> RevisionSource` · `lifecycle.list_addable_langs(revision: Revision, sources: Sequence[RevisionSource | SourceMeta], *, login_id: str, sysadmin: bool) -> list[Lang]` · `RevisionOut.addable_langs: list[Lang]` · API `POST /api/revisions/{id}/sources` 본문 `{"lang": "en"}` → 201 `SourceMetaOut` · `Document.created_lang: Mapped[str]`(CHECK lang) · 사건 `language` payload `{"lang": <새 언어>, "from_lang": <복사한 언어>}`.

- [ ] **Step 1: 머리 값 바꾸기 시험을 쓴다** — `tests/dialect/test_front_matter.py`

```python
def test_set_front_matter_value() -> None:
    src = '---\ndoc_no: "SOP-1"\nlang: ko\nrev: "4"\n---\n\n# 1 목적 {#b-aaaa}\n'
    assert set_front_matter_value(src, "lang", "en") == src.replace("lang: ko", "lang: en")
    no_lang = '---\ndoc_no: "SOP-1"\n---\n\n# 1 x {#b-aaaa}\n'
    out = set_front_matter_value(no_lang, "lang", "en")
    assert read_front_matter(out.split("---\n")[1])[0] == {"doc_no": "SOP-1", "lang": "en"}
    assert out.endswith("\n# 1 x {#b-aaaa}\n")
    assert set_front_matter_value("# 1 x {#b-aaaa}\n", "lang", "en") == "---\nlang: en\n---\n\n# 1 x {#b-aaaa}\n"
    broken = "---\nlang: [ko\n---\n\n# 1 x\n"
    assert set_front_matter_value(broken, "lang", "en") == broken  # 못 읽는 머리는 손대지 않는다 — 템플릿 검사가 알린다
```

- [ ] **Step 2: 돌려 실패를 본다** — `cd backend && .venv/bin/python -m pytest tests/dialect/test_front_matter.py -q` → ImportError(`set_front_matter_value`).
- [ ] **Step 3: `set_front_matter_value`를 `app/dialect/front_matter.py`에** — 머리 블록은 parser가 front matter로 읽는 그 꼴(첫 줄 `---`부터 다음 `---`까지). `key:`로 시작하는 줄이 있으면 그 줄만 `key: value`로, 없으면 닫는 `---` 앞에 한 줄. 머리가 없으면 맨 위에 새 머리 + 빈 줄. `read_front_matter`가 이슈를 내면 원문 그대로. 값은 영문 소문자만 받으므로 따옴표 없이 쓴다.
- [ ] **Step 4: 통과를 본다** — 같은 명령 → PASS.
- [ ] **Step 5: 언어 더하기 시험을 쓴다** — `tests/documents/test_languages.py`(도우미는 `tests/documents/__init__.py`의 `post_doc` · `put_source` · `get_source` · `list_events` · `list_snapshots` · `as_user`)

```python
def test_add_language_copies_the_source_with_its_markers(client): ...
    # ko 문서(제목 · 문단 · 병합 표 · 아이콘)를 저장 → POST sources {"lang": "en"} (작성자) → 201, body["lang"] == "en", author_login == 작성자
    # en 원문의 블록 표지 차례 == ko 원문의 차례 (parse_document(...).blocks의 id)
    # en 머리: lang == "en", doc_no · rev · title은 ko와 같다; 머리 밖 글은 한 글자도 같다
    # en 기록: reason "created" 하나; 사건 마지막: kind "language", payload == {"lang": "en", "from_lang": "ko"}

def test_add_language_rules(client, sysadmin): ...
    # 같은 언어 두 번 → 409 rule lang_exists; 작성자 아닌 qa.other → 403 not_allowed; dev.admin → 201
    # 얼린 판 → 409 revision_not_draft; lang "fr" → 422

def test_addable_langs_in_revision_out(client): ...
    # ko만인 draft: 작성자 GET /api/revisions/{id} → addable_langs == ["en"], 다른 사람 → []
    # 더한 뒤 → []; 얼린 판 → []

def test_list_copy_follows_the_created_language(client): ...
    # ko로 만든 문서에 en을 더하고 en 머리 title을 "Weighing"으로 저장 → GET /api/documents 제목은 ko 제목 그대로
    # ko 머리 title을 바꿔 저장 → 목록 제목이 바뀐다

def test_open_next_copies_both_languages(client): ...
    # 두 언어 판을 얼리고(짝 검사가 막지 않게 같은 원문으로) 발행 → 다음 판 열기 → 두 원문이 글자 그대로, 작성자 = 연 사람
```

- [ ] **Step 6: 돌려 실패를 본다** — `.venv/bin/python -m pytest tests/documents/test_languages.py -q` → 404/405(라우트 없음) · KeyError(`addable_langs`).
- [ ] **Step 7: 모델 · 리비전 `0007`** — `Document.created_lang`(String(2), CHECK `lang`, NOT NULL), `EventKind`에 `"language"`(CHECK를 리비전에서 바꾼다). `0007`은 칸을 nullable로 더한 뒤 각 문서의 가장 작은 판의 가장 작은 원문 id의 `lang`으로 채우고 NOT NULL로(sqlite는 `batch_alter_table` — `0004`의 제약 이름 꼴을 읽고 따른다). 내릴 때는 칸을 빼고 CHECK를 되돌린다.
- [ ] **Step 8: `create_document`가 `created_lang=lang`을 넣고, `_copy_front_matter`가 저장한 원문의 언어가 `document.created_lang`일 때만 고친다(D29)** — `_write_source`에서 원문 언어를 넘긴다.
- [ ] **Step 9: `list_addable_langs`(lifecycle — 판정 한 곳)와 `add_source`(service)** — 판정: draft이고 (관리자 또는 그 판 원문의 작성자 중 하나)면 `("en", "ko")` 가운데 없는 언어, 아니면 `[]`. `add_source` 차례: 판 잠금(`_lock_revision`과 같은 FOR UPDATE) → draft 아니면 409 `revision_not_draft` → 이미 있으면 409 `lang_exists` → `list_addable_langs`에 없으면 403 `not_allowed` → 다른 언어 원문(하나뿐)을 `set_front_matter_value(text, "lang", lang)`로 복사 → 원문 행(version 1, author = actor) · 기록 `created` · 사건 `language` → commit. 둘 다 원문 글자를 로그에 남기지 않는다.
- [ ] **Step 10: 스키마 · 라우트** — `AddSourceIn{lang: Lang}`, `RevisionOut.addable_langs`(`_build_revision_outs`가 `list_addable_langs`로 채운다 — `get_revision` · `get_document` 둘 다), `POST /api/revisions/{revision_id}/sources` → 201. i18n `rule.lang_exists`: en "This revision already has that language." · ko "이 판에는 이미 그 언어가 있습니다."
- [ ] **Step 11: 통과를 본다** — `.venv/bin/python -m pytest tests/documents tests/dialect tests/test_invariants.py -q` → PASS.
- [ ] **Step 12: 옛 DB 채우기를 손으로 본다** — 임시 sqlite에서 `DATABASE_URL=sqlite+aiosqlite:///<scratch>/m.db .venv/bin/alembic upgrade 0006` → 문서 · 판 · 원문(ko) 한 벌을 SQL로 넣고 → `alembic upgrade head` → `select created_lang from documents`가 `ko`. `alembic downgrade 0006`도 오류 없이.
- [ ] **Step 13: 전체 · 커밋** — `.venv/bin/python -m pytest -q -n auto && .venv/bin/ruff check app tests` → 모두 PASS. `backend/CLAUDE.md`(documents 줄에 언어 더하기 · `addable_langs` · 목록 사본 언어, alembic 줄에 `0007`), `PROGRESS.md` 한 줄.

```bash
git add backend/alembic/versions/0007_two_languages.py backend/app/documents/*.py backend/app/dialect/front_matter.py backend/app/dialect/__init__.py backend/tests/documents/test_languages.py backend/tests/dialect/test_front_matter.py frontend/src/lib/i18n-messages.ts backend/CLAUDE.md PROGRESS.md
git commit -m "feat(documents): add a second language as a copy of the source — 둘째 언어를 지금 원문의 복사로 더하기"
```

---

### Task 2: 짝 판정 (순수 함수)

브랜치 `feat/p2-2-pair-checks`.

**Files:**
- Create: `backend/app/pairs/__init__.py` · `numbers.py` · `check.py`
- Modify: `frontend/src/lib/i18n-messages.ts`(`check.pair_*` 열 개 en · ko)
- Test: `backend/tests/pairs/__init__.py` · `test_numbers.py` · `test_check_pairs.py`

**Interfaces:**
- Consumes: `parse_document` · `build_doc_tree` · `BlockRef` · `Issue` · `TextEdit` · `read_clause_number` · `PARAGRAPH_CLAUSE_MIN_DEPTH`.
- Produces:
  - `NUMBER_TOLERANCE = 0.005`(±0.5%, 설계 §6.4) · `extract_numbers(text: str) -> list[float]` · `find_unmatched_numbers(mine: Sequence[float], other: Sequence[float], *, tolerance: float = NUMBER_TOLERANCE) -> tuple[list[float], list[float]]`
  - `@dataclass(frozen=True) class PairSide: lang: str; parsed: ParsedDocument; tree: DocTree` · `build_pair_side(lang: str, source: str) -> PairSide`
  - `check_pairs(mine: PairSide, other: PairSide) -> list[Issue]` — 이쪽(mine) 원문 기준 줄 · block_id · fix
  - `find_insert_spot(mine: PairSide, other: PairSide, block_id: str) -> tuple[int, int]` — (글 위치, 줄): other에만 있는 블록을 mine에 넣을 자리
  - `read_block_text(parsed: ParsedDocument, block: BlockRef) -> str` — 표지까지 포함한 블록 원문(표 · 울타리는 위 표지 줄부터, 끝 줄바꿈 없이)
  - `PAIRED_FRONT_MATTER = ("doc_no", "type", "rev")` · `PRIMARY_LANG = "en"`(차례 판정 기준)

- [ ] **Step 1: 수 읽기 시험** — `tests/pairs/test_numbers.py`

```python
@pytest.mark.parametrize(("mine", "other"), [
    ("30분 동안", "for 30 minutes"),
    ("1,000 mL", "1000 mL"),
    ("2–8 ℃", "2-8 °C"),
    ("−20 ℃", "-20 °C"),
    ("0.5% 이내", "within 0.5 %"),
    ("6.2항에 따라", "per section 6.2"),
    ("2026-12-22", "2026년 12월 22일"),
    ("1.2.3 절", "clause 1.2.3"),
    ("30.1", "30"),  # 0.33% — 허용 안
])
def test_extract_numbers_reads_matching_translations(mine, other):
    assert find_unmatched_numbers(extract_numbers(mine), extract_numbers(other)) == ([], [])

def test_extract_numbers_values():
    assert extract_numbers("2–8 ℃, −20 ℃, 1,000 mL") == [2, 8, -20, 1000]
    assert extract_numbers("2026-12-22") == [2026, 12, 22]
    assert extract_numbers("1.2.3") == [1, 2, 3]
    assert extract_numbers("pH 7.0") == [7.0]

def test_find_unmatched_numbers_counts_and_tolerance():
    assert find_unmatched_numbers([45], [54]) == ([45], [54])
    assert find_unmatched_numbers([30, 30], [30]) == ([30], [])
    assert find_unmatched_numbers([0], [0.001]) == ([0], [0.001])  # 0은 같은 값만
    assert find_unmatched_numbers([100], [100.5]) == ([], [])
```

- [ ] **Step 2: 실패를 본다** — `.venv/bin/python -m pytest tests/pairs/test_numbers.py -q` → ImportError.
- [ ] **Step 3: `numbers.py`** — 수 = 숫자 덩이. 숫자 사이의 `-` · `–`(범위 · 날짜)는 가름표, 앞이 숫자가 아닌 `-` · `−`(U+2212)는 부호. `,` 뒤에 숫자 셋이 이어지는 꼴은 천 단위. 점이 하나면 소수, 둘 이상이면 마디마다 정수. 짝짓기는 두 쪽을 정렬해 차례로 `|a−b| ≤ tolerance·max(|a|,|b|)`로 맞추고 남는 것을 낸다.
- [ ] **Step 4: 통과** — 같은 명령 → PASS.
- [ ] **Step 5: 짝 검사 시험** — `tests/pairs/test_check_pairs.py`. 원문은 시험 안에서 표지를 직접 적은 짧은 글(`FRONT_EN` · `FRONT_KO` 머리 + 블록). 아래 이름과 확인을 그대로:

```python
def test_pairs_are_quiet_for_a_faithful_translation(): assert check_pairs(ko, en) == [] and check_pairs(en, ko) == []
def test_pair_missing_only_on_the_side_without_the_block():
    # en에 문단 b-p2가 더 있다 → check_pairs(ko, en)에 pair_missing 하나(block_id "b-p2", args {"lang": "en"}, severity block), check_pairs(en, ko)에는 없음
def test_pair_missing_fix_inserts_after_the_previous_pair():
    # en: h1, p1, p2(새), h2 / ko: h1, p1, h2 → fix를 apply_edits로 얹은 ko의 블록 차례 == [h1, p1, p2, h2], 다시 check_pairs → pair_missing 없음
    # 이슈 줄 == 얹은 뒤 p2가 시작하는 줄
def test_pair_missing_fix_at_the_top_and_into_an_empty_source():
    # 짝 블록이 앞에 없으면 머리 바로 뒤에, 이쪽에 블록이 하나도 없으면 끝에 — 얹은 글이 빈 줄로 갈려 블록 차례가 맞는다
def test_pair_missing_fix_inside_a_list():
    # en "- a {#b-li01}\n- b {#b-li02}" / ko "- 가 {#b-li01}" → 얹으면 ko에 "- b {#b-li02}"가 목록 항목으로(나무의 list items 2개)
def test_pair_missing_fix_copies_a_table_with_its_marker_line():
    # 표는 위 표지 줄부터 복사 — 얹은 ko에서 표 블록 id가 같다
def test_pair_kind_heading_and_table_checks():
    # 같은 표지: 제목 ↔ 문단 → pair_kind {mine: "para", other: "heading"}
    # "## 6.2" ↔ "## 6.3" → pair_heading {mine: "## 6.2", other: "## 6.3"}; "## 6.2" ↔ "### 6.2" → pair_heading
    # 3×2 ↔ 3×3 → pair_table_size {mine: "3×2", other: "3×3"}; 같은 크기, 병합만 다름 → pair_table_merge
def test_pair_icons_numbers_same_text():
    # ":icon[goggles] :icon[gloves]" ↔ ":icon[goggles]" → pair_icons {mine: "goggles, gloves", other: "goggles"}
    # "30분" ↔ "45 minutes" → pair_numbers (warn) {mine: "30", other: "45"}
    # "6.2 Weighing" 제목이 두 쪽에 글자 그대로 → pair_same_text (warn); "N/A" 문단은 같아도 없음
def test_pair_order_uses_english_order_on_both_sides():
    # en: a, b, c / ko: a, c, b → 두 쪽 모두 같은 블록 하나에 pair_order (en 기준 LIS)
def test_pair_front_matter_fields():
    # rev "4" ↔ "5" → 두 쪽에 pair_front_matter {field: "rev", mine, other}, 줄 0; title · dept가 달라도 없음
def test_blocks_without_ids_are_not_paired():
    # 저장 전 새 블록(표지 없음)은 짝 검사에서 빠진다 — 이슈 없음
```

- [ ] **Step 6: 실패를 본다** — `.venv/bin/python -m pytest tests/pairs -q` → ImportError.
- [ ] **Step 7: `check.py`** — 블록 = `parsed.blocks` 가운데 id가 있는 것, 나무 노드는 `build_doc_tree`의 노드를 `id`로 모은다(목록 · 인용 · 상자 안까지). 블록 글 = 인라인 `text` · `raw` · `code`의 v(soft · br은 공백), 표는 모든 칸. 넣을 자리: other 차례에서 그 블록 앞쪽으로 mine에도 있는 가장 가까운 블록을 찾아 그 블록 끝 줄 끝에 `"\n\n" + read_block_text(...)`, 없으면 mine 첫 블록 시작(머리 뒤)에 `read_block_text(...) + "\n\n"`, mine에 블록이 없으면 글 끝에. 이슈 정렬은 `collect_checks`와 같은 열쇠(줄 → block 먼저 → 코드).
- [ ] **Step 8: 문구** — `check.pair_*` en · ko(`tests/test_invariants.py`가 args 변수를 본다). 예: `pair_missing` en "Missing here — the {lang} source has this block. Fix inserts a copy to translate." · ko "이 언어에 없는 블록 — {lang} 원문에 있습니다. 고치기를 누르면 번역할 사본이 들어갑니다." 나머지도 무엇이 다른지 + 어떻게 고치는지 한 줄.
- [ ] **Step 9: 통과 · 커밋** — `.venv/bin/python -m pytest tests/pairs tests/test_invariants.py -q && .venv/bin/ruff check app tests` → PASS. `backend/CLAUDE.md`에 `app/pairs/` 줄(짝 판정 한 곳 · 순수), `PROGRESS.md`.

```bash
git add backend/app/pairs backend/tests/pairs frontend/src/lib/i18n-messages.ts backend/CLAUDE.md PROGRESS.md
git commit -m "feat(pairs): rule checks between the two languages — 두 언어 짝 규칙 검사"
```

---

### Task 3: 미리보기 · 얼림에 짝 검사 잇기

브랜치 `feat/p2-3-pair-checks-wiring`.

**Files:**
- Create: `backend/app/pairs/partner.py`
- Modify: `backend/app/checks/collect.py`, `backend/app/documents/lifecycle.py`
- Test: `backend/tests/checks/test_preview_pairs.py`(새), `backend/tests/documents/test_lifecycle.py`(더함)

**Interfaces:**
- Consumes: T2 `PairSide` · `build_pair_side` · `check_pairs`.
- Produces: `PARTNER_CACHE_SIZE = 8` · `async load_partner_side(session, revision_id: int, mine_lang: Lang) -> PairSide | None`(mine_lang이 아닌 언어의 저장된 원문 — 없으면 None — 먼저 id · version만 읽고 캐시에 없을 때만 글을 읽어 스레드에서 해석) · `SourceContext.partner: PairSide | None` · `collect_checks(..., partner: PairSide | None = None)`.

- [ ] **Step 1: 시험** — `tests/checks/test_preview_pairs.py`

```python
def test_preview_lists_pair_issues_against_the_saved_partner(client): ...
    # ko 문서 + en 더함, en에 문단을 하나 더 저장 → POST preview(ko, 지금 ko 글) → checks에 pair_missing(block_id = 그 문단)
    # 그 fix를 apply_utf16_edits로 얹은 글로 다시 preview → pair_missing 없음
def test_preview_has_no_pair_checks_for_one_language(client): ...  # 코드가 "pair_"로 시작하는 검사 없음
def test_partner_parse_is_cached_by_version(client, monkeypatch): ...
    # app.pairs.partner의 해석 함수를 세는 것으로 감싸 ko preview 두 번 → 1번, en 저장(version+1) 뒤 ko preview → 2번
def test_duplicate_marker_in_one_language_shows_as_missing_in_the_other(client): ...
    # ko에 같은 표지 블록을 둘 붙여 저장 → 서버가 하나를 새 표지로 → en preview에 그 새 표지의 pair_missing 정확히 하나
```

`tests/documents/test_lifecycle.py`에:

```python
def test_freeze_is_blocked_by_a_missing_pair(client): ...
    # en에만 문단 → POST freeze → 409 checks_blocking, issues에 {"lang": "ko", "code": "pair_missing", ...}
def test_pair_warnings_do_not_block_freeze(client): ...
    # 숫자만 다름(pair_numbers) → 얼림 200
```

- [ ] **Step 2: 실패를 본다** — `.venv/bin/python -m pytest tests/checks/test_preview_pairs.py tests/documents/test_lifecycle.py -q` → pair 코드 없음으로 FAIL.
- [ ] **Step 3: `partner.py` · `collect.py`** — 캐시는 `OrderedDict` LRU(열쇠 `(source_id, version)`), 단일 워커라 잠금 없음. `load_source_context`가 `partner`를 채우고 `preview_source`가 `build_pair_side(ctx.lang, source)`(이미 만든 parsed · tree를 다시 쓴다)로 이쪽을 만들어 `collect_checks`에 넘긴다.
- [ ] **Step 4: 얼림** — `freeze_revision`에서 언어마다 검사한 뒤, 원문이 둘이면 서로를 `PairSide`로 `check_pairs` — 막음은 `blocking`에(언어 · 줄 차례 그대로). 캐시를 쓰지 않고 잠근 채 읽은 글로.
- [ ] **Step 5: 통과 · 전체 · 커밋** — `.venv/bin/python -m pytest -q -n auto && .venv/bin/ruff check app tests` → PASS. `backend/CLAUDE.md`(checks · lifecycle 줄에 짝 검사), `PROGRESS.md`.

```bash
git add backend/app/pairs/partner.py backend/app/checks/collect.py backend/app/documents/lifecycle.py backend/tests/checks/test_preview_pairs.py backend/tests/documents/test_lifecycle.py backend/CLAUDE.md PROGRESS.md
git commit -m "feat(checks): run the pair checks in the preview and at freeze — 미리보기 · 얼림에 짝 검사"
```

---

### Task 4: 짝 줄 · 짝 행 API

브랜치 `feat/p2-4-pair-api`.

**Files:**
- Create: `backend/app/pairs/rows.py` · `backend/app/pairs/router.py`
- Modify: `backend/app/main.py`(라우터), `backend/app/documents/compare.py`(`_render_front_matter` → 공개 `render_front_matter_html`), `frontend/src/lib/i18n-messages.ts`(`rule.pairs_need_two_langs` · `rule.pair_same_lang`)
- Test: `backend/tests/pairs/test_rows.py` · `backend/tests/pairs/test_pairs_api.py`

**Interfaces:**
- Consumes: T2 `PairSide` · `check_pairs` · `find_insert_spot`, `compare.render_block_html` · `render_front_matter_html`.
- Produces:
  - `find_pair_line(source: PairSide, target: PairSide, line: int) -> tuple[int, bool]` — (target 줄, 짝을 찾았나)
  - `@dataclass(frozen=True) class PairRow: block_id: str; sides: Mapping[str, tuple[int, str] | None]; issues: tuple[tuple[str, Issue], ...]` — sides는 언어 → (줄, HTML), issues는 (언어, 이슈)
  - `build_pair_rows(en: PairSide, ko: PairSide, *, icons: Mapping[str, Mapping[str, IconView]]) -> list[PairRow]` — 첫 행은 `block_id == "front-matter"`(`compare.FRONT_MATTER_ID`)
  - `GET /api/revisions/{id}/pair-line?from=<lang>&to=<lang>&line=<int ≥ 0>` → `PairLineOut{line: int, found: bool}`
  - `GET /api/revisions/{id}/pairs` → `PairsOut{rows: list[PairRowOut]}`, `PairRowOut{block_id: str, en: PairSideOut | None, ko: PairSideOut | None, issues: list[PairIssueOut]}`, `PairSideOut{line: int, html: str}`, `PairIssueOut{lang, code, severity, line, args}`
  - 거절: 원문이 하나면 409 `pairs_need_two_langs`, `from == to`면 422 `pair_same_lang`. 로그인한 누구나 읽는다(D10).

- [ ] **Step 1: 시험** — `tests/pairs/test_rows.py`

```python
def test_find_pair_line_on_a_block(): # en 문단 줄(그 블록의 둘째 줄이어도) → ko의 그 짝 line_start, True
def test_find_pair_line_off_block():
    # 머리 줄 · 첫 블록 앞 → (0, True); 빈 줄 → 바로 앞 블록의 짝; 줄이 끝을 넘으면 마지막 블록의 짝
def test_find_pair_line_without_a_pair(): # ko에 없는 블록 → (find_insert_spot의 줄, False)
def test_pair_rows_order(): # en [h1,p1,p2] ko [h1,p2,p3] → block_id 차례 [front-matter, h1, p1, p2, p3]; p1의 ko · p3의 en은 None
def test_pair_rows_out_of_order_pair_stays_at_the_english_place(): # 그 행 issues에 ("en","pair_order") · ("ko","pair_order")
def test_pair_rows_wrap_list_blocks(): # 목록 항목 문단의 html에 "<li"
def test_pair_rows_carry_both_sides_issues(): # pair_missing은 빠진 쪽 언어로, 줄 = 넣을 자리; pair_numbers는 두 언어로
```

`tests/pairs/test_pairs_api.py`: 두 언어 판 `GET pairs` 200 · 행 수 · 첫 행 front-matter, 한 언어 판 409 `pairs_need_two_langs`, `pair-line` 200 · `from == to` 422 · `line=-1` 422 · 없는 판 404.

- [ ] **Step 2: 실패를 본다** — `.venv/bin/python -m pytest tests/pairs -q` → ImportError · 404.
- [ ] **Step 3: `rows.py`** — 행 차례는 `compare.compare_documents`와 같은 꼴(영어 차례, 한국어에만 있는 블록은 한국어에서 바로 앞 짝 블록의 행 뒤에, 짝 블록이 앞에 없으면 머리 행 뒤). 이슈는 `check_pairs(en, ko)` · `check_pairs(ko, en)`을 block_id로 모으고 `pair_front_matter`는 머리 행에. HTML은 언어마다 그 언어 아이콘 사전으로 `render_block_html`.
- [ ] **Step 4: `router.py`** — 두 원문을 읽어(이 API는 캐시를 쓰지 않는다) 스레드에서 해석 · 행 만들기(`run_in_threadpool`). 스키마는 `checks/router.py`처럼 라우터 파일 안에.
- [ ] **Step 5: 통과 · 전체 · 커밋** — `.venv/bin/python -m pytest -q -n auto && .venv/bin/ruff check app tests` → PASS. `backend/CLAUDE.md` pairs 줄에 rows · API, `PROGRESS.md`.

```bash
git add backend/app/pairs backend/app/main.py backend/app/documents/compare.py backend/tests/pairs frontend/src/lib/i18n-messages.ts backend/CLAUDE.md PROGRESS.md
git commit -m "feat(pairs): pair line and pair rows API for switching and side by side — 같은 자리 전환 · 짝 보기 API"
```

---

### Task 5: PDF 한 파일 두 세트

브랜치 `feat/p2-5-pdf-two-sets`.

**Files:**
- Create: `backend/alembic/versions/0008_one_pdf_per_revision.py`
- Modify: `backend/app/pdf/models.py` · `build.py` · `service.py` · `router.py` · `styles/sop.typ` · `styles/wi.typ`, `backend/app/documents/lifecycle.py`, `backend/tests/pdf/__init__.py`(`read_pdf_pages` · `freeze_revision` 도우미에서 lang 빼기), `frontend/src/lib/api-preview.ts` · `frontend/src/components/editor/pdf-button.tsx` · `source-editor.tsx`(PdfButton에 lang을 넘기지 않음) · 그 시험들
- Test: `backend/tests/pdf/test_pdf_build.py` · `test_pdf_api.py` · `backend/tests/documents/test_lifecycle.py` · `backend/tests/test_row_ids.py`(pdf 경로가 있으면)

**Interfaces:**
- Produces: `PRINT_ORDER = ("en", "ko")` · `build_pdf(trees: Sequence[DocTree], *, kind: str, draft: bool, files: Mapping[str, tuple[str, bytes]]) -> bytes`(doc.json `{"sets": [{"tree": …}, …], "draft": …, "files": …}`) · `async typeset_revision(session, revision, trees: Mapping[str, DocTree], *, draft: bool) -> bytes` · `async render_revision_pdf(session, *, revision_id: int) -> RenderedPdf` · `async store_revision_pdf(session, *, revision_id: int, data: bytes, actor: str) -> None` · `async delete_stored_pdfs(session, *, revision_id: int) -> str | None` · `async load_stored_pdf(session, *, revision_id: int) -> bytes | None` · `build_pdf_filename(meta: Mapping[str, str], langs: Sequence[str], draft: bool) -> str` · API `GET /api/revisions/{id}/pdf` · 화면 `fetchRevisionPdf(revisionId: number)` · `PdfButton`에서 `lang` 뺌.

- [ ] **Step 1: 시험** — `tests/pdf/__init__.py`에 `read_pdf_pages(data: bytes) -> list[str]`(쪽마다 글). `test_pdf_build.py`:

```python
def test_pdf_two_sets_english_first():
    # en(title "Weighing SOP", 본문 "Weigh the material") · ko(title "칭량 SOP", 본문 "원료 칭량") 나무 → build_pdf([en, ko], ...)
    # pages = read_pdf_pages(...); en 세트 쪽 수 n_en = count_pages(build_pdf([en])) — pages[0]에 "Weighing SOP" · "1 / {n_en}", pages[n_en]에 "칭량 SOP" · "1 / {n_ko}"
    # count_pages == n_en + n_ko
def test_pdf_two_sets_embed_media_of_either_set():
    # ko 세트에만 있는 asset 그림 → 두 세트 PDF의 ko 첫 쪽 그림 수 1
def test_build_pdf_filename():  # 고친다
    # ({"doc_no": "SOP-QA-001", "rev": "4"}, ["en", "ko"], False) → "SOP-QA-001_Rev4_en-ko.pdf"; ["ko"] → "SOP-QA-001_Rev4_ko.pdf"; draft → "…_DRAFT.pdf"
```

`test_pdf_api.py`: 두 언어 초안 `GET /api/revisions/{id}/pdf` → 영어 제목이 한국어 제목보다 앞 쪽, 이름 `…_en-ko_DRAFT.pdf`; 얼린 판은 보관본 하나를 준다(도우미 `freeze_revision(stored=…)`). 지금 시험의 `?lang=ko`는 빼고 같은 확인. `test_lifecycle.py`: 두 언어 얼림 → `revision_pdfs` 행 하나 · 사건 `pdf_sha256`이 64자 글, 얼림 풀기 → 행 없음 · 사건 `pdf_sha256`이 그 글.

- [ ] **Step 2: 실패를 본다** — `.venv/bin/python -m pytest tests/pdf tests/documents/test_lifecycle.py -q` → FAIL(시그니처 · 두 세트 없음).
- [ ] **Step 3: 리비전 `0008` · 모델** — `revision_pdfs`에서 `lang` 칸과 `(revision_id, lang)` 유일 제약을 빼고 `revision_id` 유일로(`0006`의 제약 이름을 읽고 `batch_alter_table`). 판마다 행이 여럿이면 id가 가장 작은 것만 남긴다(1단계 자료는 한 언어라 하나). 내릴 때 `lang`을 `server_default 'en'`으로 되살린다.
- [ ] **Step 4: 인쇄 꼴** — `sop.typ` · `wi.typ`가 `data.sets`를 차례로: 세트마다 `set text(lang: …)`(지금처럼 아는 언어만) · 그 세트 머리 값의 머리말 표 · 세트 첫 쪽에서 쪽 번호 1 · 바닥글 "쪽 / 그 세트의 쪽 수"(세트 끝에 `metadata` 표지를 두고 `counter(page).at(…)`로) · 세트마다 새 쪽 · `DRAFT` 물자국은 모든 쪽. 문서 제목(`set document`)은 첫 세트 제목.
- [ ] **Step 5: service · lifecycle · router** — 나무를 `PRINT_ORDER` 차례로, 그림 파일은 세트들의 합(아이콘 열쇠는 언어마다 사전에서 아는 것만). 이름의 doc_no · rev는 첫 세트 머리. 얼림은 `typeset_revision`을 한 번, 보관 · sha256 하나. 사건 `pdf_sha256`은 글(얼림 풀기는 지운 것이 없으면 null). `?lang=`을 받던 라우트는 인자를 없앤다(남은 질의는 FastAPI가 무시한다 — 화면도 같은 커밋에서 뺀다).
- [ ] **Step 6: 화면** — `fetchRevisionPdf(revisionId)` · `PdfButton`의 `lang` 빼기, 저장 이름 기본값 `revision-<id>.pdf`. 사건 목록이 `pdf_sha256`을 읽는 곳이 있으면(`rg -n "pdf_sha256" frontend/src`) 글 하나로. 시험(`api-preview` · `source-editor` · `history-panel`)을 맞춘다.
- [ ] **Step 7: 통과 · 전체 · 커밋** — backend `.venv/bin/python -m pytest -q -n auto && .venv/bin/ruff check app tests`, frontend `npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run` → 모두 PASS. `backend/CLAUDE.md` pdf 줄(세트 · 보관본 판마다 하나 · `0008`) · `frontend/CLAUDE.md` · `PROGRESS.md`.

```bash
git add backend/alembic/versions/0008_one_pdf_per_revision.py backend/app/pdf backend/app/documents/lifecycle.py backend/tests/pdf backend/tests/documents/test_lifecycle.py backend/tests/test_row_ids.py frontend/src/lib/api-preview.ts frontend/src/components/editor/pdf-button.tsx frontend/src/components/editor/source-editor.tsx <바뀐 프런트 시험> backend/CLAUDE.md frontend/CLAUDE.md PROGRESS.md
git commit -m "feat(pdf): one file with an English set then a Korean set — PDF 한 파일에 영어 → 한국어 세트"
```

---

### Task 6: 언어 탭 · 둘째 언어 더하기 · 같은 자리 전환 (화면)

브랜치 `feat/p2-6-lang-switch`.

**Files:**
- Create: `frontend/src/lib/api-pairs.ts` · `lib/lang-switch-model.ts` · `lib/use-lang-shortcut.ts` · `components/editor/lang-tabs.tsx`
- Modify: `frontend/src/lib/api-documents.ts`(`addSource` · `RevisionDetail.addable_langs`), `components/editor/source-editor.tsx`, `app/documents/[id]/revisions/[rid]/page.tsx`, `lib/use-codemirror.ts`(`initialTop`), `lib/i18n-messages.ts`
- Test: `lib/lang-switch-model.test.ts` · `lib/api-pairs.test.ts` · `components/editor/lang-tabs.test.tsx` · `components/editor/source-editor.test.tsx`(더함)

**Interfaces:**
- Consumes: T1 `POST /api/revisions/{id}/sources` · `addable_langs`, T4 `GET pair-line` · `GET pairs`(타입만).
- Produces:
  - `addSource(revisionId: number, lang: DocLang): Promise<SourceMeta>`
  - `getPairLine(revisionId: number, from: DocLang, to: DocLang, line: number): Promise<{ line: number; found: boolean }>` · `getPairs(revisionId: number): Promise<PairsResult>`(`PairsResult` · `PairRow` · `PairSide` · `PairIssue` 타입 — backend `PairsOut` 그대로)
  - `orderLangs(langs: readonly DocLang[]): DocLang[]`(en 먼저) · `pickOtherLang(langs: readonly DocLang[], current: DocLang): DocLang | null` · `parseTop(value: string | null): number | undefined`(0~10000 정수만)
  - `useLangShortcut(onToggle: (() => void) | null): void` — 창 keydown(캡처)에서 Alt+KeyL(Ctrl · Meta · Shift 없이)이면 기본 동작을 막고 최신 처리기를 부른다, null이면 듣지 않는다
  - `LangTabs({ langs, addable, current, busy, onSelect, onAdd }: { langs: DocLang[]; addable: DocLang[]; current: DocLang | "pairs"; busy: boolean; onSelect: (target: DocLang | "pairs") => void; onAdd: (lang: DocLang) => void })` — testid `lang-tabs` · `lang-tab-<en|ko>` · `lang-tab-pairs`(언어가 둘일 때만) · `lang-add-<lang>`, 지금 탭에 `aria-current="page"`
  - `SourceEditor` · `RevisionSource`에 `initialTop?: number`, `onOpenSource(lang: DocLang, line: number, top?: number)`, 새 `onOpenPairs: () => void` · `onLanguageAdded: (lang: DocLang, line: number, top?: number) => Promise<void>`
  - `useCodeMirror({ …, initialTop?: number })` — 있으면 `scrollIntoView(head, { y: "start", yMargin: initialTop })`, 없으면 지금처럼 가운데

- [ ] **Step 1: 시험을 쓴다**

```ts
// lang-switch-model.test.ts
expect(orderLangs(["ko", "en"])).toEqual(["en", "ko"]);
expect(pickOtherLang(["en", "ko"], "en")).toBe("ko"); expect(pickOtherLang(["ko"], "ko")).toBeNull();
expect(parseTop("120")).toBe(120); expect(parseTop("-1")).toBeUndefined(); expect(parseTop("1e3")).toBeUndefined(); expect(parseTop(null)).toBeUndefined();
// lang-tabs.test.tsx
// langs ["ko","en"] → 탭 차례 en, ko; pairs 탭 있음; current "ko" → lang-tab-ko에 aria-current
// langs ["ko"], addable ["en"] → pairs 탭 없음, lang-add-en 누르면 onAdd("en"); busy면 모든 단추 disabled
// source-editor.test.tsx (api 모듈은 vi.mock)
// "switches to the pair of the cursor block at the same height": 두 언어 판, 커서 줄 5 → lang-tab-en 누름 → flush가 먼저, getPairLine(rev, "ko", "en", 5) → onOpenSource("en", 7, <숫자>)
// "stays when the flush fails": 저장 실패 → onOpenSource 안 불림, lang-switch-error 보임
// "Alt+L toggles between the two languages": 창에 keydown {code: "KeyL", altKey: true} → 위와 같은 흐름; 한 언어 판이면 아무것도 안 함
// "adds a language and opens it at the same place": lang-add-en → addSource(rev, "en") → onLanguageAdded("en", <짝 줄>, <top>)
// "opens at the given top": initialTop 120 → EditorView.scrollIntoView가 { y: "start", yMargin: 120 }으로 불림(spy)
```

- [ ] **Step 2: 실패를 본다** — `cd frontend && npx vitest run src/lib/lang-switch-model.test.ts src/components/editor/lang-tabs.test.tsx src/components/editor/source-editor.test.tsx` → FAIL(모듈 없음).
- [ ] **Step 3: 모듈 · 부품** — `lang-tabs.tsx`는 메타 줄 오른쪽의 작은 분할 단추(토큰 색 — 지금 탭 `accent-soft`, 화면 개편 V-규칙 그대로), `+ 한국어`는 흐린 단추. 단축키 안내는 탭 묶음의 툴팁(`title` + `aria-keyshortcuts="Alt+L"`).
- [ ] **Step 4: 전환 흐름(source-editor)** — `switchTo(target)`: 바쁨 표시 → `autosave.flush()` 실패면 까닭을 `lang-switch-error`에 두고 멈춘다 → 커서 줄(0부터)과 그 줄의 화면 높이 `top = view.coordsAtPos(head).top − view.scrollDOM.getBoundingClientRect().top`(0보다 작으면 0) → `getPairLine` → `onOpenSource(target, line, round(top))`. 짝 보기 탭은 flush 뒤 `onOpenPairs()`. 더하기는 flush → `addSource` → `getPairLine` → `onLanguageAdded`. 탭은 `header.meta` 뒤에 붙인다(`PageHeader` 그대로). Alt+L은 `useLangShortcut`(두 언어일 때만 처리기를 준다).
- [ ] **Step 5: 페이지** — `?top`을 `parseTop`으로 읽어 넘긴다. `onOpenSource` · `onLanguageAdded`는 `?lang&line&top`으로 `router.push`, `onLanguageAdded`는 판을 다시 읽은 **뒤에** 옮긴다(판의 sources에 새 언어가 없으면 페이지가 첫 원문으로 떨어진다 — `useApiResource`의 reload가 promise를 주지 않으면 새 판을 `getRevision`으로 직접 받아 상태를 바꾼다). `onOpenPairs`는 `/documents/{id}/revisions/{rid}/pairs`로.
- [ ] **Step 6: 문구** — `lang-tabs.label` en "Language" · ko "언어", `lang-tabs.pairs` en "Side by side" · ko "짝 보기", `lang-tabs.add` en "+ {lang}" · ko "+ {lang}", `lang-tabs.shortcut` en "Alt+L switches between the languages" · ko "Alt+L로 두 언어를 오갑니다", `lang-tabs.switch-failed` en "Could not switch the language: {reason}" · ko "언어를 바꾸지 못했습니다: {reason}".
- [ ] **Step 7: 통과 · 전체 · 커밋** — `npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run` → PASS. `frontend/CLAUDE.md` 구조 줄(lang-tabs · api-pairs · use-lang-shortcut · 전환 흐름), `PROGRESS.md`.

```bash
git add frontend/src/lib/api-pairs.ts frontend/src/lib/api-pairs.test.ts frontend/src/lib/lang-switch-model.ts frontend/src/lib/lang-switch-model.test.ts frontend/src/lib/use-lang-shortcut.ts frontend/src/lib/api-documents.ts frontend/src/lib/use-codemirror.ts frontend/src/lib/i18n-messages.ts frontend/src/components/editor/lang-tabs.tsx frontend/src/components/editor/lang-tabs.test.tsx frontend/src/components/editor/source-editor.tsx frontend/src/components/editor/source-editor.test.tsx "frontend/src/app/documents/[id]/revisions/[rid]/page.tsx" frontend/CLAUDE.md PROGRESS.md
git commit -m "feat(editor): language tabs, add a language and switch at the same place — 언어 탭 · 둘째 언어 더하기 · 같은 자리 전환"
```

---

### Task 7: 짝 보기 화면

브랜치 `feat/p2-7-pair-view`.

**Files:**
- Create: `frontend/src/app/documents/[id]/revisions/[rid]/pairs/page.tsx` · `page.test.tsx`, `frontend/src/components/pairs/pair-table.tsx`, `frontend/src/components/preview-html.tsx`, `frontend/src/lib/pairs-model.ts` · `pairs-model.test.ts`
- Modify: `frontend/src/lib/i18n-messages.ts`, `frontend/src/app/documents/[id]/compare/page.tsx`(공용 `PreviewHtml`로)

**Interfaces:**
- Consumes: T6 `getPairs` · `PairsResult` · `LangTabs`, T4 행 꼴, `sanitizePreviewHtml` · `useMediaBlobs` · `describeCheck`.
- Produces: `listMismatchRows(rows: readonly PairRow[]): number[]`(issues가 있는 행 색인) · `stepMismatch(rows: readonly PairRow[], current: number | null, direction: 1 | -1): number | null`(끝에서 처음으로 돌지 않는다) · testid `pairs-table` · `pairs-count` · `pairs-prev` · `pairs-next` · `pairs-row-<i>`(`data-selected` · `data-has-issues`) · `pairs-cell-<i>-<en|ko>` · `pairs-missing-<i>-<lang>` · `pairs-issues-<i>`.

- [ ] **Step 1: 시험**

```ts
// pairs-model.test.ts
// rows: [fm(이슈 없음), a(이슈), b, c(이슈)] → listMismatchRows == [1, 3]; stepMismatch(rows, null, 1) == 1; (rows, 1, 1) == 3; (rows, 3, 1) == null; (rows, 3, -1) == 1
// page.test.tsx (getPairs · useRouter mock)
// 두 쪽 블록 HTML이 한 행에(pairs-cell-1-en · pairs-cell-1-ko), 빠진 쪽은 pairs-missing-2-ko("번역 없음")
// pairs-count가 "2"(어긋난 행 수), pairs-next → 행 1 data-selected, pairs-issues-1에 describeCheck 문구, scrollIntoView 불림
// 행 칸 두 번 누름 → router.push("/documents/9/revisions/5?lang=en&line=<그 칸 줄>"); 빠진 칸 두 번 누름 → 그 언어 pair_missing 이슈의 줄로
// 409 pairs_need_two_langs → 까닭 글(describeApiError)
```

- [ ] **Step 2: 실패를 본다** — `npx vitest run src/lib/pairs-model.test.ts "src/app/documents/[id]/revisions/[rid]/pairs/page.test.tsx"` → FAIL.
- [ ] **Step 3: 화면** — 머리는 편집 화면과 같은 `PageHeader`(경로 · 제목 · 메타 + `LangTabs` current "pairs" — 언어 탭을 누르면 고른 행의 그 언어 줄로, 고른 행이 없으면 줄 0). 두 칸 머리(English · 한국어) 고정, 본문은 `grid-cols-[minmax(0,1fr)_minmax(0,1fr)]`에 행마다 두 칸(긴 쪽에 맞춰 같은 높이). 이슈가 있는 행은 왼쪽 막대 띠(막음 `danger` · 경고 `warn` — 한쪽 막대 강조는 막대 쪽 모서리 직각), 고른 행은 `accent-soft` 바탕 + 그 아래 이슈 줄. 칸 안 HTML은 `md-doc`(흑백 미리보기 꼴). 판 비교 화면의 `PreviewHtml`을 `components/preview-html.tsx` 공용 부품으로 빼서 두 화면이 함께 쓰고(같은 정화 · 같은 `md-doc`), 그림은 판 비교와 같은 `useMediaBlobs` 꼴로 불러온다.
- [ ] **Step 4: 문구** — `pairs.title`(en "Side by side" · ko "짝 보기"), `pairs.count`(en "{n} rows need a look" · ko "살펴볼 행 {n}"), `pairs.prev` · `pairs.next`(en "Previous" · "Next" · ko "이전" · "다음"), `pairs.missing`(en "No translation" · ko "번역 없음"), `pairs.open-hint`(en "Double-click to edit here" · ko "두 번 누르면 이 자리를 고칩니다"), `pairs.front-matter`(en "Document header" · ko "문서 머리").
- [ ] **Step 5: 통과 · 전체 · 커밋** — `npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run` → PASS, `npm run build` 경고 0(next dev를 먼저 내린다). `frontend/CLAUDE.md` · `PROGRESS.md`.

```bash
git add "frontend/src/app/documents/[id]/revisions/[rid]/pairs" "frontend/src/app/documents/[id]/compare/page.tsx" frontend/src/components/preview-html.tsx frontend/src/components/pairs frontend/src/lib/pairs-model.ts frontend/src/lib/pairs-model.test.ts frontend/src/lib/i18n-messages.ts frontend/CLAUDE.md PROGRESS.md
git commit -m "feat(pairs): side-by-side view of the two languages — 두 언어 짝 보기 화면"
```

---

### Task 8: 스모크 9~11 · 문서 · 최종 검토 · 보고

브랜치 `feat/p2-8-smoke-docs`(문서 · 스모크), 최종 검토 고침은 `fix/p2-review`.

**Files:**
- Modify: `frontend/scripts/pw-smoke.mjs` · `frontend/scripts/README.md`, 루트 `CLAUDE.md` 상태 줄, `docs/qa/2026-12-21-phase1-deferred.md`(2단계에서 미룬 것 절), `PROGRESS.md`

- [ ] **Step 1: 스모크 단계를 더한다**(1~8은 손대지 않는다 — 7단계가 연 다음 판(draft, ko)에서 이어 간다)
  - 9 `add-language`: `lang-add-en` → URL `lang=en` · `editor-lang`이 English, API로 읽은 en 원문의 블록 표지 차례 == ko(서버 `parse`가 아니라 `{#b-…}` 차례를 글에서 모아 비교 — 스모크는 판정을 재현하지 않고 같은지만 본다) → 첫 제목 줄로 커서를 두고 `Alt+L` → URL `lang=ko` · `line`이 그 제목의 ko 줄(API `pair-line`과 같음).
  - 10 `pair-view`: en 문단의 수 하나를 바꿔 저장 → `lang-tab-pairs` → `pairs-count` ≥ 1 → `pairs-next` → 고른 행의 `pairs-issues-<i>`에 숫자 다름 문구 → 그 행 en 칸 두 번 누름 → 편집기 `lang=en`.
  - 11 `two-set-pdf`: en에만 문단을 하나 더하고 두 언어 머리 rev를 앞 판과 다르게 맞춘 뒤 얼림 → 막힘 목록에 ko `pair_missing` → 그 줄 누름 → ko 편집기 → 검사 알약에서 그 고침 → 얼림 성공 → `pdf-download` 받은 파일 이름이 `/_en-ko\.pdf$/`, API로 받은 PDF가 `%PDF`로 시작.
- [ ] **Step 2: 새 DB에서 스모크** — backend(:8787, 새 sqlite, `AUTH_MODE=dev` · `APP_SYSADMINS=dev.admin`) · frontend(:3787)를 띄워 `SHOTS=1 node frontend/scripts/pw-smoke.mjs` → `ok 1` ~ `ok 11`. 실패하면 고친 뒤 새 DB에서 다시(기대값 · 단계는 그대로).
- [ ] **Step 3: 전체 확인** — backend `pytest -q -n auto` · `ruff check app tests`, frontend `lint` · `tsc` · `vitest run` · `build`(경고 0) → 모두 PASS. 수를 적어 둔다.
- [ ] **Step 4: 문서 · 커밋** — 루트 `CLAUDE.md` 상태(2단계 로컬 main), `frontend/scripts/README.md` 단계 목록, 미룬 것 절, `PROGRESS.md`. 브랜치 커밋 → main `--no-ff`.
- [ ] **Step 5: 최종 검토** — 2단계 전체(`git diff <T1 앞 main>..main`)를 opus 검토자 하나가 본다(서버 · 브라우저를 띄우지 않는다고 적는다). 검토 묶음에 이 계획 · 설계 · Review Focus · 장부의 Ruling 줄. Critical · Important는 `fix/p2-review`에서 시험을 먼저 실패시키고 고친 뒤 전체 시험 · 고친 화면 스모크, Minor는 미룬 목록에.
- [ ] **Step 6: 화면 그림** — 1600 · 1080px로 편집 화면(언어 탭) · 짝 보기(긴 제목, 어긋난 행 여럿) · PDF 두 세트 첫 쪽들. 띄운 서버는 내가 띄운 것만 끈다.
- [ ] **Step 7: 보고** — 지금(`.dev/smoke/before-p2/`) / 새로 그림을 나란히 보는 폰용 HTML 아티팩트, 채팅에는 한국어로 짧게. 결정(D23~D30)을 설계 §9로 옮기고 이 계획을 지우는 일은 사용자 확인 뒤.

---

## 범위 밖 (이 계획이 하지 않는 것)

- AI 번역 확인 · 번역 초안 · "AI 초안" 표시(6단계), 흐름도 상자 수 검사(4단계), 검토 의견의 "따라 고칠 것"(3단계).
- 언어 빼기, 새 문서를 두 언어로 바로 만들기(D23 — 만든 뒤 더한다).
- 짝 보기 화면에서 바로 고치기(읽기만 — 두 번 누르면 편집기로).
