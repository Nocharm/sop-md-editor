"""PDF 조판 — 문서 나무(D6)를 JSON 자료로 써 두고 종류별 인쇄 꼴(styles/<kind 소문자>.typ)이 그것을 읽어 그린다.

한 파일에 세트(한 언어의 문서 나무)를 받은 차례로 — 두 언어면 영어 세트 → 한국어 세트(U13 · D28), Typst 한 번에.
글을 Typst 문법으로 바꿔 쓰지 않으니 # $ @ * _ < 같은 글자가 명령으로 읽히지 않는다. Typst는 자식 프로세스에서 돈다(typst_process). 동기 함수 — 부르는 쪽이 스레드에서 돌린다.
"""

import asyncio
import json
import shutil
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from app.child_process import open_work_folder
from app.dialect import DocTree
from app.dialect.link_labels import iter_links
from app.pdf import STYLE_DIR
from app.pdf.typst_process import TYPST_TIMEOUT_SECONDS, compile_pdf, run_typst

LIB_STYLE = "lib.typ"  # 모든 인쇄 꼴이 들이는 나무 그리개
FILES_DIR = "files"  # 임시 폴더 안 그림 자리 — doc.json의 files 값의 path가 이 아래 상대 경로
FILE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/svg+xml": "svg"}  # 그림 종류(sniff_image) → Typst가 읽는 확장자
PDF_MAX_CONCURRENCY = 2  # 동시에 도는 Typst 수(조판 + 올린 그림 검사) — 단일 워커 CPU · 메모리, 넘으면 차례를 기다린다. 늘리면 긴 문서 여럿이 다른 요청을 늦추고 풀어 놓는 그림 메모리가 는다
typst_slots = asyncio.Semaphore(PDF_MAX_CONCURRENCY)
_IMAGE_CHECK = '#set page(width: auto, height: auto, margin: 0pt)\n#image("{name}", width: 1cm)\n'  # 그림 하나만 그리는 쪽


def get_print_form_path(kind: str) -> Path:
    return STYLE_DIR / f"{kind.lower()}.typ"


def has_print_form(kind: str) -> bool:
    path = get_print_form_path(kind)
    return path.name != LIB_STYLE and path.is_file()  # 관리자가 LIB 종류를 더해도 나무 그리개를 인쇄 꼴로 읽지 않게


def find_unprintable_images(images: Sequence[tuple[str, bytes]], *, timeout_s: float = TYPST_TIMEOUT_SECONDS) -> list[str | None]:
    """그림(종류, 바이트)마다 Typst가 그리지 못하면 까닭 이름, 그리면 None — 자식 하나가 차례로 그린다. 머리만 그림이고 몸이 깨진 파일(닫히지 않은 SVG 태그 · 잘린 PNG)을
    올릴 때 걸러 — 받아 두면 그 그림을 쓰는 문서의 PDF가 통째로 실패한다. 그림을 다 풀어 보니 화소 한도와 한 번에 볼 양은 부르는 쪽(media.images)이 먼저 본다.
    동기 함수 — 부르는 쪽이 typst_slots 안에서 스레드로 돌린다."""
    with open_work_folder("sop-image-") as folder:
        root = Path(folder)
        names = []
        for number, (media_type, data) in enumerate(images):
            picture = f"image-{number}.{FILE_EXTENSIONS[media_type]}"
            (root / picture).write_bytes(data)
            names.append(f"check-{number}.typ")
            (root / names[-1]).write_text(_IMAGE_CHECK.format(name=picture), encoding="utf-8")
        return run_typst(root, names, keep_output=False, timeout_s=timeout_s)


def find_link_targets(tree: DocTree) -> dict[str, int]:
    """문서 안 링크가 가리키는 블록 표지 → 그 블록의 줄 — 인쇄 꼴은 이 블록에만 이름을 달고, 여기 있는 곳으로만 잇는다. 같은 표지가 둘이면 처음 것."""
    wanted = {link["ref"] for link in iter_links(tree["blocks"])}
    targets: dict[str, int] = {}
    for block in _iter_marked_blocks(tree["blocks"]) if wanted else ():
        if block["id"] in wanted:
            targets.setdefault(block["id"], block["line"])
    return targets


def _iter_marked_blocks(blocks: Sequence[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for block in blocks:
        if block.get("id") is not None:
            yield block
        for inner in (block.get("blocks", ()), *(item["blocks"] for item in block.get("items", ()))):
            yield from _iter_marked_blocks(inner)


def build_pdf(
    trees: Sequence[DocTree], *, kind: str, draft: bool, files: Mapping[str, tuple[str, bytes]], widths: Mapping[str, float] = MappingProxyType({})
) -> bytes:
    """trees는 세트 차례 그대로 찍는다(차례는 부르는 쪽 — service.PRINT_ORDER). 세트마다 새 쪽 · 그 세트 머리의 머리말 · 쪽 번호 1부터.
    files 열쇠는 "asset:<id>" · "icon:<원문 키>" → (확장자, 바이트), 모든 세트가 함께 쓴다. id · 키는 방언이 좁힌 글자(소문자 · 숫자 · -)라 파일 이름에 그대로 쓴다.
    widths는 같은 열쇠 → 찍을 폭(mm) — 없는 그림은 칸 폭의 80%."""
    main = get_print_form_path(kind)
    with open_work_folder("sop-pdf-") as folder:
        root = Path(folder)
        shutil.copyfile(STYLE_DIR / LIB_STYLE, root / LIB_STYLE)
        shutil.copyfile(main, root / main.name)
        (root / FILES_DIR).mkdir()
        pictures: dict[str, dict[str, str | float | None]] = {}
        for key, (extension, data) in files.items():
            prefix, name = key.split(":", 1)
            relative = f"{FILES_DIR}/{'icon-' if prefix == 'icon' else ''}{name}.{extension}"
            (root / relative).write_bytes(data)
            pictures[key] = {"path": relative, "width": widths.get(key)}
        doc = {"sets": [{"tree": tree, "targets": find_link_targets(tree)} for tree in trees], "draft": draft, "files": pictures}
        (root / "doc.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return compile_pdf(root, main.name)
