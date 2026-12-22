"""sniff_image — what counts as a PNG, JPEG or safe SVG (no script, no event attributes, no links outside the file)."""

import base64
import struct

import pytest
from fastapi import HTTPException

from app.media.images import ASSET_TYPES, ICON_TYPES, MAX_IMAGE_PIXELS, find_image_size_problem, sniff_image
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


SVG_OPEN = "<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' viewBox='0 0 24 24'>"
UNSAFE_SVGS = {
    "script": SVG_OPEN + "<script>alert(1)</script></svg>",
    "script upper case": SVG_OPEN + "<SCRIPT>alert(1)</SCRIPT></svg>",
    "script with a prefix": SVG_OPEN + "<h:script xmlns:h='http://www.w3.org/1999/xhtml'>alert(1)</h:script></svg>",
    "foreignObject": SVG_OPEN + "<foreignObject width='9' height='9'><div xmlns='http://www.w3.org/1999/xhtml'>x</div></foreignObject></svg>",
    "foreignobject lower case": SVG_OPEN + "<foreignobject/></svg>",
    "onload": "<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>",
    "onClick with spaces": SVG_OPEN + "<rect\n  onClick = \"alert(1)\" width='1'/></svg>",
    "javascript href": SVG_OPEN + "<a href='javascript:alert(1)'><text>x</text></a></svg>",
    "javascript mixed case": SVG_OPEN + "<a xlink:href='JaVaScRiPt:alert(1)'><text>x</text></a></svg>",
    "javascript after spaces": SVG_OPEN + "<a href='  javascript:alert(1)'><text>x</text></a></svg>",
    "javascript split by a tab entity": SVG_OPEN + "<a href='java&#x09;script:alert(1)'><text>x</text></a></svg>",
    "javascript with a decimal entity": SVG_OPEN + "<a href='jav&#97;script:alert(1)'><text>x</text></a></svg>",
    "javascript with a zero-padded entity": SVG_OPEN + "<a href='&#" + "0" * 5000 + "106;avascript:alert(1)'><text>x</text></a></svg>",
    "javascript set by animation": SVG_OPEN + "<a><set attributeName='href' to='javascript:alert(1)'/><text>x</text></a></svg>",
    "outside image": SVG_OPEN + "<image href='https://example.com/x.png' width='1' height='1'/></svg>",
    "outside use": SVG_OPEN + "<use xlink:href='http://example.com/sprite.svg#a'/></svg>",
    "protocol-relative link": SVG_OPEN + "<a href='//example.com/'><text>x</text></a></svg>",
    "relative file": SVG_OPEN + "<image href='other.png' width='1' height='1'/></svg>",
    "data that is not an image": SVG_OPEN + "<a href='data:text/html;base64,PGI+eDwvYj4='><text>x</text></a></svg>",
    "stylesheet instruction": "<?xml-stylesheet type='text/xsl' href='https://example.com/x.xsl'?>" + SVG_OPEN + "</svg>",
}


@pytest.mark.parametrize("svg", UNSAFE_SVGS.values(), ids=UNSAFE_SVGS.keys())
def test_sniff_image_refuses_svg_that_can_run_script_or_load_outside_files(svg: str) -> None:
    with pytest.raises(HTTPException) as refused:
        sniff_image(svg.encode())

    assert refused.value.status_code == 422
    assert refused.value.detail == {"code": "image_invalid", "reason": "svg_unsafe"}


def test_sniff_image_reads_a_char_reference_with_thousands_of_digits_as_one_unknown_char() -> None:
    # Python int()는 4,300자리가 넘는 숫자 글을 거절한다(ValueError → 500) — 범위 밖 글자와 같이 빈 자리 하나로 본다
    svg = SVG_OPEN + "<text>&#" + "9" * 5000 + ";&#x" + "f" * 5000 + ";</text></svg>"

    assert sniff_image(svg.encode()) == "image/svg+xml"


def test_sniff_image_keeps_a_plain_svg_with_same_document_and_image_data_references() -> None:
    svg = (
        "<?xml version='1.0' encoding='UTF-8'?>\n" + SVG_OPEN + "\n"
        "<defs><linearGradient id='g'><stop offset='0' stop-color='#fff'/></linearGradient>"
        "<path id='p' d='M0 0h24v24H0z' stroke-linejoin='round'/></defs>\n"
        "<use href='#p' fill='url(#g)'/><use xlink:href='#p'/>\n"
        "<image href='data:image/png;base64,iVBORw0KGgo=' width='1' height='1'/>\n"
        "<text font-family='sans-serif' text-anchor='middle'>Wear gloves</text>\n"
        "</svg>"
    )

    assert sniff_image(svg.encode()) == "image/svg+xml"


def declare_png(width: int, height: int) -> bytes:
    """IHDR에 크기만 적은 PNG — 풀면 width×height 화소지만 파일은 작다(압축 폭탄의 머리)."""
    png = bytearray(make_png())
    png[16:24] = struct.pack(">II", width, height)
    return bytes(png)


def declare_jpeg(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width) + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + b"\xff" + app0 + sof + b"\xff\xd9"  # 채움 바이트(\xff) 하나를 끼워 둔다


def svg_with(href: str) -> bytes:
    return (SVG_OPEN + f"<image width='9' height='9' href='{href}'/></svg>").encode()


def as_data(kind: str, data: bytes) -> str:
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"


def test_image_size_limit_reads_the_size_from_the_png_and_jpeg_header() -> None:
    side = int(MAX_IMAGE_PIXELS**0.5) + 1

    assert find_image_size_problem("image/png", declare_png(side, side)) == "too_many_pixels"
    assert find_image_size_problem("image/jpeg", declare_jpeg(side, side)) == "too_many_pixels"
    assert find_image_size_problem("image/png", declare_png(6000, 4000)) is None  # 24 MP 사진
    assert find_image_size_problem("image/jpeg", declare_jpeg(6000, 4000)) is None
    assert find_image_size_problem("image/png", b"\x89PNG\r\n\x1a\n") is None  # 크기를 못 읽으면 Typst가 판정한다


def test_image_size_limit_looks_inside_an_svg_even_through_char_references_and_nesting() -> None:
    big = declare_png(20000, 20000)
    nested = (SVG_OPEN + f"<image width='9' height='9' href='{as_data('png', big)}'/></svg>").encode()

    assert find_image_size_problem("image/svg+xml", svg_with(as_data("png", big))) == "too_many_pixels"
    assert find_image_size_problem("image/svg+xml", svg_with(as_data("jpeg", declare_jpeg(20000, 20000)))) == "too_many_pixels"
    assert find_image_size_problem("image/svg+xml", svg_with(as_data("png", big).replace(":", "&#x3a;", 1))) == "too_many_pixels"
    assert find_image_size_problem("image/svg+xml", svg_with(as_data("svg+xml", nested))) == "too_many_pixels"
    assert find_image_size_problem("image/svg+xml", svg_with(as_data("png", make_png()))) is None
    assert find_image_size_problem("image/svg+xml", svg_with("#p")) is None


def test_image_size_limit_refuses_other_pictures_inside_an_svg() -> None:
    gif = b"GIF89a" + struct.pack("<HH", 20000, 20000) + b"\x80\x00\x00"

    assert find_image_size_problem("image/svg+xml", svg_with(as_data("gif", gif))) == "svg_inner_image"
    assert find_image_size_problem("image/svg+xml", svg_with(as_data("webp", b"RIFF\x00\x00\x00\x00WEBP"))) == "svg_inner_image"
