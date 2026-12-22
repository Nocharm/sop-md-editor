"""시험 흐름도 — SOP에 나올 법한 합성 글(여섯 + 몇 가지)과 고정 씨앗으로 만드는 무작위 그래프. F2의 골든 시험도 같은 글을 쓸 수 있다."""

import random

from app.dialect.flowchart.types import Arrow, Box, Flowchart

CASES = {
"1-line6": '''flowchart TD
    A(["시작"])
    B["원료 입고 확인"]
    C["라벨 대조"]
    D["칭량실 청소 상태 확인"]
    E["원료 칭량"]
    F(["기록 후 종료"])
    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
''',
"2-branch-merge": '''flowchart TD
    A(["시작"])
    B["원료 시험성적서 확인"]
    C{"기준에 적합한가?"}
    D["적합 라벨 부착"]
    E["부적합 라벨 부착 후 격리"]
    F["보관 창고로 이동"]
    G(["종료"])
    A --> B
    B --> C
    C -->|"예"| D
    C -->|"아니오"| E
    D --> F
    E --> F
    F --> G
''',
"3-loop-back": '''flowchart TD
    A(["시작"])
    B["혼합기 가동 (30분, 25 rpm)"]
    C["검체 채취"]
    D{"함량 균일성 적합?"}
    E["추가 혼합 5분"]
    F["배출"]
    G(["종료"])
    A --> B
    B --> C
    C --> D
    D -->|"예"| F
    D -->|"아니오"| E
    E --> C
    F --> G
''',
"4-three-decisions": '''flowchart TD
    A(["일탈 발생"])
    B["일탈 보고서 작성"]
    C{"제품 품질에 영향이 있는가?"}
    D{"재발 가능성이 있는가?"}
    E{"다른 배치에도 영향이 있는가?"}
    F["경미 일탈로 종결"]
    G["교육 후 종결"]
    H["해당 배치만 격리"]
    I["전체 배치 격리 및 CAPA"]
    J(["품질부서 승인"])
    A --> B
    B --> C
    C -->|"아니오"| F
    C -->|"예"| D
    D -->|"아니오"| G
    D -->|"예"| E
    E -->|"아니오"| H
    E -->|"예"| I
    F --> J
    G --> J
    H --> J
    I --> J
''',
"5-long-korean": '''flowchart TD
    A(["작업 시작 전 작업자는 복장과 개인보호구를 확인한다"])
    B["칭량실의 온도가 20~25℃, 상대습도가 60% 이하인지 확인하고 기록지에 측정값과 측정 시각을 적는다"]
    C{"온도 · 습도가 모두 기준 안에 있고 저울의 일일 점검이 끝났는가?"}
    D["저울에 용기를 올리고 영점을 맞춘 다음 원료를 천천히 덜어 목표량의 ±0.5% 이내로 칭량한다"]
    E["작업을 멈추고 시설 담당자에게 알린 뒤 공조 설비가 정상으로 돌아올 때까지 기다린다"]
    F(["칭량 기록지에 서명하고 확인자에게 넘긴다"])
    A --> B
    B --> C
    C -->|"모두 기준 이내"| D
    C -->|"하나라도 벗어남"| E
    E --> B
    D --> F
''',
"6-25-boxes": '''flowchart TD
    n1(["변경 요청 접수"])
    n2["요청서 내용 확인"]
    n3{"내용이 충분한가?"}
    n4["요청자에게 보완 요청"]
    n5["변경 번호 부여"]
    n6{"품질 영향 평가 필요?"}
    n7["영향 평가팀 구성"]
    n8["평가 실시"]
    n9{"허가 사항 변경인가?"}
    n10["허가 담당부서 검토"]
    n11["허가 변경 신청"]
    n12{"승인되었는가?"}
    n13["변경 반려 통보"]
    n14(["종결(반려)"])
    n15["변경 계획 수립"]
    n16["관련 부서 회람"]
    n17{"이의가 있는가?"}
    n18["계획 수정"]
    n19["품질부서 승인"]
    n20["변경 실시"]
    n21["관련 SOP 개정"]
    n22["작업자 교육"]
    n23{"유효성 확인 적합?"}
    n24["추가 조치 실시"]
    n25(["종결"])
    n1 --> n2
    n2 --> n3
    n3 -->|"예"| n5
    n3 -->|"아니오"| n4
    n4 --> n2
    n5 --> n6
    n6 -->|"예"| n7
    n6 -->|"아니오"| n15
    n7 --> n8
    n8 --> n9
    n9 -->|"예"| n10
    n9 -->|"아니오"| n15
    n10 --> n11
    n11 --> n12
    n12 -->|"예"| n15
    n12 -->|"아니오"| n13
    n13 --> n14
    n15 --> n16
    n16 --> n17
    n17 -->|"예"| n18
    n18 --> n16
    n17 -->|"아니오"| n19
    n19 --> n20
    n20 --> n21
    n21 --> n22
    n22 --> n23
    n23 -->|"예"| n25
    n23 -->|"아니오"| n24
    n24 --> n23
''',
"7-LR": '''flowchart LR
    A(["시작"])
    B["원료 칭량"]
    C["혼합"]
    D{"균일성 적합?"}
    E["타정"]
    F(["포장"])
    G["재혼합"]
    A --> B
    B --> C
    C --> D
    D -->|"예"| E
    D -->|"아니오"| G
    G --> C
    E --> F
''',
"8-3way-source": '''flowchart TD
    A(["민원 접수"])
    B{"민원 종류"}
    C["품질 민원 조사"]
    D["배송 민원 처리"]
    E["단순 문의 답변"]
    F["원인 분석"]
    G["조치"]
    H(["회신 및 종결"])
    R["보관 검체"]
    A --> B
    B -->|"품질"| C
    B -->|"배송"| D
    B -->|"문의"| E
    C --> F
    R --> F
    F --> G
    G --> H
    D --> H
    E --> H
''',
"9-manual": '''flowchart TD
    %% grid A:1,2 B:2,2 C:3,1 D:3,3 E:4,2
    A(["시작"])
    B{"원료 종류"}
    C["분말 칭량"]
    D["액체 칭량"]
    E["혼합"]
    F(["종료"])
    A --> B
    B -->|"분말"| C
    B -->|"액체"| D
    C --> E
    D --> E
    E --> F
''',
}


KO_WORDS = "원료 칭량 확인 후 기록지에 서명하고 품질부서 승인을 받는다 온도 습도 기준 이내 부적합 라벨 부착 격리 보관 배출 혼합 검체 채취".split()
EN_WORDS = "Check the balance and record each measured weight within limits then sign off by QA before release material".split()


def make_words(rng: random.Random, low: int, high: int) -> str:
    words = rng.choice((KO_WORDS, EN_WORDS))
    return " ".join(rng.choice(words) for _ in range(rng.randint(low, high)))


def make_structured_flowchart(rng: random.Random, count: int) -> Flowchart:
    """본줄 + 판단 갈래 + 합류 + 되돌아감 — 짜임 있는 무작위 그래프."""
    boxes = [Box("n0", "terminal", "시작")]
    arrows: list[Arrow] = []
    main = ["n0"]
    while len(boxes) < count:
        box_id = f"n{len(boxes)}"
        kind = "decision" if rng.random() < 0.3 and len(main) > 1 else "process"
        boxes.append(Box(box_id, kind, make_words(rng, 1, 9)))
        previous = next(box for box in boxes if box.id == main[-1])
        arrows.append(Arrow(previous.id, box_id, "예" if previous.kind == "decision" else ""))
        main.append(box_id)
        if kind == "decision" and len(boxes) < count:
            side = f"n{len(boxes)}"
            boxes.append(Box(side, "process", make_words(rng, 1, 7)))
            arrows.append(Arrow(box_id, side, rng.choice(("아니오", "No", make_words(rng, 1, 3)))))
            if rng.random() < 0.4:
                arrows.append(Arrow(side, rng.choice(main[:-1])))
    return Flowchart(rng.choice(("TD", "LR")), tuple(boxes), tuple(arrows))


# 읽을 때 다르게 해석될 수 있는 조각 — 따옴표 · 글자 코드 · 태그 · 글자 참조 · 괄호 · 화살표 · 주석 · 낱말
HARD_PIECES = ['"', "#3;", "#quot;", "<b>", "&lt;", "\\n", "`", "글", " ", "\n", "a", "&", "#", ";", "|", "<", ">", "%%", "©", "&copy", "&#13;", "#13;", "&#x41;", "#x0d;", "(", ")", "[", "]", "{", "}", "-->", "--", "end", "style", "classDef", "@", ":", ":::", "~~~"]


def make_hard_text(rng: random.Random) -> str:
    """까다로운 글 하나(줄 양 끝 빈칸 없음, 한 글자 이상)."""
    joined = "".join(rng.choice(HARD_PIECES) for _ in range(rng.randint(1, 9)))
    text = "\n".join(line.strip() for line in joined.split("\n"))
    return text if text.strip("\n ") else "x"
