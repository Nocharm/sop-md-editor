"""두 언어 문서 — 배치마다 하나씩과, 언어를 잘못 보기 쉬운 한 언어 문서들(꼴은 number_cases.py 머리말). 글은 모두 지어낸 것이다."""

import copy
import random
from collections import Counter
from collections.abc import Sequence

from app.word.blocks import Block, build_blocks
from app.word.languages import split_languages
from app.word.meta import list_head_texts, read_head
from app.word.pairing import list_open_clauses, opens_section
from app.word.reader import read_word
from app.word.text import InlineReader
from tests.word.converting import convert
from tests.word.number_cases import NumberCase, build_case

DOCS = {
    # 앞에 표지와 개정 이력(두 언어가 함께), 영문 한 벌 → 국문 한 벌, 끝에 관계 문서 표(함께)
    "sets_en_ko": """
|Document No.|Ver.|Title|
|SOP-QA-0101|2.0|Balance use / 저울 사용|

|Rev|Change|
|01|New document|

# 1 Purpose
This procedure describes how to weigh a sample.
# 2 Procedure
## 2.1 Preparation
Switch on the balance and wait for 30 minutes.
Check the level indicator.
## 2.2 Weighing
Place the sample on the pan.
Record the value.
# 1 목적
이 절차는 시료의 무게를 재는 방법을 정한다.
# 2 절차
## 2.1 준비
저울을 켜고 30분 동안 기다린다.
수평계를 확인한다.
## 2.2 칭량
시료를 저울판에 올린다.
값을 기록한다.
# Document Relationships
|Form|FRM-QA-0001|
|SOP|SOP-QA-0004|
""",
    # 한쪽에만 있는 조항 — 국문 2.2, 영문 4
    "sets_ko_en_missing": """
# 1 목적
이 절차는 시료의 무게를 재는 방법을 정한다.
# 2 절차
## 2.1 준비
저울을 켜고 30분 동안 기다린다.
수평계를 확인한다.
## 2.2 청소
저울판을 마른 천으로 닦는다.
쓴 천을 지정된 통에 버린다.
## 2.3 칭량
시료를 저울판에 올린다.
# 3 기록
기록은 5년 동안 보관한다.
# 1 Purpose
This procedure describes how to weigh a sample.
# 2 Procedure
## 2.1 Preparation
Switch on the balance and wait for 30 minutes.
Check the level indicator.
## 2.3 Weighing
Place the sample on the pan.
# 3 Records
Keep the record for five years.
# 4 Attachments
Attach the record sheet.
""",
    # 세트마다 제 제목 줄이 있다
    "sets_with_titles": """
SOP-QA-0101 저울 사용
# 1 목적
이 절차는 시료의 무게를 재는 방법을 정한다.
# 2 절차
시료를 저울판에 올린다.
SOP-QA-0101 Balance use
# 1 Purpose
This procedure describes how to weigh a sample.
# 2 Procedure
Place the sample on the pan.
""",
    # 제목 번호가 영문 세트에만 있다
    "sets_numbered_once": """
# 목적
이 절차는 시료의 무게를 재는 방법을 정한다.
# 절차
시료를 저울판에 올린다.
# 기록
값을 기록한다.
# 1 Purpose
This procedure describes how to weigh a sample.
# 2 Procedure
Place the sample on the pan.
# 3 Records
Record the value.
""",
    # 번호는 국문 줄에만 — 번역 줄이 물려받는다. 하나뿐인 표와 문서 번호 줄은 함께 쓴다
    "interleaved": """
# 1 목적
Purpose
@•0 저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 준비
Preparation
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
|부위 Part|방법 Method|시간 Time|
|저울판 Pan|닦는다 Wipe|5 min|

수평계의 기포를 가운데에 맞춘다.
Center the bubble of the level indicator.
# 3 기록
Records
SOP-QA-0004 기록 관리
SOP-QA-0004 Record management
FRM-QA-0001
""",
    # 조항마다 국문 문단들 뒤에 영문 문단들
    "blockwise": """
# 1 목적
# 1 Purpose
이 절차는 저울 사용 방법을 정한다.
시험실의 모든 저울에 적용한다.
This procedure describes how to use the balance.
It applies to all balances in the laboratory.
# 2 준비
# 2 Preparation
전원을 켜고 30분 동안 예열한다.
수평계의 기포를 가운데에 맞춘다.
저울판을 닦는다.
Switch on the balance and warm it up for 30 minutes.
Center the bubble of the level indicator.
Wipe the pan.
""",
    # 한 줄에 두 언어
    "inline": """
# 1 목적 / Purpose
이 절차는 저울 사용 방법을 정한다. This procedure describes how to use the balance.
# 2 준비물 / Materials
보안경 Safety glasses
마른 천 Dry wipes
# 3 준비 / Preparation
전원을 켠다. (Switch on the power.)
START 단추를 누른다. Press the START button.
""",
    # 제목 · 표 · 약어 목록이 영어인 국문 문서
    "korean_with_english": """
# 1 Purpose
이 절차는 저울로 시료의 무게를 재는 방법을 정한다. 모든 시험실에 적용한다.
# 2 Definitions
약어는 아래와 같다. 다른 문서에서 정한 약어는 그 문서를 따른다.
QA: Quality Assurance
HEPA: High Efficiency Particulate Air
# 3 Procedures
전원을 켜고 30분 동안 예열한 뒤 Instrument X의 수평계를 본다.
|Item|Limit|
|Temperature|20 to 25 °C|

시료를 저울판 가운데에 올리고 화면의 값이 안정될 때까지 기다린다.
화면의 값을 기록지에 적고 담당자가 서명한 뒤 문서실에 보낸다.
# 9 Document Change History
개정 내용을 표에 적고 품질 부서의 확인을 받는다.
""",
    # 제목마다 영어를 덧붙인 국문 문서
    "korean_with_both_titles": """
# 1 목적 (Purpose)
이 절차는 저울 사용 방법을 정한다.
# 2 범위 (Scope)
시험실의 모든 저울에 적용한다.
# 3 절차 (Procedure)
전원을 켜고 30분 동안 예열한다.
시료를 저울판 가운데에 올린다.
""",
    # 용어집 표 하나만 국문 | 영문인 국문 문서
    "korean_with_glossary": """
# 1 용어
용어는 아래 표와 같다.
|국문|English|
|영점|The zero point of the balance|
|수평계|The level indicator of the balance|
|표준 분동|The certified check weight|

# 2 절차
전원을 켜고 30분 동안 예열한다.
시료를 저울판 가운데에 올린다.
""",
    # 사람 · 회사 · 장소 이름만 한글인 영문 문서
    "english_with_names": """
# 1 Purpose
This procedure describes how to weigh a sample.
Manufacturer: 한일과학
Contact 홍길동 at the QA office for help.
# 2 Scope
This procedure applies to 서울 공장 and 대전 연구소.
Location: 품질시험실
# 3 Procedure
Switch on the balance and wait for 30 minutes.
Record the value in the 칭량 logbook.
""",
}


def build_doc(name: str) -> bytes:
    return build_case(NumberCase(DOCS[name], ""))


def convert_doc(name: str, **options: object):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return convert(build_doc(name), **options)


# --- 무작위로 뺀 번역 ---


def read_blocks(data: bytes) -> list[Block]:
    tree = read_word(data)
    head = read_head(tree, "")
    is_wi = any(field.name == "type" and field.value == "WI" for field in head)
    return build_blocks(tree, InlineReader(tree, {}), is_wi=is_wi, head_texts=list_head_texts(head)).blocks


def measure_pairs(data: bytes, rate: float, *, seeds: int, by_clause: bool = False, renumbers: bool = False) -> Counter[str]:
    """다 옮긴 문서에서 문단(by_clause면 조항째)을 언어마다 따로 빼고 다시 맞춘다 — right · wrong · silent(알림 없는 틀린 짝) · total(남은 참 짝).

    참 짝은 맞춤이 아니라 차례에서 온다 — 다 옮긴 문서는 두 언어의 블록 수가 같고 k번째가 k번째의 번역이다. renumbers면 Word의 자동 번호처럼 빠진 조항 뒤의 번호를
    당긴다 — 두 언어에서 같은 번호가 다른 조항이 된다.
    """
    blocks = read_blocks(data)
    layout, rows = split_languages(copy.deepcopy(blocks))
    own = [row for row in rows if not row.is_shared]
    truth = dict(zip((row.en.order for row in own if row.en), (row.ko.order for row in own if row.ko), strict=True))
    assert not any(row.is_open for row in rows), "the clean document must be fully translated"
    counts: Counter[str] = Counter()
    for seed in range(seeds):
        rng = random.Random(seed)
        gone: dict[bool, tuple[int, ...]] = {True: (), False: ()}  # 언어(영문인가)마다 지금 빠져 있는 조항 — 그 아래 조항도 함께 빠진다
        kept: list[Block] = []
        for block in copy.deepcopy(blocks):
            is_en = block.order in truth
            inside = bool(gone[is_en]) and block.parts[: len(gone[is_en])] == gone[is_en]
            if block.parts and not inside:
                gone[is_en] = block.parts if by_clause and len(block.parts) > 1 and rng.random() < rate else ()
            is_text = is_en or block.order in truth.values()
            if not (is_text and (gone[is_en] or not by_clause and block.kind == "para" and rng.random() < rate)):
                kept.append(block)
        if renumbers:
            for is_en in (True, False):
                _renumber([block for block in kept if block.parts and (block.order in truth) is is_en])
        _, rows = split_languages(kept, pinned=layout.name)
        orders = {block.order for block in kept}
        counts["total"] += sum(en in orders and ko in orders for en, ko in truth.items())
        starts = [index for index, row in enumerate(rows) if any(block is not None and opens_section(block) for block in (row.en, row.ko))]
        watched = {start for start, _ in list_open_clauses(rows, may_shift=layout.has_sets)}
        for index, row in enumerate(rows):
            if row.en is None or row.ko is None or row.is_shared:
                continue
            is_right = truth.get(row.en.order) == row.ko.order
            clause = max((start for start in starts if start <= index), default=0)
            counts["right" if is_right else "wrong"] += 1
            counts["silent"] += not is_right and clause not in watched
    return counts


def _renumber(blocks: Sequence[Block]) -> None:
    """번호를 1부터 다시 센다 — 빠진 조항의 자리를 뒤의 조항이 채운다."""
    counts: list[int] = []
    for block in blocks:
        depth = len(block.parts)
        counts = [*counts[:depth], *[1] * (depth - len(counts) - 1), *[0] * (depth > len(counts))]
        counts[-1] += 1
        block.parts = tuple(counts)
