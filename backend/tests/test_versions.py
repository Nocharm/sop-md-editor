"""버전 기록 — 진짜 CHANGELOG의 꼴과 번호, 이 서버에서 처음 켜진 때, 함께 올라온 버전, 관리자만."""

import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import versions
from app.clock import KST
from app.db import SessionLocal
from app.models import AppVersion
from app.versions import parse_changelog, read_changelog, read_key, record_started_version

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = """# Changelog
<!-- ## 9.9.9 - 2026-01-01 -->
## 0.10.0 - 2027-01-03
Third | 셋째
- fixed | A fix | 고침

## 0.9.0 - 2027-01-02
Second | 둘째
- better | Better | 나아짐

## 0.1.0 - 2027-01-01
First | 첫째
- new | New | 새것
"""


@pytest.fixture
def sample(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """세 버전짜리 기록과 빈 표 — 뒤에는 기동 때의 줄로 되돌린다."""
    path = tmp_path / "CHANGELOG.md"
    path.write_text(SAMPLE, encoding="utf-8")
    monkeypatch.setattr(versions, "CHANGELOG", path)
    client.portal.call(replace_rows, {})
    yield path
    client.portal.call(replace_rows, {})


async def replace_rows(rows: dict[str, datetime]) -> None:
    async with SessionLocal() as session:
        await session.execute(delete(AppVersion))
        session.add_all(AppVersion(version=version, started_at=at) for version, at in rows.items())
        await session.commit()


async def record() -> None:
    async with SessionLocal() as session:
        await record_started_version(session)


def test_the_newest_entry_is_the_version_the_screen_shows() -> None:
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    assert read_changelog()[0].version == package["version"] == lock["version"] == lock["packages"][""]["version"], "npm version <x.y.z> --no-git-tag-version in frontend/, and a section on top of backend/CHANGELOG.md"


def test_entries_go_from_the_newest_and_never_repeat() -> None:
    releases = read_changelog()
    keys = [read_key(release.version) for release in releases]
    assert keys == sorted(set(keys), reverse=True)
    assert [release.date for release in releases] == sorted((release.date for release in releases), reverse=True)


def test_entries_are_written_like_the_screens() -> None:
    lines = [text for release in read_changelog() for text in (release.title, release.title_ko, *(part for change in release.changes for part in (change.text, change.text_ko)))]
    assert [line for line in lines if re.search(r"\bAI\b|초안|—|[.?!]$", line)] == []
    korean = [text for release in read_changelog() for text in (release.title_ko, *(change.text_ko for change in release.changes))]
    english = [line for line in lines if line not in korean]
    assert [line for line in english if re.search("[가-힣]", line)] == []


def test_the_image_carries_the_changelog() -> None:
    assert "COPY CHANGELOG.md ." in (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("broken", [
    "", "## 0.1 - 2027-01-01\nA | 가\n- new | A | 가", "## 0.1.0 - 2027-01-01\nA\n- new | A | 가", "## 0.1.0 - 2027-01-01\nA | 가",
    "## 0.1.0 - 2027-01-01\nA | 가\n- other | A | 가", "## 0.1.0 - 2027-01-01\nA | 가\n- new | A |",
])
def test_a_line_that_does_not_fit_is_refused(broken: str) -> None:
    with pytest.raises(ValueError):
        parse_changelog(broken)


def test_starting_keeps_the_first_time_only(client: TestClient, sample: Path) -> None:
    client.portal.call(record)
    first = client.get("/api/admin/versions").json()["versions"][0]["started_at"]
    client.portal.call(record)
    body = client.get("/api/admin/versions").json()
    assert body["current"] == "0.10.0"
    assert first is not None and body["versions"][0]["started_at"] == first


def test_a_version_without_its_own_start_came_with_the_next_one(client: TestClient, sample: Path) -> None:
    client.portal.call(replace_rows, {"0.9.0": datetime(2027, 1, 2, 9, tzinfo=KST), "0.10.0": datetime(2027, 1, 3, 9, tzinfo=KST)})
    body = client.get("/api/admin/versions").json()
    assert [(each["version"], each["started_at"], each["shipped_with"]) for each in body["versions"]] == [
        ("0.10.0", "2027-01-03T09:00:00+09:00", None), ("0.9.0", "2027-01-02T09:00:00+09:00", None), ("0.1.0", None, "0.9.0"),
    ]
    assert body["versions"][0] | {"started_at": None} == {
        "version": "0.10.0", "date": "2027-01-03", "title": "Third", "title_ko": "셋째", "changes": [{"kind": "fixed", "text": "A fix", "text_ko": "고침"}], "started_at": None, "shipped_with": None,
    }


def test_only_admins_read_it(client: TestClient) -> None:
    refused = client.get("/api/admin/versions", headers={"X-Dev-User": "dev.user"})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "not_admin")
