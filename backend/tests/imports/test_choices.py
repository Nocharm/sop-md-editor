"""고르기 — 배치 바꿔 다시 읽기, 모르는 아이콘 네 갈래와 다음 문서에 남는 별칭, 브라우저가 바꾼 PNG와 포기한 그림."""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.dialect import build_doc_tree, parse_document
from app.imports import service
from app.media.images import MAX_ASSET_BYTES
from app.media.models import Asset, Icon, IconAlias
from app.pdf.service import find_media
from tests.documents import DocIds, as_user, get_source, run_async
from tests.imports import (
    build_korean_docx,
    build_two_language_docx,
    call,
    choose_icons,
    create_document,
    get_preview,
    icon_line,
    make_emf,
    make_picture,
    picture_line,
    post_document,
    read_import,
    refuse_code,
)
from tests.media import admin_post, post_icon
from tests.word import docx_factory as f
from tests.word.shapes import icon, para


def read_source(client: TestClient, ids: DocIds, lang: str = "ko") -> str:
    """머리와 표지를 뺀 원문."""
    return re.sub(r" \{#b-\w+\}", "", get_source(client, ids, "qa.member", lang)["source"].split("---\n", 2)[2]).strip()


def load_row(client: TestClient, model: type, key: object):  # noqa: ANN201
    async def run():  # noqa: ANN202
        async with SessionLocal() as session:
            return await session.get(model, key)

    return run_async(client, run)


def list_assets(client: TestClient, document_id: int) -> list[Asset]:
    async def run() -> list[Asset]:
        async with SessionLocal() as session:
            return list(await session.scalars(select(Asset).where(Asset.document_id == document_id)))

    return run_async(client, run)


def get_name(view: dict) -> str:  # type: ignore[type-arg]
    """하나뿐인 모르는 아이콘의 그림 이름."""
    return view["icons"][0]["url"].rsplit("/", 1)[1]


# --- 배치 ---


def test_a_picked_layout_reads_the_file_again_and_keeps_the_choices(client: TestClient) -> None:
    media = {"mark.png": make_picture(), "diagram.emf": make_emf(), "chart.emf": make_emf()}
    extra = icon_line("mark.png", "함께 작업한다.") + picture_line("diagram.emf") + picture_line("chart.emf")
    view = read_import(client, build_two_language_docx(extra_ko=extra, media=media))
    sha256, (diagram, chart) = view["icons"][0]["sha256"], [image["asset_id"] for image in view["images"]]
    choose_icons(client, view["id"], {sha256: {"action": "drop"}})
    assert call(client, "PUT", f"/{view['id']}/images/{diagram}", content=make_picture()).status_code == 200
    assert call(client, "DELETE", f"/{view['id']}/images/{chart}").status_code == 200

    pinned = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "ko_only"}).json()

    assert (pinned["layout"], pinned["is_layout_pinned"], pinned["langs"]) == ("ko_only", True, ["ko"])
    assert pinned["icons"][0]["choice"] == {"action": "drop"} and pinned["images_pending"] == 0
    codes = [item["code"] for item in pinned["report"]]
    assert "image_unusable" in codes and "icon_dropped" in codes and "Switch on the power" in get_preview(client, view["id"])["html"]
    back = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "sets_ko_en"}).json()
    assert (back["langs"], back["is_layout_pinned"], back["images_pending"]) == (["en", "ko"], True, 0)


def test_a_wrong_layout_name_is_refused_at_the_door(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("배치를 고른다."))

    assert call(client, "PUT", f"/{view['id']}/layout", json={"layout": "sideways"}).status_code == 422


def test_creating_with_a_layout_the_screen_no_longer_shows_is_refused(client: TestClient) -> None:
    """다른 탭에서 배치를 바꿨다 — 본 적 없는 원문으로 문서를 만들지 않는다."""
    seen = read_import(client, build_two_language_docx())
    changed = call(client, "PUT", f"/{seen['id']}/layout", json={"layout": "ko_only"}).json()

    refused = post_document(client, seen)

    assert refuse_code(refused) == (409, {"code": "import_changed"})
    create_document(client, changed)


# --- 아이콘 ---


def make_icon_file(picture: bytes, name: str = "mark.png") -> bytes:
    return build_korean_docx(icon_line(name, "두 명이 작업한다."), "밸브를 연다.", para(icon(name)), "끝났다.", media={name: picture})


def test_an_icon_left_alone_becomes_a_provisional_icon(client: TestClient) -> None:
    picture = make_picture()
    view = read_import(client, make_icon_file(picture))

    ids = create_document(client, view)

    key = f"w-{view['icons'][0]['sha256'][:12]}"
    assert read_source(client, ids).count(f":icon[{key}]") == 2
    made = load_row(client, Icon, key)
    assert (made.status, made.image, made.media_type, made.created_by, made.name_ko) == ("provisional", picture, "image/png", "qa.member", key)
    assert read_import(client, make_icon_file(picture))["icons"] == []  # 다음 문서에서는 아는 아이콘이다


def test_linking_an_icon_leaves_an_alias_for_the_next_file(client: TestClient) -> None:
    assert post_icon(client, "imp-goggles", data=make_picture()).status_code == 201
    picture = make_picture()
    view = read_import(client, make_icon_file(picture))
    sha256 = view["icons"][0]["sha256"]

    linked = choose_icons(client, view["id"], {sha256: {"action": "link", "key": "imp-goggles"}})

    assert linked["icons"][0]["choice"] == {"action": "link", "key": "imp-goggles"}
    assert 'data-icon-key="imp-goggles" data-icon-status' in get_preview(client, view["id"])["html"]
    assert load_row(client, IconAlias, sha256) is None  # 만들기 전에는 사전을 건드리지 않는다
    ids = create_document(client, view)
    assert read_source(client, ids).count(":icon[imp-goggles]") == 2
    alias = load_row(client, IconAlias, sha256)
    assert (alias.icon_key, alias.created_by) == ("imp-goggles", "qa.member")
    following = read_import(client, make_icon_file(picture), "prod.member")
    assert following["icons"] == [] and ":icon[imp-goggles]" in read_source(client, create_document(client, following, login_id="prod.member"))


def test_an_alias_follows_an_icon_that_was_merged_away(client: TestClient, sysadmin: None) -> None:
    picture = make_picture()
    for key in ("imp-old", "imp-new"):
        assert post_icon(client, key, data=make_picture()).status_code == 201
    view = read_import(client, make_icon_file(picture))
    choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "link", "key": "imp-old"}})
    assert admin_post(client, "/api/admin/icons/imp-new/promote").status_code == 200
    assert admin_post(client, "/api/admin/icons/imp-old/merge", into="imp-new").status_code == 200

    source = read_source(client, create_document(client, view))
    following = read_source(client, create_document(client, read_import(client, make_icon_file(picture))))

    assert (source.count(":icon[imp-new]"), following.count(":icon[imp-new]")) == (2, 2)


def test_a_new_icon_takes_the_key_a_person_typed(client: TestClient) -> None:
    view = read_import(client, make_icon_file(make_picture()))

    choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "new", "key": "imp-two-persons"}})
    ids = create_document(client, view)

    assert read_source(client, ids).count(":icon[imp-two-persons]") == 2 and load_row(client, Icon, "imp-two-persons").status == "provisional"


def test_an_icon_kept_as_a_picture_is_printed_small(client: TestClient) -> None:
    picture = make_picture()
    view = read_import(client, make_icon_file(picture))

    choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "image"}})
    ids = create_document(client, view)

    [asset] = list_assets(client, ids.document_id)
    assert (asset.data, asset.width_mm) == (picture, service.ICON_WIDTH_MM)
    assert read_source(client, ids) == f"# 1 목적\n\n![](asset:{asset.id}) 두 명이 작업한다.\n\n밸브를 연다.\n\n![](asset:{asset.id})\n\n끝났다."
    assert load_row(client, Icon, f"w-{view['icons'][0]['sha256'][:12]}") is None


def test_a_dropped_icon_leaves_the_text_and_a_line_in_the_report(client: TestClient) -> None:
    view = read_import(client, make_icon_file(make_picture()))

    dropped = choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "drop"}})
    ids = create_document(client, view)

    [item] = [item for item in dropped["report"] if item["code"] == "icon_dropped"]
    assert item == {"code": "icon_dropped", "level": "note", "lang": None, "block_id": None, "line": None, "text": "", "count": 2}
    assert read_source(client, ids) == "# 1 목적\n\n두 명이 작업한다.\n\n밸브를 연다.\n\n끝났다."
    assert item in call(client, "GET", f"/{view['id']}").json()["report"]


def test_a_choice_can_be_changed_any_number_of_times(client: TestClient) -> None:
    """읽은 초안은 그대로 둔다 — 빼기로 골랐다가 되돌려도 원래 자리에 돌아온다."""
    view = read_import(client, make_icon_file(make_picture()))
    sha256, before = view["icons"][0]["sha256"], get_preview(client, view["id"])["html"]

    for choice in ({"action": "drop"}, {"action": "image"}, {"action": "new", "key": "imp-again"}):
        changed = choose_icons(client, view["id"], {sha256: choice})
        assert changed["icons"][0]["choice"] == choice

    assert get_preview(client, view["id"])["html"] == before.replace(f"w-{sha256[:12]}", "imp-again")


def test_icon_choices_are_refused_like_the_icon_dictionary_does(client: TestClient) -> None:
    assert post_icon(client, "imp-taken", data=make_picture()).status_code == 201
    media = {"one.png": make_picture(), "two.png": make_picture()}
    view = read_import(client, build_korean_docx(icon_line("one.png", "하나"), icon_line("two.png", "둘"), media=media))
    one, two = (icon["sha256"] for icon in view["icons"])

    def put(choices: dict[str, dict[str, str]]) -> tuple[int, object]:
        return refuse_code(call(client, "PUT", f"/{view['id']}/icons", json={"choices": choices}))

    assert put({one: {"action": "link", "key": "imp-nowhere"}}) == (404, {"code": "icon_not_found"})
    assert put({"0" * 64: {"action": "drop"}}) == (404, {"code": "icon_not_found"})
    assert put({one: {"action": "new", "key": "Not A Key"}}) == (422, {"code": "icon_key_invalid"})
    assert put({one: {"action": "new", "key": "imp-taken"}}) == (409, {"code": "icon_exists"})
    assert put({one: {"action": "new", "key": f"w-{two[:12]}"}}) == (409, {"code": "icon_exists"})  # 고르지 않은 다른 아이콘의 임시 열쇠
    assert put({one: {"action": "new", "key": "imp-same"}, two: {"action": "new", "key": "imp-same"}}) == (409, {"code": "icon_exists"})
    assert call(client, "PUT", f"/{view['id']}/icons", json={"choices": {one: {"action": "burn"}}}).status_code == 422
    assert [icon["choice"] for icon in call(client, "GET", f"/{view['id']}").json()["icons"]] == [None, None]  # 거절된 것은 하나도 적지 않는다


def test_a_key_someone_took_in_the_meantime_stops_the_whole_document(client: TestClient) -> None:
    view = read_import(client, make_icon_file(make_picture()))
    choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "new", "key": "imp-raced"}})
    assert post_icon(client, "imp-raced", data=make_picture()).status_code == 201

    refused = post_document(client, view)

    assert refuse_code(refused) == (409, {"code": "icon_exists"})
    assert call(client, "GET", f"/{view['id']}").json()["state"] == "read"


def test_a_picture_registered_after_the_file_was_read_is_linked_by_itself(client: TestClient) -> None:
    """같은 그림이 든 두 Word를 먼저 읽고 차례로 만든다 — 둘째는 첫째가 만든 아이콘에 이어진다."""
    picture = make_picture()
    first, second = (read_import(client, make_icon_file(picture)) for _ in range(2))
    choose_icons(client, first["id"], {first["icons"][0]["sha256"]: {"action": "new", "key": "imp-first"}})
    create_document(client, first)

    shown = call(client, "GET", f"/{second['id']}").json()
    source = read_source(client, create_document(client, second))

    assert shown["icons"][0]["choice"] == {"action": "link", "key": "imp-first"} and source.count(":icon[imp-first]") == 2


def test_a_choice_survives_a_re_read_even_when_the_dictionary_learned_the_picture(client: TestClient) -> None:
    picture = make_picture()
    view = read_import(client, make_icon_file(picture))
    sha256 = view["icons"][0]["sha256"]
    choose_icons(client, view["id"], {sha256: {"action": "drop"}})
    assert post_icon(client, "imp-late", data=picture).status_code == 201

    after = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "ko_only"}).json()

    assert [(icon["sha256"], icon["choice"]) for icon in after["icons"]] == [(sha256, {"action": "drop"})]
    assert ":icon[" not in read_source(client, create_document(client, after))


def test_a_picture_too_large_for_the_icon_dictionary_is_kept_as_a_picture(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.imports.compose.MAX_ICON_BYTES", 10)
    monkeypatch.setattr("app.imports.service.MAX_ICON_BYTES", 10)
    view = read_import(client, make_icon_file(make_picture()))

    refused = call(client, "PUT", f"/{view['id']}/icons", json={"choices": {view["icons"][0]["sha256"]: {"action": "new", "key": "imp-big"}}})

    assert view["icons"][0]["choice"] == {"action": "image"}
    assert refuse_code(refused) == (413, {"code": "file_too_large", "max_bytes": 10})
    assert len(list_assets(client, create_document(client, view).document_id)) == 1


def test_a_small_jpeg_can_become_an_icon(client: TestClient) -> None:
    """올리는 아이콘은 PNG · SVG만이지만 Word의 작은 JPEG는 서버가 바꿀 길이 없다 — 그대로 담는다."""
    jpeg = bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27"
        "393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d01020300"
        "041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475"
        "767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda"
        "0008010100003f00fbd28a28ffd9"
    )
    view = read_import(client, make_icon_file(jpeg, "mark.jpg"))

    ids = create_document(client, view)

    [key] = find_media(build_doc_tree(parse_document(get_source(client, ids, "qa.member")["source"])))[0]
    response = client.get(f"/api/icons/{key}/image", headers=as_user("prod.member"))
    assert (response.content, response.headers["content-type"]) == (jpeg, "image/jpeg")


# --- 그림 ---


def test_a_picture_the_browser_must_convert_blocks_until_its_png_arrives(client: TestClient) -> None:
    emf, png = make_emf(), make_picture(80, 40)
    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), f.p("그림 1. 합성 도면"), media={"diagram.emf": emf}))
    [image] = view["images"]
    path = f"/{view['id']}/images/{image['asset_id']}"
    assert image == {"asset_id": image["asset_id"], "kind": "emf", "needs_png": True, "width_mm": 50.0, "url": f"/api/imports{path}"}

    raw, refused = call(client, "GET", path), post_document(client, view)
    converted = call(client, "PUT", path, content=png, headers={"Content-Type": "image/png"})

    assert raw.content == emf and refuse_code(refused) == (409, {"code": "import_images_pending", "count": 1})
    # 올린 Word에서 나온 바이트가 이 앱의 주소에서 문서로 열리지 않게
    assert (raw.headers["content-type"], raw.headers["content-disposition"], raw.headers["x-content-type-options"]) == ("application/octet-stream", "attachment", "nosniff")
    assert "sandbox" in raw.headers["content-security-policy"] and raw.headers["cache-control"] == "no-store"
    assert (converted.status_code, converted.json()["images"], converted.json()["images_pending"]) == (200, [], 0)
    shown = call(client, "GET", path)
    assert (shown.content, shown.headers["content-type"], shown.headers["x-content-type-options"]) == (png, "image/png", "nosniff")
    [asset] = list_assets(client, create_document(client, view).document_id)
    assert (asset.data, asset.media_type, asset.width_mm, asset.filename) == (png, "image/png", 50.0, "image-1.png")


def test_a_picture_given_up_leaves_its_place_and_its_caption(client: TestClient) -> None:
    media = {"diagram.emf": make_emf(), "chart.emf": make_emf()}
    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), f.p("그림 1. 합성 도면"), picture_line("chart.emf"), media=media))
    first, second = (image["asset_id"] for image in view["images"])

    after = call(client, "DELETE", f"/{view['id']}/images/{first}").json()

    assert [(image["asset_id"], image["needs_png"]) for image in after["images"]] == [(first, False), (second, True)] and after["images_pending"] == 1
    [item] = [item for item in after["report"] if item["code"] == "image_unusable"]
    assert (item["level"], item["lang"], item["count"]) == ("must", "ko", 1) and item["line"] is not None
    assert f'<p data-line="{item["line"]}" data-block-id="{item["block_id"]}">〔그림을 넣으세요〕 그림 1. 합성 도면</p>' in get_preview(client, view["id"])["html"]
    done = call(client, "DELETE", f"/{view['id']}/images/{second}").json()
    assert done["images_pending"] == 0
    ids = create_document(client, view)
    assert read_source(client, ids) == "# 1 목적\n\n〔그림을 넣으세요〕 그림 1. 합성 도면\n\n〔그림을 넣으세요〕" and list_assets(client, ids.document_id) == []


def test_giving_up_never_takes_away_a_picture_that_is_already_there(client: TestClient) -> None:
    """PNG는 저장됐는데 답만 끊긴 화면이 포기를 눌러도, 바꿀 필요가 없던 그림에 눌러도 아무것도 바뀌지 않는다."""
    media = {"diagram.emf": make_emf(), "photo.png": make_picture()}
    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), picture_line("photo.png"), media=media))
    [emf] = [image["asset_id"] for image in view["images"]]
    [photo] = [name for name in re.findall(r'data-asset-id="(a-\w+)"', get_preview(client, view["id"])["html"]) if name != emf]
    before = call(client, "PUT", f"/{view['id']}/images/{emf}", content=make_picture()).json()

    responses = [call(client, "DELETE", f"/{view['id']}/images/{name}") for name in (emf, photo)]

    assert [(response.status_code, response.json()) for response in responses] == [(200, before)] * 2
    assert len(list_assets(client, create_document(client, view).document_id)) == 2


def test_a_png_sent_after_giving_up_is_used_again(client: TestClient) -> None:
    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), media={"diagram.emf": make_emf()}))
    path = f"/{view['id']}/images/{view['images'][0]['asset_id']}"
    assert call(client, "DELETE", path).json()["images_pending"] == 0

    after = call(client, "PUT", path, content=make_picture()).json()

    assert [item for item in after["report"] if item["code"] == "image_unusable"] == []


def test_a_converted_picture_goes_through_the_same_checks_as_an_upload(client: TestClient) -> None:
    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), media={"diagram.emf": make_emf()}))
    path = f"/{view['id']}/images/{view['images'][0]['asset_id']}"
    huge = bytearray(make_picture())
    huge[16:24] = (20000).to_bytes(4, "big") * 2

    refused = [
        call(client, "PUT", path, content=b"<svg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/>"),
        call(client, "PUT", path, content=b"\x89PNG\r\n\x1a\nbroken"),
        call(client, "PUT", path, content=bytes(huge)),
        call(client, "PUT", path, content=make_picture() + b"\x00" * MAX_ASSET_BYTES),
        call(client, "PUT", f"/{view['id']}/images/a-zzzzzzzz", content=make_picture()),
    ]

    assert [(response.status_code, response.json()["detail"]["code"]) for response in refused] == [
        (422, "image_invalid"), (422, "image_invalid"), (422, "image_invalid"), (413, "file_too_large"), (404, "asset_not_found"),
    ]  # fmt: skip
    assert call(client, "GET", f"/{view['id']}").json()["images_pending"] == 1


def test_an_icon_the_browser_converted_matches_the_original_picture_next_time(client: TestClient) -> None:
    """사전에는 PNG가 들어가지만 다음 Word에 든 것은 원래 EMF다 — 별칭이 그 파일을 가리킨다."""
    emf = make_emf()
    view = read_import(client, make_icon_file(emf, "mark.emf"))
    assert view["images_pending"] == 1 and get_name(view) == view["images"][0]["asset_id"]
    assert call(client, "PUT", f"/{view['id']}/images/{get_name(view)}", content=make_picture()).json()["images_pending"] == 0

    create_document(client, view)

    alias = load_row(client, IconAlias, view["icons"][0]["sha256"])
    assert alias.icon_key == f"w-{view['icons'][0]['sha256'][:12]}"
    assert read_import(client, make_icon_file(emf, "mark.emf"))["icons"] == []


def test_the_picture_of_a_linked_or_dropped_icon_is_not_waited_for(client: TestClient) -> None:
    assert post_icon(client, "imp-linked", data=make_picture()).status_code == 201
    view = read_import(client, make_icon_file(make_emf(), "mark.emf"))
    sha256 = view["icons"][0]["sha256"]

    pending = [choose_icons(client, view["id"], {sha256: choice})["images_pending"] for choice in ({"action": "image"}, {"action": "drop"}, {"action": "link", "key": "imp-linked"})]

    assert pending == [1, 0, 0]
    create_document(client, view)


def test_pictures_the_pdf_cannot_draw_are_reported_instead_of_refusing_the_file(client: TestClient) -> None:
    media = {"broken.png": b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 20, "good.png": make_picture()}
    view = read_import(client, build_korean_docx(picture_line("broken.png"), "가운데 글이다.", picture_line("good.png"), media=media))

    [item] = [item for item in view["report"] if item["code"] == "image_unusable"]
    assert view["images_pending"] == 0 and [image["needs_png"] for image in view["images"]] == [False] and item["level"] == "must"
    ids = create_document(client, view)
    assert read_source(client, ids).startswith("# 1 목적\n\n〔그림을 넣으세요〕\n\n가운데 글이다.\n\n![](asset:a-")
    assert client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("qa.member")).status_code == 200


def test_a_cropped_picture_is_listed_with_its_report(client: TestClient) -> None:
    cropped = f.make_drawing_run("photo.png", cx=1_800_000, cy=1_200_000).replace("</a:blip>", "</a:blip><a:srcRect l=\"10000\"/>").replace("/><a:stretch>", '/><a:srcRect l="10000"/><a:stretch>')
    view = read_import(client, build_korean_docx(para(cropped), media={"photo.png": make_picture()}))

    assert [item["code"] for item in view["report"] if item["level"] == "must"] == ["image_cropped"]
    assert [(image["kind"], image["needs_png"]) for image in view["images"]] == [("png", False)]
