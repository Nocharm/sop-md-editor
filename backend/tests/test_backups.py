"""DB 백업 — 상태 넷 · 이름 꼴 거르기 · 요청 줄 · 대기 / 실패 읽기 · /api/admin 라우트(403 · 409 · 404 · 받기 바이트 · batch-runs)."""

import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import clock
from app.backups import (
    ALIVE_FILE,
    BACKUP_NAME_RE,
    JOB_DB_BACKUP,
    STALE_AFTER_SECONDS,
    BackupFile,
    find_backup_file,
    get_next_backup_at,
    list_backup_days,
    list_backup_files,
    read_age_seconds,
    read_backup_state,
    read_last_failure,
    as_kst,
    read_pending_request,
    request_backup,
)
from app.db import SessionLocal
from app.models import BatchJobRun
from app.settings import settings
from tests.documents import run_async

ADMIN = {"X-Dev-User": "dev.admin"}
MEMBER = {"X-Dev-User": "qa.member"}
OLD = "sop-md-editor_20261210-060001.dump"
NEW = "sop-md-editor_20261211-060002.dump"


@pytest.fixture
def backup_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(settings, "app_backup_dir", str(tmp_path))
    return tmp_path


@pytest.fixture
def clean_runs(client: TestClient) -> Iterator[None]:
    async def wipe() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(BatchJobRun))
            await session.commit()

    run_async(client, wipe)
    yield
    run_async(client, wipe)


def write_alive(folder: Path, age_seconds: float = 0) -> None:
    alive = folder / ALIVE_FILE
    alive.touch()
    stamp = time.time() - age_seconds
    os.utime(alive, (stamp, stamp))


def put_run(client: TestClient, outcome: str, detail: str | None = None, ago: timedelta = timedelta()) -> None:
    async def add() -> None:
        async with SessionLocal() as session:
            session.add(BatchJobRun(job=JOB_DB_BACKUP, outcome=outcome, ran_at=clock.now() - ago, detail=detail))
            await session.commit()

    run_async(client, add)


# --- 상태 넷 ---------------------------------------------------------------------


def test_state_off_when_the_folder_is_not_configured() -> None:
    assert read_backup_state("", time.time()) == "off"


def test_state_no_sidecar_without_the_alive_file(backup_dir: Path) -> None:
    assert read_backup_state(str(backup_dir), time.time()) == "no_sidecar"


def test_state_stale_when_the_alive_file_is_old(backup_dir: Path) -> None:
    write_alive(backup_dir, STALE_AFTER_SECONDS + 5)
    assert read_backup_state(str(backup_dir), time.time()) == "stale"


def test_state_ready_when_the_alive_file_is_fresh(backup_dir: Path) -> None:
    write_alive(backup_dir, 3)
    assert read_backup_state(str(backup_dir), time.time()) == "ready"


# --- 이름 꼴 · 목록 · 찾기 ----------------------------------------------------------


def test_listing_keeps_only_dump_names_newest_first(backup_dir: Path) -> None:
    (backup_dir / OLD).write_bytes(b"aa")
    (backup_dir / NEW).write_bytes(b"bbbb")
    for other in (ALIVE_FILE, NEW + ".tmp", "pre-restore-20261211-070000.dump", "sop-archivist_20261211-060002.dump"):
        (backup_dir / other).write_bytes(b"x")
    (backup_dir / "sop-md-editor_20261212-060000.dump").mkdir()  # 이름이 맞아도 파일이 아니면 뺀다

    files = list_backup_files(str(backup_dir))

    assert [item.name for item in files] == [NEW, OLD]
    assert [item.size for item in files] == [4, 2]
    assert files[0].modified_at.utcoffset() == timedelta(hours=9)


def test_a_symlink_named_like_a_dump_is_neither_listed_nor_served(backup_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    outside = tmp_path_factory.mktemp("outside") / "secret.txt"
    outside.write_bytes(b"not a dump")
    (backup_dir / OLD).symlink_to(outside)
    (backup_dir / NEW).write_bytes(b"real")

    assert [item.name for item in list_backup_files(str(backup_dir))] == [NEW]
    assert find_backup_file(str(backup_dir), OLD) is None
    assert find_backup_file(str(backup_dir), NEW) == backup_dir / NEW


def test_as_kst_converts_an_aware_utc_value_the_postgres_way() -> None:
    utc = datetime(2026, 12, 22, 21, 30, tzinfo=UTC)

    converted = as_kst(utc)

    assert converted == utc  # 같은 순간
    assert converted.utcoffset() == timedelta(hours=9)
    assert (converted.day, converted.hour) == (23, 6)
    naive = as_kst(datetime(2026, 12, 23, 6, 30))  # sqlite — 벽시계가 이미 KST
    assert naive.utcoffset() == timedelta(hours=9) and naive.hour == 6


def test_listing_a_missing_folder_is_empty(tmp_path: Path) -> None:
    assert list_backup_files(str(tmp_path / "nope")) == []
    assert list_backup_files("") == []


@pytest.mark.parametrize(
    "name",
    ["../" + OLD, "a/" + OLD, OLD + "/", "..", "", OLD + ".tmp", "sop-md-editor_2026121-060001.dump", "x" + OLD, OLD + "\n"],
)
def test_names_outside_the_pattern_are_rejected(backup_dir: Path, name: str) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    assert BACKUP_NAME_RE.fullmatch(name) is None
    assert find_backup_file(str(backup_dir), name) is None


def test_find_returns_the_path_of_a_listed_dump(backup_dir: Path) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    assert find_backup_file(str(backup_dir), OLD) == backup_dir / OLD
    assert find_backup_file(str(backup_dir), NEW) is None
    assert find_backup_file("", OLD) is None


# --- 날마다의 띠 · 다음 때 ------------------------------------------------------------

NOON = datetime(2026, 12, 24, 12, 0, tzinfo=clock.KST)


def make_files(*days: str) -> list[BackupFile]:
    return [BackupFile(f"sop-md-editor_{day}-060000.dump", 1, NOON) for day in days]


def read_strip(*days: str) -> str:
    """12-11 ~ 12-24를 글자 열넷으로 — o 뜸 · x 빠짐 · . 빠진 것이 아님."""
    return "".join({"made": "o", "missing": "x", "none": "."}[each.state] for each in list_backup_days(make_files(*days), NOON))


def test_a_day_without_a_dump_is_missing_only_after_the_first_dump_and_before_today() -> None:
    assert read_strip("20261220", "20261222", "20261223") == "." * 9 + "oxoo."
    assert read_strip("20261201", "20261224") == "x" * 13 + "o"  # 첫 덤프가 띠보다 앞이면 모두 센다
    assert read_strip("20269999", "20261223") == "." * 12 + "o."  # 이름 꼴은 맞아도 없는 날짜


def test_a_folder_without_dumps_has_no_strip() -> None:
    assert list_backup_days([], NOON) == []


@pytest.mark.parametrize(("days", "expected"), [((), 24), (("20261223",), 24), (("20261224",), 25)])
def test_the_next_backup_is_today_until_there_is_one_of_today(days: tuple[str, ...], expected: int) -> None:
    assert get_next_backup_at(make_files(*days), NOON) == datetime(2026, 12, expected, 6, 0, tzinfo=clock.KST)


# --- 요청 줄 · 기다림 · 실패 -----------------------------------------------------------


def test_request_writes_one_row_and_a_second_press_joins_it(client: TestClient, clean_runs: None) -> None:
    async def work() -> tuple:
        async with SessionLocal() as session:
            first = await request_backup(session, "dev.admin")
            second = await request_backup(session, "other.admin")
            rows = list(await session.scalars(select(BatchJobRun)))
            pending = await read_pending_request(session)
            return first, second, rows, pending

    first, second, rows, pending = run_async(client, work)

    assert second == first
    assert [(row.job, row.outcome, row.detail) for row in rows] == [(JOB_DB_BACKUP, "requested", "dev.admin")]
    assert pending is not None and pending.stage == "waiting"


def test_pending_prefers_running_over_waiting(client: TestClient, clean_runs: None) -> None:
    put_run(client, "requested", "a", ago=timedelta(seconds=30))
    put_run(client, "running", "a", ago=timedelta(seconds=20))

    async def work():
        async with SessionLocal() as session:
            return await read_pending_request(session)

    pending = run_async(client, work)

    assert pending is not None and pending.stage == "running"
    assert 15 <= read_age_seconds(pending.since, clock.now()) <= 60


def test_last_failure_only_when_it_is_newer_than_the_last_success(client: TestClient, clean_runs: None) -> None:
    async def read():
        async with SessionLocal() as session:
            return await read_last_failure(session)

    assert run_async(client, read) is None
    put_run(client, "failure", "pg_dump or verify failed", ago=timedelta(minutes=5))
    failure = run_async(client, read)
    assert failure is not None and failure.detail == "pg_dump or verify failed"

    put_run(client, "success", "x.dump (1M)", ago=timedelta(minutes=1))
    assert run_async(client, read) is None


# --- 라우트 --------------------------------------------------------------------------


def test_routes_refuse_a_non_admin(client: TestClient, sysadmin: None, backup_dir: Path) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    write_alive(backup_dir)
    calls = (
        client.get("/api/admin/batch-runs", headers=MEMBER),
        client.get("/api/admin/backups", headers=MEMBER),
        client.post("/api/admin/backups/run", headers=MEMBER),
        client.get(f"/api/admin/backups/{OLD}", headers=MEMBER),
    )
    for response in calls:
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "not_admin"


def test_list_reports_state_files_pending_and_failure(client: TestClient, sysadmin: None, backup_dir: Path, clean_runs: None) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    write_alive(backup_dir)
    put_run(client, "failure", "pg_dump or verify failed")
    put_run(client, "requested", "dev.admin")

    body = client.get("/api/admin/backups", headers=ADMIN).json()

    assert body["state"] == "ready"
    assert [(item["name"], item["size"]) for item in body["files"]] == [(OLD, 4)]
    assert body["files"][0]["modified_at"].endswith("+09:00")
    assert body["pending"]["stage"] == "waiting" and body["pending"]["age_seconds"] >= 0
    assert body["pending"]["since"].endswith("+09:00")
    assert body["failed"]["detail"] == "pg_dump or verify failed"
    assert len(body["days"]) == 14 and body["days"][-1] == {"day": clock.now().date().isoformat(), "state": "none"}
    assert body["next_at"] == f"{clock.now().date().isoformat()}T06:00:00+09:00"


def test_list_is_off_without_a_configured_folder(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch, clean_runs: None) -> None:
    monkeypatch.setattr(settings, "app_backup_dir", "")
    assert client.get("/api/admin/backups", headers=ADMIN).json() == {"state": "off", "files": [], "days": [], "next_at": None, "pending": None, "failed": None}


@pytest.mark.parametrize("alive_age", [None, STALE_AFTER_SECONDS + 5])
def test_run_is_409_unless_the_sidecar_is_ready(client: TestClient, sysadmin: None, backup_dir: Path, clean_runs: None, alive_age: float | None) -> None:
    if alive_age is not None:
        write_alive(backup_dir, alive_age)

    response = client.post("/api/admin/backups/run", headers=ADMIN)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "backup_unavailable"
    assert client.get("/api/admin/backups", headers=ADMIN).json()["pending"] is None


def test_run_when_ready_is_202_and_writes_the_request_row(client: TestClient, sysadmin: None, backup_dir: Path, clean_runs: None) -> None:
    write_alive(backup_dir)

    response = client.post("/api/admin/backups/run", headers=ADMIN)

    assert response.status_code == 202
    assert response.json()["requested_at"].endswith("+09:00")
    again = client.post("/api/admin/backups/run", headers=ADMIN)
    assert again.json() == response.json()  # 두 번 눌러도 요청은 하나
    assert client.get("/api/admin/backups", headers=ADMIN).json()["pending"]["stage"] == "waiting"


def test_download_returns_the_file_bytes(client: TestClient, sysadmin: None, backup_dir: Path) -> None:
    payload = bytes(range(256)) * 3
    (backup_dir / OLD).write_bytes(payload)

    response = client.get(f"/api/admin/backups/{OLD}", headers=ADMIN)

    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["content-type"] == "application/octet-stream"
    assert OLD in response.headers["content-disposition"]


def test_download_with_an_encoded_slash_is_404(client: TestClient, sysadmin: None, backup_dir: Path) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    assert client.get(f"/api/admin/backups/..%2F{OLD}", headers=ADMIN).status_code == 404


@pytest.mark.parametrize("name", [NEW, "pre-restore-20261211-070000.dump", ALIVE_FILE, "notes.txt"])
def test_download_of_an_unknown_name_is_404(client: TestClient, sysadmin: None, backup_dir: Path, name: str) -> None:
    (backup_dir / OLD).write_bytes(b"data")
    (backup_dir / "pre-restore-20261211-070000.dump").write_bytes(b"secret")
    write_alive(backup_dir)

    response = client.get(f"/api/admin/backups/{name}", headers=ADMIN)

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "backup_not_found"


def test_batch_runs_lists_results_and_hides_the_pending_rows(client: TestClient, sysadmin: None, clean_runs: None) -> None:
    put_run(client, "success", "a.dump (1M)")
    put_run(client, "failure", "pg_dump or verify failed")
    put_run(client, "requested", "dev.admin")
    put_run(client, "running", "dev.admin")

    body = client.get("/api/admin/batch-runs", headers=ADMIN).json()

    assert [(row["job"], row["outcome"], row["detail"]) for row in body] == [
        (JOB_DB_BACKUP, "failure", "pg_dump or verify failed"),
        (JOB_DB_BACKUP, "success", "a.dump (1M)"),
    ]
    assert all(row["ran_at"].endswith("+09:00") for row in body)
