"""검토 시험 고정물 — 요청 하나가 던지는 질의 수를 센다."""

from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from sqlalchemy import event

from app.db import engine

CountQueries = Callable[[Callable[[], httpx2.Response]], tuple[httpx2.Response, int]]


@pytest.fixture
def count_queries() -> Iterator[CountQueries]:
    """부른 응답과 그동안 DB에 보낸 문장 수 — 행이 늘어도 질의가 늘지 않는지(N+1) 본다."""
    statements: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_rest: Any) -> None:
        statements.append(statement)

    def run(call: Callable[[], httpx2.Response]) -> tuple[httpx2.Response, int]:
        statements.clear()
        response = call()
        assert response.status_code == 200, response.text
        return response, len(statements)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    yield run
    event.remove(engine.sync_engine, "before_cursor_execute", record)
