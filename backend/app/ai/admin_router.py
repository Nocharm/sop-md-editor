"""관리자 AI API — 켜짐 · 설정 문제 · 모델마다 마지막 성공 · 실패 · 30일 사용량, 그리고 고정 글 한 번 시험. 전부 시스템 관리자만. 글 · 주소 · 토큰은 싣지 않는다."""

import time
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.ai import llm, usage
from app.ai.client import AiEndpoint
from app.ai.models import KEEP_DAYS
from app.clock import as_kst
from app.settings import settings
from app.sysadmin import require_sysadmin

router = APIRouter(prefix="/api/admin/ai", tags=["admin-ai"])

TEST_SYSTEM = (
    "You are a connection test. The user message holds one data block between two marker lines. "
    'Answer with a single JSON object and nothing else: {"items": [{"n": 1, "text": "ok"}]}'
)
TEST_PAYLOAD = {"items": [{"n": 1, "kind": "text", "text": "Connection test."}]}


class AiModelOut(BaseModel):
    name: str
    state: Literal["ok", "failed", "unused"]  # 가장 최근 결과 — unused는 부른 적이 없다
    median_ms: int | None  # 최근 days일에 답한 호출이 보통 걸린 시간
    last_ok_at: datetime | None
    last_failed_at: datetime | None
    last_code: str | None  # 마지막 실패의 코드


class AiUseOut(BaseModel):
    feature: str
    calls: int
    items: int  # 물은 조각 수
    failed: dict[str, int]  # 걸린 까닭별 수(호출의 결과 코드 + 못 쓴 조각의 까닭)
    median_ms: int | None
    tokens: int


class AiAdminOut(BaseModel):
    is_on: bool
    is_private_only: bool  # 공인 주소의 모델에는 글을 보내지 않는다(AI_ALLOW_PUBLIC_ADDRESS가 꺼져 있다)
    problems: list[str]
    models: list[AiModelOut]
    days: int
    uses: list[AiUseOut]


class AiTestIn(BaseModel):
    model: str | None = None


class AiTestOut(BaseModel):
    ok: bool
    code: str  # ok · off · bad_config · unknown_model · busy · timeout · refused · bad_reply
    model: str
    latency_ms: int


async def _read_model_row(endpoint: AiEndpoint, label: str) -> AiModelOut:
    ok_at, failed = await usage.read_model_last_results(label)
    failed_at, code = (as_kst(failed[0]), failed[1]) if failed else (None, None)
    seen_at, seen_code = llm.read_model_failure(endpoint)
    if seen_at is not None and (failed_at is None or seen_at > failed_at):
        failed_at, code = seen_at, seen_code
    last_ok_at = None if ok_at is None else as_kst(ok_at)
    is_failing = failed_at is not None and (last_ok_at is None or failed_at > last_ok_at)
    return AiModelOut(
        name=label,
        state="failed" if is_failing else "unused" if last_ok_at is None else "ok",
        median_ms=await usage.read_model_median_ms(label),
        last_ok_at=last_ok_at,
        last_failed_at=failed_at,
        last_code=code,
    )


@router.get("", response_model=AiAdminOut)
async def get_ai_admin(_login_id: str = Depends(require_sysadmin)) -> AiAdminOut:
    config = llm.read_ai_config()
    models = [await _read_model_row(endpoint, llm.get_model_label(endpoint, config.endpoints)) for endpoint in config.endpoints]
    uses = [
        AiUseOut(feature=use.feature, calls=use.calls, items=use.items, failed=dict(use.failed), median_ms=use.median_ms, tokens=use.tokens)
        for use in await usage.read_feature_uses()
    ]
    return AiAdminOut(
        is_on=llm.is_ai_on(), is_private_only=not settings.ai_allow_public_address, problems=[*config.problems, *llm.list_runtime_problems()], models=models, days=KEEP_DAYS, uses=uses
    )


@router.post("/test", response_model=AiTestOut)
async def test_ai(body: AiTestIn, request: Request, login_id: str = Depends(require_sysadmin)) -> AiTestOut:
    """고정 글 한 번 — 그 모델 하나에 다시 하기 없이. 실패는 오류가 아니라 ok=false와 코드로(관리자가 까닭을 보려고 누른다)."""
    if not settings.ai_enabled:
        return AiTestOut(ok=False, code="off", model="", latency_ms=0)
    config = llm.read_ai_config()
    if config.problems or not config.endpoints:
        return AiTestOut(ok=False, code="bad_config", model="", latency_ms=0)
    labels = {llm.get_model_label(endpoint, config.endpoints): endpoint for endpoint in config.endpoints}
    wanted = body.model if body.model is not None else next(iter(labels))
    if wanted not in labels and all(endpoint.model != wanted for endpoint in config.endpoints):
        return AiTestOut(ok=False, code="unknown_model", model=wanted, latency_ms=0)
    started = time.monotonic()
    try:
        reply = await llm.ask_model(
            feature="test", login_id=login_id, system=TEST_SYSTEM, task="ping", payload=TEST_PAYLOAD, pieces=1,
            is_disconnected=request.is_disconnected, only_model=wanted, try_once=True,
        )
    except llm.AiBusy:
        code = "busy"
    except llm.AiUnavailable as exc:
        code = exc.code if exc.code == "public_address" else exc.reason  # 설정 문제는 이름 그대로 — 관리자가 무엇을 고칠지 안다
    except (llm.AiOff, llm.AiDisconnected):
        code = "off"
    else:
        items = reply.data.get("items")
        code = "ok" if isinstance(items, list) and items else "bad_reply"
    return AiTestOut(ok=code == "ok", code=code, model=wanted, latency_ms=round((time.monotonic() - started) * 1000))
