---
paths:
  - "backend/app/hr/**"
  - "backend/tests/hr/**"
  - "backend/scripts/fake_hr_server.py"
---

# HR 동기화 — `app/hr/`

경로는 `backend/` 기준. 결정은 [시범 준비 설계](../../../docs/specs/2026-12-22-pilot-prep-design.md) S1~S12.

- **사람은 지우지 않고 비활성으로만, 피드에서 빠진 HR 부서(`source=hr`)는 지운다** — 문서는 dept_code를 그대로 두고 고아 부서로 보인다(`orphans.py`). dev 행(`source=dev`)은 건드리지 않는다. 지키는 문 하나라도 걸리면 아무것도 바꾸지 않는다 — 상한은 `hr_sync_delete_cap_pct`(한 번에 비활성 · 지울 관리 행의 %, 0 = 끔).
- 웹훅 주소 · 키 · HR 행 값(이름)은 로그 · 회차 · 예외에 싣지 않는다 — 수 · loginId · 까닭만.
- `app/hr/` — HR 웹훅(n8n) 동기화(설계 S1 ~ S8, 리비전 `0010`).
- `client.py`(표준 라이브러리 urllib만 — POST JSON + X-API-Key, 프록시 · 3xx 따라가기 없음, 응답 16 MiB 상한(풀면 약 16 ~ 25배 — backend 메모리 절반 안, `tests/test_deploy_config.py`가 대조) · 몸은 `read1`로(조금씩 흘리는 상대도 전체 기한에 끊는다), 깨진 주소 꼴도 `bad_url`, 요청 셋 `fetch_all_employees`(180초) · `fetch_departments`(60초) · `fetch_employee_rows`(10초, 똑같은 loginId만), 실패는 모두 `HrSourceError(reason)` — reason은 `HTTP <상태>` · 예외 클래스 이름 · `bad_payload` · `bad_url`뿐)
- `plan.py`(**맞추기 판정 한 곳** — 순수 계산: 피드에 없는 칸은 지킴(status가 없으면 재직 여부도 — 새 행은 재직, 부서 상위는 키가 없으면 지키고 null이면 꼭대기 — 키 유무는 `HrDepartmentRow.has_parent_field`), status는 대소문자 없이 active만 재직, 같은 loginId는 재직 행, 칸 길이 · 담을 수 없는 글자 · level 0 ~ 2³¹−1 밖이면 그 행을 건너뜀(자르지 않음), 지키는 문 `find_abort_reason` — 개수 → 빈 피드 → 상한, 까닭은 `<코드>[: <수>]`)
- `service.py`(`run_full_sync` — 부서 · 직원 피드를 받은 뒤 이미 HR에 묻고 있는 한 사람 맞추기가 끝나길 기다려(최대 `SINGLE_DRAIN_SECONDS` — 같은 사람 INSERT가 겹치지 않게) 한 트랜잭션, 같은 프로세스 잠금 `HrSyncRunning` · 관리자 5분 간격 `HrSyncTooSoon`, 회차는 성공 · 멈춤 · 원천 실패(`source_failed: …`) 모두 남김, 성공하면 그 KST 날짜를 `full_synced_on`에 / `build_sync_preview`(쓰지 않음) / `sync_one`(로그인 때 그 사람, KST 하루 한 번 — 그날 전부 맞추기가 성공했으면 HR 행이 있는 사람은 묻지 않음, HR 실패 뒤 10분 쉼))
- `history.py`(최근 200회차만 · `find_last_applied_run` 마지막으로 적용한 회차 — 관리 첫 화면이 읽는다)
- `orphans.py`(**고아 부서 판정 한 곳** `find_orphan_codes` — 문서가 가리키는데 부서 행이 없는 코드)
- `scheduler.py`(매일 06:30 KST, 마지막 성공이 24시간보다 오래면 기동 5분 뒤 따라잡기, 한 번도 성공하지 않았으면 다음 06:30)
- `router.py`(전부 `require_sysadmin`: `GET /api/admin/hr-sync` 상태 · `GET …/preview` · `POST …`(멈춤도 200 `aborted_reason`) · `GET …/runs?limit=`(1 ~ 200) · `GET …/orphans` — 상태에는 지금 앱에 있는 재직자 · 부서 수도(`app/directory.py` `count_directory`), 미리 보기와 지금 맞추기의 답에는 누가 바뀌는지의 표본도(`HrSyncSamples` — 저마다 `SAMPLE_MAX` 50개, loginId만) 든다. 미리 보기 · 지금 맞추기만 설정이 있어야 한다(503 `hr_not_configured`), 원천 실패 502 `hr_source_failed {reason}`, 409 `hr_sync_running` · `hr_sync_too_soon {seconds}`).

## 시험 — `tests/hr/`

(`client._urlopen`만 가짜 `FakeHr`로 — 고정물 `hr`가 설정 · 행 · 프로세스 상태를 회차마다 비운다): 클라이언트(조금씩 흘리는 응답은 진짜 HTTP) · 계획(순수, `test_plan.py`) · 맞추기 · 지키는 문 · 미리 보기 · 한 사람(전부 맞추기와 겹침은 `FakeHr.single_gate`) · 시각 · 라우트 · `/api/me` · 고아 부서 · 가짜 서버(진짜 HTTP) · 리비전 `0010`.
