"""API 경계의 행 id — 표의 id 칸은 32비트 Integer라 그보다 큰 값은 Postgres가 DataError(500)로 거절한다. 경계에서 422(비교 ref는 404)로."""

from typing import Annotated

from fastapi import Path
from pydantic import Field

MAX_ROW_ID = 2_147_483_647  # Postgres integer 상한 — id 칸을 BigInteger로 바꾸면 함께 올린다

PathId = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]  # 경로의 문서 · 판 · 기록 id
BodyId = Annotated[int, Field(ge=1, le=MAX_ROW_ID)]  # 본문의 id 칸


def is_row_id(value: int) -> bool:
    """글에서 읽은 id(비교 ref 등)가 표에 있을 수 있는 값인지."""
    return 1 <= value <= MAX_ROW_ID
