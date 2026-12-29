"""FastAPI app entrypoint — routes are mounted under /api (nginx pass-through)."""
# 출처: sop-archivist backend/app/main.py (2026-12-21 복사 후 수정)

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.ai import admin_router as ai_admin_router
from app.ai import router as ai_router
from app.ai.usage import purge_old_calls
from app.checks import flowcharts as flowcharts_router
from app.checks import router as checks_router
from app.db import SessionLocal, engine, run_migrations
from app.dev_users import seed_dev_directory
from app.documents import router as documents_router
from app.equis import admin_router as equis_admin_router
from app.equis import router as equis_router
from app.equis.refresh import run_equis_refresh_loop
from app.equis.service import stop_lookups
from app.hr import router as hr_router
from app.hr.scheduler import run_hr_sync_loop
from app.imports import router as imports_router
from app.imports.cleanup import run_import_cleanup_loop
from app.mail import router as mail_router
from app.mail.sender import run_mail_loop
from app.media import router as media_router
from app.pairs import router as pairs_router
from app.pdf import router as pdf_router
from app.practice import router as practice_router
from app.review import router as review_router
from app.review.mail_jobs import run_review_mail_loop
from app.routers import admin_jobs, admin_overview, admin_versions, auth, directory, me, todos
from app.settings import settings
from app.templates import router as templates_router
from app.templates.service import seed_default_rule_sets
from app.usage import router as usage_router
from app.usage.counter import UsageMiddleware, run_usage_loop, run_usage_round
from app.versions import record_started_version
from app.word.process_guard import make_process_undumpable


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Word 들여오기의 격리 자식이 같은 사용자라도 이 프로세스의 /proc 파일(환경 · 메모리)을 읽지 못하게 — 리눅스만, 실패는 로그 한 줄
    make_process_undumpable()
    # Alembic env.py가 asyncio.run을 쓰므로 실행 중인 루프를 막지 않게 스레드에서 돌린다.
    await asyncio.to_thread(run_migrations)
    # dev 모드만 가짜 부서 · 사용자를 시드한다 — keycloak은 실제 디렉터리를 쓴다
    if settings.resolved_auth_mode() == "dev":
        async with SessionLocal() as session:
            await seed_dev_directory(session)
    async with SessionLocal() as session:
        await seed_default_rule_sets(session)
    # 이 버전이 처음 켜진 때 — 관리 화면의 "서버 반영". 못 남겨도 기동은 계속(다음 기동에 다시)
    try:
        async with SessionLocal() as session:
            await record_started_version(session)
    except Exception as exc:  # noqa: BLE001 -- 버전 기록이 기동을 막지 않게
        logger.warning("version record failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
    # AI 호출 기록 30일 지나면 지우기 — 줄을 쓸 때도 6시간마다 지운다(usage.py). 못 지워도 기동은 계속
    try:
        await purge_old_calls()
    except Exception as exc:  # noqa: BLE001 -- 묵은 기록 정리가 기동을 막지 않게(다음 줄 쓸 때 다시)
        logger.warning("AI call purge failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
    # HR 밤 맞추기 — HR_SYNC_ENABLED와 웹훅 주소 · 키가 함께일 때만(관리자 미리 보기 · 지금 맞추기는 켬 없이도 된다)
    hr_task = asyncio.create_task(run_hr_sync_loop()) if settings.is_hr_auto_sync_on() else None
    # 메일 보내기 — 메일이 설정됐을 때만(꺼져 있으면 쌓인 줄은 skipped로 남는다)
    mail_task = asyncio.create_task(run_mail_loop()) if settings.is_mail_configured() else None
    review_mail_task = asyncio.create_task(run_review_mail_loop()) if settings.is_mail_configured() else None  # 요청 밖의 검토 메일 — 묶음 · 마감 전날
    # EQUIS 조회 결과 새로 고치기 — 웹훅 주소와 표 이름이 맞을 때만(링크 앞부분은 없어도 된다)
    equis_task = asyncio.create_task(run_equis_refresh_loop()) if settings.is_equis_configured() else None
    import_task = asyncio.create_task(run_import_cleanup_loop())  # 만들지 않은 Word 들여오기 — 7일 뒤 파일째 지운다
    usage_task = asyncio.create_task(run_usage_loop())  # 메모리에 센 사용량 — 1분마다 표에 더한다
    try:
        yield
    finally:
        for task in (hr_task, mail_task, review_mail_task, equis_task, import_task, usage_task):
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        await stop_lookups()  # 고리나 사람이 기다리던 EQUIS 조회 — DB를 닫은 뒤에 결과를 쓰지 않게
        await run_usage_round()  # 고리가 아직 쓰지 않은 마지막 1분
        await engine.dispose()


app = FastAPI(title="SOP MD Editor", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.add_middleware(UsageMiddleware)


app.include_router(auth.router)
app.include_router(me.router)
app.include_router(todos.router)
app.include_router(directory.router)
app.include_router(admin_jobs.router)
app.include_router(admin_overview.router)
app.include_router(admin_versions.router)
app.include_router(hr_router.router)
app.include_router(mail_router.router)
app.include_router(templates_router.router)
app.include_router(documents_router.router)
app.include_router(media_router.router)
app.include_router(checks_router.router)
app.include_router(flowcharts_router.router)
app.include_router(pairs_router.router)
app.include_router(pdf_router.router)
app.include_router(review_router.router)
app.include_router(ai_router.router)
app.include_router(ai_admin_router.router)
app.include_router(equis_router.router)
app.include_router(practice_router.router)
app.include_router(equis_admin_router.router)
app.include_router(imports_router.router)
app.include_router(usage_router.router)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 본문에는 type·loc·msg만 싣는다 — 기본 핸들러의 input·ctx는 요청 원문(SOP 글)을 응답과 로그로 되돌린다."""
    detail = [{"type": error["type"], "loc": list(error["loc"]), "msg": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/api/health")
async def get_health() -> dict[str, str]:
    return {"status": "ok"}
