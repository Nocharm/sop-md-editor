# 관리 첫 화면 API 계약

backend(`app/routers/admin_overview.py`)와 관리 첫 화면(`frontend/src/components/admin/overview.tsx`)이 함께 보는 계약. 결정은 설계 §15 S19(칸마다 상태) · S33(칩 · 그림 · 수). 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **시스템 관리자만** 읽는다(403 `not_admin`).
- **저장해 둔 것만 읽는다** — 화면을 여는 동안 HR · EQUIS · 사내 모델 · 메일 서버를 부르지 않는다. 사실은 칸마다의 관리 API와 같은 함수가 낸 것이라 그 칸을 열었을 때의 수와 같다.
- 날은 모두 KST이고 때는 ISO 8601(KST)이다. `daily` · `days`는 오래된 날부터이고 마지막이 오늘이다.

## GET /api/admin/overview

```ts
type AreaState = "ok" | "attention" | "off";   // off — 이 서버에서 켜지 않은 것

interface AdminOverview {
  at: string;                    // 이 답을 만든 때
  usage: {
    state: "ok";                 // 볼 것이 생기는 칸이 아니다
    people: number;              // 최근 7일에 쓴 사람
    change: number | null;       // 직전 7일과의 차이 — 견줄 기록이 없으면 null
    daily: number[];             // 최근 14일 동안 날마다 쓴 사람
  };
  icons: {
    state: AreaState;            // 임시가 하나라도 있으면 attention
    provisional: number;
    official: number;
    samples: { key: string; name_ko: string; name_en: string; status: "provisional" | "official" }[];   // 다섯까지, 임시부터. 합쳐진 것은 없다
  };
  templates: { state: "ok"; kinds: { kind: string; version: number }[] };                               // 종류마다 지금 쓰는 버전
  backups: {
    state: AreaState;
    reason: "failed" | "stale" | "old" | null;   // 가장 최근 백업이 실패 · 백업 서비스가 멈춤 · 30시간 넘게 새 백업이 없음
    last_at: string | null;
    last_size: number | null;                    // 바이트
    days: { day: string; state: "made" | "missing" | "none" }[];   // 최근 14일 — GET /api/admin/backups의 days와 같다. 백업이 하나도 없으면 빈 목록
  };
  directory: {
    state: AreaState;
    reason: "failed" | "orphans" | null;         // 가장 최근 동기화가 실패 · 부서가 없어진 문서가 있음
    employees: number;                           // 지금 앱에 있는 재직자
    departments: number;
    orphans: number;                             // 부서가 없어진 문서
    last_success_at: string | null;
    changes: { added: number; updated: number; left: number } | null;   // 마지막으로 적용한 동기화가 바꾼 직원 — added는 새로 온 사람과 돌아온 사람. 동기화한 적이 없으면 null
  };
  mail: { state: AreaState; sent: number; failed: number; daily: number[] };   // 최근 7일 — failed가 있으면 attention, daily는 날마다 보낸 수(더하면 sent)
  ai: {
    state: AreaState;
    reason: "settings" | "failed" | null;
    calls: number;                               // 최근 30일
    last_ok_at: string | null;
    model: string | null;                        // 가장 최근에 답한 모델, 답한 것이 없으면 먼저 부를 모델
    median_ms: number | null;                    // 그 모델이 답하는 데 보통 걸리는 시간(최근 30일의 가운데값)
    daily: number[];                             // 최근 7일에 날마다 부른 수
  };
  equis: {
    state: AreaState;
    reason: "settings" | "failed" | null;
    current: number;                             // 문서들이 쓰는 번호 가운데 현행 버전이 있는 것
    in_progress: number;                         // 승인 · 시행을 향해 가는 버전이 있는 것 — 현행이 있는 문서의 다음 버전이면 current에도 든다
    not_found: number;                           // EQUIS에 없는 것
    last_success_at: string | null;
  };
}
```

- **attention과 까닭은 서버가 정한다.** 화면은 까닭마다의 말과 색, 갈 곳만 고른다. 까닭을 더하면 화면 문구 `admin.attention.<칸>.<까닭>` · `admin.flag.<칸>.<까닭>`도 — icons와 mail은 까닭이 하나라(`provisional` · `failed`) 따로 오지 않는다.
- **backups.days의 none**은 빠진 날이 아니다 — 첫 백업보다 앞선 날과, 아직 뜰 수 있는 오늘이다.
