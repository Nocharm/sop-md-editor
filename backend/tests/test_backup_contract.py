"""db-backup 사이드카 · 배포 스크립트와 backend 백업 모듈이 같은 계약을 말하는지 — 한쪽만 고쳐 어긋나는 것을 막는다."""

import re
from pathlib import Path

from app import backups
from app.models import BatchJobRun

ROOT = Path(__file__).resolve().parents[2]
SIDECAR = (ROOT / "scripts" / "db-backup.sh").read_text(encoding="utf-8")
DEPLOY = (ROOT / "ci" / "deploy.sh").read_text(encoding="utf-8")
SMOKE = (ROOT / "frontend" / "scripts" / "pw-smoke.mjs").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
PREFIX = "sop-md-editor_"


def test_dump_name_prefix_is_the_same_in_the_sidecar_deploy_script_and_backend() -> None:
    assert f'PREFIX="{PREFIX}"' in SIDECAR
    assert backups.BACKUP_NAME_RE.pattern.startswith(f"^{PREFIX}")
    assert backups.BACKUP_NAME_RE.fullmatch(f"{PREFIX}20261222-060000.dump")
    # 배포 직전 덤프 · 확인 패턴도 같은 접두와 꼴
    assert f'"/backups/{PREFIX}$ts.dump"' in DEPLOY
    assert f"{PREFIX}[0-9]*-[0-9]*.dump" in DEPLOY
    # 사이드카의 이름 꼴: PREFIX + YYYYMMDD-HHMMSS + .dump
    assert 'date +%Y%m%d-%H%M%S' in SIDECAR and 'name="${PREFIX}$ts.dump"' in SIDECAR


def test_heartbeat_file_name_is_the_same_in_the_sidecar_and_backend() -> None:
    match = re.search(r'^ALIVE="\$BACKUP_DIR/([^"]+)"', SIDECAR, re.MULTILINE)
    assert match is not None
    assert match.group(1) == backups.ALIVE_FILE == ".alive-sop-md-editor"
    # 스모크 12단계가 사이드카 대신 놓는 표지도 같은 이름이어야 상태가 ready다
    assert f'"{backups.ALIVE_FILE}"' in SMOKE


def test_the_daily_time_and_the_days_kept_are_the_defaults_of_the_sidecar() -> None:
    # 화면의 "다음"과 띠의 길이가 이것이다 — compose는 BACKUP_TIME을 넘기지 않는다
    assert f'BACKUP_TIME="${{BACKUP_TIME:-{backups.BACKUP_TIME:%H:%M}}}"' in SIDECAR
    assert f'RETENTION_DAYS="${{BACKUP_RETENTION_DAYS:-{backups.SHOWN_DAYS}}}"' in SIDECAR
    assert "BACKUP_TIME" not in COMPOSE


def test_outcome_words_are_the_same_in_the_sidecar_and_backend() -> None:
    recorded = set(re.findall(r"record_status (\w+)", SIDECAR))
    assert recorded == {"success", "failure"}
    assert f"outcome = '{backups.RUNNING}'" in SIDECAR
    assert f"outcome = '{backups.REQUESTED}'" in SIDECAR
    assert f"'{backups.JOB_DB_BACKUP}'" in SIDECAR
    assert set(backups.PENDING_OUTCOMES) == {backups.REQUESTED, backups.RUNNING}


def test_insert_column_list_matches_the_batch_job_runs_model() -> None:
    match = re.search(r"INSERT INTO batch_job_runs \(([^)]*)\)", SIDECAR)
    assert match is not None
    columns = [name.strip() for name in match.group(1).split(",")]
    assert columns == [column.name for column in BatchJobRun.__table__.columns]
    assert BatchJobRun.__tablename__ == "batch_job_runs"
    primary_key = [column.name for column in BatchJobRun.__table__.primary_key.columns]
    assert f"ON CONFLICT ({', '.join(primary_key)})" in SIDECAR
