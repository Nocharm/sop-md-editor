"""보기용 사본의 수식 — 그리개(docx-preview)가 그리는 요소만으로 새로 짓고, 그릴 수 없는 것이 섞였으면 글로 적는다(5단계 W7).

그리개는 괄호의 가름 글자와 글자 위의 표시를 말없이 빠뜨리고((1,5)가 (15)로, x̄가 x로), 있어야 할 자식이 없으면 문서 전체를 그리다 멈춘다. 그래서 짝은 늘 채워 적고,
빠뜨리는 것은 글자로 옮긴다 — 가름 글자는 사이의 글로, 위아래의 줄과 표시는 결합 문자로.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.numbering import Style, list_format_layers
from app.word.reader import RunFormat, read_format
from app.word.view_format import write_script

# 이름 → 안에 하나씩만 있는 것(그리개가 바라는 차례) — 빠졌으면 빈 것으로 채운다. 더 있거나 모르는 것이 있으면 그리개가 말없이 버리므로 글로 적는다
_FIXED: Mapping[str, tuple[str, ...]] = {
    "f": ("num", "den"), "func": ("fName", "e"), "rad": ("deg", "e"), "sSup": ("e", "sup"), "sSub": ("e", "sub"), "sSubSup": ("e", "sub", "sup"), "sPre": ("sub", "sup", "e"),
    "nary": ("sub", "sup", "e"), "limLow": ("e", "lim"), "groupChr": ("e",), "box": ("e",),
}
_LISTS: Mapping[str, str] = {"eqArr": "e", "m": "mr", "mr": "e", "d": "e"}  # 이름 → 안에 여럿 있는 것
_HOLDERS = frozenset({"oMath", "oMathPara", "num", "den", "deg", "e", "sup", "sub", "lim", "fName"})  # 무엇이든 담는 것
_STACKED = frozenset({"f", "rad", "nary", "m", "eqArr", "limLow", "groupChr"})  # 여러 층인 것 — 그 위의 줄은 글자마다 그어서는 뜻이 달라진다
_OVERLINE, _UNDERLINE, _CROSSED = chr(0x305), chr(0x332), chr(0x338)  # 글자마다 붙이면 이어진 한 줄로 보인다. 마지막은 글자를 가로지르는 사선 — 지운 항
_STRIKES = ("strikeH", "strikeV", "strikeBLTR", "strikeTLBR")  # m:borderBox가 안의 글에 긋는 줄
_DEFAULT_ACCENT = chr(0x302)  # m:acc가 표시를 적지 않으면 ^다
_ACCENTS: Mapping[str, str] = {  # 결합 문자가 아닌 것으로 적은 표시
    **dict.fromkeys((chr(0x304), "¯", "ˉ", "‾"), _OVERLINE), "^": chr(0x302), "ˆ": chr(0x302), "~": chr(0x303), "˜": chr(0x303), "˙": chr(0x307), "¨": chr(0x308), "ˇ": chr(0x30C), "→": chr(0x20D7),
}
_SIGN_RE = re.compile(r"\S{0,2}")  # 괄호 · 큰 연산자의 글자 하나(결합 글자까지)
_INTEGRAL, _BRACE = "∫", "⏟"  # m:nary · m:groupChr가 글자를 적지 않았을 때


def _make(name: str, attributes: Mapping[str, str] | None = None, children: Iterable[Element] = ()) -> Element:
    element = Element(f"{{{x.M_NS}}}{name}", {f"{{{x.M_NS}}}{key}": value for key, value in (attributes or {}).items()})
    element.extend(children)
    return element


def _read_name(element: Element) -> str:
    """수식 이름공간의 이름 — 다른 이름공간이면 ""."""
    space, _, name = element.tag.rpartition("}")
    return name if space == f"{{{x.M_NS}" else ""


def _read_setting(element: Element, name: str, default: str) -> str:
    """설정(m:<이름>Pr 안) 하나의 값 — 요소가 없으면 default. 값을 적지 않은 것은 ""다(괄호를 그리지 않는다)."""
    found = element.find(f"{{{x.M_NS}}}{_read_name(element)}Pr/{{{x.M_NS}}}{name}")
    return found.get(f"{{{x.M_NS}}}val", "") if found is not None else default


def _read_sign(element: Element, name: str, default: str) -> str:
    value = _read_setting(element, name, default)
    return value if _SIGN_RE.fullmatch(value) else default


def _is_on(element: Element, name: str, default: str) -> bool:
    return _read_setting(element, name, default) in ("", "1", "on", "true")


def _read_mark(element: Element) -> str:
    """m:acc · m:bar · m:borderBox가 글자에 붙이는 결합 문자 — 줄 없이 테두리만 두른 것이면 ""."""
    name = _read_name(element)
    if name == "bar":
        return _OVERLINE if _read_setting(element, "pos", "bot") == "top" else _UNDERLINE
    if name == "borderBox":
        return _CROSSED if any(_is_on(element, strike, "0") for strike in _STRIKES) else ""
    sign = _read_sign(element, "chr", _DEFAULT_ACCENT)
    return _ACCENTS.get(sign, sign)


def _mark_text(text: str, mark: str) -> str:
    """글에 줄이나 표시를 — 줄은 글자마다, 표시는 글자 하나에. 글자가 여럿이면 어디까지인지 괄호로 묶는다."""
    if not mark:
        return text
    if mark in (_OVERLINE, _UNDERLINE, _CROSSED):
        return "".join(char if char.isspace() or unicodedata.combining(char) else char + mark for char in text)
    if not unicodedata.combining(mark[0]):
        return f"{mark}({text})"
    return text + mark if len(text) == 1 else f"({text}){mark}"


def write_math(element: Element, styles: Mapping[str, Style], fmt: RunFormat, *, as_text: bool) -> Element:
    """수식 하나(m:oMath · m:oMathPara) → 새로 지은 수식이나 글 run. fmt는 문단의 바탕 서식, as_text면 늘 글로."""
    return _MathWriter(styles, fmt).write(element, as_text=as_text)


class _MathWriter:
    def __init__(self, styles: Mapping[str, Style], fmt: RunFormat) -> None:
        self._styles = dict(styles)
        self._base = vars(fmt)

    def write(self, element: Element, *, as_text: bool) -> Element:
        rebuilt = None if as_text else self._rebuild(element)
        if rebuilt is not None:
            return rebuilt
        terms = [self._read_format(term) for term in element.iter(x.M_R_TAG) if self._read_term(term)]
        text = Element(x.W_T, {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        text.text = self._read_text(element)
        run = Element(x.W_R)
        run.extend([*self._write_strike(is_struck=bool(terms) and all(fmt.is_struck for fmt in terms)), text])
        return run

    def _write_strike(self, *, is_struck: bool) -> list[Element]:
        rpr = Element(x.W_RPR)
        rpr.extend(write_script("", is_struck=is_struck))
        return [rpr] if len(rpr) else []

    # --- 짓기 ---

    def _rebuild(self, element: Element) -> Element | None:
        """아는 요소만으로 새로 — 글과 아는 설정만 옮기고, 그릴 수 없는 것이 섞였으면 None."""
        name = _read_name(element)
        if name == "r":
            return self._make_term(self._read_term(element), is_struck=self._read_format(element).is_struck)
        if name in ("acc", "bar", "borderBox"):
            return self._rebuild_marked(element)
        if name == "phant":  # 자리만 차지하는 글 — 보이지 않게 적었으면 Word에도 없다
            return self._rebuild_box(element) if _is_on(element, "show", "1") else _make("box", children=[_make("e")])
        parts = self._rebuild_parts(element)
        if parts is None:
            return None
        if name in _HOLDERS:
            return _make(name, children=[part for _, part in parts])
        if name in _LISTS:
            return self._make_list(element, name, parts)
        return self._make_fixed(element, name, parts)

    def _rebuild_parts(self, element: Element) -> list[tuple[str, Element]] | None:
        parts: list[tuple[str, Element]] = []
        for child in element:
            name = _read_name(child)
            if name.endswith("Pr") or not name and all(next(child.iter(tag), None) is None for tag in (x.M_T, x.W_T)):
                continue  # 그리개가 보지 않는 설정과, 수식 사이에 낀 글 없는 표지(책갈피 …)
            part = self._rebuild(child)
            if part is None:
                return None
            parts.append((name, part))
        return parts

    def _make_list(self, element: Element, name: str, parts: list[tuple[str, Element]]) -> Element | None:
        if any(part_name != _LISTS[name] for part_name, _ in parts):
            return None
        items = [part for _, part in parts]
        if name != "d":
            return _make(name, children=items)
        separator = _read_sign(element, "sepChr", "|")
        content: list[Element] = []
        for item in items:
            content.extend([*([self._make_term(separator)] if content and separator else []), item])
        signs = [_make(key, {"val": _read_sign(element, key, default)}) for key, default in (("begChr", "("), ("endChr", ")"))]
        return _make(name, children=[_make("dPr", children=signs), *content])

    def _make_fixed(self, element: Element, name: str, parts: list[tuple[str, Element]]) -> Element | None:
        wanted, found = _FIXED.get(name), dict(parts)
        if wanted is None or len(found) != len(parts) or not found.keys() <= set(wanted):
            return None
        ordered = [found[part] if part in found else _make(part) for part in wanted]
        if name == "sSubSup":  # 그리개가 모르는 이름 — 아래 첨자를 단 것에 위 첨자를 단다
            base, sub, sup = ordered
            return _make("sSup", children=[_make("e", children=[_make("sSub", children=[base, sub])]), sup])
        if name == "f" and _read_setting(element, "type", "bar") == "noBar":  # 줄 없이 쌓은 것은 분수가 아니다 — 두 줄짜리 행렬로
            return _make("m", children=[_make("mr", children=[_make("e", children=list(part))]) for part in ordered])
        settings: dict[str, str] = {}
        if name == "nary":
            settings["chr"] = _read_sign(element, "chr", _INTEGRAL)
        elif name == "groupChr":  # 그리개는 표시의 자리(pos)를 vertJc로 읽는다
            settings = {"chr": _read_sign(element, "chr", _BRACE), "vertJc": "bot" if _read_setting(element, "pos", "bot") == "top" else "top"}
        elif name == "rad" and (_is_on(element, "degHide", "0") or not len(ordered[0])):
            settings["degHide"] = "1"
        props = [_make(f"{name}Pr", children=[_make(key, {"val": value}) for key, value in settings.items()])] if settings else []
        return _make(name, children=[*props, *ordered])

    def _rebuild_box(self, element: Element) -> Element | None:
        parts = self._rebuild_parts(element)
        return None if parts is None or [name for name, _ in parts] != ["e"] else _make("box", children=[parts[0][1]])

    def _rebuild_marked(self, element: Element) -> Element | None:
        """글자 위의 표시(x̄ · ŷ) · 위아래의 줄 · 지운 줄 — 그리개는 표시를 모르고 줄은 CSS로만 긋는다. 글자에 붙은 결합 문자는 어디서나 같이 보인다."""
        boxed, mark = self._rebuild_box(element), _read_mark(element)
        if boxed is None or not mark:
            return boxed
        texts = list(boxed.iter(x.M_T))
        is_line = mark in (_OVERLINE, _UNDERLINE, _CROSSED)
        if any(_read_name(part) in _STACKED for part in boxed.iter()) or not is_line and len("".join(text.text or "" for text in texts)) != 1:
            return None
        for text in texts:
            text.text = _mark_text(text.text or "", mark)
        return boxed

    def _make_term(self, text: str, *, is_struck: bool = False) -> Element:
        content = _make("t")
        content.text = text
        return _make("r", children=[*self._write_strike(is_struck=is_struck), content])

    # --- 글로 적기 ---

    def _read_format(self, term: Element) -> RunFormat:
        return read_format(list_format_layers(term.find(x.W_RPR), self._styles), self._base)

    def _read_term(self, term: Element) -> str:
        """글자 run의 글 — 숨긴 것은 "". 안에는 그림 · 개체도 들어갈 수 있다(w:pict …), 글만 본다."""
        return "" if self._read_format(term).hidden else "".join(text.text or "" for text in term.iter() if text.tag in (x.M_T, x.W_T))

    def _read_text(self, element: Element) -> str:
        """수식의 글 — 글자만 이으면 1/2이 12로, 10의 -3승이 10-3으로 읽히니 사이의 뜻을 적는다."""
        name = _read_name(element)
        if name == "r" or element.tag == x.W_R:
            return self._read_term(element)
        parts = [(_read_name(child), self._read_text(child)) for child in element if not _read_name(child).endswith("Pr")]
        texts = [text for _, text in parts]
        whole = "".join(texts)

        def pick(part: str, mark: str = "") -> str:
            text = "".join(text for part_name, text in parts if part_name == part)
            return f"{mark}({text})" if text and mark else text

        if name in ("acc", "bar", "borderBox"):
            return _mark_text(whole, _read_mark(element)) if whole else ""
        if name == "phant":
            return whole if _is_on(element, "show", "1") else ""
        if name == "d":
            return f"{_read_sign(element, 'begChr', '(')}{_read_sign(element, 'sepChr', '|').join(texts)}{_read_sign(element, 'endChr', ')')}"
        if name == "f":
            return f"({pick('num')} | {pick('den')})" if _read_setting(element, "type", "bar") == "noBar" else f"({pick('num')})/({pick('den')})"
        if name == "rad":
            degree = "" if _is_on(element, "degHide", "0") else pick("deg")
            return f"{f'[{degree}]' if degree else ''}√({pick('e')})"
        if name == "nary":
            return f"{_read_sign(element, 'chr', _INTEGRAL)}{pick('sub', '_')}{pick('sup', '^')}{pick('e')}"
        if name in ("sSup", "sSub", "sSubSup", "limLow", "limUpp"):
            return f"{pick('e')}{pick('sub', '_')}{pick('sup', '^')}{pick('lim', '_' if name == 'limLow' else '^')}"
        if name == "sPre":
            return f"{pick('sub', '_')}{pick('sup', '^')}{pick('e')}"
        if name in ("m", "eqArr", "mr"):
            return f"[{'; '.join(texts)}]" if name == "m" else (", " if name == "mr" else "; ").join(texts)
        return f"{pick('fName')} {pick('e')}" if name == "func" else whole
