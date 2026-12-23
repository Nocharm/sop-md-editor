"""문서 머리(YAML front matter) 읽기 — 값은 모두 글자로(D3)."""

import re

import yaml

from app.dialect.types import Issue


def read_front_matter(text: str) -> tuple[dict[str, str], Issue | None]:
    try:
        # BaseLoader는 파이썬 객체를 만들지 않고(!!python 태그도 글자) 모든 값을 글자로 둔다 — safe_load보다 좁고,
        # "doc_no: 001"이 1이 되지 않는다. 다른 Loader는 쓰지 않는다.
        data = yaml.load(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        return {}, Issue("front_matter_invalid", "block", 0)
    if data is None:
        return {}, None
    if isinstance(data, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        return dict(data), None
    return {}, Issue("front_matter_invalid", "block", 0)


FENCE_LINE = "---"
MAX_HEAD_CHARS = 20_000  # 이보다 긴 머리는 읽지 않는다 — 칸 여섯에 넉넉하고, YAML 해석은 글이 길수록 느리다
_HEAD_RE = re.compile(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)


def read_head(source: str) -> dict[str, str]:
    """원문 맨 위 머리의 칸들 — 글 전체를 해석하지 않고 머리만 읽는다. 머리가 없거나 너무 길거나 못 읽으면 빈 것."""
    found = _HEAD_RE.match(source, 0, MAX_HEAD_CHARS)
    return read_front_matter(found[1])[0] if found else {}


def set_front_matter_value(source: str, key: str, value: str) -> str:
    """머리의 한 칸을 바꾼다 — 있으면 그 줄만, 없으면 닫는 `---` 앞에 한 줄, 머리가 없으면 맨 위에 새 머리.
    못 읽는 머리는 손대지 않는다(템플릿 검사가 알린다). 값은 영문 소문자 같은 짧은 글이라 따옴표 없이 쓴다."""
    lines = source.split("\n")
    if lines[0].rstrip() != FENCE_LINE:
        return f"{FENCE_LINE}\n{key}: {value}\n{FENCE_LINE}\n\n{source}"
    close = next((index for index in range(1, len(lines)) if lines[index].rstrip() == FENCE_LINE), None)
    if close is None:  # 닫히지 않은 `---`는 머리가 아니라 구분선이다
        return f"{FENCE_LINE}\n{key}: {value}\n{FENCE_LINE}\n\n{source}"
    if read_front_matter("\n".join(lines[1:close]))[1] is not None:
        return source
    key_line = re.compile(rf"^{re.escape(key)}\s*:")
    found = next((index for index in range(1, close) if key_line.match(lines[index])), None)
    if found is None:
        lines.insert(close, f"{key}: {value}")
    else:
        lines[found] = f"{key}: {value}"
    return "\n".join(lines)
