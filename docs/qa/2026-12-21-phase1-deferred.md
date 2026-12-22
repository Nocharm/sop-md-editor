# 1단계에서 미룬 작은 것 (2026-12-21)

1단계(T1~T18) 작업마다 검토가 찾았지만 고치지 않고 미룬 Minor와, 최종 검토에서 미룬 판정. 원본은 실행 장부(git에 넣지 않는 작업 폴더 — 1단계를 마치며 지웠다). 고칠 때 이 줄을 지운다. 큰 것과 시범 전 조건은 설계 §9.1.

## 최종 검토에서 미룬 판정

- Ruling: I3 parked — spec §219 makes HR sync the employee source and the plan already puts HR sync and the backup sidecar in the "before the first department pilot" deploy plan; a login-upsert source would be a second, unplanned data source — cost if wrong: author handover stays unusable on the server until HR sync lands (pilot precondition anyway); surfaced to the user
- Ruling: M4 (no CSP on app pages) parked as a minor — needs a Next nonce study — cost if wrong: no second wall if a script slips into a page

## 작업마다 미룬 Minor

- Task 1: minor (deferred): no test pins the 422 handler (detail keys == {type, loc, msg}) — app/main.py:26-30
- Task 1: minor (deferred): test_models_match_migrations passes even if migrations never ran (empty Base) — could assert alembic_version == "0001"
- Task 1: minor (deferred): test_raise_rule uses try/except/else instead of pytest.raises
- Task 1: minor (deferred): CLAUDE.md Commands bash only (documentation.md asks bash + PowerShell)
- Task 1: minor (deferred): README says copy .env.example to .env without saying backend/.env (Settings reads cwd backend/)
- Task 1: minor (deferred): httpx2 wheel check evidence (manylinux 3.11) not recorded
- Task 2: minor (deferred): /api/me blanks inactive employees (get_active_employee) — comment at routers/me.py:21 says only "no row"; reference uses session.get
- Task 2: minor (deferred): no tests for active-only search, seed idempotence, missing azp / unset client id, unknown AUTH_MODE ValueError
- Task 2: minor (deferred): RED run not captured (impl before tests)
- Task 2: minor (deferred): tests/test_directory.py:37 untyped monkeypatch + type: ignore, local import; :25 .__len__(); :16 exact-match on shared DB
- Task 3: minor (deferred): marker-shaped text inside inline code / indented code / html block end is stripped as a marker (save rewrites it) — note in spec D1 or handle later
- Task 3: minor (deferred): removing a stray marker at line start can change block structure ("가\n{#b-aaaa}1. 나") — second ensure not idempotent in that edge
- Task 3: minor (deferred): fence-language read duplicated check.py:30-31 vs tree.py:74-75 (one-place verdict) — add read_fence_lang
- Task 3: minor (deferred): validate_grid docstring promises round-trip but leading/trailing spaces and literal "<br>" text do not round-trip — T7 must normalize GridIn text (strip) before format
- Task 3: minor (deferred): two different _read_plain helpers (html.py:173 nodes, tree.py:164 tokens)
- Task 3: minor (deferred): {#b-…} typed inside a table cell renders as text, no check flags it
- Task 3: minor (deferred): constants without unit/effect comments (CELL_OPENS, SPAN_TAGS, SPANS, FLOWCHART_LANG, MERGE_UP)
- Task 4: minor (deferred): heading level vs written depth mismatch — check counts written depth, renumber uses level (e.g. "# 1 A / ## 1 X": check says duplicate 1, fix writes 1.1)
- Task 4: minor (deferred): section check counts # headings inside quotes/lists, numbering skips them — two "document headings" collections
- Task 4: minor (deferred): create_rule_set_version race on (kind, version) unique -> IntegrityError 500 (admin only, single worker)
- Task 4: minor (deferred): service mixes raise_rule (get_rule_set) and RuleError (create) styles; get_rule_set untested
- Task 4: minor (deferred): front_matter_lang only when lang present (lang not required)
- Task 4: minor (deferred): test gaps (setext/quote headings, marker-suffixed section titles, section_missing name arg); 0003 formatting; constants without comments; _to_out and test helper names not verb-first
- Task 5: minor (deferred): duplicated test helpers run_async / set_state-freeze across tests/documents files
- Task 5: minor (deferred): _copy_front_matter — broken YAML mid-typing blanks doc_no/rev (flicker) while title keeps previous; decide one rule (keep all three when fm unreadable)
- Task 5: minor (deferred): _record_autosave loads old snapshot text needlessly (defer); list_snapshots loads full source for an id
- Task 5: minor (deferred): router re-normalizes base text for UTF-16 edits; restore path reads snapshot after overwrite — fragile layering
- Task 5: minor (deferred): schemas imports Lang from service; change_author borrows can_write_source; no test for restore on frozen revision; helper names as_user/source_url not verb-first
- Task 6: minor (deferred): asset id retry loop off-by-one (last id unchecked) — near-dead code with 36^8 ids
- Task 6: minor (deferred): icon merge takes no row lock — concurrent a->b, b->c merges can chain; readers follow one step
- Task 6: minor (deferred): IconStatus listed twice (models.py vs dialect/types.py IconView), CHECK helper duplicated from documents/models._build_in_check
- Task 6: minor (deferred): tests — merged icon image content not asserted; 403 code not asserted; exact-limit upload not tested; as_user / engine helper copies; noqa ANN201
- Task 6: minor (deferred): router docstring uses 올리기 for both upload and promote; 0005 autogenerate leftovers
- Task 7: minor (deferred): collect.py _ICON_RE copies dialect ICON_RE (one-regex rule) — export and reuse
- Task 7: minor (deferred): icon_merged fix rewrites :icon[key] inside code spans / fences / front matter too (brief wording) — take spans from parser icon tokens
- Task 7: minor (deferred): _iter_spots second D6 tree walker next to tree.py walkers
- Task 7: minor (deferred): synthetic.py constant comment; docstring says clean but uses unknown icon goggles; no test that an old revision uses its pinned rule set; new_revision helper name
- Task 8: minor (deferred): frozen/published revision without stored PDF is typeset fresh without DRAFT (only before T14 or via DB edits) — T14 should make freeze always store; consider 409
- Task 8: minor (deferred): build_pdf does not guard has_print_form (LIB typesets blank, unknown kind -> FileNotFoundError 500) — latent, only typeset_revision calls it
- Task 8: minor (deferred): sop.typ and wi.typ identical (expected to diverge with company templates); SVG icon test lacks "[vector]" not in text; tree_of / field / noqa naming nits
- Task 9: minor (deferred): globals.css --font-mono self-reference; dev-auth.test comment overclaims (hand-copied literal); api.test translate helper uses replaceAll (reuse interpolateMessage, add $& test); modal no onClose for native close + wrong comment; postcss.config role line; README trailing space
- Task 10: minor (deferred): author-change-modal catch lacks stale-answer guard, empty query keeps old error; person-name fallback in three places; jsonInit/sourcePath/displayPersonName naming; MAX_TITLE_LENGTH unit comment; NaN document id -> 422 text; small tidy (Lang type, indentation, "use client" in hook, stale field error); no debounce on employee search (a shared use-debounced-value hook is allowed)
- Task 11: minor (deferred): non-ApiError failure shows network text; onDocChange path unused (T12 may use it); test gaps (visibilitychange, beforeunload, ?lang fallback, not-draft reason, conflict copy, multi-cursor); test_invariants i18n regex reader brittle (add a format comment)
- Task 12: minor (deferred): scroll-sync anchors not re-measured on pane-height/column-width changes (ResizeObserver); .md-doc clickable div has no testid / keyboard path; preview/autosave controller skeleton duplicated; test gaps (preview-error/loading, selection click), Range.prototype patch not restored
- Task 13: minor (deferred): upload then insert refused (read-only meanwhile) shows the notice behind the modal; second click uploads again / 409 icon
- Task 13: minor (deferred): multi-image paste "uploading" notice cleared early; icon preview requests per keystroke inside :icon[…]; icon key regex in two frontend places; server limits hard-coded in i18n texts; new table up to 1000x100 textareas freezes UI; nested paste tables double work; naming (overlaps/containsCell), as-assertion, inline props type; slash-menu "/…" removal is its own undo step and is lost on dialog cancel; table rectangle select mouse-only; test gaps
- Task 14: minor (deferred): sqlite-only race — a save that read draft before freeze UPDATE can commit after freeze (freeze does not bump versions); docs claim it closed — bump versions in freeze or reword
- Task 14: minor (deferred): no request-wide compare budget (many big blocks); compare cannot see ::: box label/open/close lines, --- rules, raw HTML lines (only BlockRef ranges) — tell T15 / spec
- Task 14: minor (deferred): unused document param (plan signature); schemas imports heavy lifecycle/compare for Literal aliases; latest-seq query duplicated; BlockDiffOut field copy; mid-freeze test hangs on PG (skipif); ko particle "{rev}가"; new i18n keys out of alphabetical order; unknown state treated as frozen in actions
- Task 15: minor (deferred): typing during an in-flight freeze is lost on remount (unmount save refused, console.warn only) — make editor read-only while a lifecycle action runs
- Task 15: minor (deferred): revision-actions ordering test cannot prove order; duplicated test helpers vs dom-harness; src/test-utils lint exemption folder-wide (no-restricted-imports); ?line persists in URL; history list stale after autosaves, closes on remount; "Compare with now" ignores unsaved typing (flush first); empty blocker list opens empty dialog; naming labelOf/json; MAX_REASON_LENGTH comment; ko "얼림 풀음" → "얼림 풂"
- Task 16: minor (deferred): displayPersonName duplicates displayPersonNameForLang(p,"ko"); admin-model reason strings English-only in ko UI; JSON error does not say which box; skeleton edited as escaped JSON strings (usability); merge button enabled during promote; templates-tab IIFE + sentinel 0; ko particle "{key}를"; no DOM test for rules_invalid / api-admin paths
- Task 17: minor (deferred): login page hasStartFailed/try-catch dead code (react-oidc-context swallows signinRedirect errors)
- Task 17: minor (deferred): api.ts renew .catch(() => null) swallows the error (log class name); "/login/" trailing slash passes sanitizeReturnPath; auth redirect decisions untested inside the component; deploy.sh #!/bin/sh + pipefail (old dash); README test-deploy lacks PowerShell note; ^ ranges for oidc deps (plan-mandated; lockfile pins); .dockerignore **/__pycache__; MALLOC_ARENA_MAX only in compose; test-deploy misses checkout-inside-deploy and dev AUTH_MODE-unset cases

## 작은 것 정리(2026-12-22)에서 미룬 것

- Ruling: 그림 검사 메모리는 자식 프로세스 + RLIMIT_AS 대신 머리 크기(화소 한도)로 막았다 — 이 맥에서 RLIMIT_AS를 시험할 수 없고 머리 판정은 결정적이다. SVG 안 GIF · WebP 같은 그림은 크기를 읽지 않고 거절한다 — cost if wrong: 그런 SVG를 쓰던 사람은 안의 그림을 PNG · JPEG로 바꿔야 한다
- Ruling: SVG는 defusedxml 없이 표준 ElementTree로 읽는다 — 파서 앞에서 UTF-8 · NUL 없음 · DTD 없음을 확인하니 엔티티 폭탄 · 외부 엔티티가 오지 않고, 새 의존성이 필요 없다 — cost if wrong: 이 검사를 빼면 엔티티 폭탄이 열린다(시험 test_image_size_limit_never_hands_a_dtd_to_the_xml_parser가 지킨다)
- minor (deferred): 번호 다시 매기기 답이 오는 사이 원문이 읽기 전용이 되면 applyEdits가 false — 고침이 알림 없이 사라지거나 stale 알림이 꺼진 단추를 가리킨다(읽기 전용 띠는 뜬다)
- minor (deferred): cm-markers 표지 앞 옮기기가 커서만 남겨 옮긴 글 안의 선택 범위는 하나로 접힌다(지금 그렇게 부르는 곳은 없다), 커서가 친 글 밖이면 친 글 끝으로
- minor (deferred): sniff_image는 이벤트 루프에서 돈다 — 10 MiB SVG면 루프가 0.3~0.7초 선다(전부터, 크기 훑기는 스레드로 옮겼다)

## 2단계(두 언어)에서 미룬 것 (2026-12-22)

2단계 T1~T7 작업이 알린 것 중 고치지 않은 것. 최종 검토에서 미룬 Minor는 아래에 더한다.

- T1 · T5: Alembic 0007(created_lang) · 0008(PDF 판마다 하나)은 sqlite에서만 올리고 내려 봤다 — Postgres는 SQL을 찍어 읽기만 했다. 개발 스택 Postgres에서 한 번 본다.
- T2: `pair_missing` 문구의 `{lang}`이 언어 코드 그대로다("the en source has this block") — 언어 이름으로.
- T2: 상자(`:::`)의 첫 블록이 빠진 경우 고치기는 그 블록만 넣고 상자는 넣지 않는다 — 번역자가 상자를 손으로 둘러야 한다.
- T4: `GET pairs` · `pair-line`은 부를 때마다 두 원문을 읽고 파싱한다(캐시 없음, 50만 자에 한쪽 약 0.3초) — 전체 시간은 재지 않았다.
- T5: 두 세트 PDF의 쪽 머리 · 바닥 · DRAFT는 글 뽑기와 스모크 그림으로만 봤다. T5 전에 쓴 얼림 사건은 `pdf_sha256`이 사전 꼴로 남는다(프런트는 읽지 않음).
- T6: 언어를 더한 뒤 짝 줄 · 판 다시 읽기가 망 문제로 실패하면 화면이 옛 판(`+ English`)에 남는다 — 다시 누르면 409 `lang_exists`가 판을 다시 읽는다(막다른 길은 아님).
- T7: 짝 보기의 고정 칸 머리는 페이지가 굴러갈 때만 봤다 — 안쪽 굴림 상자가 생기면 다시 본다.
