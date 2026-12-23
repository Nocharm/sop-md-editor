"""출력물 표본(print_sample.json) — 합성 SOP의 보기용 사본과 그 출력물 PDF 한 쌍. 화면이 둘의 글을 맞춰 문단마다 종이의 자리를 찾는지 frontend 시험이 진짜 pdf.js로 본다
(src/lib/print-sample.test.ts). 표본이나 사본의 꼴을 바꾸면 다시 뽑는다(backend/에서): .venv/bin/python -m tests.imports.print_sample"""

import base64
import json
import pathlib
import zipfile
from io import BytesIO

from app.word.view_copy import build_view_copy
from scripts.make_import_samples import build_sop, build_sop_print

SAMPLE_PATH = pathlib.Path(__file__).with_suffix(".json")
REGENERATE = "if the change is meant, run .venv/bin/python -m tests.imports.print_sample in backend/ and check the frontend test that reads the same file"


def build_sample() -> dict[str, str]:
    sop = build_sop()
    return {name: base64.b64encode(data).decode("ascii") for name, data in {"view": build_view_copy(sop), "pdf": build_sop_print(sop)}.items()}


def unpack_sample(sample: dict[str, str]) -> tuple[dict[str, bytes], bytes]:
    """견줄 꼴 — docx는 압축한 바이트가 zlib 판마다 달라 푼 내용으로 견준다. PDF는 Typst가 스스로 압축해 판이 같으면 같다."""
    with zipfile.ZipFile(BytesIO(base64.b64decode(sample["view"]))) as archive:
        return {name: archive.read(name) for name in archive.namelist()}, base64.b64decode(sample["pdf"])


def main() -> None:
    SAMPLE_PATH.write_text(json.dumps(build_sample(), indent=0) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
