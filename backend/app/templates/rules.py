"""템플릿 규칙 — 규칙 JSON 읽기 · 장 / 머리 칸 / 번호 판정 · 새 문서 뼈대."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, get_args

from app.dialect import Issue, ParsedDocument, RuleSeverity, TextEdit
from app.dialect.numbers import StepNumbers
from app.templates.numbering import check_numbering, split_typed_number

LANGS = ("en", "ko")
MAX_SKELETON_CHARS = 100_000  # 새 문서가 시작하는 글 — 장 이름과 몇 문단이면 되고, 미리보기가 칠 때마다 이만큼을 읽는다
MAX_GUIDE_CHARS = 200  # 장 안내 글 — 빈 장에 흐리게 보이는 한두 문장
DEFAULT_GUIDE = {"en": "Write here.", "ko": "여기에 작성하세요."}  # 안내를 정하지 않은 장
_SKELETON_FIELD_RE = re.compile(r"\{(title|dept|kind|lang)\}")
_HANGUL_RE = re.compile("[가-힣ㄱ-ㅎㅏ-ㅣ]")
_NAME_JOINER_RE = re.compile(r"[()\[\]（）/|·,]+")  # 두 언어의 장 이름을 함께 쓸 때 사이에 끼는 부호 — "목적 (Purpose)" · "Purpose / 목적"


class RuleError(ValueError):
    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


@dataclass(frozen=True)
class SectionRule:
    key: str
    names: Mapping[str, str]
    required: bool
    guide: Mapping[str, str] = field(default_factory=dict)  # 그 장에 무엇을 쓰는지 한두 문장 — 빈 장에만 흐리게 보이고 원문 · PDF에는 없다. 없는 언어는 안내가 없다


@dataclass(frozen=True)
class RuleSet:
    kind: str
    front_matter_required: tuple[str, ...]
    front_matter_severity: RuleSeverity
    sections: tuple[SectionRule, ...]
    sections_severity: RuleSeverity
    numbering_severity: RuleSeverity
    numbering_steps: StepNumbers  # 번호 목록이 조항 번호를 잇는지(S10) — 나무를 만드는 곳마다 이것을 넘긴다


def parse_rules(raw: Mapping[str, Any]) -> RuleSet:
    """규칙 JSON을 읽는다. 틀리면 RuleError(.path)로 어느 칸인지 알린다."""
    if not isinstance(raw, Mapping):
        raise RuleError("rules", "must be an object")
    kind = raw.get("kind")
    if not isinstance(kind, str) or not kind:
        raise RuleError("kind", "must be a non-empty string")
    front_matter = _read_object(raw, "front_matter")
    required = front_matter.get("required")
    if not isinstance(required, list) or not all(isinstance(key, str) and key for key in required):
        raise RuleError("front_matter.required", "must be a list of non-empty strings")
    sections = _read_object(raw, "sections")
    items = sections.get("items")
    if not isinstance(items, list):
        raise RuleError("sections.items", "must be a list")
    rules: list[SectionRule] = []
    keys: set[str] = set()
    for index, item in enumerate(items):
        path = f"sections.items[{index}]"
        if not isinstance(item, Mapping):
            raise RuleError(path, "must be an object")
        key = item.get("key")
        if not isinstance(key, str) or not key or key in keys:
            raise RuleError(f"{path}.key", "must be a unique non-empty string")
        keys.add(key)
        names = item.get("names")
        if not isinstance(names, Mapping) or not all(isinstance(names.get(lang), str) and names[lang].strip() for lang in LANGS):
            raise RuleError(f"{path}.names", "must have a non-empty string for each of en and ko")
        if not isinstance(item.get("required"), bool):
            raise RuleError(f"{path}.required", "must be true or false")
        rules.append(SectionRule(key, {lang: names[lang] for lang in LANGS}, item["required"], _read_guide(item, path)))
    numbering = _read_object(raw, "numbering")
    return RuleSet(
        kind=kind,
        front_matter_required=tuple(required),
        front_matter_severity=_read_severity(front_matter, "front_matter"),
        sections=tuple(rules),
        sections_severity=_read_severity(sections, "sections"),
        numbering_severity=_read_severity(numbering, "numbering"),
        numbering_steps=_read_steps(numbering),
    )


def parse_skeleton(raw: object) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise RuleError("skeleton", "must be an object")
    for lang in LANGS:
        if not isinstance(raw.get(lang), str) or len(raw[lang]) > MAX_SKELETON_CHARS:
            raise RuleError(f"skeleton.{lang}", f"must be a string of up to {MAX_SKELETON_CHARS} characters")
    return {lang: raw[lang] for lang in LANGS}


def parse_rule_set(kind: str, rules: object, skeleton: object) -> tuple[RuleSet, dict[str, str]]:
    """저장하거나 미리 보기 전에 — 주소의 종류와 규칙의 종류가 같아야 한다."""
    parsed = parse_rules(rules)
    if parsed.kind != kind:
        raise RuleError("kind", "must match the kind in the URL")
    return parsed, parse_skeleton(skeleton)


def check_template(parsed: ParsedDocument, rules: RuleSet, *, lang: str, kind: str) -> list[Issue]:
    issues = _check_front_matter(parsed, rules, lang=lang, kind=kind)
    if rules.sections:
        issues.extend(_check_sections(parsed, rules, lang))
    issues.extend(check_numbering(parsed, severity=rules.numbering_severity))
    return sorted(issues, key=lambda issue: issue.line)


def build_skeleton(skeleton: str, *, title: str, lang: str, kind: str, dept: str) -> str:
    """새 문서 뼈대 — 제목 · 부서는 YAML 큰따옴표 글로(따옴표 · 콜론이 머리를 깨지 않게). 한 번에 바꿔 값 안의 {kind}가 다시 바뀌지 않는다."""
    values = {"title": json.dumps(title, ensure_ascii=False), "dept": json.dumps(dept, ensure_ascii=False), "kind": kind, "lang": lang}
    return _SKELETON_FIELD_RE.sub(lambda found: values[found.group(1)], skeleton)


def _read_object(raw: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = raw.get(key)
    if not isinstance(value, Mapping):
        raise RuleError(key, "must be an object")
    return value


def _read_guide(item: Mapping[str, Any], path: str) -> dict[str, str]:
    """장 안내 글 — 없어도 된다. 있으면 언어마다 한 줄 글이고 빈 글은 없는 것과 같다."""
    guide = item.get("guide", {})
    if not isinstance(guide, Mapping) or not all(lang in LANGS and isinstance(text, str) and len(text) <= MAX_GUIDE_CHARS and "\n" not in text for lang, text in guide.items()):
        raise RuleError(f"{path}.guide", f"must have one line of up to {MAX_GUIDE_CHARS} characters for en and ko")
    return {lang: text.strip() for lang, text in guide.items() if text.strip()}


def _read_steps(numbering: Mapping[str, Any]) -> StepNumbers:
    """번호 목록의 번호 — 없으면 조항 번호를 잇는다."""
    value = numbering.get("steps", "clause")
    if value not in get_args(StepNumbers):
        raise RuleError("numbering.steps", "must be clause or plain")
    return value


def _read_severity(section: Mapping[str, Any], path: str) -> RuleSeverity:
    value = section.get("severity")
    if value not in get_args(RuleSeverity):
        raise RuleError(f"{path}.severity", "must be block or warn")
    return value


def _check_front_matter(parsed: ParsedDocument, rules: RuleSet, *, lang: str, kind: str) -> list[Issue]:
    meta = parsed.front_matter
    issues = [
        Issue("front_matter_missing", rules.front_matter_severity, 0, {"key": key})
        for key in rules.front_matter_required
        if not meta.get(key, "").strip()
    ]
    if meta.get("type") and meta["type"] != kind:
        issues.append(Issue("front_matter_type", "block", 0, {"expected": kind, "found": meta["type"]}))
    if meta.get("lang") and meta["lang"] != lang:
        issues.append(Issue("front_matter_lang", "block", 0, {"expected": lang, "found": meta["lang"]}))
    return issues


def _fold_name(text: str) -> str:
    return " ".join(text.split()).casefold()


def _list_foreign_names(rules: RuleSet, lang: str) -> dict[str, SectionRule]:
    """다른 언어의 장 이름(접은 글) → 그 장."""
    return {_fold_name(rule.names[other]): rule for rule in rules.sections for other in LANGS if other != lang and other in rule.names}


def find_section_name(rules: RuleSet, name: str, lang: str) -> str | None:
    """name이 다른 언어의 장 이름이거나 두 언어의 이름을 함께 쓴 것("목적 (Purpose)")이면 그 장의 lang 이름, 아니면 None — 검사의 고침(section_extra)과 AI 초안이 같은 이름으로
    바꾼다(D78, 관리자가 정한 값이라 사람이 확인할 것이 없다)."""
    both = _list_two_names(rules).get(_fold_two_names(name))
    rule = _list_foreign_names(rules, lang).get(_fold_name(name)) or (None if both is None else rules.sections[both])
    return rule.names[lang] if rule is not None else None


def _build_rename_fix(parsed: ParsedDocument, line: int, content: str, rest: str, new_name: str) -> tuple[TextEdit, ...]:
    """제목 줄에서 장 이름 글자만 바꾸는 고침 — 표지 · 앞 `#`과 사람이 적은 번호는 그대로(rest는 content에서 번호를 뗀 글). 이름을 줄에서 그대로 못 찾으면(여러 줄 setext 제목 ·
    줄 끝 `#`만 다른 꼴 …) 고침을 달지 않는다."""
    text = parsed.lines[line]
    start = text.find(content)
    if start < 0:
        return ()
    name = rest.strip()
    begin = start + len(content) - len(rest.lstrip())
    if not name or text[begin : begin + len(name)] != name:
        return ()
    base = parsed.line_starts[line] + begin
    return (TextEdit(base, base + len(name), new_name),)


def _list_english_names(parsed: ParsedDocument, rules: RuleSet) -> dict[str, int]:
    """국문 원문에서 같은 장으로 받을 영어 장 이름(D69 — 회사 SOP 템플릿의 국문 세트는 절 제목이 영어다). 본문에 한글이 하나도 없으면 비운다 —
    영문을 베낀 직후(D23)의 사본이라, 받으면 한 줄도 번역하지 않은 국문 세트가 막음 없이 얼린다."""
    if not any(token.type == "inline" and _HANGUL_RE.search(token.content) for token in parsed.tokens):
        return {}
    return {_fold_name(rule.names["en"]): index for index, rule in enumerate(rules.sections) if "en" in rule.names}


def _fold_two_names(text: str) -> str:
    return _fold_name(_NAME_JOINER_RE.sub(" ", text))


def _list_two_names(rules: RuleSet) -> dict[str, int]:
    """두 언어의 장 이름을 함께 쓴 꼴 → 그 장의 자리 — 옛 Word 문서에 흔하다("목적 (Purpose)")."""
    pairs = [(rule.names["en"], rule.names["ko"], index) for index, rule in enumerate(rules.sections) if "en" in rule.names and "ko" in rule.names]
    return {_fold_two_names(text): index for en, ko, index in pairs for text in (f"{ko} {en}", f"{en} {ko}")}


def _has_korean_body(parsed: ParsedDocument) -> bool:
    """제목 말고 한글이 있는가 — 제목에만 있으면 두 이름을 쓴 영문을 베낀 직후의 사본일 수 있다(_list_english_names와 같은 까닭)."""
    tokens = parsed.tokens
    return any(token.type == "inline" and _HANGUL_RE.search(token.content) for before, token in zip(tokens, tokens[1:], strict=False) if before.type != "heading_open")


@dataclass(frozen=True)
class _Chapter:
    """문서의 장(1단계 제목) 하나와 그것이 템플릿의 어느 장인지."""

    index: int  # 여는 토큰의 자리
    line: int
    content: str  # 제목 글 그대로
    rest: str  # 사람이 적은 번호를 뗀 글
    name: str
    position: int | None  # rules.sections의 자리 — 템플릿에 없는 장이면 None
    both: int | None  # 두 언어의 이름을 함께 쓴 꼴이면 그 장의 자리


def _match_chapters(parsed: ParsedDocument, rules: RuleSet, lang: str) -> list[_Chapter]:
    order = {_fold_name(rule.names.get(lang, "")): index for index, rule in enumerate(rules.sections)}
    english = _list_english_names(parsed, rules) if lang == "ko" else {}
    two_names = _list_two_names(rules)  # 국문은 같은 장으로 받고, 영문은 영어 이름만 남기는 고침을 단다 — 받으면 국문을 베낀 영문이 막음 없이 얼린다
    takes_two_names = lang == "ko" and _has_korean_body(parsed)
    chapters: list[_Chapter] = []
    found: set[int] = set()
    for index, token in enumerate(parsed.tokens):
        if token.type != "heading_open" or token.tag != "h1" or not token.map:
            continue
        content = parsed.tokens[index + 1].content
        rest = split_typed_number(content, 1)[1]
        name = rest.strip()
        position = order.get(_fold_name(name))
        if position is None and english.get(_fold_name(name), -1) not in found:  # 국문 이름의 장이 이미 있으면 영어 이름은 남은 사본이다
            position = english.get(_fold_name(name))
        both = two_names.get(_fold_two_names(name))
        if position is None and takes_two_names:
            position = both
        if position is not None:
            found.add(position)
        chapters.append(_Chapter(index, token.map[0], content, rest, name, position, both))
    return chapters


def list_guides(parsed: ParsedDocument, rules: RuleSet, lang: str) -> list[tuple[int, str]]:
    """아직 비어 있는 장의 제목 줄과 그 장의 안내 글 — 편집기가 제목 아래에 흐리게 보인다. 글이나 하위 제목이 하나라도 생기면 빠진다.
    템플릿에 안내가 없는 장도, 템플릿에 없는 장도 DEFAULT_GUIDE로 어디에 쓰는지는 보인다(설계 S22)."""
    tokens = parsed.tokens
    guides: list[tuple[int, str]] = []
    for chapter in _match_chapters(parsed, rules, lang):
        guide = rules.sections[chapter.position].guide.get(lang) if chapter.position is not None else None
        after = tokens[chapter.index + 3] if chapter.index + 3 < len(tokens) else None  # 제목은 여는 · 글 · 닫는 토큰 셋
        if after is None or (after.type == "heading_open" and after.tag == "h1"):
            guides.append((chapter.line, guide or DEFAULT_GUIDE[lang]))
    return guides


def _check_sections(parsed: ParsedDocument, rules: RuleSet, lang: str) -> list[Issue]:
    foreign = _list_foreign_names(rules, lang)  # 사본을 만든 직후 영어 세트에 남은 한국어 장 이름을 그 언어 이름으로 고친다(D78)
    chapters = _match_chapters(parsed, rules, lang)
    issues: list[Issue] = []
    furthest = -1
    for chapter in chapters:
        if chapter.position is None:
            renamed = (foreign.get(_fold_name(chapter.name)) or (None if chapter.both is None else rules.sections[chapter.both])) if lang in LANGS else None
            fix = _build_rename_fix(parsed, chapter.line, chapter.content, chapter.rest, renamed.names[lang]) if renamed else ()
            issues.append(Issue("section_extra", "warn", chapter.line, {"name": chapter.name}, None, fix))
            continue
        if chapter.position < furthest:
            issues.append(Issue("section_order", rules.sections_severity, chapter.line, {"name": chapter.name}))
        furthest = max(furthest, chapter.position)
    found = {chapter.position for chapter in chapters}
    issues.extend(
        Issue("section_missing", rules.sections_severity, 0, {"name": rule.names.get(lang, rule.key)})
        for position, rule in enumerate(rules.sections)
        if rule.required and position not in found
    )
    return issues
