# DB 자동 백업 · 복구 런북

운영 서버(사내 71번) Postgres의 자동 백업 정책과 복구 절차. 백업 주체는 compose의 `db-backup` 사이드카(`scripts/db-backup.sh`, `postgres:16-alpine` — db와 같은 이미지, 서버에 이미 있어 반입할 것이 없다). 서버 명령은 bash 기준이고 `docker compose` 명령은 **배포 폴더**에서 실행한다. 복구는 파이프라인이 아니라 사람이 손으로 하는 절차다. sop-archivist에서 돌고 있는 방식을 옮겼다(설계 `docs/specs/2026-12-22-pilot-prep-design.md` S10).

> 최초 셋업(`BACKUP_DIR` · `BACKUP_RETENTION_DAYS`)은 [`setup-once.md`](setup-once.md) A2 · A6. 관리 화면 Admin → Backups(상태 · 목록 · 받기 · 지금 백업)이 이 API를 그린다.

## 1. 백업 정책

| 항목 | 값 |
|------|-----|
| 대상 | Postgres 전체(`pg_dump -Fc`, 압축 custom 포맷). 앱의 영속 상태(문서 · 판 · 원문 · 보관 PDF · 그림 · 들여온 Word와 그 출력물)는 전부 DB에 있어 덤프 하나로 앱 상태 전부가 커버된다 |
| 주기 | 매일 **06:00 KST** 이후 하루 1회(같은 서버가 bpm 03:30 · 04:00, sop-archivist 05:00 백업 · 05:30 HR 동기화를 돌려 30분씩 비킨다 — 이 앱은 백업 06:00, HR 동기화 06:30) + 컨테이너 기동 직후 오늘자 덤프가 없으면 즉시 1회 + 관리자의 **Back up now**(§2.5, 5초 안에 집는다) + **운영 배포 직전 1회**(아래) |
| 저장 위치 | 호스트 `${BACKUP_DIR}`(기본 `./backups`, 배포 폴더 기준) — 배포가 지우지 않는 곳(`.env`와 함께, 복사 목록에 없다). git 추적 제외. 배포 폴더 안의 다른 경로는 `ci/deploy.sh`가 거절한다. **앱마다 전용 폴더 하나** — 홈이나 여럿이 나누는 상위 폴더를 `BACKUP_DIR`로 두지 않는다(사이드카가 폴더를 0755로 바꾼다). 이름 접두 · 표지 이름은 이 앱 것이라 같은 NAS 폴더를 나눠도 서로 안 지우지만, 권한은 나눌 수 없다 |
| 파일명 | `sop-md-editor_YYYYMMDD-HHMMSS.dump`(KST) |
| 보존 | `${BACKUP_RETENTION_DAYS}`(기본 14)일 초과분은(폴더 바로 아래의 이 접두 덤프 파일만) 백업 성공 시마다 자동 삭제. `pre-restore-*.dump`처럼 접두가 다른 파일은 지우지 않는다 |
| 무결성 | 덤프 직후 `pg_restore --list` 검증을 통과해야만 `.dump`로 확정한다(`.tmp`로 쓰고 이름을 바꾼다). 실패하면 `.tmp`를 지우고 FAIL 로그 + `batch_job_runs` 실패 줄을 남기고 60초 뒤 다시 한다 |
| 권한 | 폴더 **0755**, 덤프 **0644**(`umask 022`) — 비root backend가 읽기 전용 마운트로 목록 · 받기를 내고, 서버 계정이면 sudo 없이 읽는다. 덤프에는 직원 디렉터리와 **SOP 원문 · 그림 · 들여온 Word 원본과 그 출력물 PDF가 모두** 들어 있어 덤프 자체가 대외비 자료다. 서버 밖으로 옮긴 사본은 사적으로 다룬다(§5) |
| 시간대 | alpine(musl)엔 zoneinfo가 없어 `TZ=KST-9`(POSIX 오프셋)를 쓴다. KST는 DST가 없어 안전하다 |
| 사이드카 생존 표지 | `.alive-sop-md-editor`를 5초마다(덤프 중에도) 갱신 — backend가 2분 넘게 그대로면 "멈춤"으로 본다 |

**배포 직전 덤프**: 운영 배포는 새 코드를 띄우기 전에 `ci/deploy.sh`가 돌고 있는 `db-backup` 컨테이너 안에서 `pg_dump` → `pg_restore --list` 검증을 한 번 돌려 같은 폴더 · 같은 이름 꼴로 남긴다. 배포가 backend를 다시 띄우면 Alembic이 스키마를 올리고 코드를 되돌려도 스키마는 내려가지 않아, 낮 배포를 되돌릴 때 기댈 곳이 새벽 덤프뿐이던 것을 막는다. 앱은 덤프하는 동안 그대로 돈다.

- Job 로그에는 파일 이름만 찍힌다(`[deploy] pre-deploy dump: sop-md-editor_….dump`). 그날 06:00 전에 배포하면 이 덤프가 "오늘자"로 세어져 그날 밤 덤프는 건너뛴다.
- **덤프가 실패하면 배포를 멈춘다**(아무것도 바꾸지 않은 채 — 복사 앞이다). `db-backup`이 돌지 않거나 디스크가 찼거나 DB가 내려가 있을 때다.
- 덤프 없이 꼭 올려야 하면(백업 폴더 자체를 고치는 날) 배포 Job 변수 `SMDE_PRE_DEPLOY_DUMP=skip`을 준다 — 로그에 `SKIPPED`가 찍힌다. `skip` 말고 다른 값은 배포가 거절한다. 프로젝트 CI/CD 변수로 걸어 두지 않는다(늘 건너뛰게 된다).
- 첫 배포(이 프로젝트의 `pgdata` 볼륨이 아직 없음 — 컨테이너만 지워지고 볼륨이 남았으면 첫 배포가 아니라 덤프한다)와 개발 스택(사이드카 없음)은 덤프하지 않는다.
- `scripts/db-backup.sh`가 바뀐 배포는(첫 배포는 `up`이 새 파일로 처음 만든다) `ci/deploy.sh`가 `db-backup`을 다시 만든다 — 스크립트가 bind mount라 `up`만으로는 옛 고리가 계속 돈다.

**메모리**: `db-backup`은 512M이다 — `pg_dump`가 행 하나를 COPY 메시지 하나로 받아 큰 값(보관 PDF 등)의 약 4배가 든다(2026-12-22 실측: 25 MiB 행은 64M에서 죽고 100 MiB 행도 512M에서 정상). 종료 신호(`docker stop` · 다시 만들기)를 받으면 뜨던 덤프를 거두고 `.tmp`를 지운다(SIGKILL로 남은 `.tmp`는 다음 기동이 10분 지난 것부터 지운다). 그때 집힌 Back up now 요청은 사라지니 다시 누른다.

**덤프 크기**: 들여온 Word 원본과 작성자가 함께 올린 출력물 PDF(파일마다 25 MiB까지), 거기서 나온 그림이 덤프에 들어가 들여온 만큼 커진다. DB에서는 만들지 않은 들여오기를 7일 뒤에, 원래 Word와 출력물을 그 문서가 처음 발행될 때(5단계 W8) 지우지만, 그전에 뜬 덤프에는 보존 일수만큼 더 남는다. 리비전 `0019`를 손으로 내리면 출력물 PDF가, `0015`를 내리면 원래 Word · 들여오기 보고 · 아이콘 별칭 · 그림의 폭 · 확정 사건이 사라진다(덤프에만 남는다) — 내리기 전에 한 번 뜬다.

**한계**: 백업이 같은 서버 디스크에만 있다. 서버 디스크 장애 · 서버 유실 시 백업도 함께 잃는다. 오프서버 사본은 운영자의 일이다(§5).

**`.env`는 별도 수동 백업**: 시크릿이 있어 git 밖 자산이다. 서버 재구축에 필수이므로 접근이 제한된 곳에 사본을 둔다.

## 2. 동작 확인 (배포 후)

```bash
cd <배포 폴더>
docker compose --project-name sop-md-editor ps db-backup              # Up
docker compose --project-name sop-md-editor logs --tail 5 db-backup   # "[db-backup] ... KST ok sop-md-editor_....dump (크기)"
ls -lh backups/                                                       # 일자별 덤프 + .alive-sop-md-editor(5초마다 갱신)
```

FAIL 로그가 반복되면 db 상태(`docker compose ps db`)와 `.env`의 `POSTGRES_*` 값을 본다.

사이드카는 `batch_job_runs`에 결과를 psql로 기록한다(`job='db_backup'`, `outcome` = success | failure). 표는 backend 리비전 `0009`가 만들고 사이드카는 직접 만들지 않는다 — 생길 때까지 최대 1분 기다린다(먼저 만들면 0009가 "already exists"로 깨진다). 칸 계약은 `backend/app/models.py` `BatchJobRun`과 `scripts/db-backup.sh` `record_status`가 같이 움직인다.

**첫 기동의 첫 덤프는 비어 있을 수 있다.** db가 healthy가 되면 사이드카가 바로 덤프를 뜨는데 그때 backend 마이그레이션이 아직 끝나지 않았을 수 있다. 오늘자 덤프가 있으면 사이드카는 다시 뜨지 않으므로 **의미 있는 첫 덤프는 다음 06:00 KST 이후다.** 쓰기 시작 전에 보험이 필요하면 **Back up now**(§2.5)로 한 번 뜬다.

## 2.5 지금 백업 · 받기 (관리자 API)

권한은 `APP_SYSADMINS`(시스템 관리자)뿐이다. 화면은 Admin → Backups이다(상태 · 덤프 목록 · 받기 · Back up now).

- `GET /api/admin/backups` — `{state, files, days, next_at, pending, failed}`. days는 최근 14일에 덤프가 있었는지(made · missing · none — 첫 덤프보다 앞선 날과 아직 뜰 수 있는 오늘은 none), next_at은 자동으로 다음에 뜰 때(state가 `ready`일 때만). state는 `off`(`APP_BACKUP_DIR` 비어 있음 — 로컬 기본) · `no_sidecar`(`.alive-sop-md-editor` 없음 — 개발 스택 · 로컬) · `stale`(`.alive-sop-md-editor`가 2분 넘게 그대로) · `ready`. files는 정해진 이름 꼴의 덤프만 최신순(`pre-restore-*` · `.tmp`는 목록 · 받기 모두 밖).
- `POST /api/admin/backups/run` — **Back up now**. state가 `ready`일 때만(아니면 409 `backup_unavailable`) `batch_job_runs`에 `('db_backup', 'requested', 요청자)` 줄을 쓴다. 사이드카가 5초마다 그 줄을 `running`으로 바꾸며 집어 덤프하고 끝나면 지운다. 두 번 눌러도 줄은 하나다. 같은 이름 꼴이라 **보존 일수 뒤 함께 지워진다** — 오래 둘 덤프는 받아 둔다.
- `GET /api/admin/backups/{name}` — 덤프 받기. 이름 꼴(`sop-md-editor_YYYYMMDD-HHMMSS.dump`)이 아니면 404(경로를 못 벗어난다).
- `GET /api/admin/batch-runs` — 작업별 최근 성공 · 실패(요청 · 뜨는 중 줄은 뺀다).

전제: backend가 같은 호스트 폴더를 `/backups`로 **읽기 전용** 마운트한다(compose `${BACKUP_DIR:-./backups}:/backups:ro` + env `APP_BACKUP_DIR=/backups` — `.env`의 `BACKUP_DIR`은 호스트 경로라 이름을 나눴다). 개발 스택(:4444)에는 사이드카가 없고 backend가 `X-Dev-User`를 믿으므로, 운영 덤프를 내주지 않게 개발 `.env`의 `BACKUP_DIR`은 `./backups`만 받는다(배포 스크립트가 거절한다).

## 3. 복구 — 기존 스택에 덮어쓰기 복원

운영 DB를 특정 시점 덤프로 되돌린다. **파괴적 작업** — 현재 DB 내용이 덤프 시점으로 교체된다.

**빈 스키마에 한 트랜잭션으로 복원한다.** `pg_restore --clean`(덮어쓰기)은 덤프 뒤 배포에서 생긴 표의 FK가 핵심 표 삭제를 막아, 오류를 무시한 채 끝나고 일부는 현재 값 · 일부는 덤프 값인 **섞인 DB**를 남길 수 있다. 아래 절차는 덤프와 같은 DB를 만들고, 덤프가 깨졌으면 아무것도 쓰지 않고 `exit 1`로 끝난다.

```bash
cd <배포 폴더>
DUMP=backups/sop-md-editor_YYYYMMDD-HHMMSS.dump   # ls backups/ 에서 고른다. 방금 배포를 되돌리는 것이면 배포 직전 덤프(Job 로그의 pre-deploy dump 줄)
docker compose --project-name sop-md-editor stop backend frontend   # 쓰기 중단 (db는 유지, 그동안 앱은 502)

# 1) 안전망 — 지금 DB를 먼저 덤프한다. 복원이 실패하면 이 파일로 되돌린다
SAFETY=backups/pre-restore-$(date +%Y%m%d-%H%M%S).dump
docker compose --project-name sop-md-editor exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' \
  | sudo sh -c 'umask 077; cat > "$0"' "$SAFETY" && sudo ls -lh "$SAFETY"

# 2) 빈 스키마로 비운다
docker compose --project-name sop-md-editor exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"'

# 3) 한 트랜잭션으로 복원 — 오류가 하나라도 나면 전부 취소하고 exit 1
sudo cat "$DUMP" | docker compose --project-name sop-md-editor exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error --single-transaction'
echo "exit=$?"                                    # 0이 아니면 4)로 가지 말고 아래 "실패하면"을 따른다

# 4) 기동 — backend가 덤프 뒤에 생긴 마이그레이션을 Alembic으로 head까지 올린다
docker compose --project-name sop-md-editor start backend frontend
docker compose --project-name sop-md-editor restart proxy   # backend IP가 바뀌었을 수 있어 nginx가 upstream을 다시 푼다
curl -s http://localhost:<APP_PORT>/api/health               # {"status":"ok"}
docker compose --project-name sop-md-editor exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT count(*) FROM documents"'
```

**실패하면(3의 exit가 0이 아님)**: 스키마는 빈 상태로 남는다(부분 복원 없음). 앱을 띄우지 말고 2) · 3)을 `DUMP=$SAFETY`로 다시 실행해 복원 직전 상태로 되돌린 뒤 4)로 기동하고, 덤프를 다른 날짜로 골라 다시 시도한다.

- `pre-restore-*.dump`는 보존 정리 대상(`sop-md-editor_*.dump`)이 아니라 자동으로 지워지지 않는다. 복구가 끝나면 `sudo rm`으로 정리한다(SOP 원문이 든 파일이니 다른 곳에 복사하지 않는다).
- **덤프보다 코드가 낡으면 기동하지 못한다.** 덤프는 그 시점의 `alembic_version`을 담고 있어, 더 새 스키마의 덤프를 옛 코드로 복원하면 backend가 `Can't locate revision`으로 뜨지 않는다. 그 덤프 시점의 코드가 필요하면 4) 대신 그 버전의 `main` 파이프라인에서 `deploy-production`을 다시 한다.

## 4. 복구 — 신규 서버 / 볼륨 유실 시

1. 새 서버에 배포 폴더와 `.env` 사본을 준비한다([`setup-once.md`](setup-once.md) A2 — `POSTGRES_PASSWORD`는 새 볼륨이 처음 만들어질 때 쓰이는 값이다).
2. 덤프를 배포 폴더의 `backups/`(또는 `BACKUP_DIR`)에 둔다(사이드카가 기동할 때 폴더 0755 · 덤프 0644로 맞춘다).
3. **새 서버(볼륨도 컨테이너도 없음)**: 파이프라인 ▶로 전체를 띄운다 — 볼륨이 없어 첫 배포로 보고 배포 직전 덤프를 건너뛴다. 그다음 `docker compose stop backend frontend`하고 §3 절차(안전망 덤프는 빈 DB라 건너뛰어도 된다)로 덮어쓰기 복원한다.
4. **이미 돌던 서버(볼륨이 남아 있음)에서 DB만 되살릴 때**: §3 절차를 그대로 쓴다. 파이프라인으로 올려야 하면 `db-backup`이 돌고 있지 않은 상태라 배포 직전 덤프가 막히니, 먼저 `docker compose --project-name sop-md-editor up -d db db-backup`으로 둘을 올리거나 배포 Job 변수 `SMDE_PRE_DEPLOY_DUMP=skip`으로 한 번 건너뛴다(복원할 덤프가 이미 있는 날이다).

## 5. 오프서버 사본

서버 디스크에만 있는 백업은 서버를 잃으면 함께 사라진다. **오프서버 사본은 운영자의 일이다** — 이 저장소는 만들지 않는다.

- **수동 사본**: 서버에서 읽어 다른 호스트에 넘긴다(받는 쪽은 소유자 전용으로). Admin → Backups의 받기(또는 관리자 API `GET /api/admin/backups/{name}`)로 받아도 된다.

  ```bash
  sudo cat backups/sop-md-editor_YYYYMMDD-HHMMSS.dump | ssh <계정>@<다른 호스트> 'umask 077; cat > <보관 경로>/sop-md-editor_YYYYMMDD-HHMMSS.dump'
  ```

- **사본도 사적으로 다룬다.** 덤프에는 직원 이름 · loginId · 부서와 SOP 원문(대외비)이 들어 있다. 소유자 전용 권한이나 접근이 통제된 저장소에만 두고, 공용 공유 폴더 · 메신저 · 메일 첨부로 옮기지 않으며 필요 없어지면 지운다.
- **NAS 마운트가 생기면**: `.env`의 `BACKUP_DIR`만 그 경로(배포 폴더 밖 절대 경로)로 바꾸면 된다.
