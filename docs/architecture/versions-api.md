# 버전 기록 API 계약

backend(`app/versions.py` · `app/routers/admin_versions.py`)와 관리 화면의 버전 기록(`frontend/src/components/admin/versions-tab.tsx`)이 함께 보는 계약. 결정은 설계 §15 S41. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- **시스템 관리자만** 읽는다(403 `not_admin`).
- 글은 [`backend/CHANGELOG.md`](../../backend/CHANGELOG.md) 하나에서 읽는다. 꼴은 그 파일의 머리에 있고, 꼴이 틀리면 시험이 실패한다.
- 때는 ISO 8601(KST)이다.

## GET /api/admin/versions

```ts
interface AppVersions {
  current: string;               // 지금 돌고 있는 버전 — 맨 위의 것
  versions: {                    // 새 버전부터
    version: string;             // "0.11.0"
    date: string;                // 만든 날, YYYY-MM-DD
    title: string;
    title_ko: string;
    changes: { kind: "new" | "better" | "fixed"; text: string; text_ko: string }[];
    started_at: string | null;   // 이 서버에서 처음 켜진 때
    shipped_with: string | null; // 따로 켜진 적이 없으면, 그 위로 가장 가까운 켜진 버전 — 그것과 함께 올라왔다
  }[];
}
```

- **started_at은 서버가 기동할 때 남긴다**(표 `app_versions`). 이전 버전으로 되돌렸다 다시 올려도 처음 때가 남는다. 로컬 DB에서는 그 DB로 처음 켠 때다.
- 둘 다 null인 것은 기동 때 남기지 못한 것이다 — 화면은 칩을 두지 않는다.
