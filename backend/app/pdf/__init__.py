"""PDF 뽑기 — 같은 문서 나무(D6)를 Typst가 그린다. 글꼴 · 인쇄 꼴 · 덮는 글자 표의 자리."""

from pathlib import Path

PDF_DIR = Path(__file__).resolve().parent
FONT_DIR = PDF_DIR / "fonts"  # 저장소 글꼴만 쓴다(시스템 글꼴 안 씀) — 서버 빌드 때 받지 않는다
STYLE_DIR = PDF_DIR / "styles"  # 문서 종류마다 인쇄 꼴 <kind 소문자>.typ + 공용 lib.typ
FONT_COVERAGE_PATH = PDF_DIR / "font_coverage.json"  # FONT_DIR 글꼴이 덮는 글자 — 글꼴을 바꾸면 scripts.build_font_coverage로 다시 뽑는다
