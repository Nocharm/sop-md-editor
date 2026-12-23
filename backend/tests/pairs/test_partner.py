"""The parsed sources kept in memory (D30) — read once per version, both languages for the pair view, and an old version makes room for the new one."""

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.pairs import partner
from app.pairs.partner import StoredSide, keep_side, load_both_sides, load_partner_side
from tests.documents import DocIds, post_doc, run_async, save_and_read
from tests.documents.test_languages import post_source, save_text
from tests.pairs import make_side
from tests.pairs.test_pairs_api import KO_SRC


@pytest.fixture(autouse=True)
def empty_cache() -> None:
    partner.clear_partner_cache()


def load(client: TestClient, ids: DocIds) -> dict[str, StoredSide]:
    async def work() -> dict[str, StoredSide]:
        async with SessionLocal() as session:
            return await load_both_sides(session, ids.revision_id, steps="clause")

    return run_async(client, work)


def test_both_languages_are_read_once_per_version(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, KO_SRC)
    assert load(client, ids) == {} and not partner._cache  # one language: nothing to pair, nothing parsed
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201

    first, second = load(client, ids), load(client, ids)

    assert list(first) == ["en", "ko"] and all(first[lang].side is second[lang].side for lang in first)
    assert {lang: (stored.version, stored.author_login) for lang, stored in first.items()} == {"en": (1, "qa.member"), "ko": (2, "qa.member")}
    save_text(client, ids, KO_SRC + "\n더한 문단.\n")
    third = load(client, ids)
    assert third["ko"].version == 3 and third["ko"].side is not first["ko"].side and third["en"].side is first["en"].side
    assert (first["ko"].source_id, 2) not in partner._cache and len(partner._cache) == 2  # nobody asks for the old version again


def test_the_preview_and_the_pair_view_share_what_was_parsed(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, KO_SRC)
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    stored = load(client, ids)

    async def work() -> object:
        async with SessionLocal() as session:
            return await load_partner_side(session, ids.revision_id, "ko", steps="clause")

    assert run_async(client, work) is stored["en"].side


def test_a_kept_version_is_found_and_the_oldest_leaves_when_it_is_full() -> None:
    side = make_side("ko", "글 {#b-p001}\n")
    for source_id in range(1, partner.PARTNER_CACHE_SIZE + 2):
        keep_side(source_id, 1, side)

    assert len(partner._cache) == partner.PARTNER_CACHE_SIZE and (1, 1) not in partner._cache and (2, 1) in partner._cache
