"""Word import API test helpers — build a synthetic .docx, upload it, make the document."""

import itertools
import struct
import zlib
from collections.abc import Collection, Mapping
from typing import Any

import httpx2
from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user, list_snapshots
from tests.word import docx_factory as f
from tests.word.shapes import MEDIA, STYLES, icon, lists, order_nums, para

_seeds = itertools.count(1)
CHAPTERS = (("목적", "Purpose"), ("적용 범위", "Scope"), ("책임", "Responsibilities"), ("절차", "Procedures"))  # SOP 규칙이 꼭 있어야 한다고 보는 장


def make_picture(width: int = 40, height: int = 40) -> bytes:
    """부를 때마다 바이트가 다른 PNG — 시험끼리 아이콘 사전 · 별칭(DB 하나를 나눠 쓴다)에서 부딪치지 않게."""
    seed = next(_seeds)
    raw = b"".join(b"\x00" + bytes((seed * 31 + seed // 256 + x * y) % 256 for x in range(width)) for y in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    text = chunk(b"tEXt", b"seed\x00" + str(seed).encode())
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + text + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def make_emf() -> bytes:
    """브라우저가 PNG로 바꿔야 하는 그림 — 머리만 EMF다."""
    return b"\x01\x00\x00\x00" + b"\x6c\x00\x00\x00" + b"\x00" * 32 + b" EMF" + next(_seeds).to_bytes(8, "big") * 8


def build_docx(body: str, media: Mapping[str, bytes] | None = None, **options: Any) -> bytes:
    return f.build_docx(body, **{"styles": STYLES, "numbering": order_nums(lists()), "media": {**MEDIA, **(media or {})}, **options})


def build_korean_docx(*paragraphs: str, media: Mapping[str, bytes] | None = None) -> bytes:
    """국문 문서 하나 — 문단은 XML이거나 글."""
    body = f.p("1. 목적", style="Heading1") + "".join(item if item.startswith("<") else f.p(item) for item in paragraphs)
    return build_docx(body, media)


def build_two_language_docx(
    extra_ko: str = "", extra_en: str = "", media: Mapping[str, bytes] | None = None, changes: Mapping[str, str] | None = None, doc_no: str = "SOP-QA-7101 Ver. 3.0",
    langs: Collection[str] = ("ko", "en"),
) -> bytes:  # fmt: skip
    """국문 한 벌 뒤에 영문 한 벌 — 장이 모두 있고 다 옮긴 문서. extra는 마지막 장에 더 넣을 XML, changes는 고친 Word를 만들 글 바꾸기, doc_no는 머리말, langs는 한 벌만 넣을 때 그 언어."""
    texts = (
        ("이 절차는 합성 저울의 사용 방법을 정한다.", "This procedure defines how to use the synthetic balance."),
        ("시험실의 모든 저울에 적용한다.", "It applies to all balances in the laboratory."),
        ("작업자는 이 절차를 따른다.", "The operator shall follow this procedure."),
        ("전원을 켜고 30분 동안 예열한다.", "Switch on the power and warm up for 30 minutes."),
    )
    sets = []
    for index, lang, extra in ((0, "ko", extra_ko), (1, "en", extra_en)):
        if lang not in langs:
            continue
        parts = [f.p(f"{number}. {names[index]}", style="Heading1") + f.p(text[index]) for number, (names, text) in enumerate(zip(CHAPTERS, texts, strict=True), start=1)]
        sets.append("".join(parts) + extra)
    body = "".join(sets)
    for old, new in (changes or {}).items():
        assert old in body, old
        body = body.replace(old, new)
    return build_docx(body, media, headers=[f.p(doc_no)])


def icon_line(media_name: str, text: str) -> str:
    return para(icon(media_name), f" {text}")


def picture_line(media_name: str, *, cx: int = 1_800_000, cy: int = 1_200_000) -> str:
    """폭 cx EMU(기본 50 mm)의 그림 문단."""
    return para(f.make_drawing_run(media_name, cx=cx, cy=cy))


def upload(client: TestClient, data: bytes, login_id: str = "qa.member", name: str = "SOP-QA-7101 저울 사용.docx") -> httpx2.Response:
    return client.post("/api/imports", headers=as_user(login_id), files={"file": (name, data, "application/octet-stream")})


def read_import(client: TestClient, data: bytes, login_id: str = "qa.member", **options: Any) -> dict[str, Any]:
    response = upload(client, data, login_id, **options)
    assert response.status_code == 201, response.text
    return response.json()


def call(client: TestClient, method: str, path: str, login_id: str = "qa.member", **options: Any) -> httpx2.Response:
    headers = {**as_user(login_id), **options.pop("headers", {})}
    return client.request(method, f"/api/imports{path}", headers=headers, **options)


def get_preview(client: TestClient, import_id: int, lang: str = "ko") -> dict[str, Any]:
    response = call(client, "GET", f"/{import_id}/preview?lang={lang}")
    assert response.status_code == 200, response.text
    return response.json()


def choose_icons(client: TestClient, import_id: int, choices: Mapping[str, Mapping[str, str]], login_id: str = "qa.member") -> dict[str, Any]:
    response = call(client, "PUT", f"/{import_id}/icons", login_id, json={"choices": choices})
    assert response.status_code == 200, response.text
    return response.json()


def build_create_body(view: Mapping[str, Any], *, created_lang: str | None = None, kind: str = "SOP", dept_code: str | None = None, **head: str) -> dict[str, Any]:
    """화면이 보내는 만들기 본문 — 읽은 머리 칸에 고친 것을 얹는다."""
    values = {lang: {**{name: found["value"] for name, found in view["head"][lang].items() if name != "type"}, **head} for lang in view["langs"]}
    lang = created_lang or ("ko" if "ko" in view["langs"] else view["langs"][0])
    return {"kind": kind, "dept_code": dept_code, "created_lang": lang, "layout": view["layout"], "head": values}


def post_document(client: TestClient, view: Mapping[str, Any], login_id: str = "qa.member", **options: Any) -> httpx2.Response:
    """문서 번호는 부를 때마다 새것 — 시험들이 DB를 나눠 쓰고, 이미 있는 번호로는 만들 수 없다. 읽은 번호 그대로 만들려면 doc_no를 준다."""
    options = {"doc_no": f"SOP-IMP-{next(_seeds):05d}", **options}
    return call(client, "POST", f"/{view['id']}/document", login_id, json=build_create_body(view, **options))


def create_document(client: TestClient, view: Mapping[str, Any], **options: Any) -> DocIds:
    response = post_document(client, view, **options)
    assert response.status_code == 201, response.text
    return DocIds(response.json()["document_id"], response.json()["revision_id"])


def refuse_code(response: httpx2.Response) -> tuple[int, dict[str, Any]]:
    return response.status_code, response.json()["detail"]


def make_imported(client: TestClient, data: bytes | None = None, login_id: str = "qa.member", **options: Any) -> tuple[dict[str, Any], DocIds]:
    """들여와 만든 문서 하나. options는 만들기 본문의 것(머리 칸 · created_lang …)."""
    view = read_import(client, data or build_two_language_docx(), login_id)
    return view, create_document(client, view, login_id=login_id, **options)


def get_revision(client: TestClient, ids: DocIds, login_id: str = "qa.member") -> dict[str, Any]:
    response = client.get(f"/api/revisions/{ids.revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def read_versions(client: TestClient, ids: DocIds) -> dict[str, int]:
    """화면이 아는 원문들의 version."""
    return {meta["lang"]: meta["version"] for meta in get_revision(client, ids)["sources"]}


def post_reimport(client: TestClient, ids: DocIds, data: bytes, login_id: str = "qa.member") -> httpx2.Response:
    """다시 들여올 Word를 그 판에 이어 올린다."""
    files = {"file": ("SOP-QA-7101 저울 사용 v4.docx", data, "application/octet-stream")}
    return client.post(f"/api/imports/for-revision/{ids.revision_id}", headers=as_user(login_id), files=files)


def read_reimport(client: TestClient, ids: DocIds, data: bytes, login_id: str = "qa.member") -> dict[str, Any]:
    response = post_reimport(client, ids, data, login_id)
    assert response.status_code == 201, response.text
    return response.json()


def apply(client: TestClient, view: Mapping[str, Any], login_id: str = "qa.member", **changes: Any) -> httpx2.Response:
    """화면이 보내는 적용 — 본 지금 원문들의 version · 본 배치 · 본 갈래(바꾸기 · 새 판)."""
    target = view["target"]
    body = {"versions": {source["lang"]: source["version"] for source in target["sources"]}, "layout": view["layout"], "mode": target["mode"], **changes}
    return call(client, "POST", f"/{view['id']}/apply", login_id, json=body)


def confirm(client: TestClient, import_id: int, versions: Mapping[str, int], login_id: str = "qa.member") -> httpx2.Response:
    return call(client, "POST", f"/{import_id}/confirm", login_id, json={"versions": dict(versions)})


def restore(client: TestClient, ids: DocIds, snapshot: Mapping[str, Any], lang: str = "ko", login_id: str = "qa.member") -> httpx2.Response:
    """저장 기록 하나로 되돌린다 — 지금 version을 읽어 함께 보낸다."""
    body = {"snapshot_id": snapshot["id"], "base_version": read_versions(client, ids)[lang]}
    return client.post(f"/api/revisions/{ids.revision_id}/sources/{lang}/restore", headers=as_user(login_id), json=body)


def find_snapshot(client: TestClient, ids: DocIds, reason: str, lang: str = "ko", *, index: int = 0) -> dict[str, Any]:
    """그 까닭의 저장 기록 — index 0이 가장 새것."""
    return [snapshot for snapshot in list_snapshots(client, ids, lang) if snapshot["reason"] == reason][index]
