---
paths:
  - "backend/app/backups.py"
  - "backend/app/batch_runs.py"
  - "backend/app/routers/admin_jobs.py"
  - "backend/tests/test_backup*.py"
  - "scripts/db-backup.sh"
---

# 백업 · 배치 실행 기록 — `app/backups.py` · `app/batch_runs.py`

경로는 `backend/` 기준(`scripts/db-backup.sh`는 저장소 루트).

- `app/backups.py`
  - 백업 폴더 읽기(사이드카 `scripts/db-backup.sh`와 계약: 이름 꼴 `BACKUP_NAME_RE`(늘 `fullmatch` — `$`는 끝 줄바꿈 앞도 맞는다) · `.alive-sop-md-editor`(`ALIVE_FILE`) · 요청 줄): `read_backup_state`(off · no_sidecar · stale(표지 120초 넘게 그대로) · ready) · `list_backup_files`
  - `find_backup_file`(`lstat` 일반 파일만 — 링크는 안 따라감, 이름 꼴 밖은 None — 경로를 못 벗어난다) · `request_backup`(`('db_backup','requested')` 줄 넣기만, 이미 기다리거나 뜨는 중이면 그 시각) · `read_pending_request`(running이 waiting보다 먼저)
  - `list_backup_days`(화면의 14일 띠 — 덤프 **이름의 날짜**로 본다. 첫 덤프보다 앞선 날과 오늘은 빠진 날이 아니다: 막 띄운 서버와 아직 뜰 수 있는 오늘이 빨갛게 보이지 않게) · `get_next_backup_at`. `BACKUP_TIME` · `SHOWN_DAYS`는 사이드카의 기본값과 같다(`tests/test_backup_contract.py`가 맞댄다). 관리 첫 화면과 백업 화면이 같은 것을 읽는다
  - `read_last_failure`(판정은 `app/batch_runs.py` — 성공이 더 늦으면 None). 시각은 `app.clock.as_kst`(sqlite 벽시계 · PG UTC를 KST로). 폴더는 `settings.app_backup_dir`(비면 꺼짐), compose가 읽기 전용으로 붙인다. 운영 절차 `docs/deploy/backup.md`.
- `app/batch_runs.py` — `batch_job_runs` 쓰기 `record_batch_run`(commit은 부르는 쪽) · 읽기 `read_job_status`(마지막 성공 · **가장 최근 결과가 실패일 때만 실패** — 백업 · HR 화면이 같은 판정). 작업 이름 `db_backup`(사이드카) · `JOB_HR_SYNC`.
- 표 `batch_job_runs`(`BatchJobRun`, 기본 키 (job, outcome), 리비전 `0009`)는 **db-backup 사이드카가 psql로 직접 INSERT하는 계약 표** — 칸을 바꾸면 `scripts/db-backup.sh`도 같은 커밋에서.
- 라우트 `admin_jobs`(전부 `require_sysadmin`: `GET /api/admin/batch-runs`(요청 · 뜨는 중 줄 뺀 최신 결과) · `GET /api/admin/backups`(`{state, files, days, next_at, pending, failed}` — next_at은 ready일 때만) · `POST /api/admin/backups/run`(202, state가 ready가 아니면 409 `backup_unavailable`) · `GET /api/admin/backups/{name}`(없거나 이름 꼴 밖이면 404 `backup_not_found`, 파일 I/O는 `asyncio.to_thread`))

## 시험

- `tests/test_backup_contract.py` — `scripts/db-backup.sh` · `ci/deploy.sh`를 글로 읽어 이름 접두 · 표지 이름 · 매일의 때 · 보관하는 날 수 · outcome 낱말 · `batch_job_runs` INSERT 칸이 `app/backups.py` · `BatchJobRun`과 같은지 본다(한쪽만 고치면 깨진다).
- `tests/test_backups.py` — 백업 상태 넷 · 이름 꼴 · 요청 줄 · 대기 · 실패 · `/api/admin` 라우트(403 · 409 · 404 · 받기 바이트 · batch-runs · 링크 이름 · `as_kst` UTC). 시험은 `tmp_path` + `monkeypatch`로 `settings.app_backup_dir`.
