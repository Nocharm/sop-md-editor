"""Media API test helpers — register icons and read the icon dictionary."""

import asyncio
from typing import Any

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.dialect.types import IconView
from app.media.icons import load_icon_views
from app.settings import settings
from tests.images import make_png

SVG = b"<svg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/>"


def as_user(login_id: str) -> dict[str, str]:
    return {"X-Dev-User": login_id}


def post_icon(
    client: TestClient, key: str, *, login_id: str = "qa.member", data: bytes | None = None, lang_names: tuple[str, str] = ("보안경", "Goggles")
) -> httpx2.Response:
    file = ("icon.png", make_png() if data is None else data, "application/octet-stream")
    form = {"key": key, "name_ko": lang_names[0], "name_en": lang_names[1]}
    return client.post("/api/icons", headers=as_user(login_id), data=form, files={"file": file})


def admin_post(client: TestClient, path: str, **body: Any) -> httpx2.Response:
    return client.post(path, headers=as_user("dev.admin"), json=body or None)


def load_views(lang: str = "en") -> dict[str, IconView]:
    """Read the dictionary through a throwaway engine — the client's loop owns the app engine."""

    async def read() -> dict[str, IconView]:
        engine = create_async_engine(settings.database_url, hide_parameters=True)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                return await load_icon_views(session, lang)
        finally:
            await engine.dispose()

    return asyncio.run(read())
