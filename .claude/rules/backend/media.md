---
paths:
  - "backend/app/media/**"
  - "backend/tests/media/**"
  - "backend/tests/images.py"
---

# 아이콘 사전 · 문서 그림 — `app/media/`

경로는 `backend/` 기준.

- `app/media/` — 아이콘 사전 · 문서 그림(표 `icons` · `icon_aliases`(Word 속 아이콘 파일의 sha256 → 사람이 이은 사전 열쇠 · 마지막에 고른 사람과 때) · `assets`(`width_mm` = Word에 놓였던 폭, 손으로 올린 그림은 NULL), 리비전 `0005` · `0015`).
- `images.py`
  - `sniff_image`(올린 바이트의 머리로 PNG · JPEG · SVG 판별, SVG는 DOCTYPE · ENTITY 거절, 스크립트 · `foreignObject` · `on*=` · `javascript:`(글자 참조 · 공백을 풀어) · `#…` · `data:image/` 밖의 href가 있으면 422 `image_invalid` reason `svg_unsafe`)
  - `ensure_printable_image`(종류를 정한 뒤 머리의 크기로 화소 한도 `MAX_IMAGE_PIXELS` — SVG는 XML 파서로 읽어(UTF-8만, DTD · svgz · 깨진 XML 거절 — 파서에 DTD를 넘기지 않는다) 모든 속성의 data:를 usvg의 data: 풀개처럼 손질해 PNG · JPEG는 같은 한도, SVG는 `MAX_SVG_NESTING`겹까지, 그 밖은 reason `svg_inner_image` · 넘으면 `too_many_pixels` — 그다음 Typst가 `typst_slots` 안에서 직접 그려 보고, 못 그리면 422 `image_invalid` reason `unprintable`. 깨진 그림 · 압축 폭탄 하나가 문서 PDF 전체나 서버 메모리를 쓰러뜨리지 않게, 아이콘 · 문서 그림 모두) · 한도
  - `IMAGE_HEADERS`(그림 응답은 늘 sandbox CSP + nosniff).
- `icons.py`: 누구나 provisional로 올리고 관리자가 official로 올리거나 합친다(합칠 때 옛 별칭도 옮겨 사슬 없음), `load_icon_views`가 방언 `IconView`를 만든다, `load_icon_files`(그림 파일의 sha256 → 열쇠를 둘로 나눠 준다 — 사전의 그림과 **바이트가 같은 것**은 묻지 않고 쓰고, **사람이 이은 별칭**은 다른 그림이라 보여 주고 묻는다. 합쳐진 아이콘에 이은 별칭은 뺀다).
- `icons.py`의 `count_icon_documents`(`GET /api/admin/icons/uses`)는 문서마다 마지막 판의 원문을 **모두 훑는다** — 아이콘 목록 · 관리 첫 화면에 붙이지 않는다. 첫 화면은 `list_icon_samples`(그림 바이트 없이 앞 몇 개, 임시부터)만 읽는다.
- `assets.py`: **올리기는 그 문서 draft 판 원문의 작성자만 — `can_write_source` 재사용**. 들여오기가 쓰는 `add_icon` · `set_icon_alias`(마지막에 고른 것이 이긴다) · `add_asset`은 권한을 보지 않고 commit도 하지 않는다(한 트랜잭션은 부르는 쪽).
- `router.py`: 올린 파일은 한도 + 1바이트까지만 읽는다.
