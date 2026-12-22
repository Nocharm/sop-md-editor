"""sniff_image — what counts as a PNG, JPEG or safe SVG (no script, no event attributes, no links outside the file)."""

import pytest
from fastapi import HTTPException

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
