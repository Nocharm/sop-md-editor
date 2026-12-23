"""자식 ↔ 부모 사이 선 위의 꼴 — 고정 머리 + JSON + 그림 덩이(5단계 W1b). 피클을 쓰지 않는다.

경계를 넘는 값은 ImportDraft(글 · 보고 · 수 · 그림 바이트)와 보기용 사본(바이트 하나, W7)뿐이다. 자식이 보낸 것은 믿지 않는다: 머리의 크기는 정수 · 범위를 보고, JSON은 칸마다
꼴(종류 · 길이 · 개수 · 값 범위)을 보고, 어긋나면 WireError(부모는 parse_error로 낸다). 되살리는 것은 draft.py의 클래스뿐이라 이름을 읽어 클래스를 찾는 길이 없다.
"""

import json
import math
import re
import struct
from dataclasses import dataclass

from app.word.draft import DraftField, DraftIcon, DraftImage, DraftSource, ImportDraft, ReportItem
from app.word.types import WordLimits

REQUEST_HEAD = struct.Struct(">4sIQ")  # 표지 · 설정 JSON 길이 · 파일 길이
REQUEST_MAGIC = b"SMWQ"
RESPONSE_HEAD = struct.Struct(">4sBII")  # 표지 · 상태 · 머리 JSON 길이 · 그림 덩이 수
RESPONSE_MAGIC = b"SMWR"
STATUS_OK, STATUS_REJECTED, STATUS_FAILED = 0, 1, 2
REPLY_DRAFT, REPLY_VIEW = "draft", "view"  # 부모가 바라는 답 — 초안 | 보기용 사본
MAX_CONFIG_BYTES = 4 * 1024 * 1024  # 부모가 자식에게 보내는 설정 JSON(한도 · 파일 이름 · 아는 아이콘 · 종류마다의 번호 규칙)

MAX_BLOBS = 2048  # 그림 덩이 수 — zip 항목 수 한도(2000)와 같은 크기
LANGS = ("ko", "en")  # 머리 칸 · 보고 줄이 가리키는 원문
MAX_SOURCES = 4
MAX_META_FIELDS = 32
MAX_REPORT_ITEMS = 20_000
MAX_ICONS = 2048
MAX_COUNTS = 1000
MAX_BLOCK_IDS = 20_000  # 그림 하나가 쓰인 블록 수
MAX_MARKS = 50_000  # 원문 하나의 블록 수 — 블록은 표지까지 적어도 13자라 업무 한도(50만 자)의 원문에 이보다 적게 든다
MAX_SOURCE_CHARS = 1_000_000  # 언어 하나의 원문 — 업무 한도(50만 자)의 두 배로 넉넉히, 그 위는 꼴이 틀린 것
MAX_SHORT_CHARS = 64
MAX_TEXT_CHARS = 2_000
MAX_META_VALUE_CHARS = 100_000  # 문서 머리 한 칸(제목 등) — 긴 제목 하나로 문서 전체가 거절되지 않게 넉넉히(전체 JSON은 worker.MAX_META_BYTES로 이미 묶인다)
MAX_INT = 2**31 - 1
_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_WORD_RE = re.compile(r"[a-z][a-z0-9_]*")
_ASSET_ID_RE = re.compile(r"a-[0-9a-z]{1,62}")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # 줄바꿈 · 제어 글자 — 까닭 코드 · 이름이 로그 줄을 가르거나 속이지 않게


class WireError(ValueError):
    """선 위의 값이 약속한 꼴이 아니다 — 메시지에는 칸 이름만(글을 싣지 않는다)."""


def _check_object(value: object, keys: tuple[str, ...], where: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise WireError(f"{where}: bad object")
    return value


def _check_list(value: object, max_items: int, where: str) -> list[object]:
    if not isinstance(value, list) or len(value) > max_items:
        raise WireError(f"{where}: bad list")
    return value


def _check_str(value: object, max_chars: int, where: str) -> str:
    if not isinstance(value, str) or len(value) > max_chars or "\x00" in value:
        raise WireError(f"{where}: bad string")
    try:
        value.encode("utf-8")  # 짝 없는 서로게이트는 저장할 수 없다
    except UnicodeEncodeError as error:
        raise WireError(f"{where}: bad string") from error
    return value


def _check_label(value: object, max_chars: int, where: str) -> str:
    """이름 · 코드 · 표지 같은 짧은 글 — 제어 글자가 없다."""
    text = _check_str(value, max_chars, where)
    if _CONTROL_RE.search(text) is not None:
        raise WireError(f"{where}: control character")
    return text


def _check_int(value: object, low: int, high: int, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise WireError(f"{where}: bad number")
    return value


def _check_word(value: object, where: str) -> str:
    text = _check_str(value, MAX_SHORT_CHARS, where)
    if _WORD_RE.fullmatch(text) is None:
        raise WireError(f"{where}: bad name")
    return text


def _check_choice(value: object, choices: tuple[str, ...], where: str) -> str:
    """정해 둔 낱말 가운데 하나 — 언어 꼬리표가 빈 채로 넘어가면 화면이 어느 원문의 것인지 모른다."""
    text = _check_str(value, MAX_SHORT_CHARS, where)
    if text not in choices:
        raise WireError(f"{where}: bad value")
    return text


def _check_pairs(value: object, max_items: int, low: int, high: int, where: str) -> tuple[tuple[str, int], ...]:
    """(이름, 수)들."""
    pairs = []
    for raw in _check_list(value, max_items, where):
        pair = _check_list(raw, 2, where)
        if len(pair) != 2:
            raise WireError(f"{where}: bad pair")
        pairs.append((_check_label(pair[0], MAX_SHORT_CHARS, f"{where}.name"), _check_int(pair[1], low, high, f"{where}.value")))
    return tuple(pairs)


def encode_draft(draft: ImportDraft) -> tuple[bytes, list[bytes]]:
    """초안 → (머리 JSON, 그림 덩이들). 그림 바이트는 JSON에 넣지 않고 크기만 적는다."""
    document = {
        "layout": draft.layout,
        "layout_origin": draft.layout_origin,
        "sources": [{"lang": s.lang, "text": s.text, "marks": [[block_id, paragraph] for block_id, paragraph in s.marks]} for s in draft.sources],
        "meta": [{"name": f.name, "value": f.value, "origin": f.origin, "lang": f.lang} for f in draft.meta],
        "report": [{"code": i.code, "level": i.level, "lang": i.lang, "block_id": i.block_id, "text": i.text, "count": i.count} for i in draft.report],
        "images": [
            {"asset_id": i.asset_id, "sha256": i.sha256, "kind": i.kind, "width_mm": i.width_mm, "block_ids": list(i.block_ids), "size": len(i.data)}
            for i in draft.images
        ],
        "icons": [{"sha256": i.sha256, "key": i.key, "count": i.count} for i in draft.icons],
        "counts": [[name, number] for name, number in draft.counts],
    }
    return json.dumps(document, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii"), [i.data for i in draft.images]


def parse_meta(meta: bytes) -> dict[str, object]:
    """머리 JSON → 사전(꼴은 아직 안 봤다). JSON이 아니거나 너무 깊으면 WireError."""
    try:
        document = json.loads(meta)
    except (ValueError, RecursionError) as error:  # UnicodeDecodeError · JSONDecodeError는 ValueError
        raise WireError("meta: not json") from error
    if not isinstance(document, dict):
        raise WireError("meta: not an object")
    return document


def list_blob_sizes(document: dict[str, object]) -> list[int]:
    """그림 덩이 크기 목록 — 개수 상한 · 0 이상의 정수만. 받는 쪽이 남은 한도를 하나씩 빼며 읽는다."""
    images = _check_list(document.get("images"), MAX_BLOBS, "images")
    sizes = []
    for item in images:
        entry = item if isinstance(item, dict) else {}
        sizes.append(_check_int(entry.get("size"), 0, MAX_INT, "images.size"))
    return sizes


@dataclass(frozen=True)
class RefusalNote:
    """자식이 알린 거절 · 실패 한 줄 — 까닭 코드와 한도뿐."""

    code: str
    what: str
    limit: int | None
    error_class: str | None


def build_refusal(document: dict[str, object]) -> RefusalNote:
    entry = _check_object(document, ("code", "what", "limit", "error_class"), "refusal")
    limit = entry["limit"]
    error_class = entry["error_class"]
    return RefusalNote(
        code=_check_label(entry["code"], MAX_SHORT_CHARS, "refusal.code"),
        what=_check_label(entry["what"], MAX_SHORT_CHARS, "refusal.what"),
        limit=None if limit is None else _check_int(limit, 0, 2**62, "refusal.limit"),
        error_class=None if error_class is None else _check_label(error_class, MAX_SHORT_CHARS, "refusal.error_class"),
    )


def build_draft(document: dict[str, object], blobs: list[bytes] | None) -> ImportDraft:
    """머리 JSON + 그림 덩이 → ImportDraft — 칸마다 꼴을 보고 어긋나면 WireError.

    blobs가 None이면 그림 바이트 없이 꼴만 본다(부모가 그림을 받기 전에 JSON 전체를 먼저 검사하고 사전을 버리려고) — 그림 data는 b""이고 받은 뒤 dataclasses.replace로 채운다.
    """
    entry = _check_object(document, ("layout", "layout_origin", "sources", "meta", "report", "images", "icons", "counts"), "draft")
    sources = tuple(
        DraftSource(
            lang=_check_word(item["lang"], "sources.lang"), text=_check_str(item["text"], MAX_SOURCE_CHARS, "sources.text"),
            marks=_check_pairs(item["marks"], MAX_MARKS, 1, MAX_INT, "sources.marks"),
        )
        for item in (_check_object(raw, ("lang", "text", "marks"), "sources") for raw in _check_list(entry["sources"], MAX_SOURCES, "sources"))
    )
    meta = tuple(
        DraftField(
            name=_check_label(item["name"], MAX_SHORT_CHARS, "meta.name"), value=_check_str(item["value"], MAX_META_VALUE_CHARS, "meta.value"),
            origin=_check_label(item["origin"], MAX_SHORT_CHARS, "meta.origin"), lang=_check_choice(item["lang"], LANGS, "meta.lang"),
        )
        for item in (_check_object(raw, ("name", "value", "origin", "lang"), "meta") for raw in _check_list(entry["meta"], MAX_META_FIELDS, "meta"))
    )
    report = []
    for raw in _check_list(entry["report"], MAX_REPORT_ITEMS, "report"):
        item = _check_object(raw, ("code", "level", "lang", "block_id", "text", "count"), "report")
        block_id = _check_label(item["block_id"], MAX_SHORT_CHARS, "report.block_id")
        report.append(
            ReportItem(
                code=_check_word(item["code"], "report.code"), level=_check_choice(item["level"], ("must", "note"), "report.level"),
                lang=_check_choice(item["lang"], LANGS if block_id else ("",), "report.lang"), block_id=block_id,
                text=_check_str(item["text"], MAX_TEXT_CHARS, "report.text"), count=_check_int(item["count"], 0, MAX_INT, "report.count"),
            )
        )
    images_raw = _check_list(entry["images"], MAX_BLOBS, "images")
    if blobs is not None and len(images_raw) != len(blobs):
        raise WireError("images: blob count differs")
    images = []
    for index, raw in enumerate(images_raw):
        blob = blobs[index] if blobs is not None else None
        item = _check_object(raw, ("asset_id", "sha256", "kind", "width_mm", "block_ids", "size"), "images")
        width = item["width_mm"]
        if isinstance(width, bool) or not isinstance(width, int | float) or (isinstance(width, float) and not math.isfinite(width)) or not 0 <= width <= 100_000:
            raise WireError("images.width_mm: bad number")  # 큰 정수는 float로 바꾸지 않고 범위만 견준다(OverflowError 방지)
        if _check_int(item["size"], 0, MAX_INT, "images.size") != (len(blob) if blob is not None else item["size"]):
            raise WireError("images.size: differs from the blob")
        sha256 = _check_str(item["sha256"], 64, "images.sha256")
        asset_id = _check_str(item["asset_id"], MAX_SHORT_CHARS, "images.asset_id")
        if _HEX64_RE.fullmatch(sha256) is None or _ASSET_ID_RE.fullmatch(asset_id) is None:
            raise WireError("images.sha256 / asset_id: bad value")
        images.append(
            DraftImage(
                asset_id=asset_id, sha256=sha256, kind=_check_label(item["kind"], 16, "images.kind"), width_mm=float(width),
                block_ids=tuple(_check_label(b, MAX_SHORT_CHARS, "images.block_ids") for b in _check_list(item["block_ids"], MAX_BLOCK_IDS, "images.block_ids")),
                data=blob if blob is not None else b"",
            )
        )
    icons = []
    for raw in _check_list(entry["icons"], MAX_ICONS, "icons"):
        item = _check_object(raw, ("sha256", "key", "count"), "icons")
        sha256 = _check_str(item["sha256"], 64, "icons.sha256")
        if _HEX64_RE.fullmatch(sha256) is None:
            raise WireError("icons.sha256: bad value")
        icons.append(DraftIcon(sha256=sha256, key=_check_label(item["key"], MAX_SHORT_CHARS, "icons.key"), count=_check_int(item["count"], 0, MAX_INT, "icons.count")))
    counts = _check_pairs(entry["counts"], MAX_COUNTS, 0, 2**62, "counts")
    return ImportDraft(
        layout=_check_word(entry["layout"], "layout"), layout_origin=_check_choice(entry["layout_origin"], ("read", "pinned"), "layout_origin"),
        sources=sources, meta=meta, report=tuple(report), images=tuple(images), icons=tuple(icons), counts=counts,
    )


# --- 보기용 사본 — 크기 하나와 덩이 하나 ---


def get_max_view_bytes(limits: WordLimits) -> int:
    """사본의 크기 한도 — 그림은 올린 그대로이고 글이 책갈피만큼 부는 것뿐이라, 올린 파일의 두 배를 넘으면 꼴이 틀린 것이다."""
    return 2 * limits.max_file_bytes


def encode_view(data: bytes) -> bytes:
    return json.dumps({"size": len(data)}).encode("ascii")


def read_view_size(document: dict[str, object]) -> int:
    return _check_int(_check_object(document, ("size",), "view")["size"], 1, MAX_INT, "view.size")
