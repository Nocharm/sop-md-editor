# 시범 준비 1 — HR 동기화 · 일간 백업 (설계)

> 2026-12-22 · 상태: 결정 확인(사용자 2026-12-22 확인 페이지 — S5만 추천과 다르게, 나머지는 추천대로), **구현 끝**(2026-12-22, 스텝 P1~P4 — 계획 파일은 지웠다, git 기록에 남는다). 제품 설계 [`2026-12-21-sop-md-editor-design.md`](2026-12-21-sop-md-editor-design.md) §6.11 · §9.1의 "한 부서 시범 전" 조건 가운데 로컬에서 만들 수 있는 둘. 옮겨 오는 방식의 원본은 sop-archivist(읽기만) `backend/app/hr/` · `scripts/db-backup.sh` · `docs/deploy/backup.md`.

## 1. 목표 · 하지 않는 것 · 실패 조건

**목표**
- keycloak 모드에서도 이름 · 부서가 보이고(지금은 직원 행이 없어 빈 글), 작성자 넘기기가 실제 직원을 찾는다(지금은 `unknown_employee`).
- 운영 DB를 매일 덤프하고 14일 보관한다 — 관리 화면에서 목록 · 받기 · 지금 백업.

**하지 않는 것**: 권한 표 · 부서 단위 읽기 제한(3단계, D10), 고아 부서의 문서를 다른 부서로 옮기는 화면(지금은 목록만 — 문서에 부서 바꾸기가 아직 없다), 원문 묶음 내보내기 · 인쇄 꼴 관리자 판 관리 · 앱 페이지 CSP(시범 준비 2), 백업 되살리기 화면(문서 절차만), 서버 밖 사본(사용자), 조직 단계(orgLevels) 저장(권한 표가 필요로 할 때).

**실패 조건**: HR 피드가 비거나 잘못 와서 사람들이 한꺼번에 사라진다 · 떠난 사람의 이름이 옛 판에서 사라진다 · 토큰이나 웹훅 주소가 로그 · 화면 · DB에 남는다 · 백업이 조용히 멈춘다 · 깨진 덤프가 정상처럼 보인다.

## 2. 알아낸 것 (2026-12-22)

- 이 저장소: `employees`(login_id · name · korean_name · department · korean_dept · dept_code · active · source hr|dev) · `departments`(dept_code · parent · level · name · name_ko)가 리비전 `0002`에 있고, 채우는 곳은 dev 시드뿐(`source="dev"` — "HR 동기화가 건드리지 않는다"는 계약이 이미 있다). 예약 작업 · 작업 기록 표 · 백업 서비스 · 외부 HTTP 클라이언트가 없다. 문서의 부서 · 작성자는 느슨한 참조라 행이 없으면 이름이 빈다.
- sop-archivist: 같은 서버에서 n8n HR 웹훅(`{"kind":"employees","status":"all"}` · `{"kind":"employees","loginId":…}` · `{"kind":"departments"}`, 헤더 `X-API-Key`, 응답 `{count, rows}`)을 매일 05:30에 부르고, 백업 사이드카가 05:00에 `pg_dump -Fc` · 14일 보관. bpm은 03:30 · 04:00. 지키는 문(개수 어긋남 · 빈 피드 · 지우기 상한)과 기록 표(`batch_job_runs` · `hr_sync_runs`)가 실제로 돌고 있다.

## 3. 결정 (S1~S12)

| # | 결정 | 까닭 |
|---|---|---|
| S1 | **HR 원천 = sop-archivist · bpm과 같은 n8n HR 웹훅**, 같은 요청 · 응답 꼴(직원 전부 · 한 사람 · 부서). 직원 행 칸은 `loginId`(필수) · `status` · `name` · `nameKo` · `deptCode` · `department` · `departmentKo`, 부서 행은 `deptCode`(필수) · `name` · `nameKo` · `parentDeptCode` · `level` (사용자 확인 2026-12-22 — 확인 페이지의 "그대로 옮기는 것") | 새 연동을 만들지 않는다 — 회사 쪽 일이 env 두 칸으로 줄어든다 |
| S2 | 웹훅 호출은 **표준 라이브러리**(`urllib.request`를 `asyncio.to_thread`에서, 전부 180초 · 한 사람 10초 기한) — 새 운영 의존성 없음 (내 판단) | 하루 한 번 + 로그인 때 한 사람뿐이다. sop-archivist는 httpx2를 운영 의존성으로 두었다 |
| S3 | 동기화는 `source="hr"` 행만 만들고 고친다 — dev 시드 행은 손대지 않는다 | 이미 있는 계약 |
| S4 | **떠난 사람 · 피드에서 빠진 사람은 지우지 않고 `active=false`** — 이름 · 부서는 남는다 (사용자 확인 2026-12-22) | 판마다 작성자 이름이 남아야 한다. sop-archivist는 피드에서 빠진 사람을 지운다 |
| S5 | **없어진 부서는 지우고, 그 부서를 가리키는 문서는 바꾸지 않는다 — 고아 부서**(bpm처럼: 저장된 참조를 고쳐 쓰지 않고 표시 · 목록으로 사람이 본다). 새 칸 `departments.source`(hr · dev, 직원과 같은 뜻 — 리비전 `0010`이 dev 시드 코드의 행을 dev로: 그때까지 부서를 넣은 길은 dev 시드뿐)로 HR 부서만 지운다. 고아 판정(문서의 `dept_code`에 부서 행이 없음)은 서버 함수 하나, 관리 화면 Directory sync에 고아 부서 목록(부서 코드 · 문서), 미리 보기에 지워질 부서와 고아가 될 문서 수. 새 문서는 없는 부서를 고를 수 없다(`unknown_department`) (사용자 결정 2026-12-22 — 추천은 비활성이었다) | 문서의 부서는 느슨한 참조 — 지워도 문서는 그대로다 |
| S6 | **지키는 문**: 머리 `count` ≠ 행 수 · 빈 피드 · 비활성으로 바뀌는 사람이 관리 중 재직 행의, 또는 지워질 부서가 관리 부서의 20%(`HR_SYNC_DELETE_CAP_PCT`)를 넘음 → 아무것도 바꾸지 않고 멈춘다(기록에 까닭). 같은 loginId가 여럿이면 active인 행. 없는 칸은 저장된 값을 지킨다(`status`가 없으면 재직 여부도 — 새 사람은 재직) — 부서의 `parentDeptCode`는 키가 없으면 지키고, null이면 꼭대기(구현 중 2026-12-22 — sop-archivist는 늘 덮지만 키를 빠뜨린 피드 하나가 모든 상위 부서를 지우지 않게). 담을 수 없는 값(칸 길이 · 글자 · level 0 ~ 2³¹−1 밖)이면 그 행을 건너뛴다 | 피드 사고 하나가 디렉터리를 비우지 않게 |
| S7 | **매일 06:30 KST**(sop-archivist 05:30 · bpm과 같은 n8n을 30분 비켜), 켤 때 마지막 실행이 24시간보다 오래면 5분 뒤 따라잡기. **기본 꺼짐**(`HR_SYNC_ENABLED=false`) — 꺼짐은 저절로 맞추기 둘(밤 · 로그인)을 다 끈다. 관리자의 미리 보기 · 지금 맞추기는 주소 · 키만 있으면 된다. 미리 보기 · 손으로 한 번 맞춘 뒤 켠다. 같은 때 두 번은 거절(잠금 + 5분 간격) (사용자 확인 2026-12-22) | 처음 켤 때 피드를 눈으로 본다 |
| S8 | **로그인 때 한 사람**(keycloak 모드 · 켜짐일 때): `/api/me`가 그 사람의 HR 행이 없거나 오늘(KST) 아직 안 맞췄으면 그 한 줄을 받아 넣는다(10초, 실패해도 로그인은 그대로 — 이름만 빈다) (사용자 확인 2026-12-22) | 새로 온 사람이 첫날부터 이름 · 작성자 넘기기에 보인다 |
| S9 | **기록**: `batch_job_runs`(작업 · 결과마다 마지막 한 줄 — 백업과 같이 씀) + `hr_sync_runs`(최근 200번 — 본 수 · 만든 수 · 고친 수 · 비활성 수 · 멈춘 까닭). 실패 글은 예외 클래스 이름 + HTTP 상태만 | 예외 글에 웹훅 주소가 실린다 |
| S10 | **백업 = sop-archivist의 사이드카를 옮긴다**: `postgres:16-alpine`(서버에 있는 같은 이미지) + `scripts/db-backup.sh`, **매일 06:00 KST**, `pg_dump -Fc` → `pg_restore --list`로 확인한 뒤에만 `.dump`, 14일 보관, 폴더 0755 · 파일 0644, 5초마다 `.alive`. "지금 백업"은 `batch_job_runs` 요청 줄을 사이드카가 집는다. backend는 같은 폴더를 읽기 전용으로 붙여 목록 · 받기만. `ci/deploy.sh`: 복사 목록에 `scripts`, `BACKUP_DIR`는 기본 `./backups`(배포가 바꾸는 것은 목록의 폴더뿐이라 남는다)나 배포 폴더 밖 절대 경로만, 개발 스택은 사이드카 없이 띄우고 `BACKUP_DIR`는 `./backups`만(개발 backend는 X-Dev-User를 믿는다), 운영 배포 직전에 사이드카 안에서 덤프 하나(못 뜨면 배포하지 않는다 — 첫 배포는 건너뛰고, 백업 폴더를 고치는 날은 `SMDE_PRE_DEPLOY_DUMP=skip`), 스크립트가 바뀌었거나 첫 배포면 사이드카를 다시 만든다(bind mount라 옛 고리가 돈다) (사용자 확인 2026-12-22 — 14일) | 운영에서 돌고 있는 방식. 이미지 넷 그대로(서버 반입 없음) |
| S11 | **관리 화면 탭 둘**: Directory sync(미리 보기 · 지금 맞추기 · 기록) · Backups(상태 · 목록 · 받기 · 지금 백업). 관리자(`APP_SYSADMINS`)만, 문구 en · ko (사용자 확인 2026-12-22) | 회사 쪽 확인을 화면에서 끝낸다 |
| S12 | **env**: backend는 `N8N_HR_URL` · `N8N_HR_TOKEN`(sop-archivist와 같은 이름 — 서버 .env에서 옮겨 쓴다, 사용자 확인 2026-12-22) · `HR_SYNC_ENABLED`(false) · `HR_SYNC_DELETE_CAP_PCT`(20, sop-archivist와 같은 이름 — 사람은 비활성 수, 부서는 지울 수를 센다) · `APP_BACKUP_DIR`(컨테이너 안 `/backups` — compose가 글자 그대로 넣고 로컬은 비워 꺼짐), settings · `.env.example` · compose 세 곳. 서버 전용은 `BACKUP_DIR`(호스트, 기본 `./backups`) · `BACKUP_RETENTION_DAYS`(14) | 체크리스트 "새 env — 3곳" |

## 4. 구조

- backend `app/hr/`: `client.py`(웹훅 — 요청 셋, 응답 행 읽기, 표준 라이브러리) · `service.py`(전부 맞추기 · 부서 맞추기 · 한 사람 · 미리 보기 · 지키는 문 · 잠금) · `scheduler.py`(lifespan의 asyncio 고리 — 06:30, 따라잡기) · `router.py`(`POST /api/admin/hr-sync` · `GET /api/admin/hr-sync/preview` · `GET /api/admin/hr-sync/runs`, 꺼져 있으면 503 `hr_not_configured`).
- backend `app/batch_runs.py`(작업 기록 한 곳) · `app/backups.py`(상태 off · no_sidecar · stale · ready, 이름 꼴 `sop-md-editor_YYYYMMDD-HHMMSS.dump`만, 요청 줄) · `GET /api/admin/backups` · `POST /api/admin/backups/run`(202, 준비 안 됐으면 409) · `GET /api/admin/backups/{name}` · `GET /api/admin/batch-runs`.
- 리비전 `0009`: `batch_job_runs`(job · outcome이 기본 키, ran_at, detail — 사이드카가 psql로 쓰는 계약). `0010`: `hr_sync_runs` · `departments.source`.
- `/api/me` → S8. 부서 고르기(`GET /api/directory/departments`)는 있는 부서 모두(지운 부서는 없다). 고아 부서 `GET /api/admin/hr-sync/orphans`(HR 설정 없이도 — 우리 표만 읽는다).
- 프런트: 관리 화면 탭 `directory` · `backups`, `api-admin.ts`에 호출.
- 배포: compose `db-backup` 서비스 · backend 읽기 전용 마운트 · env, `scripts/db-backup.sh`, `ci/deploy.sh` 복사 목록에 `scripts` · `BACKUP_DIR` 가드 · 배포 직전 덤프, `docs/deploy/backup.md`(정책 · 되살리기 절차), `setup-once.md`에 HR · 백업 절.
- 시험용 가짜 HR: `backend/scripts/fake_hr_server.py`(표준 라이브러리, :9787, 합성 직원 · 부서, 사고 꼴 고르기 — 빈 피드 · 개수 어긋남 · 대량 퇴직) — 스모크와 로컬 개발이 쓴다.

## 5. 사용자가 할 일 (다음 주, 회사에서)

1. 서버 `.env`에 `N8N_HR_URL` · `N8N_HR_TOKEN`(sop-archivist와 같은 값), 백업 폴더를 배포 폴더 밖에 두려면 `BACKUP_DIR`(절대 경로).
2. 배포 뒤 관리 → Directory sync에서 미리 보기 → 지금 맞추기 한 번 → 이름 · 부서를 보고 `HR_SYNC_ENABLED=true`.
3. 관리 → Backups에서 오늘 덤프가 보이는지, 받기 한 번.

## 6. 아직 모르는 것

- n8n 피드가 이 앱의 호출을 받을지(키 하나를 같이 쓰는지 따로 받는지) — 사용자에게.
- 사람 수(피드 크기)와 응답 시간 — 첫 미리 보기에서.
