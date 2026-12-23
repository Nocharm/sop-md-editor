"""Word 구조 나무 자료형 · 한도 상수 · 거절 예외 — 읽기(reader)가 만들고 뒤 스텝(W2 · W3 · W4 · W7)은 이것만 본다.

모두 frozen dataclass · 튜플 · 평범한 값이다. 이 나무는 자식 안에서만 산다 — 부모로 넘어가는 것은 ImportDraft뿐이고 JSON으로 건넨다(wire.py).
글자 · 수는 문서에 적힌 그대로이고, 거르고 바꾸는 판정은 여기 없다(W2의 몫).
"""

from dataclasses import dataclass, field

_MIB = 1024 * 1024

# --- 서버 한도(D70) — 이름 있는 상수, 바꾸면 거절되는 문서가 달라진다 ---
MAX_FILE_BYTES = 25 * _MIB  # 올린 파일 크기(바이트)
MAX_ZIP_ENTRIES = 2000  # zip 항목 수
MAX_COMPRESSION_RATIO = 200  # 항목 하나의 풀린 크기 / 압축 크기 — RATIO_CHECK_MIN_BYTES 이상인 항목에만
RATIO_CHECK_MIN_BYTES = _MIB  # 이보다 작은 항목은 비율을 보지 않는다(작은 XML은 비율이 높게 나온다)
MAX_UNZIPPED_BYTES = 200 * _MIB  # 헤더에 적힌 풀린 크기의 합
MAX_DOCUMENT_XML_BYTES = 24 * _MIB  # word/document.xml 풀린 크기
MAX_XML_PART_BYTES = 8 * _MIB  # 그 밖 XML 부분(스타일 · 번호 · 머리말 · 각주 · 관계)의 풀린 크기
MAX_XML_DEPTH = 200  # XML 요소 겹침 깊이 — 파이썬 재귀(약 1000틀) 안에서 읽기 · 변경 수락이 끝나게(표 하나 ≈ 3겹)
MAX_XML_ELEMENTS = 1_500_000  # XML 부분 하나의 요소 수 — 나무가 메모리 한도(1 GiB) 안에서 지어지게(칸 10만 개 문서 ≈ 80만)
MAX_IMAGE_BYTES = MAX_UNZIPPED_BYTES  # 읽어 나무에 싣는 그림 바이트의 합 — 풀린 합 한도 안이면 25 MiB 파일이 이것으로 거절되지 않는다(부모 메모리는 worker의 META 상한과 따로 세어 각각 backend 메모리 절반 안 — tests/test_deploy_config.py)
MAX_TREE_NODES = 250_000  # 나무의 문단 + 칸 + 글 안 조각 수 — 자식 안 메모리(RLIMIT_AS)가 한도 안에 들게 자식이 먼저 거절한다
MAX_SOURCE_CHARS = 500_000  # 언어 하나의 원문 글자 수(D19) — app.text_input.MAX_SOURCE_CHARS와 같다(넘는 원문은 만들어도 저장하지 못한다)
MAX_PATH_CHARS = 500  # 문단 · 표의 xml 경로 길이 — 깊이 겹친 문서에서 문단마다 긴 글이 곱으로 불지 않게
MAX_STYLE_NAME_CHARS = 100
MAX_HREF_CHARS = 2048
MAX_BOOKMARKS_PER_PARAGRAPH = 200  # 목차를 다시 만들 때마다 제목에 책갈피가 쌓인다 — 줄이면 상호 참조가 가리키는 것이 잘린다
MAX_BOOKMARK_CHARS = 100
MAX_TITLE_CHARS = 500

# 거절 코드 — 뜻은 WordRejected. W5가 거절 문구(import_* )로 옮긴다
NOT_ZIP = "not_zip"  # zip이 아니다(손상 · 다른 파일)
OLE_CONTAINER = "ole_container"  # 옛 .doc 또는 암호 · DRM이 걸린 Office 파일(OLE 복합 문서)
PDF = "pdf"
DRM_MARKED = "drm_marked"  # zip이 깨졌고 머리에 DRM 표지가 있다
ENCRYPTED = "encrypted"  # 암호가 걸린 zip 항목
UNSAFE_ZIP = "unsafe_zip"  # 항목 수 · 압축 비율 · 풀린 합 · 경로 탈출 · 크기 속임 · 겹친 이름
NOT_DOCX = "not_docx"  # zip이지만 word/document.xml이 없다
INVALID_FORMAT = "invalid_format"  # 부분이 없거나 항목이 깨졌다
INVALID_XML = "invalid_xml"  # XML이 아니거나 DTD가 있다(what = "dtd")
ALT_CHUNK = "alt_chunk"  # 다른 문서를 끼운 altChunk
TOO_LARGE = "too_large"  # 한도를 넘었다(what = file | part | images | elements | nodes | source)
TOO_DEEP = "too_deep"  # 요소가 너무 깊이 겹쳤다


class WordRejected(Exception):
    """받지 않는 파일 — code는 위 상수, what · limit은 한도에 걸렸을 때 무엇이 얼마를 넘었는지."""

    def __init__(self, code: str, what: str = "", limit: int | None = None) -> None:
        # args에 모두 넣어야 복사 · 되살리기에서도 같은 예외다
        super().__init__(code, what, limit)
        self.code = code
        self.what = what
        self.limit = limit


@dataclass(frozen=True)
class WordLimits:
    """읽기 한도 묶음 — 기본값이 D70이고, 시험은 작은 값을 넣어 한도에 걸리게 한다."""

    max_file_bytes: int = MAX_FILE_BYTES
    max_zip_entries: int = MAX_ZIP_ENTRIES
    max_compression_ratio: int = MAX_COMPRESSION_RATIO
    max_unzipped_bytes: int = MAX_UNZIPPED_BYTES
    max_document_xml_bytes: int = MAX_DOCUMENT_XML_BYTES
    max_xml_part_bytes: int = MAX_XML_PART_BYTES
    max_xml_depth: int = MAX_XML_DEPTH
    max_xml_elements: int = MAX_XML_ELEMENTS
    max_image_bytes: int = MAX_IMAGE_BYTES
    max_tree_nodes: int = MAX_TREE_NODES
    max_source_chars: int = MAX_SOURCE_CHARS


# --- 글 안(인라인) 조각 ---


@dataclass(frozen=True)
class Run:
    """같은 서식으로 이어지는 글 한 덩이 — 이웃한 같은 서식 run은 합쳐져 있다. 탭(w:tab)은 탭 글자, 문단 안 줄바꿈 글자(w:cr)는 줄바꿈 글자 그대로."""

    text: str
    bold: bool = False
    italic: bool = False
    strike: bool = False  # 취소선(strike · dstrike)
    vert: str = ""  # 첨자 — "" | "sup"(위) | "sub"(아래)
    font: str = ""  # 기호 글꼴 — "" | symbol | wingdings | wingdings2 | wingdings3 | webdings(글자가 사설 영역 코드일 수 있다)
    is_symbol: bool = False  # w:sym 글자(글자 코드는 font의 표로 푼다)
    href: str | None = None  # 바깥 링크 주소(원문 그대로 · 열지 않는다 — 어떤 주소를 남길지는 W2가 정한다)나, 문서 안의 책갈피("#이름"). 갈 곳을 적지 않는 쪽 번호 참조는 "#"
    shows_number: bool = False  # 책갈피의 글이 아니라 그 문단의 번호를 보이는 상호 참조(REF \r · \n · \w) — 앱이 센 번호로 통째로 바꾼다
    hidden: bool = False  # 숨긴 글(w:vanish) — 지우지 않고 표시만 한다
    underline: bool = False
    colored: bool = False  # 검정이 아닌 글자색이나 형광펜


@dataclass(frozen=True)
class Break:
    """줄바꿈 — kind는 line | page | column."""

    kind: str


@dataclass(frozen=True)
class NoteRef:
    """각주 · 미주를 가리키는 자리 — note_id는 WordTree.notes의 (kind, note_id)."""

    kind: str  # footnote | endnote
    note_id: str


@dataclass(frozen=True)
class ImageRef:
    """그림 자리 — part는 zip 안 경로(WordTree.images의 part). 바깥에 연결된 그림이면 None이고 is_linked."""

    part: str | None
    cx: int | None = None  # 문서에 적힌 폭(EMU, 1 cm = 360,000) — 읽지 못하면 None
    cy: int | None = None
    is_cropped: bool = False
    is_anchor: bool = False  # 떠 있는 그림(wp:anchor)
    is_ole: bool = False  # 개체(w:object)의 미리보기 그림
    is_linked: bool = False  # 파일에 들어 있지 않고 바깥 주소로 연결된 그림 — 열지 않는다
    is_turned: bool = False  # 돌리거나 뒤집어 놓은 그림 — 그림 파일은 그 전 그대로다


@dataclass(frozen=True)
class Shape:
    """도형 하나 — 좌표 · 크기는 그림 왼쪽 위 기준 EMU. geom "pic"은 도형 묶음 속 사진(part가 그림 파일),
    "unknown:<종류>"는 읽지 못한 그래픽 틀(차트 · 스마트아트 …)이 그 자리에 있다는 표시다."""

    shape_id: str  # wps:cNvPr id — 연결선의 start_id · end_id가 가리킨다(없으면 "")
    geom: str  # prstGeom 이름(rect · flowChartDecision · straightConnector1 …), 40자까지
    x: int
    y: int
    w: int
    h: int
    rot: float = 0.0  # 도(degree)
    flip_h: bool = False
    flip_v: bool = False
    has_line: bool = True  # 테두리가 보인다
    line_width: int = 0  # EMU
    head_end: str = ""  # 선 시작 · 끝 모양(없으면 ""), 20자까지
    tail_end: str = ""
    is_connector: bool = False
    nodes: tuple["Node", ...] = ()  # 도형 안 글 — 글상자(TextBox)와 같은 문단 · 표 나무라 첨자 · 기호 · 자동 번호 · 줄 안 바꿈 하이픈이 그대로 산다(자르지 않는다)
    font_size: int = 0  # 처음 만난 글자 크기(반 포인트), 모르면 0
    start_id: str | None = None  # 연결선이 붙은 도형 id(stCxn) — 붙지 않았으면 None
    end_id: str | None = None  # endCxn
    part: str | None = None  # geom == "pic"이면 그림 파일


@dataclass(frozen=True)
class ShapeDrawing:
    """도형 캔버스(wpc) · 묶음(wgp) 하나 — width · height는 그림 크기(EMU), shapes는 그린 순서."""

    width: int
    height: int
    shapes: tuple[Shape, ...]


@dataclass(frozen=True)
class Placeholder:
    """못 옮긴 조각의 자리 표시 — 글과 종류만 남긴다. source는 math(분수 · 근호 · 합 기호 … 수식) | field(결과 없이 닫힌 모르는 필드 · EQ),
    kind는 수식 요소 이름(f · rad · nary …)이나 필드 이름(소문자), text는 안에서 읽은 글(없으면 "")."""

    source: str
    kind: str
    text: str = ""


@dataclass(frozen=True)
class DrawingRef:
    drawing: ShapeDrawing


@dataclass(frozen=True)
class TextBox:
    """글상자 — nodes는 안의 문단 · 표. is_vml은 옛 VML 글상자."""

    nodes: tuple["Node", ...]
    is_vml: bool = False


@dataclass(frozen=True)
class UnknownGraphic:
    """읽지 못한 그래픽(차트 · 스마트아트 · 글 없는 VML …) — kind는 graphicData uri의 끝 조각이나 "vml"."""

    kind: str


Inline = Run | Break | NoteRef | ImageRef | DrawingRef | TextBox | UnknownGraphic | Placeholder


# --- 블록 ---


@dataclass(frozen=True)
class ListNumber:
    """문단에 걸린 자동 번호(Word가 보여 주는 글자로 푼 것)."""

    label: str  # 번호 글자 — 글머리표면 그 모양의 유니코드(모르는 모양은 "•"), 번호가 안 보이는 수준 · 숨긴 문단이면 ""
    fmt: str  # numFmt(decimal · lowerLetter · upperRoman · bullet · koreanCounting …)
    level: int  # 수준(ilvl, 0부터)
    list_id: str  # 목록 정의(abstractNum) id — 같은 정의를 쓰는 목록은 번호가 이어진다
    is_clause_text: bool  # lvlText가 "%1.%2." 같은 조항 꼴이고 쓰인 수준이 모두 숫자다
    is_multi_level: bool  # lvlText가 윗수준 번호를 함께 쓴다("%1.%2")
    has_clause_below: bool  # 아래 수준에 조항 꼴(윗수준 번호를 쓰는 점 번호)이 있다 — 이 수준은 장 · 절 머리일 수 있다
    is_resolved: bool = True  # 목록 정의를 찾았다. False면 label은 ""이고 Word에서 번호가 보였을지 모른다


@dataclass(frozen=True)
class Paragraph:
    runs: tuple[Inline, ...]
    path: str  # 부분 이름으로 시작하는 xml 경로("document/body/p[3]" 꼴), 500자까지
    index: int  # 읽은 차례(1부터, 문서에 하나뿐 — 글상자 · 도형 안 문단은 그것을 품은 문단 다음). 보기용 사본의 책갈피 번호라 다른 데서 다시 세지 않는다
    style_name: str = ""  # 스타일 이름(적힌 대소문자 그대로, 스타일이 없으면 "")
    heading_level: int | None = None  # 제목 스타일 · 개요 수준(1부터), 본문이면 None
    is_caption: bool = False  # 스타일이 caption
    toc_reasons: tuple[str, ...] = ()  # 목차로 보이는 까닭 — style | field | sdt | leader
    number: ListNumber | None = None
    bookmarks: tuple[str, ...] = ()  # 이 문단 안 책갈피 이름


@dataclass(frozen=True)
class TableCell:
    col: int  # 격자 열(0부터) — gridBefore를 센 시작 열
    span: int  # gridSpan
    v_merge: str | None  # None | "restart"(위 칸 시작) | "continue"(위 칸에 이어짐)
    nodes: tuple["Node", ...]


@dataclass(frozen=True)
class TableRow:
    cells: tuple[TableCell, ...]
    is_header: bool = False  # 쪽마다 되풀이하는 머리 행(w:tblHeader)


@dataclass(frozen=True)
class Table:
    widths: tuple[int, ...]  # 격자 열 폭(twip)
    rows: tuple[TableRow, ...]
    path: str


Node = Paragraph | Table


def is_turned(shape: Shape) -> bool:
    """도형 묶음 속 사진을 돌리거나 뒤집어 놓았는가 — 홀로 놓인 그림은 ImageRef.is_turned."""
    return shape.rot % 360 != 0 or shape.flip_h or shape.flip_v


def get_shape_text(shape: Shape) -> str:
    """도형 안 글을 줄글로 — 문단마다 한 줄, 기호 · 첨자는 글자 그대로(서식은 shape.nodes에서 본다)."""
    lines: list[str] = []

    def collect(nodes: tuple[Node, ...]) -> None:
        for node in nodes:
            if isinstance(node, Paragraph):
                lines.append("".join(run.text for run in node.runs if isinstance(run, Run)))
            else:
                for row in node.rows:
                    for cell in row.cells:
                        collect(cell.nodes)

    collect(shape.nodes)
    return "\n".join(lines).strip()


# --- 문서 ---


@dataclass(frozen=True)
class Note:
    kind: str  # footnote | endnote
    note_id: str
    nodes: tuple[Node, ...]


@dataclass(frozen=True)
class ImageFile:
    """문서 안 그림 파일 하나(참조된 것만)."""

    part: str  # zip 안 경로
    kind: str  # png | jpeg | gif | emf | wmf | bmp | tiff | 확장자
    size: int  # 바이트
    sha256: str
    px: tuple[int, int] | None  # 가로 · 세로 픽셀(png · jpeg · gif · bmp만, 모르면 None)
    data: bytes


@dataclass(frozen=True)
class RevisionSummary:
    """수락한 변경 추적의 수 — 나무는 모두 수락한 모습이다."""

    insertions: int = 0
    deletions: int = 0
    moves: int = 0
    format_changes: int = 0

    def get_total(self) -> int:
        return self.insertions + self.deletions + self.moves + self.format_changes


@dataclass(frozen=True)
class TreeCounts:
    """나무에 다 싣지 않은 것의 수 — 보고(알림 단계)의 재료."""

    hidden_chars: int = 0  # 숨긴 글(run은 hidden 표시로 남아 있다)의 글자 수
    hidden_objects: int = 0  # 숨긴 글에 든 그림 · 도형 · 각주 — Word에 보이지 않아 나무에 없다
    comments: int = 0  # 메모 참조
    underline_runs: int = 0
    color_runs: int = 0
    equations: int = 0  # 수식(m:t) 글자 조각
    unknown_graphics: int = 0  # UnknownGraphic · "unknown:" 도형 · 파일이 없는 그림
    textboxes: int = 0  # 글상자 · 도형 안 글 덩이
    fields: int = 0  # 필드(begin) 수 — 결과 글은 보통 글로 있다
    page_breaks: int = 0
    math_parts: int = 0  # 수식에서 글로 옮기지 못해 Placeholder로 남긴 조각
    unknown_fields: int = 0  # 결과 없이 닫혀 Placeholder로 남긴 모르는 필드
    unclosed_fields: int = 0  # 닫히지 않은 채 문단이 끝난 필드(코드 구간의 글은 버렸다)
    decorative_shapes: int = 0  # 글도 연결선도 사진도 없어 버린 도형(꾸밈)
    empty_tables: int = 0  # 행이 모두 지워졌거나 숨어 노드를 내지 않은 표


@dataclass(frozen=True)
class WordTree:
    body: tuple[Node, ...]
    headers: tuple[tuple[Node, ...], ...]
    footers: tuple[tuple[Node, ...], ...]
    notes: tuple[Note, ...]
    images: tuple[ImageFile, ...]  # 처음 참조된 차례
    counts: TreeCounts
    revisions: RevisionSummary
    has_language_halves: bool  # 한글 절반 · 영어 절반을 가르는 책갈피나 스타일 한 쌍이 있다
    core_title: str  # docProps/core.xml의 제목(500자까지)
    raw_texts: tuple[str, ...] = field(default=())  # 누락 대조용 — 나무와 다른 길로 모은 본문 문단 글(숨긴 글 뺌, 문단마다 하나)
    hidden_rows: tuple[TableRow, ...] = ()  # 통째로 숨겨 Word에 보이지 않는 표 행 — 표에는 없고, 뺀 글을 보고할 때 본다
