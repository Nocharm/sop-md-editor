"""sniff_image — what counts as a PNG, JPEG or safe SVG."""

from app.media.images import ASSET_TYPES, ICON_TYPES, sniff_image
from tests.images import make_png


def test_sniff_image() -> None:
    assert sniff_image(make_png()) == "image/png"
    assert sniff_image(b"<svg xmlns='http://www.w3.org/2000/svg'/>") == "image/svg+xml"
    assert sniff_image(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff_image(b"hello") is None
    assert sniff_image(b"<!DOCTYPE svg [<!ENTITY x 'y'>]><svg/>") is None


def test_sniff_image_rejects_entities_and_binary_text() -> None:
    assert sniff_image(b"<svg><!ENTITY x 'y'></svg>") is None
    assert sniff_image(b"\xff\xfe<svg/>") is None  # UTF-8로 읽히지 않는 글
    assert sniff_image(b"") is None


def test_sniff_image_looks_only_at_the_first_1024_chars_for_svg() -> None:
    assert sniff_image(b" " * 1100 + b"<svg/>") is None


def test_type_sets() -> None:
    assert "image/jpeg" in ASSET_TYPES and "image/jpeg" not in ICON_TYPES
