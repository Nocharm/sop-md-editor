"""사용 세기 — 성공한 요청을 메모리에 모아 1분마다 usage_days에 더한다. 답이 나간 뒤에 세므로 요청은 기다리지 않고, 세기가 실패해도 답은 그대로다. 연습 문서에 한 일은 세지 않는다.

프로세스 안의 기억이다(backend는 워커 하나). 갑자기 죽으면 마지막 1분을 잃고, 다시 뜬 뒤 이어 쓰던 사람은 한 번 더 센다 — 얼마나 쓰는지를 보는 수라 그만큼은 괜찮다.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.dialects import postgresql, sqlite
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import clock
from app.db import SessionLocal, engine
from app.usage.features import FEATURE_BY_ROUTE, Feature
from app.usage.models import UsageDay
from app.usage.practice import is_about_practice

logger = logging.getLogger(__name__)

STRETCH = timedelta(minutes=10)  # 같은 사람이 같은 기능을 이 안에 다시 쓰면 이어서 쓴 것이라 한 번이다 — 화면 문구(usage.stretch)와 계약에도 적힌 길이다
WRITE_EVERY_SECONDS = 60.0  # 대시보드가 이만큼 늦고, 갑자기 죽으면 이만큼 잃는다
MAX_LOGIN_CHARS = 100  # usage_days.login_id의 폭 — 넘는 이름 하나가 섞이면 Postgres가 그 바퀴의 줄을 모두 거절한다

UseKey = tuple[date, str, Feature]


@dataclass
class Use:
    uses: int
    last_at: datetime


class UseCounter:
    """아직 쓰지 않은 수와, 이어서 쓴 것인지 볼 마지막 때."""

    def __init__(self) -> None:
        self._waiting: dict[UseKey, Use] = {}
        self._last_at: dict[tuple[str, Feature], datetime] = {}

    def add(self, login_id: str, feature: Feature, at: datetime) -> None:
        """한 번 썼다 — STRETCH 안에 이어 쓴 것이면 마지막 때만 옮긴다. 자정을 넘겨 이어 쓰면 새 날에도 한 번이다(그날 쓴 사람에 들게)."""
        last = self._last_at.get((login_id, feature))
        self._last_at[login_id, feature] = at
        is_same_stretch = last is not None and at - last <= STRETCH and last.date() == at.date()
        use = self._waiting.setdefault((at.date(), login_id, feature), Use(0, at))
        use.uses += 0 if is_same_stretch else 1
        use.last_at = at

    def take(self, at: datetime) -> dict[UseKey, Use]:
        """쓸 것을 모두 꺼낸다 — 이어 쓸 수 있는 때가 지난 사람은 잊는다."""
        taken, self._waiting = self._waiting, {}
        self._last_at = {key: last for key, last in self._last_at.items() if at - last <= STRETCH}
        return taken

    def put_back(self, taken: dict[UseKey, Use]) -> None:
        """쓰지 못한 것을 되돌린다 — 그사이 센 것이 있으면 거기에 더한다(때는 그쪽이 늦다)."""
        for key, use in taken.items():
            if (waiting := self._waiting.get(key)) is None:
                self._waiting[key] = use
            else:
                waiting.uses += use.uses


counter = UseCounter()


class UsageMiddleware:
    """답이 나간 뒤에 센다 — 성공(2xx)한 요청만, 누구인지는 인증(app/auth.py get_current_user)이 요청에 적어 둔 것으로."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # lifespan
            await self.app(scope, receive, send)
            return
        status = 0

        async def watch_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        await self.app(scope, receive, watch_status)
        if 200 <= status < 300:
            await count_request(scope)


async def count_request(scope: Scope) -> None:
    feature = FEATURE_BY_ROUTE.get((scope["method"], getattr(scope.get("route"), "path", "")))
    login_id = scope.get("state", {}).get("login_id")
    if feature is None or not login_id or len(login_id) > MAX_LOGIN_CHARS or await is_about_practice(scope.get("path_params", {})):
        return
    counter.add(login_id, feature, clock.now())


def build_upsert(dialect: str) -> postgresql.Insert | sqlite.Insert:
    """있는 줄에는 더하고 없으면 넣는다 — 두 DB가 같은 꼴(ON CONFLICT)을 저마다의 insert로 낸다."""
    table = UsageDay.__table__
    insert = postgresql.insert(table) if dialect == "postgresql" else sqlite.insert(table)
    return insert.on_conflict_do_update(
        index_elements=["day", "login_id", "feature"], set_={"uses": table.c.uses + insert.excluded.uses, "last_at": insert.excluded.last_at}
    )


async def write_uses() -> int:
    """모은 것을 표에 더하고 줄 수를 돌려준다. 못 쓰면 되돌려 두고 예외를 그대로 올린다."""
    taken = counter.take(clock.now())
    if not taken:
        return 0
    rows = [{"day": day, "login_id": login_id, "feature": feature, "uses": use.uses, "last_at": use.last_at} for (day, login_id, feature), use in taken.items()]
    try:
        async with SessionLocal() as session:
            await session.execute(build_upsert(engine.dialect.name), rows)
            await session.commit()
    except BaseException:  # 끊긴 것(CancelledError)도 — 앱을 내릴 때 lifespan이 고리를 끊은 뒤 한 번 더 쓴다
        counter.put_back(taken)
        raise
    return len(rows)


async def run_usage_round() -> None:
    """한 바퀴 — 못 써도 예외를 내지 않는다. 모은 것은 남아 다음 바퀴에 다시 쓴다."""
    try:
        await write_uses()
    except Exception as exc:  # noqa: BLE001 -- 한 바퀴의 실패가 고리나 앱을 내리는 일을 막지 않게
        logger.warning("usage write failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})


async def run_usage_loop() -> None:
    """lifespan이 띄우는 고리 — 끊기(CancelledError)로만 끝난다. 그때 남은 것은 lifespan이 run_usage_round로 마저 쓴다."""
    while True:
        await asyncio.sleep(WRITE_EVERY_SECONDS)
        await run_usage_round()
