"""Icon dictionary API — provisional register, key rules, promote, merge aliases, how many documents use an icon, sandboxed images."""

from fastapi.testclient import TestClient

from app.media.images import MAX_ICON_BYTES
from tests.documents import SRC, post_doc, save_and_read
from tests.images import make_png
from tests.media import SVG, admin_post, as_user, load_views, post_icon


def test_register_icon_is_provisional(client: TestClient) -> None:
    response = post_icon(client, "clear-goggles")  # 다른 시험이 쓰지 않는 열쇠 — DB는 작업자마다 하나를 이어 쓴다

    assert response.status_code == 201
    assert response.json() == {
        "key": "clear-goggles", "name_ko": "보안경", "name_en": "Goggles", "status": "provisional", "merged_into": None, "created_by": "qa.member", "created_by_name": "품질담당",
    }
    listed = client.get("/api/icons", headers=as_user("prod.member")).json()
    assert "clear-goggles" in [icon["key"] for icon in listed]


def test_icon_key_rules(client: TestClient) -> None:
    bad_key = post_icon(client, "Goggles")
    assert (bad_key.status_code, bad_key.json()["detail"]["code"]) == (422, "icon_key_invalid")

    assert post_icon(client, "gloves").status_code == 201
    twice = post_icon(client, "gloves")
    assert (twice.status_code, twice.json()["detail"]["code"]) == (409, "icon_exists")

    text = post_icon(client, "plain-text", data=b"hello")
    assert (text.status_code, text.json()["detail"]["code"]) == (422, "image_invalid")

    jpeg = post_icon(client, "photo", data=b"\xff\xd8\xff\xe0jpeg")  # 아이콘은 PNG · SVG만
    assert (jpeg.status_code, jpeg.json()["detail"]["code"]) == (422, "image_invalid")

    big = post_icon(client, "big", data=make_png() + b"\x00" * MAX_ICON_BYTES)
    assert (big.status_code, big.json()["detail"]["code"]) == (413, "file_too_large")


def test_register_refuses_an_svg_that_can_run_script(client: TestClient) -> None:
    response = post_icon(client, "scripted", data=b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>")

    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "image_invalid", "reason": "svg_unsafe"}
    assert client.get("/api/icons/scripted/image", headers=as_user("qa.member")).status_code == 404


def test_register_refuses_an_svg_the_pdf_cannot_draw(client: TestClient) -> None:
    response = post_icon(client, "broken", data=b"<svg xmlns='http://www.w3.org/2000/svg'><rect></svg>")

    assert (response.status_code, response.json()["detail"]) == (422, {"code": "image_invalid", "reason": "unprintable"})
    assert client.get("/api/icons/broken/image", headers=as_user("qa.member")).status_code == 404


def test_promote_requires_admin(client: TestClient, sysadmin: None) -> None:
    post_icon(client, "mask")

    denied = client.post("/api/admin/icons/mask/promote", headers=as_user("qa.member"))
    assert (denied.status_code, denied.json()["detail"]["code"]) == (403, "not_admin")

    done = admin_post(client, "/api/admin/icons/mask/promote")
    assert (done.status_code, done.json()["status"]) == (200, "official")

    again = admin_post(client, "/api/admin/icons/mask/promote")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "icon_not_provisional")

    missing = admin_post(client, "/api/admin/icons/nope/promote")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "icon_not_found")


def test_merge_resolves_alias(client: TestClient, sysadmin: None) -> None:
    for key in ("a", "b", "c"):
        post_icon(client, key, lang_names=(f"{key}-ko", f"{key}-en"))
    admin_post(client, "/api/admin/icons/b/promote")
    admin_post(client, "/api/admin/icons/c/promote")

    assert admin_post(client, "/api/admin/icons/a/merge", into="b").status_code == 200
    assert admin_post(client, "/api/admin/icons/b/merge", into="c").status_code == 200

    views = load_views("ko")
    assert (views["a"].resolved_key, views["a"].status) == ("c", "merged")
    assert (views["b"].resolved_key, views["b"].status) == ("c", "merged")
    assert views["c"].resolved_key == "c" and views["c"].name == "c-ko"
    assert load_views("en")["a"].name == "c-en"  # 이름은 끝 아이콘의 그 언어
    assert client.get("/api/icons/a/image", headers=as_user("qa.member")).status_code == 200


def test_merge_rejections(client: TestClient, sysadmin: None) -> None:
    for key in ("m1", "m2"):
        post_icon(client, key)
    admin_post(client, "/api/admin/icons/m1/promote")

    to_provisional = admin_post(client, "/api/admin/icons/m1/merge", into="m2")
    assert (to_provisional.status_code, to_provisional.json()["detail"]["code"]) == (409, "icon_not_official")
    to_self = admin_post(client, "/api/admin/icons/m1/merge", into="m1")
    assert (to_self.status_code, to_self.json()["detail"]["code"]) == (422, "icon_merge_self")
    denied = client.post("/api/admin/icons/m2/merge", headers=as_user("qa.member"), json={"into": "m1"})
    assert denied.status_code == 403


def test_uses_count_documents_by_their_last_text(client: TestClient, sysadmin: None) -> None:
    for text in ("장갑 :icon[used-gloves]을 두 번 :icon[used-gloves]", "장갑 :icon[used-gloves]과 마스크 :icon[used-mask]", "아이콘 없음"):
        save_and_read(client, post_doc(client, "qa.member"), SRC + f"\n{text}\n")
    changed = post_doc(client, "qa.member")
    save_and_read(client, changed, SRC + "\n:icon[used-hat]\n")
    save_and_read(client, changed, SRC)

    uses = client.get("/api/admin/icons/uses", headers=as_user("dev.admin"))

    assert uses.status_code == 200
    assert {key: count for key, count in uses.json().items() if key.startswith("used-")} == {"used-gloves": 2, "used-mask": 1}  # 한 문서는 한 번, 지운 아이콘은 세지 않는다
    assert client.get("/api/admin/icons/uses", headers=as_user("qa.member")).status_code == 403


def test_icon_images_served_sandboxed(client: TestClient) -> None:
    post_icon(client, "vector", data=SVG)

    response = client.get("/api/icons/vector/image", headers=as_user("prod.member"))

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/icons/missing/image", headers=as_user("prod.member")).status_code == 404
