"""들여오기 초안 — Word 하나를 바꾼 결과로, 격리 자식이 부모에게 넘기는 값의 전부다(5단계 W2).

글 · 수 · 튜플 · 그림 바이트뿐이다. 자식과 부모 사이는 JSON과 그림 덩이로 바뀌므로(W1b) 사전 · 임의 객체 · 겹친 클래스 나무를 두지 않는다 —
받는 쪽이 칸마다 꼴을 보고 되살릴 수 있어야 한다. 원문 글이 든 칸은 sources · meta · report.text · images.data뿐이고 counts에는 이름과 수만 있다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DraftSource:
    """언어 하나의 방언 원문 — 문서 머리와 블록 표지까지 쓴 글."""

    lang: str  # ko | en
    text: str
    marks: tuple[tuple[str, int], ...]  # 블록 표지 → 그 블록이 온 Word 문단(Paragraph.index = 보기용 사본의 책갈피 p<n>), 원문 차례. 문단이 하나도 없는 표만 빠진다


@dataclass(frozen=True)
class DraftField:
    """문서 머리 한 칸 — 어디서 읽었는지와 함께(화면이 사람에게 보여 고치게 한다)."""

    name: str  # doc_no | title | type | rev | dept
    value: str  # 못 읽었으면 ""
    origin: str  # header(머리말) | cover(표지 표) | title(제목 스타일) | line(본문 앞의 번호 + 제목 줄) | file_name | core(파일 속성) | ""(못 찾음)
    lang: str  # 이 값을 쓰는 원문(ko | en) — 두 언어 문서는 칸마다 둘이다(번호 · 종류 · 판은 값이 같다). 배치를 정하기 전(read_head)에는 ""


@dataclass(frozen=True)
class ReportItem:
    """사람이 볼 것 한 줄 — level이 must면 꼭 볼 것, note면 알림(같은 code는 하나로 모아 count에 수)."""

    code: str  # audit.REPORT_LEVELS의 열쇠 — 화면 문구는 import.<code>
    level: str  # must | note
    lang: str  # 그 블록이 있는 원문(ko | en) — 짝은 두 원문에서 같은 표지를 쓴다. 자리가 없으면 ""
    block_id: str  # 그 글이 있는 블록의 표지, 자리가 없으면 ""
    text: str  # 짧은 글(audit.MAX_REPORT_CHARS까지) — 없으면 ""
    count: int


@dataclass(frozen=True)
class DraftImage:
    """원문이 가리키는 그림 파일 하나(같은 파일은 하나) — 원문에는 asset:<asset_id>로 들어 있다."""

    asset_id: str  # a- + 8자. 파일 내용에서 뽑아 늘 같다 — 같은 그림을 쓴 다른 문서와도 겹치므로 문서를 만들 때(W5) 새 id로 바꿔 넣는다
    sha256: str
    kind: str  # png | jpeg는 그대로 쓰고, 나머지(emf · wmf · gif · bmp)는 브라우저가 PNG로 바꿔 올린다(D61)
    width_mm: float  # 문서에 놓인 폭(여러 곳이면 가장 넓은 것), 모르면 0
    block_ids: tuple[str, ...]  # 쓰인 블록
    data: bytes


@dataclass(frozen=True)
class DraftIcon:
    """아이콘 사전에 없는 작은 그림 하나 — 원문에는 :icon[<key>]로 들어 있고, 사람이 고른 뒤 그 열쇠를 바꾼다(D62). 그림은 images에 sha256으로."""

    sha256: str
    key: str  # w-로 시작하는 임시 열쇠
    count: int  # 쓰인 수


@dataclass(frozen=True)
class ImportDraft:
    layout: str  # 언어 배치(languages.LAYOUTS) — ko_only | en_only | sets_ko_en | sets_en_ko | interleaved | columns
    layout_origin: str  # read(글에서 정했다) | pinned(사람이 골랐다). 판정에 쓴 수는 counts의 layout.…
    sources: tuple[DraftSource, ...]  # 두 언어면 영어 · 국문 차례 — 번역 짝은 같은 블록 표지
    meta: tuple[DraftField, ...]
    report: tuple[ReportItem, ...]
    images: tuple[DraftImage, ...]
    icons: tuple[DraftIcon, ...]
    counts: tuple[tuple[str, int], ...]  # 이름 → 수(표 갈래 · 블록 종류 · 보고 코드 …) — "수만 복사"의 재료라 글을 넣지 않는다
