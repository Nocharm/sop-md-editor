"""문서 머리(YAML front matter) 읽기 — 값은 모두 글자로(D3)."""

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
