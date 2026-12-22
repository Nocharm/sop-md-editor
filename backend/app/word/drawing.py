"""도형 그림 읽기 — Word 도형 캔버스(wpc) · 묶음(wgp) 안 도형(wps)과 묶음 속 사진을 Shape 목록으로 바꾼다(순수 함수).

출처: sop-archivist backend/app/sop/extract/drawing.py (2026-12-22 복사 후 수정) + 시제품 wordtree.py의 read_shapes.
추가: 도형 id · 연결선이 붙은 도형(stCxn · endCxn) · 묶음 속 사진(geom "pic"). 좌표는 그림 왼쪽 위 기준 EMU.
"""

from collections.abc import Callable
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.types import Node, Shape, ShapeDrawing, get_shape_text

ReadText = Callable[[Element], tuple[Node, ...]]  # w:txbxContent → 문단 · 표 나무(reader가 주는 읽기 — 도형 글도 글상자와 같은 규칙으로 읽는다)

A = x.A_NS
WPC = "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas"
WPG = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"

A_GRAPHIC = f"{{{A}}}graphic"
A_XFRM, A_OFF, A_EXT, A_CH_OFF, A_CH_EXT = (
    f"{{{A}}}xfrm", f"{{{A}}}off", f"{{{A}}}ext", f"{{{A}}}chOff", f"{{{A}}}chExt",
)
A_CUST_GEOM = f"{{{A}}}custGeom"
A_PRST_GEOM, A_LN, A_NO_FILL, A_HEAD_END, A_TAIL_END = (
    f"{{{A}}}prstGeom", f"{{{A}}}ln", f"{{{A}}}noFill", f"{{{A}}}headEnd", f"{{{A}}}tailEnd",
)
A_ST_CXN, A_END_CXN = f"{{{A}}}stCxn", f"{{{A}}}endCxn"
WPC_WPC, WPG_WGP, WPG_GRP_SP, WPG_GRP_SP_PR = f"{{{WPC}}}wpc", f"{{{WPG}}}wgp", f"{{{WPG}}}grpSp", f"{{{WPG}}}grpSpPr"
WPS_WSP, WPS_SP_PR, WPS_CNV_PR, WPS_CNV_CN_PR, WPS_TXBX = (
    f"{{{WPS}}}wsp", f"{{{WPS}}}spPr", f"{{{WPS}}}cNvPr", f"{{{WPS}}}cNvCnPr", f"{{{WPS}}}txbx",
)
PIC_PIC, PIC_SP_PR = f"{{{PIC}}}pic", f"{{{PIC}}}spPr"
W_SZ = x.w("sz")

MAX_ITEMS = 500  # 그림 하나에 남기는 도형 수 — 조작한 캔버스가 나무와 그리기 시간을 끝없이 늘리지 못하게(실사례 최대 27)
MAX_GROUP_DEPTH = 8  # 묶음 안 묶음 깊이 상한
MAX_ID_CHARS = 20
ROT_UNIT = 60000  # a:xfrm rot 단위(1도 = 60000)

Transform = tuple[float, float, float, float]  # 바깥 좌표 = 안 좌표 × (sx, sy) + (tx, ty)
_IDENTITY: Transform = (1.0, 1.0, 0.0, 0.0)


def read_shape_drawing(drawing: Element, rel_targets: dict[str, str], read_text: ReadText) -> ShapeDrawing | None:
    """w:drawing 하나 → 도형 그림. 캔버스 · 묶음이 아니거나 도형이 하나도 없으면 None(보통 그림 · 글상자로 읽는다)."""
    frame = next((child for child in drawing if child.tag in (x.WP_INLINE, x.WP_ANCHOR)), None)
    if frame is None:
        return None
    extent, data = frame.find(x.WP_EXTENT), frame.find(f"{A_GRAPHIC}/{x.A_GRAPHIC_DATA}")
    if extent is None or data is None:
        return None
    width, height = _read_int(extent, "cx"), _read_int(extent, "cy")
    root = next((child for child in data if child.tag in (WPC_WPC, WPG_WGP)), None)
    if root is None or width <= 0 or height <= 0:
        return None
    shapes: list[Shape] = []
    transform = _IDENTITY  # 캔버스 안 도형 좌표는 이미 캔버스 왼쪽 위 기준이다
    if root.tag == WPG_WGP:
        # 맨 바깥 묶음은 제 틀이 그림 틀이다 — 자식 좌표(chOff · chExt)를 그림 크기(extent)에 맞춘다
        transform = _fit_group(root.find(f"{WPG_GRP_SP_PR}/{A_XFRM}"), (0, 0, width, height), _IDENTITY)
    _read_children(root, transform, shapes, 0, rel_targets, read_text)
    return ShapeDrawing(width, height, tuple(shapes)) if shapes else None


def read_lone_shape(drawing: Element, read_text: ReadText) -> tuple[ShapeDrawing | None, bool]:
    """캔버스 · 묶음 밖에 홀로 떠 있는 도형(w:drawing 안 wps:wsp 하나) — (도형 그림 하나, 꾸밈이라 버렸는가).

    글도 연결선도 없는 도형은 꾸밈(선 · 네모 표시)이라 버리고 센다. 연결선과 글이 있는 도형은 크기만 가진 그림 하나로 남긴다
    (자리는 문서 쪽 위치라 읽지 않는다 — 연결선의 붙은 도형 id는 그대로 남아 이웃 낱개 도형과 id로 잇는다).
    """
    frame = next((child for child in drawing if child.tag in (x.WP_INLINE, x.WP_ANCHOR)), None)
    extent = frame.find(x.WP_EXTENT) if frame is not None else None
    wsp = next((n for n in drawing.iter() if n.tag == WPS_WSP), None)
    if frame is None or extent is None or wsp is None:
        return None, False
    width, height = max(_read_int(extent, "cx"), 0), max(_read_int(extent, "cy"), 0)
    shape = _read_shape(wsp, _IDENTITY, read_text, fallback_box=(0, 0, width, height))
    if shape is None:
        return None, False
    if not shape.is_connector and not get_shape_text(shape):
        return None, True
    return ShapeDrawing(width, height, (shape,)), False


def _read_children(
    parent: Element, transform: Transform, shapes: list[Shape], depth: int, rel_targets: dict[str, str], read_text: ReadText
) -> None:
    for child in parent:
        if len(shapes) >= MAX_ITEMS:
            return
        if child.tag == x.MC_ALTERNATE_CONTENT:
            picked = x.pick_alternative(child)
            if picked is not None:
                _read_children(picked, transform, shapes, depth, rel_targets, read_text)
        elif child.tag == WPS_WSP:
            shape = _read_shape(child, transform, read_text)
            if shape is not None:
                shapes.append(shape)
        elif child.tag.endswith("}graphicFrame"):
            # 도형 틀 안의 차트 · 스마트아트 — 그리지 못하지만 그 자리에 있었다는 표시를 남긴다
            uri = next((n.get("uri", "") for n in child.iter(x.A_GRAPHIC_DATA)), "")
            box = _read_box(child.find(f"{{{A}}}xfrm") if child.find(f"{{{A}}}xfrm") is not None else child.find(f"{{{WPG}}}xfrm"), transform)
            bx, by, bw, bh = box or (0, 0, 0, 0)
            shapes.append(Shape("", "unknown:" + (uri.rsplit("/", 1)[-1][:30] or "graphic"), bx, by, bw, bh))
        elif child.tag == PIC_PIC:
            box = _read_box(child.find(f"{PIC_SP_PR}/{A_XFRM}"), transform)
            blip = next((n for n in child.iter() if n.tag == x.A_BLIP), None)
            if box is not None:
                part = rel_targets.get(blip.get(x.R_EMBED, "")) if blip is not None else None
                shapes.append(Shape("", "pic", box[0], box[1], box[2], box[3], part=part))
        elif child.tag in (WPG_GRP_SP, WPG_WGP) and depth < MAX_GROUP_DEPTH:  # Word는 캔버스 안 묶음을 wgp로 쓴다
            group_xfrm = child.find(f"{WPG_GRP_SP_PR}/{A_XFRM}")
            box = _read_raw_box(group_xfrm)
            if box is not None:
                _read_children(child, _fit_group(group_xfrm, box, transform), shapes, depth + 1, rel_targets, read_text)


def _read_shape(
    shape: Element, transform: Transform, read_text: ReadText, fallback_box: tuple[int, int, int, int] | None = None
) -> Shape | None:
    sp_pr = shape.find(WPS_SP_PR)
    if sp_pr is None:
        return None
    xfrm = sp_pr.find(A_XFRM)
    box = _read_box(xfrm, transform) or fallback_box
    if box is None:
        return None
    geom_element = sp_pr.find(A_PRST_GEOM)
    geom = geom_element.get("prst", "rect") if geom_element is not None else "custGeom" if sp_pr.find(A_CUST_GEOM) is not None else "rect"  # 자유형은 이름이 없다 — 뒤 읽기가 "모르는 모양"으로 센다
    line = sp_pr.find(A_LN)
    has_line = line is None or line.find(A_NO_FILL) is None
    line_width, head, tail = 0, "", ""
    if line is not None:
        line_width = _read_int(line, "w")
        head, tail = _read_end(line.find(A_HEAD_END)), _read_end(line.find(A_TAIL_END))
    ident = shape.find(WPS_CNV_PR)
    cnv = shape.find(WPS_CNV_CN_PR)
    start = cnv.find(A_ST_CXN) if cnv is not None else None
    end = cnv.find(A_END_CXN) if cnv is not None else None
    content = shape.find(f"{WPS_TXBX}/{x.W_TXBX_CONTENT}")
    nodes = read_text(content) if content is not None else ()
    size = _read_font_size(content) if content is not None else 0
    return Shape(
        shape_id=ident.get("id", "")[:MAX_ID_CHARS] if ident is not None else "",
        geom=geom[:40], x=box[0], y=box[1], w=box[2], h=box[3],
        rot=round(_read_int(xfrm, "rot") / ROT_UNIT, 2) if xfrm is not None else 0.0,
        flip_h=_is_true(xfrm, "flipH") != (transform[0] < 0), flip_v=_is_true(xfrm, "flipV") != (transform[1] < 0),  # 뒤집힌 묶음 안의 선은 끝이 맞바뀐다
        has_line=has_line, line_width=line_width, head_end=head, tail_end=tail,
        is_connector=cnv is not None, nodes=nodes, font_size=size,
        start_id=start.get("id", "")[:MAX_ID_CHARS] if start is not None else None,
        end_id=end.get("id", "")[:MAX_ID_CHARS] if end is not None else None,
    )


def _read_font_size(content: Element) -> int:
    """글상자에서 처음 만난 글자 크기(반 포인트) — 없으면 0."""
    node = next((n for n in content.iter(W_SZ)), None)
    return _read_int(node, x.W_VAL) if node is not None else 0


def _fit_group(xfrm: Element | None, box: tuple[int, int, int, int], transform: Transform) -> Transform:
    """묶음 자식 좌표 → 바깥 좌표 변환. box는 바깥 좌표계의 묶음 틀(off · ext), 자식 좌표계는 chOff · chExt."""
    gx, gy, width, height = box
    ch_off = xfrm.find(A_CH_OFF) if xfrm is not None else None
    ch_ext = xfrm.find(A_CH_EXT) if xfrm is not None else None
    child_x, child_y = (_read_int(ch_off, "x"), _read_int(ch_off, "y")) if ch_off is not None else (0, 0)
    child_w, child_h = (_read_int(ch_ext, "cx"), _read_int(ch_ext, "cy")) if ch_ext is not None else (width, height)
    scale_x = width / child_w if child_w > 0 else 1.0
    scale_y = height / child_h if child_h > 0 else 1.0
    # 묶음 안: inner = (p - chOff) × scale + off, 그다음 바깥 변환. 뒤집힌 묶음(flipH · flipV, 180도 돌림은 둘 다)은 틀 안에서 거울상이다
    turned = xfrm is not None and abs(_read_int(xfrm, "rot") / ROT_UNIT % 360 - 180) < 1
    flip_x, flip_y = _is_true(xfrm, "flipH") != turned, _is_true(xfrm, "flipV") != turned
    sx, sy, tx, ty = transform
    local_x = (-scale_x, gx + width + child_x * scale_x) if flip_x else (scale_x, gx - child_x * scale_x)
    local_y = (-scale_y, gy + height + child_y * scale_y) if flip_y else (scale_y, gy - child_y * scale_y)
    return (sx * local_x[0], sy * local_y[0], sx * local_x[1] + tx, sy * local_y[1] + ty)


def _read_raw_box(xfrm: Element | None) -> tuple[int, int, int, int] | None:
    if xfrm is None:
        return None
    off, ext = xfrm.find(A_OFF), xfrm.find(A_EXT)
    if off is None or ext is None:
        return None
    return _read_int(off, "x"), _read_int(off, "y"), max(_read_int(ext, "cx"), 0), max(_read_int(ext, "cy"), 0)


def _read_box(xfrm: Element | None, transform: Transform) -> tuple[int, int, int, int] | None:
    raw = _read_raw_box(xfrm)
    if raw is None:
        return None
    bx, by, width, height = raw
    sx, sy, tx, ty = transform
    x0, x1 = bx * sx + tx, (bx + width) * sx + tx  # 뒤집힌 묶음은 배율이 음수라 두 모서리 가운데 작은 쪽이 왼쪽 위다
    y0, y1 = by * sy + ty, (by + height) * sy + ty
    return round(min(x0, x1)), round(min(y0, y1)), round(abs(x1 - x0)), round(abs(y1 - y0))


def _read_end(end: Element | None) -> str:
    kind = end.get("type", "none") if end is not None else "none"
    return "" if kind == "none" else kind[:20]


def _read_int(element: Element | None, name: str) -> int:
    return x.parse_int(element.get(name, "0")) if element is not None else 0


def _is_true(element: Element | None, name: str) -> bool:
    return element is not None and element.get(name, "0") in ("1", "true", "on")
