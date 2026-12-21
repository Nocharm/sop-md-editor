"""PDF 조판 — 문서 나무(D6)를 JSON 자료로 써 두고 종류별 인쇄 꼴(styles/<kind 소문자>.typ)이 그것을 읽어 그린다.

글을 Typst 문법으로 바꿔 쓰지 않으니 # $ @ * _ < 같은 글자가 명령으로 읽히지 않는다. 동기 함수 — 부르는 쪽이 스레드에서 돌린다.
"""

import json
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

import typst

from app.dialect import DocTree
from app.pdf import FONT_DIR, STYLE_DIR

LIB_STYLE = "lib.typ"  # 모든 인쇄 꼴이 들이는 나무 그리개
FILES_DIR = "files"  # 임시 폴더 안 그림 자리 — doc.json의 files 값이 이 아래 상대 경로


def get_print_form_path(kind: str) -> Path:
    return STYLE_DIR / f"{kind.lower()}.typ"


def has_print_form(kind: str) -> bool:
    path = get_print_form_path(kind)
    return path.name != LIB_STYLE and path.is_file()  # 관리자가 LIB 종류를 더해도 나무 그리개를 인쇄 꼴로 읽지 않게


def build_pdf(tree: DocTree, *, kind: str, draft: bool, files: Mapping[str, tuple[str, bytes]]) -> bytes:
    """files 열쇠는 "asset:<id>" · "icon:<원문 키>" → (확장자, 바이트). id · 키는 방언이 좁힌 글자(소문자 · 숫자 · -)라 파일 이름에 그대로 쓴다."""
    main = get_print_form_path(kind)
    with tempfile.TemporaryDirectory(prefix="sop-pdf-") as folder:
        root = Path(folder)
        shutil.copyfile(STYLE_DIR / LIB_STYLE, root / LIB_STYLE)
        shutil.copyfile(main, root / main.name)
        (root / FILES_DIR).mkdir()
        paths: dict[str, str] = {}
        for key, (extension, data) in files.items():
            prefix, name = key.split(":", 1)
            relative = f"{FILES_DIR}/{'icon-' if prefix == 'icon' else ''}{name}.{extension}"
            (root / relative).write_bytes(data)
            paths[key] = relative
        doc = {"tree": tree, "draft": draft, "files": paths}
        (root / "doc.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        # 시스템 글꼴을 보지 않아 서버 · 맥이 같은 글꼴로 찍는다(Typst에 든 DejaVu Sans Mono는 남는다 — 코드 글꼴)
        return typst.compile(str(root / main.name), root=str(root), font_paths=[str(FONT_DIR)], ignore_system_fonts=True)
