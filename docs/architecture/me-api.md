# 로그인한 사람과 설정 API 계약

backend(`app/routers/me.py` · `app/preferences.py`)와 화면이 함께 보는 계약. 결정은 설계 §15 S30. 꼴을 바꾸면 이 문서와 두 쪽을 같은 커밋에서.

- 설정은 **그 사람의 것만** 읽고 바꾼다. 다른 사람의 설정을 보는 길은 관리자에게도 없다.
- **모든 칸에 기본값이 있다.** 한 번도 바꾸지 않은 사람은 표에 줄이 없고, 기본값은 설정이 생기기 전과 같은 동작이다.
- 표에는 고른 칸만 JSON 하나로 남는다(`user_preferences.chosen`). 칸을 더하는 데 리비전이 필요 없고, 없앤 칸이나 값이 남아 있으면 기본값으로 읽는다.

## 꼴

```ts
interface Me {
  login_id: string;
  name: string;                  // 직원 표에 행이 없으면(첫 로그인 · HR 동기화 전) 이름과 부서 네 칸은 빈 글
  korean_name: string;
  department: string;
  korean_dept: string;
  is_sysadmin: boolean;
  auth_mode: "keycloak" | "dev";
  is_equis_on: boolean;          // 이 칸과 다음 칸의 뜻은 equis-api.md
  equis_url: string | null;
  preferences: Preferences;
}

interface Preferences {
  lang: "ko" | "en" | null;      // 화면 언어. null이면 아직 고르지 않았다
  accent: "indigo" | "green" | "amber" | "rose" | "slate" | "mono";   // 기본 indigo
  text_size: "small" | "normal" | "large";                            // 쓰는 칸과 미리보기(검토 · 비교의 문서 글도)의 글자. 기본 normal, PDF는 그대로다
  has_line_numbers: boolean;     // 쓰는 칸의 줄 번호. 기본 켬
  is_cursor_followed: boolean;   // 미리보기가 커서를 따라온다. 기본 켬
  new_doc_kind: string | null;   // 새 문서를 만들 때 먼저 골라 둘 것 셋. null이면 SOP · 화면 언어 · 내 부서
  new_doc_lang: "ko" | "en" | null;
  new_doc_dept: string | null;   // 부서 코드
  is_comment_mail_on: boolean;   // 의견과 답글을 모은 메일. 기본 켬
  is_due_mail_on: boolean;       // 검토 기한 메일. 기본 켬
  is_tutorial_card_on: boolean;  // 첫 화면의 튜토리얼 카드. 기본 켬 — 한 번 시작하거나 닫으면 꺼진다
  tutorial: TutorialPlace | null;   // 하던 튜토리얼. 없거나 끝냈으면 null
}

interface TutorialPlace {
  role: "author" | "reviewer";
  lang: "ko" | "en";             // 주로 쓰는 언어
  document_id: number;           // 연습 문서(practice-api.md)
  revision_id: number;
  scene: number;                 // 이어 할 장면, 1부터 — 장면이 무엇인지는 화면만 안다
  is_paused: boolean;            // 그만두었다 — 연습 문서를 열어도 카드가 서지 않는다
}
```

## 길

| 길 | 본문 | 답 | 거절 |
|---|---|---|---|
| `GET /api/me` | | `Me` | |
| `PATCH /api/me/preferences` | `Preferences`의 칸 가운데 바꿀 것만 | `Preferences` 모두 | 422 — 모르는 칸 · 맞지 않는 값. `kind_unknown` 422(없는 문서 종류) · `unknown_department` 422(없는 부서) |

- 본문에 없는 칸은 그대로다. null을 받는 칸(`lang` · `new_doc_*`)에 null을 보내면 고르지 않은 것으로 돌아간다.
- 하나라도 거절되면 아무것도 바뀌지 않는다.
- 고른 종류나 부서가 나중에 없어질 수 있다 — 저장된 값은 그대로 오고, 새 문서 화면은 목록에 있을 때만 쓴다.

## 화면이 이 브라우저에도 두는 것

첫 그림은 서버의 답을 기다리지 않는다. 언어 · 색 · 글자 크기 · 줄 번호 · 커서 따라가기는 localStorage(`smde.lang` · `smde.accent` · `smde.textSize` · `smde.lineNumbers` · `smde.cursorFollow`)에도 두고, 서버의 답이 오면 서버의 것을 쓴다. `lang`이 null인데 이 브라우저에 고른 언어가 있으면 그 언어를 쓰고 그 사람의 것으로 저장한다.

화면은 `GET /api/me`를 페이지에서 한 번만 부른다(몇 부품이 함께 읽어도). 10분이 지난 뒤 다른 화면을 열면 뒤에서 다시 불러, 오래 열어 둔 탭의 이름과 설정이 낡지 않게 한다 — 사용량이 "앱을 연 것"으로 세는 것도 이 부름이다(`usage-api.md`).

## 메일

보낼지는 서버(`app/review/mail_jobs.py`) 한 곳이 정한다.

- 검토 요청은 늘 간다 — 끄는 칸이 없다.
- 끈 갈래의 메일은 쌓지 않는다. 의견과 답글은 끈 사람의 알림 줄도 여느 때처럼 닫힌다.
- **다시 켜도 꺼 둔 동안의 것은 오지 않는다** — 그동안 달린 의견, 그동안 알림 때가 지난 기한, 그동안 당겨진 기한. 끄기 전에 달려 아직 보내지 않은 의견은 켜면 간다.
