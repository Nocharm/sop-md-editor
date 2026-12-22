"""번역이 정해진 이름과 낱말 — 두 글이 서로의 번역인지 보는 근거로만 쓴다(D59). 글을 옮기지 않고, 여기 없는 낱말은 아무 근거도 되지 않는다.

길이 · 수 · 영어 이름만으로는 짧은 문장이 이어진 조항에서 어느 줄이 어느 줄의 번역인지 모른다. 절차서에 흔한 낱말 몇십 개가 그런 자리를 꽤 가른다. 표에는 거의 한 가지로
옮기는 낱말만 둔다 — "확인" · "사용"처럼 여러 말로 옮기는 것을 넣으면 멀쩡한 짝이 어긋나 보인다.
"""

import re
from collections.abc import Mapping

# 흔한 장 이름 — 같은 줄이면 번역이 확실하고, 다른 줄이면("범위" · "Responsibilities") 번호가 같아도 짝이 아니다
_SECTION_NAMES = (
    ("목적", "purpose", "objective", "objectives", "aim"), ("범위", "적용범위", "scope"),
    ("개요", "서론", "일반", "일반사항", "일반요구사항", "introduction", "overview", "general", "generalrequirements"),
    ("정의", "용어", "용어정의", "용어의정의", "definition", "definitions", "terms", "termsanddefinitions"), ("약어", "abbreviation", "abbreviations"),
    ("책임", "책임과권한", "책임및권한", "역할과책임", "responsibility", "responsibilities", "rolesandresponsibilities"), ("정책", "policy"), ("안전", "safety"),
    ("준비", "preparation"), ("준비물", "재료", "materials"), ("절차", "작업절차", "procedure", "procedures"), ("기록", "record", "records"),
    ("참고", "참고문헌", "참고문서", "관련문서", "reference", "references", "relateddocuments", "documentrelationships"),
    ("첨부", "붙임", "부록", "attachment", "attachments", "appendix", "appendices"), ("서식", "양식", "form", "forms"),
    ("개정이력", "변경이력", "revisionhistory", "changehistory", "documentchangehistory"),
)
_SECTIONS = {name: index for index, names in enumerate(_SECTION_NAMES, start=1) for name in names}

# 국문 낱말 = 영문 낱말 — 국문은 뒤에 조사나 다른 말이 붙어도 되고, 영문은 _ENDINGS까지, *로 끝나면 그 글자로 시작하는 말 모두.
# ~는 여러 말로 옮기거나 다른 뜻으로도 쓰는 말 — 두 글에 다 있으면 짝의 근거지만, 한쪽에만 있다고 어긋난 것은 아니다("Record the value" · "값을 적는다")
_WORDS = """
밸브=valve; 펌프=pump; 탱크=tank; 필터=filter; 호스,튜브=hose,tube,tubing; 배관=pipe,piping; 노즐=nozzle; 챔버=chamber; 로터=rotor; 덮개,뚜껑=lid,cap,~cover; 저울판=pan; 저울=balance,scale;
스위치=~switch; 단추,버튼=button,~key; ~화면=screen,~display; ~표시등=lamp,~light,~indicator; 경보,알람=alarm; ~용기=~container,~vessel,~bottle; ~장비,~기기=~equipment,~instrument,~device,~unit;
~부품=~part,~component; 라벨=label; ~전원=~power,~switch,~turn; 온도=temperature; 습도=humidity; 압력=pressure; 속도=speed; ~무게=weigh,~weight; ~분동=~weight; 시료,검체=sample,sampling,specimen;
시약=reagent; 용액=solution; ~정제수=~water; 에탄올,알코올=ethanol,alcohol; 제품=product; ~원료=~material; 장갑=glove; 보안경=goggle,glasses; ~보호구=~ppe,~protecti*; 바닥=floor,~bottom;
~수평=~level; ~기록=~record,~log,~write,~written; ~문서=~document; ~양식,~서식=~form; ~절차=~procedure; 서명=sign,signature; 승인=approv*; 검토=review,reviewer; 교육=train; 품질=quality;
~담당자,~책임=~person,~owner,~charge,~responsib*; ~작업자=~operator,~worker; ~관리자=~supervisor,~manager,~administrator; 시험실,실험실=laborator*,lab; ~시험=~test; ~결과=~result;
세척,세정,청소,닦,씻,헹=clean,wash,rinse,rinsing,wipe,wiping; 소독=disinfect*,sanitiz*; 멸균=steriliz*,autoclav*; ~점검,~검사=~check,~inspect*; ~측정=~measur*; 교정=calibrat*;
~보관=~store,~storage,~storing,~keep,~kept,~retain; 폐기,버리,버린,버려=dispos*,discard,waste; ~설치=~install*; ~교체=~replac*,~change,~changing; ~매일=~daily; ~매주=~week,~weekly;
~매월=~month,~monthly; ~매년=~annual*,~year,~yearly
"""
_ENDINGS = frozenset(("", "s", "es", "d", "ed", "ing"))
_TOKEN_RE = re.compile(r"[a-z]{2,40}")

Words = Mapping[int, frozenset[str]]  # 표의 몇째 줄 → 글에 있던 낱말


def _load_words() -> tuple[dict[str, list[int]], dict[str, list[int]], frozenset[str]]:
    """(국문 낱말, 영문 낱말 → 표의 몇째 줄인가, ~가 붙은 말) — "switch"처럼 두 줄에 있는 말도 있다."""
    sides: tuple[dict[str, list[int]], dict[str, list[int]]] = ({}, {})
    loose: set[str] = set()
    for index, entry in enumerate(_WORDS.split(";")):
        for side, words in zip(sides, entry.split("="), strict=True):
            for item in words.split(","):
                word = item.strip().removeprefix("~")
                side.setdefault(word, []).append(index)
                if item.strip().startswith("~"):
                    loose.add(word)
    return *sides, frozenset(loose)


_KO_WORDS, _EN_WORDS, _LOOSE_WORDS = _load_words()
_KO_RE = re.compile("|".join(sorted(_KO_WORDS, key=len, reverse=True)))  # 긴 것부터 — "저울판"은 저울이 아니다


def get_section(text: str) -> int:
    """흔한 장 이름의 뜻 — 두 언어에서 같은 수, 모르는 이름이면 0. "목적 (Purpose)"는 어느 쪽으로 보아도 같다."""
    return next((section for part in (text, *re.split(r"[()\[\]/|]", text)) if (section := _SECTIONS.get("".join(part.split()).casefold(), 0))), 0)


def find_words(text: str, *, is_ko: bool) -> Words:
    """글에 있는 표의 낱말."""
    known = _KO_WORDS if is_ko else _EN_WORDS
    found: dict[int, set[str]] = {}
    for word in _KO_RE.findall(text) if is_ko else filter(None, map(_find_entry, _TOKEN_RE.findall(text.casefold()))):
        for index in known[word]:
            found.setdefault(index, set()).add(word)
    return {index: frozenset(words) for index, words in found.items()}


def _find_entry(token: str) -> str | None:
    """영어 낱말이 표의 어느 말인가 — "valves" · "calibration" → "valve" · "calibrat*". "pipette"는 pipe가 아니다."""
    for size in range(len(token), 1, -1):
        word = token[:size]
        if word in _EN_WORDS and token[size:] in _ENDINGS:
            return word
        if f"{word}*" in _EN_WORDS:
            return f"{word}*"
    return None


def compare_words(ko: Words, en: Words) -> str:
    """same(같은 낱말이 있다) · mixed(같은 것도, 저마다 다른 것도) · other(저마다 다른 것뿐) · alone(한쪽에만 있거나 ~인 말뿐이다) · ""(없다)."""
    if not ko or not en:
        return "alone" if ko or en else ""
    shared = ko.keys() & en.keys()
    is_apart = all(any(words - _LOOSE_WORDS for index, words in side.items() if index not in shared) for side in (ko, en))
    if shared:
        return "mixed" if is_apart else "same"
    return "other" if is_apart else "alone"
