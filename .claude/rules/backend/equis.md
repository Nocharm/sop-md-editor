---
paths:
  - "backend/app/equis/**"
  - "backend/tests/equis/**"
  - "backend/scripts/fake_equis_server.py"
---

# EQUIS 문서 조회 — `app/equis/`

경로는 `backend/` 기준. 결정은 설계 §15 S5, 응답 꼴과 길은 [`docs/architecture/equis-api.md`](../../../docs/architecture/equis-api.md).

- **문서 정보만 읽는다** — 문서 내용은 가져오지 않고 EQUIS에 쓰지 않는다. 옛 번호(Legacy)를 따라가지 않는다(sop-archivist v1은 따라갔다 — 여기서는 작성자가 지금 번호를 적는다).
- **화면은 받아 둔 줄만 읽는다.** 묻는 길은 `service.lookup_now` 하나이고(고리 · 조회 API · 관리자 시험이 함께 쓴다) 문서의 저장 · 확정 · 발행 · 목록은 `load_lookups`(질의 하나)만 부른다. 이 길에 웹훅을 부르는 것을 더하지 않는다.
- 관리 화면의 수(`service.read_status`)에서 current · in_progress · retired는 found를 다시 가른 것이고, 현행이 있으면서 다음 버전이 올라가는 번호는 둘 다에 든다.
- **판정은 `rules.py` 한 곳**(순수): 물을 수 있는 번호 `read_number`, 현행 · 다음 · 폐기 `build_facts`, Rev. 대조 `is_same_version` · `match_rev`. 다시 물을 때는 `refresh.is_due`, 켜짐은 `Settings.is_equis_configured`.
- 실제 표의 함정 — sop-archivist가 표를 보고 적어 둔 것이라 시험의 합성 행과 가짜 서버도 이 모양이다:
  - 표는 EQUIS가 아니라 데이터 창고(EDW)의 사본이라 EQUIS보다 늦다. 다시 묻는 간격을 줄여도 더 새것이 오지 않는다.
  - 최신 표시(`LATEST_VERSION__V`)는 한 문서의 여러 행이 참이다. 읽지 않는다.
  - 초안 행에는 **앞 버전의 승인일 · 시행일이 그대로 적혀 있다.** 승인을 마친 상태의 날짜만 싣는다 — 아니면 발행 창이 앞 버전의 날짜로 채워진다.
  - 조건을 모르는 옛 워크플로는 표의 앞 행들을 준다. 조건이 걸린 답인지 확인되지 않으면 "없음"이 아니라 실패다(`not_filtered`).
  - `_KST` 칸의 값은 자정 Z로 오지만 이미 KST 날짜다. 옮기지 않는다.
- 표에는 사람 이름 칸이 있다. `parse_row`가 고른 칸만 남고, 받은 행은 `client.py` 밖으로 나가지 않는다 — 칸을 더할 때 이름 칸이 아닌지 본다.
- 앱이 남기는 로그에는 수와 까닭 코드만 — 주소 · 표 이름 · 문서 번호를 싣지 않는다.
- 웹훅을 기다리는 스레드는 `client._EXECUTOR`로 따로 둔다. asyncio의 기본 스레드는 PDF 조판과 함께 쓰므로, 거기서 기다리면 EQUIS가 죽었을 때 확정이 밀린다.
- 실패한 조회는 앞의 사실과 받은 때를 지킨다(`EquisLookup`의 머리 글). 실패도 10분 동안은 결과로 다시 쓴다 — 웹훅이 죽었을 때 화면을 열 때마다 10초씩 기다리지 않게. 고리의 `RETRY_FAILED_AFTER`를 이보다 짧게 하면 고리가 묻지 않는다.

## 같은 커밋에서 함께 움직이는 것

- 응답 꼴 · 거절 코드 → 계약 문서 · `frontend/src/lib/i18n-messages.ts`의 `rule.equis_*` · 화면.
- `rules.DocFacts`의 칸 → 받아 둔 옛 줄도 읽히게 기본값을 둔다. 못 읽는 줄은 빈 칸으로 보이고 다음 조회 때 채워진다.
- 요청 · 응답 꼴 → `scripts/fake_equis_server.py`.
- 까닭 코드 · 설정 문제 코드 → `docs/deploy/setup-once.md` A11의 표.

## 시험 — `tests/equis/`

`client._urlopen`만 가짜(`FakeEquis`)다 — `webhook`은 설정과 가짜만, `equis`는 DB의 줄까지 비운다. 같은 작업자의 DB에 앞 시험의 문서가 남아 있어 번호는 `make_number`로 새로 만들고, 고리를 볼 때는 `settle_documents`로 남은 문서를 먼저 치운다. 흘리는 응답 · 3xx · 가짜 서버는 진짜 HTTP다.
