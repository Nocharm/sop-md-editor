"""Document image assets API — only the draft author uploads; images are served sandboxed."""

import asyncio
import re

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.documents.models import Revision
from app.media.assets import clean_filename
from app.media.images import MAX_ASSET_BYTES
from app.settings import settings
from tests.documents import post_doc
from tests.images import make_png
from tests.media import SVG, as_user


def upload(client: TestClient, document_id: int, login_id: str, data: bytes, name: str = "figure.png"):  # noqa: ANN201
    return client.post(
        f"/api/documents/{document_id}/assets", headers=as_user(login_id), files={"file": (name, data, "application/octet-stream")}
    )


def test_asset_upload_by_author_only(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    ok = upload(client, ids.document_id, "qa.member", make_png())
    assert ok.status_code == 201
    body = ok.json()
    assert re.fullmatch(r"a-[a-z0-9]{8}", body["id"])
    assert (body["media_type"], body["filename"], body["size"]) == ("image/png", "figure.png", len(make_png()))

    other = upload(client, ids.document_id, "prod.member", make_png())
    assert (other.status_code, other.json()["detail"]["code"]) == (403, "not_author")

    big = upload(client, ids.document_id, "qa.member", make_png() + b"\x00" * MAX_ASSET_BYTES)
    assert (big.status_code, big.json()["detail"]["code"]) == (413, "file_too_large")

    text = upload(client, ids.document_id, "qa.member", b"not an image")
    assert (text.status_code, text.json()["detail"]["code"]) == (422, "image_invalid")

    missing = upload(client, 999999, "qa.member", make_png())
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "document_not_found")


def test_asset_upload_refuses_an_svg_with_a_script(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    response = upload(client, ids.document_id, "qa.member", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "x.svg")

    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "image_invalid", "reason": "svg_unsafe"}


def test_asset_upload_refuses_an_image_the_pdf_cannot_draw(client: TestClient) -> None:
    # 머리는 그림이지만 몸이 깨진 파일 — 받아 두면 그 문서 PDF가 통째로 422가 된다
    ids = post_doc(client, "qa.member")

    broken_svg = upload(client, ids.document_id, "qa.member", b"<svg xmlns='http://www.w3.org/2000/svg'><rect></svg>", "x.svg")
    broken_png = upload(client, ids.document_id, "qa.member", b"\x89PNG\r\n\x1a\n" + b"not a picture", "x.png")

    assert (broken_svg.status_code, broken_svg.json()["detail"]) == (422, {"code": "image_invalid", "reason": "unprintable"})
    assert (broken_png.status_code, broken_png.json()["detail"]) == (422, {"code": "image_invalid", "reason": "unprintable"})
    assert upload(client, ids.document_id, "qa.member", SVG, "ok.svg").status_code == 201


def test_asset_upload_refuses_a_picture_with_too_many_pixels(client: TestClient) -> None:
    # 1 MB도 안 되는 PNG가 20000²를 적으면 풀 때 1.2 GB — Typst에 넘기기 전에 머리로 거절한다
    ids = post_doc(client, "qa.member")
    png = bytearray(make_png())
    png[16:24] = (20000).to_bytes(4, "big") * 2

    response = upload(client, ids.document_id, "qa.member", bytes(png))

    assert (response.status_code, response.json()["detail"]) == (422, {"code": "image_invalid", "reason": "too_many_pixels", "max_megapixels": 50})


async def freeze_revision(revision_id: int) -> None:
    """얼리기 API는 아직 없다 — 판 상태를 직접 바꿔 draft가 아닌 판을 만든다."""
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        async with async_sessionmaker(engine)() as session:
            await session.execute(update(Revision).where(Revision.id == revision_id).values(state="frozen"))
            await session.commit()
    finally:
        await engine.dispose()


def test_asset_upload_needs_a_draft(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    asyncio.run(freeze_revision(ids.revision_id))

    response = upload(client, ids.document_id, "qa.member", make_png())

    assert (response.status_code, response.json()["detail"]["code"]) == (403, "not_author")


def test_asset_images_served_sandboxed(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    asset_id = upload(client, ids.document_id, "qa.member", SVG, "mark.svg").json()["id"]

    response = client.get(f"/api/assets/{asset_id}", headers=as_user("prod.member"))

    assert response.status_code == 200
    assert response.content == SVG
    assert response.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    missing = client.get("/api/assets/a-zzzzzzzz", headers=as_user("prod.member"))
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "asset_not_found")


def test_clean_filename_drops_unstorable_names() -> None:
    # httpx가 헤더의 NUL을 %00으로 바꿔 보내므로 NUL 이름은 서비스 함수에서 직접 본다(Starlette은 NUL을 그대로 돌려준다)
    assert clean_filename("a\x00b.png") == "image"
    assert clean_filename("dir/") == "image"
    assert clean_filename("x" * 300) == "x" * 255


def test_asset_filename_is_made_storable(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    long = upload(client, ids.document_id, "qa.member", make_png(), "x" * 300 + ".png")
    assert (long.status_code, len(long.json()["filename"])) == (201, 255)

    path = upload(client, ids.document_id, "qa.member", make_png(), "C:\\dir\\pic.png")
    assert path.json()["filename"] == "pic.png"
