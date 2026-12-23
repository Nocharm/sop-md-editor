"""기능의 표 — 표의 길이 모두 앱에 있고(길의 이름을 바꾸면 말없이 세지 않게 된다), 기능마다 길과 화면 이름이 있다."""

from fastapi.routing import APIRoute

from app.main import app
from app.usage.features import FEATURE_BY_ROUTE, FEATURES, SHOWN_FEATURES
from tests.test_invariants import MESSAGE_TABLES, read_messages


def test_every_counted_route_is_a_route_of_the_app() -> None:
    routes = {(method, route.path) for route in app.routes if isinstance(route, APIRoute) for method in route.methods}
    gone = [f"{method} {path}" for method, path in FEATURE_BY_ROUTE if (method, path) not in routes]
    assert not gone, f"these are counted but no longer exist - fix app/usage/features.py: {gone}"


def test_every_feature_has_a_route_and_a_name_on_the_screen() -> None:
    assert set(FEATURE_BY_ROUTE.values()) == set(FEATURES)
    assert "open" not in SHOWN_FEATURES
    for table in MESSAGE_TABLES.values():
        messages = read_messages(table)
        assert [key for key in SHOWN_FEATURES if f"usage.feature.{key}" not in messages] == []
