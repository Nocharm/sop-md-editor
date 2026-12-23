# 사용량 API 계약

backend(`app/usage/`)와 관리 화면이 함께 보는 계약. 결정은 설계 §15 S29 — 누가 언제 어떤 기능을 썼는지만 남기고 어느 문서인지는 남기지 않는다. 사람은 이름으로 보인다(사용자 결정 2026-12-24). 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **시스템 관리자만** 읽는다(403 `not_admin`). 다른 사람에게 보이는 화면에는 이 수를 싣지 않는다.
- 날은 모두 KST이고 `YYYY-MM-DD`, 때는 ISO 8601(KST)이다.
- **한 번의 뜻**: 같은 사람이 같은 기능을 10분 안에 다시 쓰면 이어서 쓴 것이라 한 번이다. 한 시간 내내 쓰는 동안 몇 초마다 저장되어도 한 번이고, 10분 넘게 쉬었다 쓰면 다시 한 번이다. 자정을 넘기면 새 날에도 한 번으로 센다.
- 성공한 요청만 센다. 센 것은 1분마다 표에 쓰므로 화면이 그만큼 늦고, 서버가 갑자기 죽으면 마지막 1분을 잃는다.
- 판정(견줄 수 있는지 · 활동의 단계 · 멈춘 문서)은 서버가 하고 화면은 온 값을 그린다.

## 세는 기능

| 열쇠 | 화면(ko · en) | 세는 것 |
|---|---|---|
| `write` | 글 쓰기 · Writing | 원문이 저장된 것 — 편집기의 저장 · 되돌리기 · 한 문단 고치기 · 제안된 번역의 확인과 버리기 |
| `comment` | 검토 의견 · Review comments | 의견 · 답글 · 수정 제안을 남기거나 고치거나 처리한 것(반영 · 거절 · 닫기 …) |
| `translate` | 번역 제안 · Suggested translations | 자동 번역을 시킨 것 |
| `check` | 번역 점검 · Translation check | 점검을 시키거나 "문제없음"으로 닫은 것 |
| `suggest` | 수정 추천 · Suggested fixes | 점검 보고서에서 추천을 받은 것 |
| `pdf` | PDF | PDF를 받은 것 |
| `flow` | 흐름도 · Flowcharts | 흐름도 그리기 창을 연 것 |
| `word` | Word 가져오기 · Import from Word | Word 파일을 올린 것 |
| `open` | (보이지 않는다) | 앱을 연 것(`GET /api/me`) — "쓴 사람"에만 들고 기능 목록에는 오지 않는다 |

어떤 요청이 어떤 기능인지는 `app/usage/features.py`의 표 하나가 정한다.

## GET /api/admin/usage

| 질의 | |
|---|---|
| `days` | 7 · 30 · 90(없으면 30), 그 밖은 422. 오늘까지의 날 수다 |
| `dept` | 부서 코드 — 그 부서와 아래 부서. 비우거나 없으면 모두, 모르는 코드면 아무도 없는 부서로 본다(오류가 아니다) |

부서로 거르면 모든 수가 **그 부서 사람이 한 것**만 남는다 — 새 문서는 만든 사람, 확정은 확정한 사람의 부서다. 멈춘 문서(`stuck`)만 문서의 부서로 거른다.

```ts
interface Usage {
  days: 7 | 30 | 90;
  dept_code: string | null;      // 부른 그대로
  start: string;                 // 기간의 첫날
  end: string;                   // 오늘
  since: string | null;          // 처음 센 날(부서와 상관없이) — null이면 아직 센 것이 없다. start보다 늦으면 기간의 앞쪽은 세기 전이다
  series_days: number;           // 추세선의 점 하나가 모으는 날 수 — 7일이면 1, 30일과 90일이면 7
  series_step: number;           // 점 사이의 날 수 — 7일이면 1, 30일이면 3, 90일이면 7
  tiles: Record<"people" | "documents" | "confirmed" | "pdfs", Tile>;   // 쓴 사람 · 새 문서 · 확정한 개정 · PDF를 받은 횟수
  daily: { day: string; people: number }[];                             // 기간의 모든 날 — 아무도 안 쓴 날은 0
  features: { key: string; uses: number; people: number }[];            // 많이 쓴 것부터. 쓰지 않은 기능도 0으로 온다
  departments: { dept_code: string | null; name: string; name_ko: string; people: number }[];   // 사람이 많은 부서부터
  persons: PersonUse[];          // 마지막에 쓴 사람부터 — 기간 안에 쓴 사람 모두
  stuck: { count: number; documents: StuckDocument[] };                 // 오래된 것부터 열까지. count는 모두
}

interface Tile {
  count: number;
  before: number | null;         // 바로 앞의 같은 길이 — 그 첫날부터 기록이 있을 때만. null이면 화면은 늘고 준 표시를 두지 않는다
  series: number[];              // 추세선의 점 7 · 10 · 12개, 오래된 것부터 — 점마다 그날까지 series_days일의 수
}

interface PersonUse {
  person: { login_id: string; name: string; korean_name: string; department: string; korean_dept: string };   // 직원 표에 없으면 로그인 id만
  last_at: string;
  documents: number;             // 글을 저장한 문서의 수(기간 안) — 만들기만 한 문서는 들지 않는다
  writes: number;                // write의 횟수
  comments: number;              // comment의 횟수
  activity: number[];            // 최근 14일, 오래된 날부터 — 고른 기간과 상관없이 14개
}

interface StuckDocument {
  document: { id: number; doc_no: string | null; title: string; kind: string };
  revision_id: number;           // 마지막 판(초안)
  touched_at: string;
  days: number;                  // 마지막으로 손댄 뒤 지난 날(달력으로)
}
```

- **people의 수**는 그 기간에 무엇이든 한 번이라도 쓴(앱을 연 것까지) 사람 수다. `daily`는 저마다의 날에 센 사람이라 더해도 기간의 수가 되지 않는다.
- **series**는 오르내림만 보려는 것이라 이레씩 모은다 — 사흘씩 끊으면 주말이 든 점만 낮아 톱니가 된다. 30일은 이레 창을 사흘씩 옮기므로 이웃한 점이 같은 날을 나눠 갖고, 더해도 `count`가 되지 않는다.
- 부서는 사람의 **지금** 부서다 — 부서를 옮긴 사람의 지난 사용도 지금 부서의 것으로 센다.
- **departments**: `dept_code`가 null인 것은 부서가 없거나 직원 표에 없는 사람들이다. 부서 표에서 사라진 코드면 두 이름이 빈 글이다.
- **documents · confirmed의 before**는 앱의 첫 문서가 앞 기간의 첫날보다 늦지 않을 때 온다 — 문서 표는 사용량을 세기 전부터 있어, 사람과 PDF의 before가 null이어도 이 둘은 올 수 있다. 확정은 지금 남아 있는 확정의 때로 센다(확정을 풀면 빠진다).
- **activity의 단계**: 그날 쓴 횟수(모든 기능, 앱을 연 것까지)가 0 → 0, 1 ~ 2 → 1, 3 ~ 7 → 2, 8부터 → 3.
- **stuck**: 마지막 판이 초안이고 30일 이상 아무도 손대지 않은 문서. 손댄 것은 원문 저장, 판의 사건(만들기 · 검토 요청 · 확정 해제 · 작성자 변경 …), 의견과 답글이다 — 다른 사람이 검토하고 있는 문서는 멈춘 것이 아니다.

## GET /api/admin/overview의 usage

관리 첫 화면의 사용량 칸 — 다른 칸과 함께 온다.

```ts
interface UsageArea {
  state: "ok";                   // 볼 것이 생기는 칸이 아니다
  people: number;                // 최근 7일에 쓴 사람
  change: number | null;         // 직전 7일과의 차이 — 견줄 기록이 없으면 null
  daily: number[];               // 최근 14일 동안 날마다 쓴 사람, 오래된 날부터
}
```
