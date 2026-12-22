"""Front matter value setter tests — replace a key, add a missing one, create a header, leave unreadable headers alone."""

from app.dialect import read_front_matter, set_front_matter_value


def test_set_front_matter_value() -> None:
    src = '---\ndoc_no: "SOP-1"\nlang: ko\nrev: "4"\n---\n\n# 1 목적 {#b-aaaa}\n'
    assert set_front_matter_value(src, "lang", "en") == src.replace("lang: ko", "lang: en")
    no_lang = '---\ndoc_no: "SOP-1"\n---\n\n# 1 x {#b-aaaa}\n'
    out = set_front_matter_value(no_lang, "lang", "en")
    assert read_front_matter(out.split("---\n")[1])[0] == {"doc_no": "SOP-1", "lang": "en"}
    assert out.endswith("\n# 1 x {#b-aaaa}\n")
    assert set_front_matter_value("# 1 x {#b-aaaa}\n", "lang", "en") == "---\nlang: en\n---\n\n# 1 x {#b-aaaa}\n"
    broken = "---\nlang: [ko\n---\n\n# 1 x\n"
    assert set_front_matter_value(broken, "lang", "en") == broken  # 못 읽는 머리는 손대지 않는다 — 템플릿 검사가 알린다
