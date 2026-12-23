"""어떤 요청을 어떤 기능으로 세나 — 메서드와 라우트 꼴에서 기능으로 가는 표. 정하는 곳은 여기 하나이고, 표에 없는 요청은 세지 않는다."""

from typing import Literal, get_args

Feature = Literal["write", "comment", "translate", "check", "suggest", "pdf", "flow", "word", "open"]
FEATURES: tuple[Feature, ...] = get_args(Feature)
SHOWN_FEATURES: tuple[Feature, ...] = tuple(feature for feature in FEATURES if feature != "open")  # open은 "쓴 사람"만 정한다 — 앱을 여는 것은 고른 기능이 아니다

FEATURE_BY_ROUTE: dict[tuple[str, str], Feature] = {
    ("GET", "/api/me"): "open",
    # 원문이 저장되는 길 — 편집기의 저장 · 되돌리기 · 한 문단 고치기 · 제안된 번역의 확인과 버리기
    ("PUT", "/api/revisions/{revision_id}/sources/{lang}"): "write",
    ("POST", "/api/revisions/{revision_id}/sources/{lang}/restore"): "write",
    ("PUT", "/api/revisions/{revision_id}/sources/{lang}/blocks/{block_id}/pieces"): "write",
    ("POST", "/api/revisions/{revision_id}/sources/{lang}/drafts"): "write",
    # 의견 · 답글 · 수정 제안을 남기거나 처리하는 길 — 반영(accept)은 원문도 저장하지만 의견을 쓴 것이다
    ("POST", "/api/revisions/{revision_id}/review/threads"): "comment",
    ("POST", "/api/review/threads/{thread_id}/messages"): "comment",
    ("PATCH", "/api/review/messages/{message_id}"): "comment",
    ("DELETE", "/api/review/messages/{message_id}"): "comment",
    ("POST", "/api/review/threads/{thread_id}/accept"): "comment",
    ("POST", "/api/review/threads/{thread_id}/unaccept"): "comment",
    ("POST", "/api/review/threads/{thread_id}/reject"): "comment",
    ("POST", "/api/review/threads/{thread_id}/resolve"): "comment",
    ("POST", "/api/review/threads/{thread_id}/reopen"): "comment",
    ("POST", "/api/ai/revisions/{revision_id}/draft"): "translate",
    ("POST", "/api/ai/revisions/{revision_id}/check"): "check",
    ("PATCH", "/api/ai/pair-checks/{check_id}"): "check",  # 점검이 의심한 문단을 "문제없음"으로 닫는 것
    ("POST", "/api/ai/revisions/{revision_id}/report"): "suggest",
    ("GET", "/api/revisions/{revision_id}/pdf"): "pdf",
    # 그리기 창을 여는 것 — 있던 흐름도는 parse, 새 흐름도는 draw로 시작한다. 그리는 동안의 draw는 이어 쓴 것이라 한 번이다
    ("POST", "/api/dialect/flowcharts/parse"): "flow",
    ("POST", "/api/dialect/flowcharts/draw"): "flow",
    ("POST", "/api/imports"): "word",
    ("POST", "/api/imports/for-revision/{revision_id}"): "word",
}
