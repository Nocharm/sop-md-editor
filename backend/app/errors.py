"""업무 규칙 거절 — 응답은 {"detail": {"code": ..., ...}}, 화면 문구는 rule.<code>."""

from typing import Any, NoReturn

from fastapi import HTTPException


def raise_rule(status: int, code: str, **context: str | int | list[dict[str, Any]]) -> NoReturn:
    raise HTTPException(status_code=status, detail={"code": code, **context})
