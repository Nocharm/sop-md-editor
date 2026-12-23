# EQUIS 조회 API 계약

backend(`app/equis/`)와 화면이 함께 보는 계약. 결정은 설계 §15 S5 — 문서 번호로 문서 정보(제목 · 부서 · 버전 · 상태 · 날짜)만 읽고, 내용은 가져오지 않으며, EQUIS에 쓰지 않는다. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **화면을 여는 것은 묻는 일이 아니다.** 문서 목록 · 문서 · 판의 응답은 서버가 받아 둔 결과만 싣는다 — EQUIS가 느리거나 죽어도 목록 · 저장 · 확정 · 발행은 그대로다. 새 결과는 서버의 고리(5분마다)와 사람이 부르는 `GET /api/equis/lookup`이 가져온다.
- **읽는 곳은 EQUIS가 아니라 사내 데이터 창고(EDW)의 사본이다** — EQUIS 화면보다 늦을 수 있고, `fresh=true`로 물어도 그보다 새것은 오지 않는다. 방금 승인된 문서는 창고에 실린 뒤에야 바뀐다 — **이틀까지 걸릴 수 있다**(사용자 확인 2026-12-24). 화면은 기다리는 자리마다 그렇게 알린다.
- **EQUIS가 답하지 않는 것은 오류가 아니다** — 200과 `state: "unavailable"`, 앞에 받은 값이 있으면 그것까지.
- 판정(현행 · 다음 · 폐기 · 이 판이 어느 버전인가)은 모두 서버(`app/equis/rules.py`)가 하고 화면은 온 값을 그린다. 버전과 상태 글자는 EQUIS가 적은 그대로다("5.0" · "In Review") — 옮기지 않는다.
- 시각은 ISO 8601(KST), 날짜는 `YYYY-MM-DD`(EQUIS의 `_KST` 칸에 적힌 날짜 그대로).
- 거절은 `{"detail": {"code": …}}` — 화면 문구는 `rule.<code>`.

## 꼴

```ts
interface EquisInfo {
  number: string;              // 물은 번호 — 앞뒤 빈칸을 떼고 대문자로
  state: "found" | "not_found" | "unavailable" | "pending";
  title: string;               // EQUIS의 문서 이름 — 모르면 title · department는 ""
  department: string;          // 소유 부서의 이름(코드가 아니라 EQUIS가 적은 글)
  current: { version: string; status: string; approved_on: string | null; effective_on: string | null } | null;   // 지금 쓰는 버전
  next: { version: string; status: string } | null;                                                               // 현행 위에서 승인 · 시행을 향해 가는 가장 높은 버전
  retired: { version: string; status: string; on: string | null } | null;                                         // 폐기 · 철회된 문서면
  url: string | null;          // EQUIS 문서 링크 — 서버에 링크 앞부분이 없으면 null
  checked_at: string | null;   // EQUIS가 마지막으로 답한 때
}

// GET /api/equis/lookup의 답 — 처음 Rev.로 쓸 번호의 제안까지: 현행 다음 개정("4.0" → "5.0"), EQUIS에 없는 번호면 "1.0", 그 밖은 null
type EquisLookup = EquisInfo & { next_rev: string | null };

interface EquisMatch {
  state: "current" | "in_progress";
  version: string;             // EQUIS가 적은 버전과 상태 — "5.0" · "Effective"
  status: string;
  approved_on: string | null;
  effective_on: string | null;
}

// 문서 API의 응답에 더한 칸(GET /api/documents · /api/documents/{id} · /api/revisions/{id}, 판을 바꾸는 요청의 답도)
// DocumentRowOut.equis · DocumentOut.equis · RevisionOut.equis: EquisInfo | null — 조회가 꺼졌거나 문서에 물을 번호가 없으면 null
// RevisionOut.equis_match: EquisMatch | null
// GET /api/me(me-api.md): is_equis_on(조회가 켜졌나 — 꺼진 서버에서는 조회 단추가 없다) · equis_url(EQUIS 첫 화면 — 링크 앞부분이 없으면 null)
```

- `state`
  - `pending` — 아직 물은 적이 없다(번호를 방금 적었다). 5분마다 도는 고리가 묻는다.
  - `found` · `not_found` — EQUIS의 답. `not_found`는 그 번호의 문서가 EQUIS에 없다는 뜻이고 아래 칸은 모두 비어 있다.
  - `unavailable` — 마지막으로 물었을 때 답을 받지 못했다. 앞에 받은 값이 있으면 그 값과 그때의 `checked_at`이 그대로 온다("언제 확인한 값"으로 보인다). 처음부터 실패했으면 칸이 비어 있고 `checked_at`은 null이다.
- `title` · `department`는 현행 버전의 것이고, 현행이 없으면 가장 높은 버전의 것이다.
- `current`가 없고 `next`만 있으면 처음 등록하는 문서다. `retired`가 있으면 폐기된 문서다(화면은 이것을 먼저 보인다) — `next`는 늘 null이고, 가장 높은 버전만 철회되고 아래 버전이 아직 쓰이면 `current`가 함께 온다.
- 문서 번호 꼴(영문 · 숫자로 시작, 영문 · 숫자 · 빈칸 · `.` `/` `_` `-`, 2 ~ 100자)이 아닌 번호는 묻지 않는다 — 그런 문서의 `equis`는 null이다.
- `equis`는 문서의 번호로 찾은 것이라 한 문서의 판마다 같다. 판마다 다른 것은 `equis_match`뿐이다.

### equis_match — 이 판이 EQUIS의 어느 버전인가

작성자가 적은 Rev.와 EQUIS의 버전을 번호로 견준다("5" = "5.0" = "Rev. 5.0"). 글에 번호가 하나가 아니면("5.0.1" · 날짜) 견주지 않고 null이다.

- `current` — EQUIS의 현행 버전이다. 날짜는 그 버전의 승인일 · 시행일. **발행 창은 이 날짜로 칸을 채운다.**
- `in_progress` — 현행보다 높은, 승인 · 시행을 향해 가는 버전이다. 날짜는 승인을 마친 버전(Authorized 등)의 것만 온다 — EQUIS의 초안 행에는 앞 버전의 날짜가 적혀 있어 싣지 않는다.
- null — 지난 버전이거나 EQUIS에 그 번호가 없거나 아는 것이 없다.

`GET /api/equis/lookup`의 답에는 이 판정이 없다(판이 아니라 번호를 묻는 길이다) — 조회한 뒤 판을 다시 읽으면 새 결과로 판정한 값이 온다.

## 길

| 길 | 본문 · 질의 | 답 | 거절 |
|---|---|---|---|
| `GET /api/equis/lookup` | `number`(필수) · `fresh`(기본 false) | `EquisLookup` — 10분 안의 결과가 있으면 그것(실패도), 없으면 EQUIS에 묻고 기다린다(최대 10초쯤). `fresh=true`면 늘 묻는다(사람이 "다시 확인"을 누를 때). 같은 번호를 이미 묻고 있으면 그 답을 함께 기다린다. 문서에 없는 번호도 된다(새 문서 창) | `equis_not_configured` 503(조회가 꺼짐) · `equis_number_invalid` 422(문서 번호 꼴이 아님) |
| `GET /api/admin/equis` | | `EquisAdmin` | `not_admin` 403 |
| `POST /api/admin/equis/test` | `{number?: string \| null}`(본문 없이도) — 비우면 번호가 있는 가장 새 문서의 것 | `EquisTest` — 받아 둔 것을 쓰지 않고 한 번 조회한다. 결과는 여느 조회처럼 남는다 | `not_admin` 403 · `equis_not_configured` 503 · `equis_number_invalid` 422 · `equis_no_number` 422(번호가 있는 문서가 없음) |

```ts
interface EquisAdmin {
  is_enabled: boolean;                                    // 켜졌나 — 이것으로만 본다(missing이 비지 않아도 켜져 있을 수 있다)
  missing: string[];                                      // 비어 있는 env 이름. EQUIS_DOC_URL_BASE만 있으면 조회는 되고 링크만 없다
  problems: string[];                                     // 채워졌지만 쓸 수 없는 설정 — bad_query_url · bad_table(꺼짐) · bad_doc_url(링크만 없음)
  last_success_at: string | null;
  last_failure: { at: string; reason: string } | null;    // 가장 최근 결과가 실패일 때만
  counts: {                                               // 문서들이 쓰는 번호를 상태마다
    found: number; not_found: number; unavailable: number; pending: number;
    current: number; in_progress: number; retired: number;   // found 가운데 — 현행이 있으면서 다음 버전이 올라가는 번호는 current와 in_progress 둘 다에 든다
  };
}

interface EquisTest {
  ok: boolean;                                            // EQUIS가 답했다 — 그 번호가 없는 것(not_found)도 답이다
  reason: string | null;                                  // 실패의 까닭
  ms: number;
  state: "found" | "not_found" | "unavailable";
}
```

`reason`은 `HTTP <상태>` · 예외 클래스 이름(`TimeoutError` · `ConnectionRefusedError` …) · `bad_payload` · `not_filtered`(웹훅이 번호 조건을 걸지 않았다)이다. 뜻은 `docs/deploy/setup-once.md` A11. 주소 · 표 이름은 어느 응답에도 없다.
