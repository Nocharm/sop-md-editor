"""FastAPI app entrypoint — routes are mounted under /api (nginx pass-through)."""
# 출처: sop-archivist backend/app/main.py (2026-12-21 복사 후 수정)

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.checks import router as checks_router
from app.db import SessionLocal, engine, run_migrations
from app.dev_users import seed_dev_directory
from app.documents import router as documents_router
from app.media import router as media_router
from app.pairs import router as pairs_router
from app.pdf import router as pdf_router
from app.routers import admin_jobs, auth, directory, me
from app.settings import settings
from app.templates import router as templates_router
from app.templates.service import seed_default_rule_sets


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Alembic env.py가 asyncio.run을 쓰므로 실행 중인 루프를 막지 않게 스레드에서 돌린다.
    await asyncio.to_thread(run_migrations)
    # dev 모드만 가짜 부서 · 사용자를 시드한다 — keycloak은 실제 디렉터리를 쓴다
    if settings.resolved_auth_mode() == "dev":
        async with SessionLocal() as session:
            await seed_dev_directory(session)
    async with SessionLocal() as session:
        await seed_default_rule_sets(session)
    yield
    await engine.dispose()


app = FastAPI(title="SOP MD Editor", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)


app.include_router(auth.router)
app.include_router(me.router)
app.include_router(directory.router)
app.include_router(admin_jobs.router)
app.include_router(templates_router.router)
app.include_router(documents_router.router)
app.include_router(media_router.router)
app.include_router(checks_router.router)
app.include_router(pairs_router.router)
app.include_router(pdf_router.router)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 본문에는 type·loc·msg만 싣는다 — 기본 핸들러의 input·ctx는 요청 원문(SOP 글)을 응답과 로그로 되돌린다."""
    detail = [{"type": error["type"], "loc": list(error["loc"]), "msg": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/api/health")
async def get_health() -> dict[str, str]:
    return {"status": "ok"}
