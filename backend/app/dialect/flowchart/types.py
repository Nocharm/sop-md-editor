"""흐름도 자료형 — 원문에서 읽은 그래프(순수). API 꼴은 docs/architecture/flowchart-api.md."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

BoxKind = Literal["process", "decision", "terminal"]
Direction = Literal["TD", "LR"]
Span = tuple[int, int]
Cell = tuple[int, int]  # (행, 열) 1부터 — 그림에서 본 자리(LR이어도 행은 위에서, 열은 왼쪽에서)

MAX_BOXES = 60  # 넘으면 그리지 않는다(flowchart_too_big) — 한 쪽에 읽히게 찍을 수 있는 크기의 두 배쯤
MAX_ARROWS = 120
MAX_FLOWCHART_CHARS = 20_000  # 울타리 하나의 원문 글자 수
MAX_COMMENTS = 50  # 자리 줄이 아닌 %% 줄의 수 — 읽을 때 넘는 줄은 버리고 알린다(API가 보낸 그래프에도 같은 한도)
MAX_LABEL_CHARS = 500  # 상자 · 화살표 글 하나 · 주석 한 줄
MAX_ID_CHARS = 64  # 상자 id 하나 — id만 적은 상자는 id가 글이라 글 한도를 안 타므로 따로 막는다


@dataclass(frozen=True)
class Box:
    id: str
    kind: BoxKind
    text: str  # 이스케이프를 푼 글 — 줄바꿈은 "\n"
    line: int = 0  # 울타리 안 줄(0부터)
    span: Span | None = None  # 날 글의 자리(울타리 안 글자 위치, 따옴표 안) — id만 적은 상자는 None
    id_span: Span | None = field(default=None, compare=False)  # id만 적은 상자에서 그 id가 처음 나온 자리 — 글이 곧 id라 검토가 여기를 가리킨다. 그래프가 같은지는 이것 없이 본다
    link: str | None = None  # 누르면 갈 블록의 표지(b-xxxx) — click 줄(S13). 두 언어가 같은 표지를 쓰니 글이 달라도 링크는 같다
    link_span: Span | None = field(default=None, compare=False)  # 그 click 문장의 자리 — 링크를 걷는 고침이 쓴다


@dataclass(frozen=True)
class Arrow:
    source: str
    target: str
    text: str = ""
    line: int = 0
    span: Span | None = None


@dataclass(frozen=True)
class Flowchart:
    direction: Direction
    boxes: tuple[Box, ...]
    arrows: tuple[Arrow, ...]
    cells: Mapping[str, Cell] = field(default_factory=dict)  # 사람이 정한 자리 — 비면 자동 배치
    comments: tuple[str, ...] = ()  # 자리 줄이 아닌 %% 줄 — 쓸 때 머리 아래에 그대로 돌려놓는다

    def __post_init__(self) -> None:
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))  # 캐시가 돌려준 그래프의 자리를 받은 쪽이 고치지 못하게
