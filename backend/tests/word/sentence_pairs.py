"""지어낸 번역 짝 — 절차서에 흔한 조항 이름과 문장. 무엇이 무엇의 번역인지 아는 두 언어 문서를 씨앗으로 만들 때 쓴다(글은 두 언어 모두 하나씩뿐이다)."""

import random
from collections.abc import Sequence

from tests.word import docx_factory as f

Pair = tuple[str, str]  # (국문, 영문)

TITLES: tuple[Pair, ...] = (
    ("칭량", "Weighing"), ("세척", "Cleaning"), ("점검", "Inspection"), ("교정", "Calibration"), ("보관", "Storage"), ("폐기", "Disposal"), ("측정", "Measurement"), ("조립", "Assembly"),
    ("분해", "Disassembly"), ("멸균", "Sterilization"), ("이송", "Transfer"), ("배출", "Drain"), ("시료 채취", "Sampling"), ("일탈 처리", "Deviation handling"), ("일일 점검", "Daily check"),
    ("장비 설치", "Equipment installation"), ("필터 교체", "Filter change"), ("경보 확인", "Alarm check"), ("라벨 붙이기", "Labeling"), ("반납", "Return"),
)
SENTENCES: tuple[Pair, ...] = (
    ("장갑과 보안경을 쓴다.", "Wear gloves and goggles."), ("바닥의 물기를 닦는다.", "Wipe up any water on the floor."), ("비상구를 막지 않는다.", "Do not block the emergency exit."),
    ("저울판을 마른 천으로 닦는다.", "Wipe the pan with a dry cloth."), ("시료를 저울판에 올린다.", "Place the sample on the pan."), ("쓴 도구를 제자리에 둔다.", "Put the used tools back in place."),
    ("값을 기록지에 적는다.", "Write the value on the record sheet."), ("수평계를 확인한다.", "Check the level indicator."), ("화면의 값을 읽는다.", "Read the displayed value."),
    ("담당자가 기록을 확인한다.", "The person in charge checks the record."), ("밸브를 천천히 연다.", "Open the valve slowly."), ("밸브를 잠근다.", "Close the valve."),
    ("탱크를 비운다.", "Empty the tank."), ("덮개를 닫는다.", "Close the cover."), ("문을 잠근다.", "Lock the door."), ("필터를 새것으로 바꾼다.", "Replace the filter with a new one."),
    ("호스를 연결한다.", "Connect the hose."), ("압력계를 읽는다.", "Read the pressure gauge."), ("펌프를 켠다.", "Start the pump."), ("펌프를 끈다.", "Stop the pump."),
    ("라벨을 붙인다.", "Attach the label."), ("기록지에 서명한다.", "Sign the record sheet."), ("품질 부서에 알린다.", "Notify the quality unit."), ("용액을 섞는다.", "Mix the solution."),
    ("용액을 거른다.", "Filter the solution."), ("시료를 냉장고에 넣는다.", "Put the sample in the refrigerator."), ("시료를 꺼낸다.", "Take out the sample."), ("표시등이 꺼졌는지 본다.", "See that the lamp is off."),
    ("작업대를 비운다.", "Clear the bench."), ("두 사람이 함께 든다.", "Lift it in pairs."), ("로터를 빼낸다.", "Remove the rotor."), ("챔버가 마를 때까지 둔다.", "Leave the chamber until it is dry."),
    ("금이 간 유리는 쓰지 않는다.", "Do not use cracked glassware."), ("손을 씻는다.", "Wash your hands."), ("환기 장치를 켠다.", "Turn on the ventilation."), ("시험이 끝나면 전원을 끈다.", "Switch off the power after the test."),
    ("전원을 켜고 30분 동안 예열한다.", "Switch on the power and warm it up for 30 minutes."), ("버튼을 3초 동안 누른다.", "Hold the button for 3 seconds."), ("온도를 25 °C로 맞춘다.", "Set the temperature to 25 °C."),
    ("70 % 에탄올로 표면을 닦는다.", "Wipe the surface with 70 % ethanol."), ("기록은 5년 동안 보관한다.", "Keep the record for 5 years."), ("START 단추를 누른다.", "Press the START button."),
    ("Instrument X의 전원을 끈다.", "Switch off Instrument X."), ("FRM-QA-0007에 결과를 적는다.", "Write the result in FRM-QA-0007."), ("압력이 0.5 bar 아래인지 본다.", "Check that the pressure is below 0.5 bar."),
    ("시료 2개를 한 번에 재지 않는다.", "Do not weigh 2 samples at a time."), ("통 4개에 나누어 담는다.", "Divide it into 4 containers."), ("QA 담당자가 매월 기록을 검토한다.", "The QA reviewer checks the records every month."),
)
PLAIN = tuple((ko, en) for ko, en in SENTENCES if not any(char.isascii() and char.isalnum() for char in ko))  # 수도 이름도 없는 짧은 문장 — 견줄 것이 길이뿐이다

Clause = tuple[Pair, list[Pair]]  # (제목, 줄들)


def draw_clauses(rng: random.Random, count: int, lines: tuple[int, int], pool: Sequence[Pair] = SENTENCES) -> list[Clause]:
    """조항 count개 — 줄 수는 lines 사이에서 고르고, 글은 되풀이하지 않는다."""
    sizes = [rng.randint(*lines) for _ in range(count)]
    texts = iter(rng.sample(pool, sum(sizes)))
    return [(title, [next(texts) for _ in range(size)]) for title, size in zip(rng.sample(TITLES, count), sizes, strict=True)]


def write_heading(text: str) -> str:
    return f.p(text, "Heading1")


def write_sets(ko: Sequence[tuple[str, Sequence[str]]], en: Sequence[tuple[str, Sequence[str]]], *, order: str = "ko") -> str:
    """두 세트의 본문 — 조항마다 (번호까지 쓴 제목, 줄들)."""
    sides = ["".join(write_heading(title) + "".join(map(f.p, lines)) for title, lines in side) for side in (ko, en)]
    return "".join(sides if order == "ko" else sides[::-1])
