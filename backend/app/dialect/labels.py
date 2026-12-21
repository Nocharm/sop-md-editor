"""상자(:::) 이름표 — 임시, 인쇄 꼴과 함께 바꾼다."""

CONTAINER_LABELS: dict[str, dict[str, str]] = {
    "why": {"en": "Why", "ko": "Why"},
    "note": {"en": "Note", "ko": "참고"},
    "warning": {"en": "Warning", "ko": "주의"},
}


def get_container_label(kind: str, lang: str) -> str:
    labels = CONTAINER_LABELS[kind]
    return labels.get(lang, labels["en"])  # 머리에 lang이 없거나 낯선 값이면 영어
