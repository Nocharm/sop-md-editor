"""AI 사용량 — 호출마다 ai_calls 한 줄 쓰기 · 30일 지나면 지우기 · 관리 화면용 모아 보기. 글 · 주소 · 토큰은 없고 수와 까닭 코드뿐."""

import logging
import statistics
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import time as day_time

from sqlalchemy import delete, select, update

from app import clock
from app.ai.models import KEEP_DAYS, AiCall
from app.clock import as_kst
from app.db import SessionLocal

logger = logging.getLogger(__name__)

PURGE_EVERY_SECONDS = 6 * 3600  # 줄을 쓸 때 이만큼 지났으면 묵은 줄도 지운다 — 기동 때만 지우면 몇 달 도는 서버에 쌓인다
_last_purge_at: float | None = None


@dataclass(frozen=True)
class CallRecord:
    login_id: str
    feature: str
    model: str
    code: str
    duration_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    pieces: int = 0


@dataclass
class FeatureUse:
    feature: str
    calls: int = 0
    items: int = 0
    tokens: int = 0
    failed: Counter[str] = field(default_factory=Counter)
    durations: list[int] = field(default_factory=list)

    @property
    def median_ms(self) -> int | None:
        return round(statistics.median(self.durations)) if self.durations else None


async def record_call(record: CallRecord) -> int | None:
    """한 줄 쓰고 id를 돌려준다 — 못 쓰면 None(기록 때문에 사람의 일이 실패하면 안 된다, 로그에는 예외 이름만). 짧은 세션이라 부르는 동안 연결을 잡지 않는다."""
    try:
        async with SessionLocal() as session:
            row = AiCall(
                login_id=record.login_id,
                feature=record.feature,
                model=record.model,
                code=record.code,
                duration_ms=record.duration_ms,
                prompt_tokens=record.prompt_tokens,
                completion_tokens=record.completion_tokens,
                pieces=record.pieces,
            )
            session.add(row)
            await session.commit()
            call_id = row.id
    except Exception as exc:  # noqa: BLE001 -- 사용량을 못 써도 호출 결과는 그대로 돌려준다
        logger.warning("AI call record failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
        return None
    await _purge_if_due()
    return call_id


async def note_failures(call_id: int | None, reasons: dict[str, int]) -> None:
    """부르는 쪽이 센 "못 쓴 조각"의 까닭별 수를 그 줄에 더한다 — 글 없이 코드와 수만(A4 · A6이 답을 확인한 뒤 부른다)."""
    if call_id is None or not reasons:
        return
    try:
        async with SessionLocal() as session:
            await session.execute(update(AiCall).where(AiCall.id == call_id).values(failed=dict(reasons)))
            await session.commit()
    except Exception as exc:  # noqa: BLE001 -- 위와 같다
        logger.warning("AI call note failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})


async def purge_old_calls() -> int:
    """KEEP_DAYS보다 오래된 줄을 지우고 수를 돌려준다."""
    global _last_purge_at
    _last_purge_at = time.monotonic()
    async with SessionLocal() as session:
        result = await session.execute(delete(AiCall).where(AiCall.created_at < clock.now() - timedelta(days=KEEP_DAYS)))
        await session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]  # DML 결과의 rowcount


async def _purge_if_due() -> None:
    if _last_purge_at is not None and time.monotonic() - _last_purge_at < PURGE_EVERY_SECONDS:
        return
    try:
        await purge_old_calls()
    except Exception as exc:  # noqa: BLE001 -- 지우기가 실패해도 호출은 계속(다음 줄 쓸 때 다시)
        logger.warning("AI call purge failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})


async def read_feature_uses() -> list[FeatureUse]:
    """최근 KEEP_DAYS일을 기능마다 모은다 — 호출 수 · 물은 조각 수 · 토큰 · 걸린 시간의 가운데값 · 까닭별 수(부른 줄의 결과 코드와 조각 까닭을 같이)."""
    async with SessionLocal() as session:
        rows = (await session.execute(
            select(AiCall.feature, AiCall.code, AiCall.duration_ms, AiCall.pieces, AiCall.prompt_tokens, AiCall.completion_tokens, AiCall.failed)
            .where(AiCall.created_at >= clock.now() - timedelta(days=KEEP_DAYS))
        )).all()
    uses: dict[str, FeatureUse] = {}
    for feature, code, duration_ms, pieces, prompt_tokens, completion_tokens, failed in rows:
        use = uses.setdefault(feature, FeatureUse(feature))
        use.calls += 1
        if code != "busy":  # 자리가 없어 모델에 묻지 않은 줄의 조각은 물은 조각이 아니다
            use.items += pieces
        use.tokens += (prompt_tokens or 0) + (completion_tokens or 0)
        if code != "busy":  # 모델에 묻지 않은 줄의 0ms가 가운데값을 끌어내리지 않게
            use.durations.append(duration_ms)
        if code not in ("ok", "disconnected"):  # 사람이 멈춘 것은 모델의 실패가 아니다
            use.failed[code] += 1
        for reason, count in (failed or {}).items():
            use.failed[reason] += int(count)
    return sorted(uses.values(), key=lambda use: use.feature)


async def read_daily_calls(days: int) -> list[int]:
    """최근 며칠 동안 날마다 부른 수, 오래된 날부터 — read_feature_uses의 calls와 같은 줄을 센다."""
    today = clock.now().date()
    shown = [today - timedelta(days=back) for back in reversed(range(days))]
    since = datetime.combine(shown[0], day_time.min, tzinfo=clock.KST)
    async with SessionLocal() as session:
        moments = await session.scalars(select(AiCall.created_at).where(AiCall.created_at >= since))
        calls = Counter(as_kst(moment).date() for moment in moments)
    return [calls[day] for day in shown]


async def read_model_median_ms(model: str) -> int | None:
    """한 모델이 답하는 데 보통 걸리는 시간 — 최근 KEEP_DAYS일에 답한 호출의 가운데값. 답한 적이 없으면 None."""
    async with SessionLocal() as session:
        query = select(AiCall.duration_ms).where(AiCall.model == model, AiCall.code == "ok", AiCall.created_at >= clock.now() - timedelta(days=KEEP_DAYS))
        durations = (await session.scalars(query)).all()
    return round(statistics.median(durations)) if durations else None


async def read_model_last_results(model: str) -> tuple[datetime | None, tuple[datetime, str] | None]:
    """한 모델의 마지막 성공 시각과 마지막 실패(시각, 코드) — 기록에서. 없으면 None."""
    async with SessionLocal() as session:
        ok_at = await session.scalar(select(AiCall.created_at).where(AiCall.model == model, AiCall.code == "ok").order_by(AiCall.id.desc()).limit(1))
        failed = (await session.execute(
            select(AiCall.created_at, AiCall.code).where(AiCall.model == model, AiCall.code.not_in(("ok", "busy", "disconnected"))).order_by(AiCall.id.desc()).limit(1)
        )).first()
    return ok_at, (failed[0], failed[1]) if failed else None
