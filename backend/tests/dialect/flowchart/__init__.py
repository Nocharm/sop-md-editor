"""흐름도 시험 도우미 — 벽시계 대신 일의 양을 센다."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import ModuleType
from unittest import mock


@contextmanager
def count_calls(module: ModuleType, name: str) -> Iterator[Callable[[], int]]:
    """module.name이 불린 횟수를 읽는 함수를 준다. 시간으로 재면 시험을 여럿 돌리는 기계에서 흔들리지만 횟수는 어디서나 같다."""
    real = getattr(module, name)
    count = 0

    def counted(*args: object) -> object:
        nonlocal count
        count += 1
        return real(*args)

    with mock.patch.object(module, name, counted):
        yield lambda: count
