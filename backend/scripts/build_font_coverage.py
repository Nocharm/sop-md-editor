"""덮는 글자 표 만들기 — app/pdf/fonts의 모든 *.ttf · *.otf cmap 합집합을 맞붙은 [시작, 끝] 구간으로 app/pdf/font_coverage.json에.

글꼴을 바꾸면 backend/에서 `.venv/bin/python -m scripts.build_font_coverage` — fontTools는 dev 의존성이라 서버는 표만 읽는다.
"""

import json
from pathlib import Path

from fontTools.ttLib import TTFont

from app.pdf import FONT_COVERAGE_PATH, FONT_DIR


def compute_font_coverage(font_dir: Path) -> list[list[int]]:
    codes: set[int] = set()
    for path in sorted(font_dir.glob("*.[ot]tf")):  # TrueType(Nanum · Noto)과 CFF OpenType(Pretendard) 둘 다
        with TTFont(path, lazy=True) as font:
            # .notdef에 이어진 글자는 글꼴에 모양이 없다 — 덮었다고 치지 않는다
            codes.update(code for code, glyph in font.getBestCmap().items() if glyph != ".notdef")
    ranges: list[list[int]] = []
    for code in sorted(codes):
        if ranges and ranges[-1][1] + 1 == code:
            ranges[-1][1] = code
        else:
            ranges.append([code, code])
    return ranges


def format_font_coverage(ranges: list[list[int]]) -> str:
    """구간마다 한 줄 — 글꼴을 바꿨을 때 diff가 바뀐 구간만 보이게."""
    return "[\n" + ",\n".join(json.dumps(pair) for pair in ranges) + "\n]\n"


def main() -> None:
    ranges = compute_font_coverage(FONT_DIR)
    FONT_COVERAGE_PATH.write_text(format_font_coverage(ranges), encoding="utf-8")
    print(f"{len(ranges)} ranges, {sum(end - start + 1 for start, end in ranges)} code points -> {FONT_COVERAGE_PATH}")


if __name__ == "__main__":
    main()
