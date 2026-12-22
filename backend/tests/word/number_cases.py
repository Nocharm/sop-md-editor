"""번호 정답 사례 열아홉 — 문서를 글로 적고, 읽었을 때 나와야 할 조항 · 목록 번호를 곁에 둔다.

출처: sop-archivist backend/tests/paragraph_cases.py · paragraph_answers/*.json (2026-12-23 — python-docx 없이 표준 라이브러리로 다시 짓고, 조항마다 본문은
한두 줄로 줄였다. 기대 차례는 그 정답을 보고 손으로 적었다).

문서 꼴: "# 글"은 제목 스타일 · "@목록수준 글"은 자동 번호 · "[스타일] 글" · "TOC 글"은 목차 줄 · "|칸|칸|"은 표의 행(<n>은 가로 병합, v와 ^는 세로 병합의
시작과 이음, ";"는 칸 안의 새 문단) · "{img}"는 그림. 빈 줄은 표를 끝낸다.
차례 꼴: "6.1 점검"은 번호 제목 · "# 이름"은 번호 없는 제목 · 들여 쓴 "1. 글"은 번호 목록 · "· 1.1 글"은 번호로 시작하는 문단.
"""

import re
from dataclasses import dataclass

from tests.word import docx_factory as f
from tests.word.shapes import MEDIA, cell, order_nums, para, row, table

_CLAUSES = tuple(("decimal", "".join(f"%{part}." for part in range(1, depth + 1))) for depth in range(1, 6))
# 자동 번호 목록 — 언어 세트마다 조항 목록이 따로(E · K), 부록 목록(a · b), WI 장마다 단계 목록(1 ~ 3은 한글, 5 ~ 7은 영어)
_LISTS = {
    "E": _CLAUSES, "K": _CLAUSES, "a": (("decimal", "%1."),), "b": (("decimal", "%1."),), "•": (("bullet", "•"),),
    "1": (("decimal", "1.%1."),), "2": (("decimal", "2.%1."),), "3": (("decimal", "%1."),), "5": (("decimal", "1.%1."),), "6": (("decimal", "2.%1."),), "7": (("decimal", "%1."),),
}
_LIST_IDS = {name: index for index, name in enumerate(_LISTS, start=1)}


@dataclass(frozen=True)
class NumberCase:
    text: str  # 문서 꼴, 또는 본문 XML(<로 시작)
    outline: str
    header: str = ""


def build_case(case: NumberCase) -> bytes:
    body = case.text if case.text.startswith("<") else _build_body(case.text)
    names = ["heading 1", "heading 2", "heading 3", "heading 4", "heading 5", "toc 1", "Title", *re.findall(r"\[(SYN_[^\]]+)\]", case.text)]
    styles = "".join(f.make_style(_get_style_id(name), name, outline=int(name[-1]) - 1 if name.startswith("heading") else None) for name in dict.fromkeys(names))
    numbering = order_nums("".join(f.make_list(number + 10, _LISTS[name], [number]) for name, number in _LIST_IDS.items()))
    return f.build_docx(body, styles=styles, numbering=numbering, media=MEDIA, headers=[f.p(case.header)] if case.header else [])


def _get_style_id(name: str) -> str:
    return re.sub(r"\W", "", name)


def _build_body(text: str) -> str:
    out: list[str] = []
    rows: list[str] = []
    for line in [*text.strip("\n").split("\n"), ""]:
        if line.startswith("|"):
            rows.append(line)
            continue
        if rows:
            out.append(_build_table(rows))
            rows = []
        if line:
            out.append(_build_paragraph(line))
    return "".join(out)


def _build_table(lines: list[str]) -> str:
    width, rows = 0, []
    for line in lines:
        cells, total = [], 0
        for text in line.strip("|").split("|"):
            found = re.match(r"(v|\^)?(?:<(\d)>)?(.*)", text)
            assert found is not None
            merge, span, content = {"v": "r", "^": "c"}.get(found[1] or ""), int(found[2] or 1), found[3]
            cells.append(cell("".join(_build_paragraph(part) for part in content.split("; ")), span=span, vm=merge))
            total += span
        width = max(width, total)
        rows.append(row(*cells))
    return table(width, *rows)


def _build_paragraph(text: str) -> str:
    ppr = ""
    style = ""
    if found := re.match(r"(#{1,5}) ", text):
        style, text = f"heading {len(found[1])}", text[found.end() :]
    elif text.startswith("TOC "):
        style, text = "toc 1", text[4:]
    number = re.match(r"@(.)(\d) ", text)
    text = text[number.end() :] if number else text
    if found := re.match(r"\[([^\]]+)\] ?", text):
        style, text = found[1], text[found.end() :]
    if style:
        ppr += f'<w:pStyle w:val="{_get_style_id(style)}"/>'
    if number:
        ppr += f'<w:numPr><w:ilvl w:val="{number[2]}"/><w:numId w:val="{_LIST_IDS[number[1]]}"/></w:numPr>'
    parts = [f.make_drawing_run("photo1.png") if part == "{img}" else f.run(part) for part in re.split(r"({img})", text) if part]
    return para(*parts, ppr=ppr)


# --- 회사 템플릿 꼴의 부품 ---


def _change_summary(no: str, rev: str, title: str) -> str:
    return f"""
|<2>Summary of Changes for Current Version|
|Document No.|Ver.|
|{no}|{rev}|
|Record No.|Title|
|CC-QA-0001|{title}|
|Section No.|Description of Change|
|ENG|KOR|
|New document (synthetic).|새 문서(합성).|
"""


def _wi(no: str, titles: tuple[str, str], toc: str, chapters: tuple[str, str]) -> str:
    """WI 템플릿 — 앞쪽 표들, 언어마다 Process Flow · Instruction · 장 표 · 부록, 끝에 관계 표."""
    ko, en = titles
    return f"""
[Title] {ko} / {en}
{_change_summary(no, "1.0", en)}
|Document Information|

|Governing SOP|<3>SOP-QA-0101|
|vApplicability|Site|<2>Site 1|
|^|Building|<2>Plant A|
|Performer|<3>QA operator|
|Key Symbol|: Quality/Process Precautions|: Safety|: Why|

|Table of Contents|

|Language|Chapter|Description|
{toc.strip()}

|Process Flow|
|{{img}}|

|Instruction|

{chapters[0].strip()}

[SYN_Appendix title_Kor] Appendix 1. 점검표
점검 결과를 아래 표에 적는다.
|항목|결과|
|수평|적합 / 부적합|

|Process Flow|
|{{img}}|

|Instruction|

{chapters[1].strip()}

[SYN_Appendix title_Eng] Appendix 1. Checklist
Write the check result in the table below.
|Item|Result|
|Level|Pass / Fail|

|Document Relationships|

|vAssociated Documents|Governing SOP|SOP-QA-0101|
|^|Form|FRM-QA-0001|
|Attachments|<2>N/A|
"""


CASES: dict[str, NumberCase] = {
    "fake_front_number": NumberCase(
        """
합성 표준 절차서
|문서 번호|SOP-QA-0301|
|판|3.0|

6.5.1 합성 장비 사용 기록
# 1 목적
합성 장비의 사용 방법을 정한다.
# 2 범위
합성 시험실에 적용한다.
# 3 절차
## 3.1 준비
장비를 켠다.
## 3.2 기록
결과를 기록지에 적는다.
""",
        """
· 6.5.1 합성 장비 사용 기록
1 목적
2 범위
3 절차
3.1 준비
3.2 기록
""",
    ),
    "ko_en_alternating": NumberCase(
        """
# 1. 목적
# 1. Purpose
합성 장비 사용법을 정한다.
This procedure defines the use of the synthetic unit.
# 2. 절차
# 2. Procedure
## 2.1 준비
## 2.1 Preparation
2.1.1 전원을 켠다.
2.1.1 Switch on the unit.
장비가 데워질 때까지 기다린다.
Wait until the unit warms up.
## 2.2 기록
## 2.2 Records
결과를 기록지에 적는다.
Write the result on the record sheet.
""",
        """
1 목적
1 Purpose
2 절차
2 Procedure
2.1 준비
2.1 Preparation
2.1.1 전원을 켠다.
2.1.1 Switch on the unit.
2.2 기록
2.2 Records
""",
    ),
    "ko_en_halves": NumberCase(
        """
# 1. 목적
합성 필터 교체 방법을 정한다.
# 2. 절차
## 2.1 준비
새 필터를 준비한다.
## 2.2 교체
헌 필터를 빼고 새 필터를 끼운다.
Synthetic filter change
# 1. Purpose
This procedure defines the filter change.
# 2. Procedure
## 2.1 Preparation
Prepare a new filter.
## 2.2 Replacement
Take out the old filter and fit the new one.
## 2.3 Disposal
Dispose of the old filter as synthetic waste.
""",
        """
1 목적
2 절차
2.1 준비
2.2 교체
1 Purpose
2 Procedure
2.1 Preparation
2.2 Replacement
2.3 Disposal
""",
    ),
    "line_front_numbers": NumberCase(
        """
# 6 절차
절차는 아래와 같다.
## 6.1 준비
### 6.1.2 점검
1. 수평을 본다.
수평계 기포가 가운데에 있어야 한다.
2. 라벨을 확인한다.
## 6.2 기록
① 결과를 기록지에 적는다.
② 기록지에 서명한다.
## 6.3 정리
1.1 저울판을 닦는다.
1.2 쓴 천을 버린다.
## 6.4 재점검
1. 전원을 끈다.
2. 덮개를 닫는다.
1. 전원을 다시 켠다.
2. 표시를 본다.
""",
        """
6 절차
6.1 준비
6.1.2 점검
  1. 수평을 본다.
  2. 라벨을 확인한다.
6.2 기록
  1. 결과를 기록지에 적는다.
  2. 기록지에 서명한다.
6.3 정리
· 1.1 저울판을 닦는다.
· 1.2 쓴 천을 버린다.
6.4 재점검
  1. 전원을 끈다.
  2. 덮개를 닫는다.
  1. 전원을 다시 켠다.
  2. 표시를 본다.
""",
    ),
    "toc_history": NumberCase(
        """
합성 표준 절차서
|문서 번호|SOP-QA-0401|
|제목|합성 세척 절차|

# Summary of Changes
|개정|내용|
|1|처음 만듦|

목차
TOC 1. 목적 ........ 3
TOC 2. 절차 ........ 3
TOC 3. 개정 이력 ........ 4
# 1. 목적
탱크 세척 방법을 정한다.
# 2. 절차
탱크를 비운다.
밸브를 닫는다.
# 3. 개정 이력
개정 내용을 적는다.
|Rev|Change|
|01|New document|

# 4. 첨부
기록지를 붙인다.
""",
        """
# Summary of Changes
1 목적
2 절차
3 개정 이력
4 첨부
""",
    ),
    "appendix": NumberCase(
        """
# 1. 목적
점검 방법을 정한다.
# 2. 절차
점검표에 따라 점검한다.
Appendix 1 점검표
1. 수평을 확인한다.
2. 라벨을 확인한다.
|항목|결과|
|수평|적합 / 부적합|

Appendix 2: 기록 양식
기록 양식을 붙인다.
Appendix 3에 따라 기록을 보관한다.
""",
        """
1 목적
2 절차
# Appendix 1 점검표
  1. 수평을 확인한다.
  2. 라벨을 확인한다.
# Appendix 2: 기록 양식
""",
    ),
    "no_output_language": NumberCase(
        """
# 1. Purpose
This procedure defines the cleaning of the synthetic unit.
# 2. Procedure
## 2.1 Preparation
Switch off the unit.
## 2.2 Cleaning
Wipe the surface with a dry wipe.
""",
        """
1 Purpose
2 Procedure
2.1 Preparation
2.2 Cleaning
""",
    ),
    "golden_cover_spec_appendix": NumberCase(
        """
|Document No.|Version|Title|
|SOP-QA-0101|3.0|Synthetic cleaning procedure|

# 1. Purpose
This procedure defines the synthetic cleaning.
# 7. Procedure
7.1 Weigh the synthetic powder.
|Item|Specification|
|Weight|7.2 kg|
|Temperature|0.1 °C|
|Absorbance|0.0004 Abs|

7.2 Mix the synthetic powder.
# Appendix 1. Synthetic checklist
1. Check the synthetic tank.
1.1 Check the synthetic valve.
1.2 Check the synthetic gauge.
""",
        """
1 Purpose
7 Procedure
7.1 Weigh the synthetic powder.
7.2 Mix the synthetic powder.
# Appendix 1. Synthetic checklist
  1. Check the synthetic tank.
· 1.1 Check the synthetic valve.
· 1.2 Check the synthetic gauge.
""",
    ),
    "golden_step_table": NumberCase(  # 세 열이라 표로 둔다(D56) — 7.2.1 · 7.2.2는 첫 칸에 있다
        f.make_band_table("7", "합성 절차") + f.make_band_table("7.2", "합성 세척")
        + table(
            3, row("단계", "내용", "기준"),
            row("7.2.1", "합성 노즐을 세척한다.", cell(f.p("합성 기준 표") + table(2, row("합성 안쪽 항목", cell(f.p("합성 안쪽 값") + table(2, row("합성 깊이3 값", "Synthetic depth three"))))))),
            row("7.2.2", cell(f.numbered("합성 밸브를 연다.", _LIST_IDS["•"]) + f.numbered("합성 압력을 본다.", _LIST_IDS["•"])), "합성 값"),
        )
        + f.make_band_table("7.3", "합성 기록") + f.p("합성 기록을 남긴다."),
        """
7 합성 절차
7.2 합성 세척
7.3 합성 기록
""",
    ),
    "asis_messy": NumberCase(
        """
|Document No.|Version|
|SOP-QA-0115|15.0|

# 1. Purpose
This procedure defines the use of Instrument X in Plant A.
## 4.1 Responsibilities
@•0 The operator prepares Instrument X.
@•0 The operator records the lot.
@•0 The reviewer checks the record.
## 6.1 Specification
Instrument X has the values below.
|Item|Specification|
|Dimensions|208 x 255 mm|
|Weight|7.2 kg|

## 6.2 Overview
Instrument X measures the synthetic sample.
""",
        """
1 Purpose
4.1 Responsibilities
6.1 Specification
6.2 Overview
""",
    ),
    "asis_separate": NumberCase(
        """
이 절차서는 합성 필터 교체를 정한다.
## 7.1 준비
새 필터를 준비한다.
## 7.2 교체
헌 필터를 빼고 새 필터를 끼운다.
|항목|기준|
|차압|최대 0.5 bar|

## 7.3 확인
차압을 확인한다.
Synthetic filter change procedure
## 7.1 Preparation
Prepare a new filter.
## 7.2 Replacement
Take out the old filter and fit the new one.
|Item|Limit|
|Differential pressure|Max. 0.5 bar|

## 7.3 Check
Check the differential pressure.
## 7.4 Disposal
Dispose of the old filter as Plant A waste.
""",
        """
7.1 준비
7.2 교체
7.3 확인
7.1 Preparation
7.2 Replacement
7.3 Check
7.4 Disposal
""",
    ),
    "asis_interleaved": NumberCase(
        """
이 절차서는 합성 원심분리기 세척을 정한다.
This procedure defines the synthetic centrifuge cleaning.
## 7.1 준비
## 7.1 Preparation
Instrument X의 전원을 끈다.
Switch off Instrument X.
## 7.2 분해
## 7.2 Disassembly
7.2.1 로터를 분리한다.
7.2.1 Remove the rotor.
로터를 받침대에 둔다.
Put the rotor on the stand.
## 7.3 세척
## 7.3 Cleaning
|부위 Part|세척제 Agent|시간 Time|
|로터 Rotor|중성 세제 Neutral detergent|10 min|
|챔버 Chamber|정제수 Purified water|5 min|

{img}
그림 1 합성 원심분리기
Figure 1 Synthetic centrifuge
## 7.4 조립
## 7.4 Assembly
7.4.1 로터를 다시 끼운다.
7.4.1 Fit the rotor again.
## 7.5 기록
## 7.5 Records
Plant A 세척 기록지에 적는다.
Write it in the Plant A cleaning log.
""",
        """
7.1 준비
7.1 Preparation
7.2 분해
7.2 Disassembly
7.2.1 로터를 분리한다.
7.2.1 Remove the rotor.
7.3 세척
7.3 Cleaning
7.4 조립
7.4 Assembly
7.4.1 로터를 다시 끼운다.
7.4.1 Fit the rotor again.
7.5 기록
7.5 Records
""",
    ),
    "demo_balance": NumberCase(
        """
SOP-QA-0101 저울 사용
SOP-QA-0101 Balance use
1. 목적
1. Purpose
저울로 시료의 무게를 잰다.
Weigh the sample on Instrument X.
2. 범위
2. Scope
이 절차는 Plant A 시험실에 적용한다.
This procedure applies to the Plant A laboratory.
3. 절차
3. Procedure
|단계 / Step|내용 / Action|
|3.1|영점을 맞춘다.; Tare the balance.|
|3.2|값을 기록한다.; Record the value.|
""",
        """
1 목적
1 Purpose
2 범위
2 Scope
3 절차
3 Procedure
3.1 영점을 맞춘다.
3.2 값을 기록한다.
""",
    ),
    "showcase_equipment": NumberCase(
        """
이 절차서는 합성 시험실 장비의 관리를 정한다.
This procedure defines the management of the synthetic laboratory equipment.
# 4. 책임
# 4. Responsibilities
장비마다 담당자와 검토자를 둔다.
Each equipment has an owner and a reviewer.
## 4.1 장비 담당자
## 4.1 Equipment owner
장비 담당자는 점검 일정을 세우고 지킨다.
The equipment owner plans and keeps the check schedule.
## 4.2 QA 검토자
## 4.2 QA reviewer
QA 검토자는 점검 기록을 매월 검토한다.
The QA reviewer reviews the check records monthly.
# 6. 절차
# 6. Procedures
## 6.1 장비 점검
## 6.1 Equipment check
장비는 사용 전에 점검한다.
Check the equipment before use.
### 6.1.1 외관 점검
### 6.1.1 Visual check
장비 표면에 금이나 녹이 없는지 본다.
Check the equipment surface for cracks or rust.
### 6.1.2 작동 점검
### 6.1.2 Operation check
전원을 켜고 자가 진단 결과를 확인한다.
Switch on and check the self-test result.
#### 6.1.2.1 일일 점검
#### 6.1.2.1 Daily check
점검 항목은 장비별 점검표를 따른다.
Follow the checklist of each equipment.
##### 6.1.2.1.1 경보 시험
##### 6.1.2.1.1 Alarm test
경보가 울리지 않으면 장비를 쓰지 않는다.
Do not use the equipment if the alarm does not sound.
## 6.2 장비 세척
## 6.2 Equipment cleaning
중성 세제 1 % 용액으로 5분 동안 닦는다.
Wipe for 5 minutes with 1 % neutral detergent solution.
70 % 에탄올을 뿌려 닦고 완전히 마르게 둔다.
Spray and wipe with 70 % ethanol and let it dry completely.
## 6.3 장비 폐기
## 6.3 Equipment disposal
### 6.3.1 폐기 요청
### 6.3.1 Disposal request
폐기할 장비는 담당자가 폐기 요청서를 쓴다.
The equipment owner writes a disposal request.
### 6.3.2 오염 제거
### 6.3.2 Decontamination
오염 제거 표시를 장비에 붙인다.
Attach a decontaminated label to the equipment.
## 6.4 교정 관리
## 6.4 Calibration control
교정 성적서는 장비 파일에 함께 둔다.
Keep the calibration certificate in the equipment file.
""",
        """
4 책임
4 Responsibilities
4.1 장비 담당자
4.1 Equipment owner
4.2 QA 검토자
4.2 QA reviewer
6 절차
6 Procedures
6.1 장비 점검
6.1 Equipment check
6.1.1 외관 점검
6.1.1 Visual check
6.1.2 작동 점검
6.1.2 Operation check
6.1.2.1 일일 점검
6.1.2.1 Daily check
6.1.2.1.1 경보 시험
6.1.2.1.1 Alarm test
6.2 장비 세척
6.2 Equipment cleaning
6.3 장비 폐기
6.3 Equipment disposal
6.3.1 폐기 요청
6.3.1 Disposal request
6.3.2 오염 제거
6.3.2 Decontamination
6.4 교정 관리
6.4 Calibration control
""",
    ),
    "showcase_tobe_sop": NumberCase(
        f"""
[Title] Laboratory equipment management / 시험실 장비 관리
{_change_summary("SOP-QA-2001", "1.0", "Laboratory equipment management")}
TOC 1 Purpose\t1
TOC 2 Procedures\t1
TOC 2.1 Equipment check\t2
TOC 1 목적\t1
TOC 2 절차\t1
@E0 [SYN_Text 1_Eng] Purpose
This procedure defines the common management of laboratory equipment.
@E0 [SYN_Text 1_Eng] Procedures
|Flow chart|
|{{img}}|

@E1 [SYN_Text 2_Eng] Equipment check
Check the equipment before each use.
@E2 [SYN_Text 3_Eng] Visual check
Check the equipment surface for cracks or rust.
@E2 [SYN_Text 3_Eng] Operation check
0.5 M KCl solution stores the electrode.
@E3 [SYN_Text 4_Eng] Daily check
Follow the checklist of each equipment.
@E4 [SYN_Text 5_Eng] Alarm test
Do not use the equipment if the alarm does not sound.
@E3 [SYN_Text 4_Eng] Weekly check
Check the filter and exhaust on the first use day of each week.
@E1 [SYN_Text 2_Eng] Equipment disposal
@E2 [SYN_Text 3_Eng] Disposal request
The equipment owner writes a disposal request.
[SYN_Text 3_Eng] Disposal record
Keep the disposal request for three years.
@E0 [SYN_Text 1_Eng] Records
Keep check and cleaning records for five years.
[SYN_Appendix title_Eng] Appendix 1.
@a0 [SYN_Appendix 1_Eng] Check the level bubble.
@a0 [SYN_Appendix 1_Eng] Check the calibration label.
@K0 [SYN_Text 1_Kor] 목적
이 절차는 시험실 장비의 공통 관리 방법을 정한다.
@K0 [SYN_Text 1_Kor] 절차
|Flow chart|
|{{img}}|

@K1 [SYN_Text 2_Kor] 장비 점검
장비는 사용할 때마다 점검한다.
@K2 [SYN_Text 3_Kor] 외관 점검
장비 표면에 금이나 녹이 없는지 본다.
@K2 [SYN_Text 3_Kor] 작동 점검
0.5 M 염화칼륨 용액은 전극 보관에 쓴다.
@K3 [SYN_Text 4_Kor] 일일 점검
점검 항목은 장비별 점검표를 따른다.
@K4 [SYN_Text 5_Kor] 경보 시험
경보가 울리지 않으면 장비를 쓰지 않는다.
@K3 [SYN_Text 4_Kor] 주간 점검
매주 첫 사용일에 필터와 배기구를 확인한다.
@K1 [SYN_Text 2_Kor] 장비 폐기
@K2 [SYN_Text 3_Kor] 폐기 요청
폐기할 장비는 담당자가 폐기 요청서를 쓴다.
[SYN_Text 3_Kor] 폐기 기록
폐기 요청서는 3년 동안 보관한다.
@K0 [SYN_Text 1_Kor] 기록
점검 · 세척 기록은 5년 동안 보관한다.
[SYN_Appendix title_Kor] Appendix 1.
@b0 [SYN_Appendix 1_Kor] 수평 기포를 확인한다.
@b0 [SYN_Appendix 1_Kor] 교정 라벨을 확인한다.
""",
        """
1 Purpose
2 Procedures
2.1 Equipment check
2.1.1 Visual check
2.1.2 Operation check
· 0.5 M KCl solution stores the electrode.
2.1.2.1 Daily check
2.1.2.1.1 Alarm test
2.1.2.2 Weekly check
2.2 Equipment disposal
2.2.1 Disposal request
# Disposal record
3 Records
# Appendix 1.
  1. Check the level bubble.
  2. Check the calibration label.
1 목적
2 절차
2.1 장비 점검
2.1.1 외관 점검
2.1.2 작동 점검
· 0.5 M 염화칼륨 용액은 전극 보관에 쓴다.
2.1.2.1 일일 점검
2.1.2.1.1 경보 시험
2.1.2.2 주간 점검
2.2 장비 폐기
2.2.1 폐기 요청
# 폐기 기록
3 기록
# Appendix 1.
  1. 수평 기포를 확인한다.
  2. 교정 라벨을 확인한다.
""",
        header="Standard Operating Procedure",
    ),
    "tobe_sop": NumberCase(
        f"""
[Title] Balance use / 저울 사용
{_change_summary("SOP-QA-0101", "2.0", "Balance use")}
@E0 [SYN_Text 1_Eng] Purpose
This procedure describes how to weigh a sample on Instrument X.
@E0 [SYN_Text 1_Eng] Scope
In Scope: weighing in the Plant A laboratory.
|Site|Building|Functional Unit|Product|
|Site 1|Plant A|QA Laboratory|N/A|

@E0 [SYN_Text 1_Eng] Procedures
@E1 [SYN_Text 2_Eng] Procedure 1
Prepare the balance before weighing.
@E2 [SYN_Text 3_Eng] Leveling
Center the level bubble.
@E1 [SYN_Text 2_Eng] Procedure 2
Weigh the sample and record the value.
@E0 [SYN_Text 1_Eng] Document Relationships
@E1 [SYN_Text 2_Eng] Associated Documents
Form: FRM-QA-0001
@E1 [SYN_Text 2_Eng] Work Instructions
WI-QA-0201 Balance check
@E0 [SYN_Text 1_Eng] Appendices
Appendix 1 lists the daily checks.
[SYN_Appendix title_Eng] Appendix 1.
@a0 [SYN_Appendix 1_Eng] Check the level bubble.
@a0 [SYN_Appendix 1_Eng] Check the calibration label.
@K0 [SYN_Text 1_Kor] Purpose
이 절차는 Instrument X로 시료의 무게를 재는 방법을 정한다.
@K0 [SYN_Text 1_Kor] Scope
In Scope: Plant A 시험실의 무게 재기.
@K0 [SYN_Text 1_Kor] Procedures
@K1 [SYN_Text 2_Kor] 절차 1
무게를 재기 전에 저울을 준비한다.
@K2 [SYN_Text 3_Kor] 수평 맞추기
수평 기포를 가운데에 맞춘다.
@K1 [SYN_Text 2_Kor] 절차 2
시료의 무게를 재고 값을 기록한다.
@K0 [SYN_Text 1_Kor] Document Relationships
@K1 [SYN_Text 2_Kor] Associated Documents
Form: FRM-QA-0001 (기록지)
@K1 [SYN_Text 2_Kor] Work Instructions
WI-QA-0201 저울 점검
@K0 [SYN_Text 1_Kor] Appendices
Appendix 1은 일일 점검 항목이다.
[SYN_Appendix title_Kor] Appendix 1.
@b0 [SYN_Appendix 1_Kor] 수평 기포를 확인한다.
@b0 [SYN_Appendix 1_Kor] 교정 라벨을 확인한다.
""",
        """
1 Purpose
2 Scope
3 Procedures
3.1 Procedure 1
3.1.1 Leveling
3.2 Procedure 2
4 Document Relationships
4.1 Associated Documents
4.2 Work Instructions
5 Appendices
# Appendix 1.
  1. Check the level bubble.
  2. Check the calibration label.
1 Purpose
2 Scope
3 Procedures
3.1 절차 1
3.1.1 수평 맞추기
3.2 절차 2
4 Document Relationships
4.1 Associated Documents
4.2 Work Instructions
5 Appendices
# Appendix 1.
  1. 수평 기포를 확인한다.
  2. 교정 라벨을 확인한다.
""",
        header="Standard Operating Procedure",
    ),
    "tobe_wi": NumberCase(
        _wi(
            "WI-QA-0201", ("저울 점검", "Balance check"),
            """
|v국문|N/A|공정 흐름|
|^|1|준비|
|^|2|측정|
|^|3|정리|
|vEnglish|N/A|Process flow|
|^|1|Preparation|
|^|2|Measurement|
|^|3|Cleanup|
|<2>|Document Relationships|
""",
            (
                """
|<2>Chapter 1. 준비|
|<2>Key Point|
|<2>보호구를 착용하고 저울 주변을 정리한다.|
|<2>@10 저울 수평 확인|
|<2>Instrument X의 수평계를 본다.|
|A|수평 나사를 돌려 기포를 가운데에 맞춘다.|
|A-1|기포가 움직이지 않으면 관리자에게 알린다.|
|B|바람막이 문을 닫는다.|
|<2>@10 영점 맞추기|
|<2>표시가 안정될 때까지 기다린다.|
|A|영점 단추를 누른다.|
|B|표시가 0.0000 g인지 확인한다.|

|<2>Chapter 2. 측정|
|<2>Key Point|
|<2>시료는 실온에서 잰다.|
|<2>@20 시료 무게 재기|
|A|표시된 값을 기록지에 적는다.|

|<2>Chapter 3.|
|<2>Key Point|
|<2>마른 천만 쓴다.|
|<2>@30 저울판에 남은 시료가 없어야 한다.|
|A|저울판을 마른 천으로 닦는다.|
|B|쓴 천을 지정된 통에 버린다.|
""",
                """
|<2>Chapter 1. Preparation|
|<2>Key Point|
|<2>Wear protective equipment and clear the area around the balance.|
|<2>@50 Check the balance level|
|<2>Look at the level indicator of Instrument X.|
|A|Turn the leveling feet until the bubble is centered.|
|A-1|Tell the supervisor if the bubble does not move.|
|B|Close the draft shield doors.|
|<2>@50 Zero the balance|
|<2>Wait until the display is stable.|
|A|Press the zero key.|
|B|Confirm that the display shows 0.0000 g.|

|<2>Chapter 2. Measurement|
|<2>Key Point|
|<2>Weigh the sample at room temperature.|
|<2>@60 Weigh the sample|
|A|Write the displayed value on the record sheet.|

|<2>Chapter 3.|
|<2>Key Point|
|<2>Use dry wipes only.|
|<2>@70 No sample may remain on the pan.|
|A|Wipe the pan with a dry wipe.|
|B|Discard the used wipe in the designated bin.|
""",
            ),
        ),
        """
# Document Information
# Process Flow
# Instruction
1 준비
1.1 저울 수평 확인
  1. 수평 나사를 돌려 기포를 가운데에 맞춘다.
    1. 기포가 움직이지 않으면 관리자에게 알린다.
  2. 바람막이 문을 닫는다.
1.2 영점 맞추기
  1. 영점 단추를 누른다.
  2. 표시가 0.0000 g인지 확인한다.
2 측정
2.1 시료 무게 재기
  1. 표시된 값을 기록지에 적는다.
3 정리
  1. 저울판에 남은 시료가 없어야 한다.
  1. 저울판을 마른 천으로 닦는다.
  2. 쓴 천을 지정된 통에 버린다.
# Appendix 1. 점검표
# Process Flow
# Instruction
1 Preparation
1.1 Check the balance level
  1. Turn the leveling feet until the bubble is centered.
    1. Tell the supervisor if the bubble does not move.
  2. Close the draft shield doors.
1.2 Zero the balance
  1. Press the zero key.
  2. Confirm that the display shows 0.0000 g.
2 Measurement
2.1 Weigh the sample
  1. Write the displayed value on the record sheet.
3 Cleanup
  1. No sample may remain on the pan.
  1. Wipe the pan with a dry wipe.
  2. Discard the used wipe in the designated bin.
# Appendix 1. Checklist
# Document Relationships
""",
        header="Work Instruction",
    ),
    "wi_chapter_letters": NumberCase(
        _wi(
            "WI-QA-0301", ("합성 작업대 정리", "Synthetic bench cleanup"),
            """
|v국문|1|정리|
|^|2|기록|
|vEnglish|1|Cleanup|
|^|2|Records|
""",
            (
                """
|<2>Chapter 1. 정리|
|<2>Key Point|
|<2>마른 천만 쓴다.|
|A|작업대를 마른 천으로 닦는다.|
|A-1|얼룩이 남으면 다시 닦는다.|
|A|닦은 자리를 눈으로 확인한다.|
|B|쓴 천을 지정된 통에 버린다.|

|<2>Chapter 2. 기록|
|<2>@20 기록지 쓰기|
|<2>기록지를 꺼낸다.|
|A|날짜와 이름을 적는다.|
|B|서명한다.|
""",
                """
|<2>Chapter 1. Cleanup|
|<2>Key Point|
|<2>Use dry wipes only.|
|A|Wipe the bench with a dry wipe.|
|A-1|Wipe again if a stain remains.|
|A|Check the wiped area by eye.|
|B|Discard the used wipe in the designated bin.|

|<2>Chapter 2. Records|
|<2>@60 Fill in the record|
|<2>Take out the record sheet.|
|A|Write the date and name.|
|B|Sign it.|
""",
            ),
        ),
        """
# Document Information
# Process Flow
# Instruction
1 정리
  1. 작업대를 마른 천으로 닦는다.
    1. 얼룩이 남으면 다시 닦는다.
  1. 닦은 자리를 눈으로 확인한다.
  2. 쓴 천을 지정된 통에 버린다.
2 기록
2.1 기록지 쓰기
  1. 날짜와 이름을 적는다.
  2. 서명한다.
# Appendix 1. 점검표
# Process Flow
# Instruction
1 Cleanup
  1. Wipe the bench with a dry wipe.
    1. Wipe again if a stain remains.
  1. Check the wiped area by eye.
  2. Discard the used wipe in the designated bin.
2 Records
2.1 Fill in the record
  1. Write the date and name.
  2. Sign it.
# Appendix 1. Checklist
# Document Relationships
""",
        header="Work Instruction",
    ),
    "wi_front_tables": NumberCase(
        _wi(
            "WI-QA-0302", ("합성 시료 보관", "Synthetic sample storage"),
            """
|v국문|N/A|공정 흐름|
|^|1|보관|
|^|Appendix 1|점검표|
|vEnglish|N/A|Process flow|
|^|1|Storage|
|^|Appendix 1|Checklist|
""",
            (
                """
|<2>Chapter 1. 보관|
|<2>Key Point|
|<2>온도를 지킨다.|
|<2>@10 보관함 넣기|
|<2>라벨을 확인한다.|
|A|시료를 선반에 둔다.|
""",
                """
|<2>Chapter 1. Storage|
|<2>Key Point|
|<2>Keep the temperature.|
|<2>@50 Put into the storage unit|
|<2>Check the label.|
|A|Place the sample on the shelf.|
""",
            ),
        ),
        """
# Document Information
# Process Flow
# Instruction
1 보관
1.1 보관함 넣기
  1. 시료를 선반에 둔다.
# Appendix 1. 점검표
# Process Flow
# Instruction
1 Storage
1.1 Put into the storage unit
  1. Place the sample on the shelf.
# Appendix 1. Checklist
# Document Relationships
""",
        header="Work Instruction",
    ),
}
