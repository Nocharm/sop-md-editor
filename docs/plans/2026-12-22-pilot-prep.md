# 시범 준비 1 — HR 동기화 · 일간 백업 (계획)

> 2026-12-22 · 설계 [`../specs/2026-12-22-pilot-prep-design.md`](../specs/2026-12-22-pilot-prep-design.md) S1~S12를 만든다. 스텝마다 브랜치 하나 → 브랜치 diff 검토 한 번(opus) → main에 `--no-ff` → 브랜치 지우기. 원본 sop-archivist는 읽기만 한다. 하위 에이전트는 서버 · 브라우저 · docker를 띄우지 않는다(단위 시험 · lint · tsc까지) — 스모크 · 화면 · docker 확인은 메인 세션.

## 차례

| 스텝 | 브랜치 | 맡김 | 한 문장 |
|---|---|---|---|
| P1 | `feat/backup-sidecar` | sonnet | 운영 DB를 매일 06:00에 덤프하는 사이드카 · 배포 가드 · 관리자 백업 API |
| P2 | `feat/backup-admin` | sonnet | 관리 화면 Backups 탭(상태 · 목록 · 받기 · 지금 백업) + 스모크 12 |
| P3 | `feat/hr-sync` | opus | n8n HR 웹훅으로 직원 · 부서를 맞추는 backend(밤 · 로그인 · 관리자 API) + 가짜 HR 서버 |
| P4 | `feat/hr-sync-admin` | sonnet | 관리 화면 Directory sync 탭 + 스모크 13 |

P1 → (P2 ∥ P3) → P4. P2와 P3은 다른 워크트리에서 함께 돈다 — P3은 프런트 파일을 고치지 않고(새 거절 코드는 보고에 적는다), 메인 세션이 P3 끝에 `rule.<code>` 문구를 더한다.

## P1 `feat/backup-sidecar`

**옮길 원본**(sop-archivist): `scripts/db-backup.sh` · `docker-compose.yml`의 `db-backup` 서비스와 backend 마운트 · `ci/deploy.sh`(BACKUP_DIR 가드 176~195행, `dump_before_deploy` 274~310행, 개발 스택 up 420~427행, 사이드카 다시 만들기 438~443행) · `backend/app/backups.py` · `backend/app/routers/admin.py`(batch-runs · backups 379~460행) · `backend/app/models.py` `BatchJobRun` · `docs/deploy/backup.md`.

**바꿀 것**: 접두 `sop-md-editor_`, `BACKUP_TIME` 기본 06:00, 권한은 `require_sysadmin`(403 `not_admin`), 거절은 `raise_rule`(`backup_unavailable` 409 · `backup_not_found` 404) + `frontend/src/lib/i18n-messages.ts`의 `rule.<code>` en · ko 한 쌍, 배포 탈출구 `SMDE_PRE_DEPLOY_DUMP=skip`, md-editor `ci/deploy.sh`의 지금 꼴(`STACK` prod|dev · `run_compose` · 복사 목록) 위에 더한다.

**파일**
- `backend/alembic/versions/0009_batch_job_runs.py` · `app/models.py` `BatchJobRun`(job String(40) · outcome String(10) 기본 키, ran_at, detail — 사이드카 INSERT와 계약)
- `backend/app/backups.py`(상태 off · no_sidecar · stale · ready, 이름 꼴, 목록 · 찾기 · 요청 줄 · 기다리는 요청 · 마지막 실패)
- `backend/app/routers/admin_jobs.py`: `GET /api/admin/batch-runs` · `GET /api/admin/backups` · `POST /api/admin/backups/run`(202) · `GET /api/admin/backups/{name}` — `main.py`에 붙인다
- `app/settings.py` `app_backup_dir` · `.env.example` · `docker-compose.yml`(`db-backup` · backend 읽기 전용 마운트 · `APP_BACKUP_DIR: /backups`)
- `scripts/db-backup.sh`(저장소 루트에 새 폴더) · `ci/deploy.sh` · `ci/test-deploy.sh`
- 시험: `backend/tests/test_backups.py`(상태 넷 · 이름 꼴 밖 파일과 `../` 이름 거절 · 요청 줄 · 라우트 403 · 409 · 404 · 받기 바이트), `test_deploy_config.py`(사이드카 이미지 · 마운트 · `APP_BACKUP_DIR`), `ci/test-deploy.sh` 경우(배포 폴더 안 · 다른 상대 경로 · 개발 스택의 다른 경로는 거절, DRY_RUN의 개발 up에 사이드카 없음)
- 문서: `docs/deploy/backup.md`(정책 · 확인 · 되살리기 절차 · 배포 직전 덤프), `docs/deploy/setup-once.md`(.env 줄 · 백업 절), `backend/CLAUDE.md` 구조 줄, `PROGRESS.md`

**끝**: backend 시험 · ruff, 프런트 lint · tsc · vitest, `sh ci/test-deploy.sh`, `sh -n scripts/db-backup.sh`.
**메인 확인**: 로컬 docker `postgres:16-alpine`에 backend 리비전을 올리고 사이드카 컨테이너를 임시 폴더로 돌려 — 덤프 · 확인 · `.alive` · `batch_job_runs` 성공 줄, 요청 줄을 5초 안에 집음, 보관 일수 넘은 파일 지움, backend `GET /api/admin/backups`가 그 폴더를 읽음.

## P2 `feat/backup-admin`

**참고**: sop-archivist `frontend/src/components/admin/backups-panel.tsx` · `batch-runs-panel.tsx`(화면 꼴만), md-editor `app/admin/page.tsx` · `components/admin/icons-tab.tsx`(모양).

**파일**: `frontend/src/lib/api-admin.ts`(목록 · 지금 백업 · 받기 · batch-runs), `components/admin/backups-tab.tsx`, `app/admin/page.tsx`(탭 `backups`), `lib/i18n-messages.ts`(`admin.tab.backups` · `admin.backups.*` en · ko), `frontend/scripts/pw-smoke.mjs` 12단계 · `frontend/scripts/README.md`, `frontend/CLAUDE.md` 구조 줄, `PROGRESS.md`.

**화면**: 상태 한 줄(꺼짐 · 사이드카 없음 · 멈춤 · 돎), 지금 백업(돎이고 기다리는 요청이 없을 때만), 기다리는/뜨는 중 줄(몇 초 전), 마지막 실패 줄, 덤프 표(이름 · 크기 · 시각 KST · 받기), 마지막 성공 · 실패 시각(batch-runs `db_backup`).

**스모크 12 `admin-backups`**: backend를 `APP_BACKUP_DIR=./smoke-backups`로 띄운다(README에). 스크립트가 폴더 · 새 `.alive` · 알려진 바이트의 `sop-md-editor_20261222-060000.dump`를 만들고 → dev.admin 관리 → Backups → 돎 · 그 파일 줄 → 받기 바이트가 같음 → 지금 백업 → 기다리는 줄.

**끝**: 프런트 lint · tsc · vitest. **메인**: build 경고 0, 스모크 1~12, 탭 화면(라이트 · 다크).

## P3 `feat/hr-sync`

**옮길 원본**(sop-archivist): `backend/app/hr/client.py` · `service.py` · `scheduler.py` · `history.py`, `backend/app/routers/me.py` 40~55행, `backend/app/routers/admin.py` hr-sync 라우트(330~380행), `models.py` `HrSyncRun`, `backend/tests/`의 HR 시험.

**바꿀 것**(설계 S1~S9)
- 클라이언트는 표준 라이브러리(`urllib.request` + `asyncio.to_thread`, 기한 전부 180초 · 부서 60초 · 한 사람 10초). 실패는 `HrSourceError`(글은 예외 클래스 이름 · HTTP 상태만). 주소 · 토큰 · 행 값은 로그 · DB · 응답에 싣지 않는다.
- 사람은 지우지 않는다: 피드에서 빠지거나 status가 재직이 아니면 `active=false`, 다시 나타나면 되살림. 부서는 지운다(HR 부서만, `source`) — 그 부서를 가리키는 문서는 바꾸지 않고 고아 부서로 본다(사용자 결정 2026-12-22, bpm처럼). dev 행은 손대지 않는다.
- 지키는 문: 머리 count ≠ 행 수 · 빈 피드 · 비활성으로 바뀌는 사람 > `HR_SYNC_DELETE_CAP_PCT`% × 관리 중 재직 행, 또는 지울 부서 > 같은 % × 관리 부서(0이면 끔) → 아무것도 바꾸지 않고 기록만. 같은 loginId 여럿은 재직 행. 피드에 없는 칸은 저장된 값.
- 조직 단계(orgLevels) · 조직도는 옮기지 않는다.
- 밤 06:30 KST + 따라잡기(마지막 성공이 24시간보다 오래면 기동 5분 뒤). `HR_SYNC_ENABLED`가 밤 · 로그인 둘을 켠다. 관리자 미리 보기 · 지금 맞추기는 주소 · 키만 있으면.
- 로그인: `/api/me`가 keycloak · 켜짐이면 그 사람을 하루(KST) 한 번 맞춘다(10초, 실패는 경고 한 줄 — 응답은 그대로).
- 관리자 API(`app/hr/router.py`, `require_sysadmin`): `GET /api/admin/hr-sync`(configured · enabled · next_run_at · 마지막 성공 · 실패) · `GET /api/admin/hr-sync/preview`(쓰지 않음, 새 · 비활성 될 loginId 표본 50) · `POST /api/admin/hr-sync`(요약, 멈춤은 오류가 아니라 요약의 `aborted_reason`) · `GET /api/admin/hr-sync/runs?limit=` · `GET /api/admin/hr-sync/orphans`(고아 부서 — 부서 코드와 문서). 거절은 `raise_rule`: 503 `hr_not_configured` · 502 `hr_source_failed`(context `reason`) · 409 `hr_sync_too_soon` · 409 `hr_sync_running`.
- 리비전 `0010_hr_sync`: `hr_sync_runs`, `departments.source`(server_default `'hr'`, 이미 있는 행은 `'dev'`). dev 시드 부서는 `source="dev"`.
- `directory.list_departments`는 그대로(있는 부서 모두), 새 문서는 없는 부서를 `unknown_department`로 거절(옛 문서는 그대로 — 고아 부서).
- settings · `.env.example` · compose: `N8N_HR_URL` · `N8N_HR_TOKEN` · `HR_SYNC_ENABLED`(false) · `HR_SYNC_DELETE_CAP_PCT`(20).
- 가짜 HR `backend/scripts/fake_hr_server.py`: 표준 라이브러리, `--port` 기본 9787, 경로 무엇이든 POST, `X-API-Key` = env `FAKE_HR_TOKEN`(기본 `fake-hr-token`), 합성 부서 넷 · 직원 여덟(퇴직 하나), `FAKE_HR_SCENARIO` = normal · empty · count-mismatch · mass-leave.
- 프런트 파일은 고치지 않는다.

**시험**: 클라이언트(urlopen 바꿔치기 — 읽기 · count · 헤더 · 기한 · 2xx 밖), 서비스(만들기 · 고치기 · 없는 칸 지킴 · 빠지면 비활성 · 되살림 · dev 행 그대로 · 부서 같음 · 문 셋은 무변경 · 중복 · 잠금 · 5분 · 미리 보기 무변경 · 기록 200개 · batch_job_runs), 스케줄러(첫 기다림), 라우터(403 · 503 · 502 · 409), me(하루 한 번 · 실패해도 200 · dev는 안 함), directory · 문서 만들기(비활성 부서), 리비전(dev 부서가 `dev`로).
**끝**: backend 시험(새 거절 코드의 두 언어 문구 시험만 빼고) · ruff. **메인**: `rule.<code>` 문구 → 전체 시험, 가짜 HR 서버로 로컬 맞추기(문 셋 시나리오 포함).

## P4 `feat/hr-sync-admin`

**참고**: sop-archivist `frontend/src/components/admin/hr-sync-panel.tsx`(화면 꼴만).

**파일**: `api-admin.ts`(HR 다섯), `components/admin/directory-tab.tsx`, 관리 탭 `directory`, i18n `admin.tab.directory` · `admin.directory.*`, 스모크 13 · README(backend env `N8N_HR_URL=http://127.0.0.1:9787/webhook/hr` · `N8N_HR_TOKEN=fake-hr-token`, 터미널 넷째에 가짜 HR), `frontend/CLAUDE.md`, `PROGRESS.md`.

**화면**: 상태(설정됨 · 켜짐 · 다음 실행 · 마지막 성공 · 실패), 미리 보기 → 수(본 · 새 · 고침 · 비활성 · 되살림, 부서) + 표본, 지금 맞추기(비활성이 있으면 확인 창) → 요약, 기록 표(최근 20), 고아 부서 목록(부서 코드 · 문서 — 누르면 그 문서).

**스모크 13 `admin-directory-sync`**: dev.admin 관리 → Directory sync → 설정됨 · 꺼짐 → 미리 보기 → 새 N → 지금 맞추기 → 만든 수 N · 기록 맨 위 성공 → `GET /api/directory/employees?q=<합성 id>`가 그 사람을 찾음.

**끝**: 프런트 lint · tsc · vitest. **메인**: build, 스모크 1~13(새 DB), 탭 화면.

## 마무리 (메인)

전체 시험 · build · 스모크 1~13 · 고친 화면 사진 → 폰 보고 HTML → 메모리. 끝난 계획의 결정은 설계로 옮기고 계획을 지운다(사용자가 말할 때).
