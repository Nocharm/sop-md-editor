"""버전 기록 — backend/CHANGELOG.md를 읽고, 버전마다 이 서버에서 처음 켜진 때를 남긴다(설계 §15 S41, 계약 docs/architecture/versions-api.md)."""

import asyncio
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal, cast, get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import as_kst
from app.models import AppVersion

ChangeKind = Literal["new", "better", "fixed"]

# 이미지에 함께 굽는다(Dockerfile) — 따로 붙이면 배포가 파일을 갈아도 돌던 컨테이너는 옛 파일을 본다
CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

_HEADING = re.compile(r"## (\d+\.\d+\.\d+) - (\d{4}-\d{2}-\d{2})")
_COMMENT = re.compile(r"<!--.*?-->", re.S)


@dataclass(frozen=True)
class Change:
    kind: ChangeKind
    text: str  # 영어
    text_ko: str


@dataclass(frozen=True)
class Release:
    version: str
    date: date
    title: str
    title_ko: str
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class VersionEntry:
    release: Release
    started_at: datetime | None  # 이 서버에서 처음 켜진 때
    shipped_with: str | None  # 따로 올린 적 없이 함께 올라온 버전


def read_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _split(line: str, count: int) -> list[str]:
    parts = [part.strip() for part in line.split("|")]
    if len(parts) != count or not all(parts):
        raise ValueError(f"expected {count} parts: {line}")
    return parts


def _parse_change(line: str) -> Change:
    kind, text, text_ko = _split(line.removeprefix("- "), 3)
    if kind not in get_args(ChangeKind):
        raise ValueError(f"unknown kind: {line}")
    return Change(cast(ChangeKind, kind), text, text_ko)


def parse_changelog(text: str) -> list[Release]:
    """새 버전부터. 꼴이 틀린 줄은 ValueError — 말없이 빠뜨리면 화면에서 아무도 모른다(시험이 진짜 파일을 읽는다)."""
    releases: list[Release] = []
    for section in re.split(r"^(?=## )", _COMMENT.sub("", text), flags=re.M)[1:]:
        heading, *lines = [line.strip() for line in section.splitlines() if line.strip()]
        found = _HEADING.fullmatch(heading)
        if found is None or len(lines) < 2:
            raise ValueError(f"bad section: {heading}")
        title, title_ko = _split(lines[0], 2)
        releases.append(Release(found[1], date.fromisoformat(found[2]), title, title_ko, tuple(_parse_change(line) for line in lines[1:])))
    if not releases:
        raise ValueError("no version")
    return releases


def read_changelog() -> list[Release]:
    return parse_changelog(CHANGELOG.read_text(encoding="utf-8"))


async def record_started_version(session: AsyncSession) -> None:
    """기동 때 한 번 — 처음 켜진 버전이면 한 줄. 되돌렸다 다시 올려도 처음 때가 남는다."""
    current = (await asyncio.to_thread(read_changelog))[0].version
    if await session.get(AppVersion, current) is None:
        session.add(AppVersion(version=current))
        await session.commit()


async def list_versions(session: AsyncSession) -> list[VersionEntry]:
    releases = await asyncio.to_thread(read_changelog)
    started = {row.version: as_kst(row.started_at) for row in await session.scalars(select(AppVersion))}

    def find_carrier(version: str) -> str | None:
        """그 위로 가장 가까운, 이 서버에서 켜진 버전 — 배포는 그때까지의 것을 모두 싣는다."""
        later = [each for each in started if read_key(each) > read_key(version)]
        return min(later, key=read_key, default=None)

    return [VersionEntry(release, started.get(release.version), None if release.version in started else find_carrier(release.version)) for release in releases]
