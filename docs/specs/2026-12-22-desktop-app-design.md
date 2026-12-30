# 윈도우 앱(B안) — 설계

- 날짜: 2026-12-22 · 상태: **사용자 미리 승인(2026-12-22 — "이 설계는 추천안대로 내가 미리 승인한다")**. 결정 페이지(폰): https://claude.ai/artifact/SKiawxnzZEzomMdFqjP4LV (slug `cd117b72-5c71-447d-bb64-8ff2910eab66`) — 정할 일곱(껍데기 · 로그인 유지 · 사내 배포 · 자동 업데이트 · 코드 서명 · 회사 PC 정책 · 맥에서 윈도우 빌드)의 추천안과 다른 안, 답은 db `answers/<shell|login|dist|update|signing|pcpolicy|macbuild|mine>`(choice · note). 이 md가 원본, 페이지는 사본
- 근거: 사용자 결정(2026-12-22) — 브라우저를 켜고 로그인하는 것이 허들이라 윈도우에서 도는 앱도 둔다, **B = 회사 서버를 여는 윈도우 설치 프로그램(exe), 로그인은 한 번만(윈도우 자격 증명 등에 안전하게 보관)**, 브라우저로 쓰는 길은 그대로. A(바로 가기 창)와 C(서버 없이 PC에서만 — 검토 · 작성자 넘기기 · 아이콘 공유가 안 된다)는 뺐다.
- 제품 설계는 [`2026-12-21-sop-md-editor-design.md`](2026-12-21-sop-md-editor-design.md)(U1~U16) — 이 문서는 그 앱을 여는 껍데기만 다룬다.
- 표기: **(사용자)** = 사용자가 정한 것, **(내 판단)** = 작성자가 채운 것(사용자가 고칠 수 있음).

## 1. 목표 · 하지 않는 것 · 실패 조건

**목표**
- 시작 메뉴 · 바탕 화면에서 누르면 바로 문서 목록 — 주소를 치지 않고, 로그인은 처음 한 번 **(사용자)**. 그 뒤로는 30일 넘게 쓰지 않거나 관리자가 세션을 끊을 때만 다시 (내 판단 — Keycloak 기본값, §3).
- 로그인 정보는 윈도우 사용자 계정으로 잠근 곳에만 **(사용자: 윈도우 자격 증명 등에 안전하게)** — DPAPI(§4 W5).
- 화면 · 기능은 브라우저와 같다 — 앱 안에 화면 사본을 두지 않고 서버의 웹 앱을 그대로 연다. 서버를 고치면 앱도 바로 바뀐다 (내 판단).
- 관리자 권한 없이 설치 · 제거 · 업데이트 (내 판단 — 회사 PC 정책을 모름, §6).
- 브라우저 길은 그대로 **(사용자)** — 프런트 변경은 앱이 있을 때만 켜지는 것 + 둘 다 득이 되는 것 하나(§5.4).

**하지 않는 것**
- 서버 없이 도는 앱(C), 오프라인 편집 **(사용자: C는 뺐다)**.
- 앱만의 화면 · 기능(알림 · 파일 끌어 놓기로 들여오기 등은 나중 후보) (내 판단).
- 맥 · 리눅스 배포 — 맥에서 띄우는 것은 개발 · 시험용 (내 판단).
- 서버 HTTPS 전환 — 서버 쪽 숙제로 남긴다(§8) (내 판단).

**실패 조건 (하나라도 생기면 실패)**
- 토큰이 평문으로 디스크에 남는다.
- 앱 창이 회사 서버 · 로그인 서버(Keycloak) 밖의 페이지를 앱 안에서 연다.
- 바꿔치기한 업데이트가 깔린다(평문 HTTP 망에서도).
- 브라우저로 쓰는 로그인이 달라지거나 깨진다.
- 저장소에 실서버 주소 · 서명 키 · 인증서가 들어간다.

## 2. 알아낸 것 (2026-12-22)

| 사실 | 출처 · 확인 |
|---|---|
| 지금 로그인은 oidc-client-ts 기본 저장소(sessionStorage) — 창을 닫으면 지워진다 | `frontend/src/lib/keycloak-login.ts` (사용자와 함께 확인) |
| 서버는 평문 HTTP 원격 IP — 브라우저에서 `crypto.subtle`이 없어 PKCE를 끈다 | 같은 파일 `disablePKCE` |
| Keycloak realm `ai-portal`의 public 클라이언트 `sop-md-editor-frontend`, 콜백 `<origin>/login`, backend는 `azp`로 다른 앱 토큰을 거절 | `docs/deploy/setup-once.md` A3 · `backend/app/auth.py` |
| 프런트는 새 창(`window.open`)을 쓰지 않고, 파일 받기는 `<a download>`(blob) | `rg` 2026-12-22 |
| oidc-client-ts `signinSilent()`는 저장된 사용자에 refresh 토큰이 있으면 iframe 대신 refresh 토큰으로 갱신한다 | `node_modules/oidc-client-ts` 소스 3114행 |
| Keycloak 보통 refresh 토큰은 SSO 세션(기본 유휴 30분 · 최대 10시간)과 함께 끝난다. `offline_access` 범위로 받은 **오프라인 토큰**은 SSO 세션과 따로 살고, 기본 유휴 30일(realm "Offline Session Idle"), 최대(Offline Session Max Limited)는 기본 꺼짐 — 켜면 기본 60일 | Red Hat build of Keycloak 26.4 문서 |
| Electron `safeStorage`: 윈도우는 DPAPI(같은 윈도우 계정만 푼다 — 같은 계정의 다른 프로그램은 막지 못한다), 맥은 키체인. Electron 45에서 동기 API는 폐기 예정 → `encryptStringAsync` · `decryptStringAsync` | electronjs.org safe-storage |
| 윈도우 자격 증명 관리자는 항목 하나가 2,560바이트(`CRED_MAX_CREDENTIAL_BLOB_SIZE`) — Keycloak 토큰 묶음(access · id · refresh)이 넘을 수 있다 | Win32 `wincred.h` |
| **electron-builder 26.18.0이 맥(arm64)에서 Wine 없이 윈도우 x64 NSIS 설치 파일을 만든다** — 아이콘 · asar 무결성 · 제거 프로그램 · blockmap까지, 설치 파일 약 121 MB | 이 맥에서 시험 빌드(2026-12-22) |
| Azure Artifact Signing은 한국 조직에도 공인(Public Trust) 코드 서명 인증서를 준다 | Microsoft Learn 빠른 시작(2026-12) |
| Tauri의 맥 → 윈도우 빌드는 "아주 실험적"(NSIS · LLVM · cargo-xwin, MS SDK 내려받기) | v2.tauri.app windows-installer |

## 3. 고려한 껍데기

| 안 | 모습 | 얻는 것 | 대가 |
|---|---|---|---|
| **Electron** — 고름 | Chromium + Node를 앱에 싣는다 | 맥과 윈도우가 같은 엔진이라 **맥에서 본 것이 윈도우에서도 같다**, DPAPI 저장(`safeStorage`) · 업데이트(electron-updater) · 맥에서 윈도우 빌드가 이미 됨(측정), Playwright로 앱을 몰 수 있다 | 설치 파일 ~120 MB, Chromium 보안 갱신은 우리가 새 판으로 낸다(앱이 우리 서버만 열어 위험은 작다) |
| Tauri 2 | 윈도우 WebView2(Edge) + Rust | 설치 파일 몇 MB, WebView2는 MS가 갱신 | 맥에서는 WKWebView(Safari)라 맥 시험이 윈도우를 대신하지 못한다, 맥 → 윈도우 빌드가 실험적 · Rust 도구 사슬 · MS SDK 약관, DPAPI는 Rust로 직접, 일부 회사 PC는 WebView2 갱신을 막는다 |
| WebView2 + .NET(WinForms) | 윈도우 전용 작은 앱 | 가장 작고 자격 증명 · DPAPI가 쉽다 | 맥에서 띄워 볼 수 없다(확인 못 함), .NET SDK · 설치 도구를 따로 |
| PWA(브라우저 "앱으로 설치") | Edge가 창을 띄움 | 만들 것 없음 | 평문 HTTP에서는 설치가 안 된다(secure context 필요), 로그인 보관이 브라우저 세션 그대로 — A안과 같아 뺐다 |

## 4. 결정 (W1~W13)

| # | 결정 | 까닭 |
|---|---|---|
| W1 | **껍데기는 Electron** (§3) (내 판단) | 맥에서 본 것 = 윈도우에서 볼 것, 필요한 부품(DPAPI · 업데이트 · 설치 파일)이 다 있고 맥에서 윈도우 빌드가 된다(측정) |
| W2 | 앱은 **회사 서버의 웹 앱을 그대로 연다**(원격 페이지). 앱이 하는 일은 창 · 메뉴 · 서버 주소 · 로그인 보관 · 업데이트뿐 (내 판단) | 화면 사본이 없으니 서버 배포만으로 앱 화면이 바뀐다. 판정은 서버 한 곳(제품 설계 §6.3)이 그대로 |
| W3 | **서버 주소** = 빌드 때 넣는 기본값(추적하지 않는 env `SMDE_SERVER_URL`) → 없으면 처음 화면에서 묻는다. 앱 메뉴 "서버 주소"로 바꾸고(사용자 설정 파일) 다시 시작 (내 판단) | 실서버 주소를 저장소에 넣지 않으면서 사람은 주소를 치지 않는다. 개발 스택 · 운영을 같은 앱으로 오갈 수 있다 |
| W4 | **로그인 = 지금 public 클라이언트 그대로**(같은 `<origin>/login` 콜백 — 새 클라이언트 · redirect 등록 없음) + **앱에서만 범위 `openid offline_access`** → 오프라인 토큰. 로그인 화면은 앱 창 안에서(Keycloak 페이지) (내 판단) | 보통 refresh 토큰은 SSO 세션(최대 10시간)과 함께 죽어 "한 번만"이 안 된다. 오프라인 토큰은 30일 유휴까지 산다. Keycloak 쪽 확인: 클라이언트 선택 범위에 `offline_access`(새 클라이언트 기본), 사용자 기본 역할에 `offline_access`(기본), realm Offline Session Idle — 공유 realm이라 관리자 확인(§7 내가 할 일) |
| W5 | **보관 = main 프로세스가 사용자 객체(토큰 포함)를 `safeStorage`(윈도우 DPAPI · 맥 키체인)로 암호화해 앱 데이터 폴더의 파일 하나에.** 웹 쪽 저장소(localStorage · sessionStorage)에 토큰을 두지 않는다. 암호화를 못 쓰는 PC면 저장하지 않고(메모리만) 매번 로그인 (내 판단) | 자격 증명 관리자는 항목 하나 2,560바이트라 토큰 묶음이 넘칠 수 있다 — 같은 DPAPI를 파일로. 평문 저장은 어떤 경우에도 없다 |
| W6 | **프런트 변경은 최소**: (1) 앱 다리 `window.smdeDesktop`가 있으면 oidc-client-ts `userStore`를 다리로, 범위에 `offline_access` (2) 앱 · 브라우저 공통 — 저장된 사용자의 access 토큰이 만료됐어도 refresh 토큰이 있으면 로그인 화면으로 보내기 전에 조용한 갱신을 한 번(실패하면 저장된 사용자를 지우고 로그인 화면) (내 판단) | (1)이 없으면 앱도 sessionStorage라 껐다 켜면 로그인. (2)가 없으면 앱을 다시 켰을 때(access 토큰은 몇 분짜리) 늘 로그인 화면이 먼저 뜬다 — 브라우저에서도 노트북을 덮었다 연 탭이 같은 득을 본다 |
| W7 | **평문 HTTP**: 앱 안에서만 서버 origin을 secure context로 본다(Chromium 스위치 `unsafely-treat-insecure-origin-as-secure`) → 앱에서는 PKCE · 클립보드가 켜진다. 스위치는 서비스 워커도 켜는데 웹 앱은 쓰지 않으므로, 앱은 서비스 워커 스크립트 요청을 막고 켤 때와 로그아웃 때 서버 origin의 서비스 워커 · 캐시 저장소를 지운다(2026-12-22 최종 검토 — 망에서 한 번 심은 워커가 매번 켤 때 다리로 토큰을 읽을 수 있었다). 전송은 평문 그대로 (내 판단) | 브라우저 길과 같은 위험 위에서 PKCE만큼 낫다. HTTPS는 서버 숙제(§8) |
| W8 | **보안 경계**: 창 안에서는 서버 origin과 Keycloak origin(서버 `/api/auth/mode`의 issuer)만 연다 — 다른 http(s)는 기본 브라우저로, 다른 scheme은 막음, 새 창 요청도 같은 규칙. `contextIsolation` · `sandbox` 켬, `nodeIntegration` 끔. 다리(IPC)는 보낸 프레임의 origin이 서버일 때만 · 키 · 값 크기 한도. 권한 요청은 클립보드 쓰기만 허용. Electron fuses로 RunAsNode · NODE_OPTIONS · --inspect를 끄고 asar 무결성을 켠다. 앱 안 로컬 페이지(주소 · 연결 실패)는 엄격한 CSP (내 판단) | 원격 페이지를 싣는 앱의 Electron 보안 지침. 다리는 서버 페이지에서만 보인다(Keycloak 페이지에는 없다) |
| W9 | **설치 = NSIS 사용자별(관리자 권한 없음)** — `%LOCALAPPDATA%\Programs\…`, 시작 메뉴 · 바탕 화면 바로 가기, 제거는 윈도우 설정 → 앱(앱 데이터 · 저장된 로그인까지 지움). 창 하나만(두 번 켜면 있던 창으로) (내 판단) | 회사 PC에서 관리자 권한을 기대하지 않는다 |
| W10 | **업데이트 = electron-updater generic, 피드 `<서버>/desktop/`**. 시작 뒤와 6시간마다 확인해 받아 두고, **받은 설치 파일은 우리 ML-DSA-87 키의 서명(`<설치 파일>.sig`)이 맞을 때만** 끝낼 때 깐다(메뉴 "다시 시작해 업데이트"). 서명은 설치 파일 이름 · 판 · sha512를 묶은 매니페스트에 하고 앱은 받은 파일 이름 · 알린 판(지금보다 커야) · 해시와 모두 대조하며, 깔기는 `autoInstallOnAppQuit` 없이 메뉴나 끝낼 때 파일 해시를 다시 본 직후에만 한다(2026-12-22 보안 검토 — 옛 서명 파일 되돌리기 · 확인 뒤 바꿔치기). 설치 프로그램은 앱을 강제로 끝내므로 그 전에 페이지를 먼저 보낸다 — 저장하지 않은 변경이 있으면 나가기/머무르기를 묻고(머무르면 깔지 않고 준비를 둔다), 끝낼 때 깔면 앱을 다시 띄우지 않는다(메뉴로 깔 때만 다시 띄움, 2026-12-22 최종 검토). 공개 키는 빌드 때(`SMDE_UPDATE_PUBLIC_KEY`) 넣고 없으면 업데이트를 끈다. 서명 알고리즘은 처음에 Ed25519였고 2026-12-22에 ML-DSA-87로 바꿨다(사용자 결정 "추천 방향" — 2026-12-02 정부 공지가 서명에 Ed25519보다 ML-DSA-87 또는 P-384를 권한다. Electron 45 · Node 24의 기본 crypto가 둘 다 새 의존성 없이 서명 · 확인하고, 양자 내성인 ML-DSA-87을 골랐다). 앱은 이 한 종류만 받는다(`UPDATE_KEY_TYPE` — 키 만들기 · 서명 · 빌드 설정도 여기서 읽는다). 서명이 4,627바이트라 `.sig`는 약 6.4 KB이고 앱은 16 KB까지 읽는다 — Node(OpenSSL)로 서명한 것을 Electron(BoringSSL)이 확인하는 것을 맥에서 봤다. 비밀 키는 저장소 밖(사용자 보관). 서버의 `/desktop/` 자리는 배포 단계에서 (내 판단) | 평문 HTTP에서는 업데이트 목록(latest.yml)과 파일을 함께 바꿔치기할 수 있다 — 코드 서명이 없을 때 electron-updater는 서명을 보지 않는다. 우리 키 서명이면 망 위 바꿔치기를 막는다(Tauri의 방식과 같다) |
| W11 | **코드 서명**: 시범은 서명 없이(처음 실행 때 SmartScreen "알 수 없는 게시자" → "추가 정보 → 실행" 한 번, 또는 IT 허용 목록). 넓힐 때 **Azure Artifact Signing**(한국 조직 가능, 월 정액) 또는 회사 OV 인증서 · 회사 내부 CA — 맥에서 `jsign`으로 서명(빌드 뒤 단계). (내 판단) | 인증서는 사용자가 산다(§7). 서명이 생기면 SmartScreen 경고가 사라지고 AppLocker 게시자 규칙을 쓸 수 있다 |
| W12 | **맥에서 윈도우용 빌드**: `npm run dist:win`(electron-builder `--win nsis --x64`) — Wine 없이 됨(측정). 시험은 vitest(설정 · 탐색 규칙 · 저장소 · 서명 확인 · 로그아웃 요청) + 맥에서 Playwright `_electron`으로 앱 띄우기 · 로컬 Keycloak 컨테이너로 "로그인 → 끄기 → SSO 세션이 끝난 뒤 다시 켜기 → 로그인 없이 목록" (내 판단) | 맥에서 확인할 수 있는 만큼 확인(사용자). 윈도우에서만 되는 것(DPAPI · 설치 · 업데이트 설치 · SmartScreen)은 윈도우 PC 확인 순서로 |
| W13 | **로그아웃(앱 메뉴)** = 오프라인 토큰을 Keycloak 폐기 주소(RFC 7009)에 보내고 → 저장 파일을 지우고 → Keycloak 쿠키를 지운 뒤 로그인 화면으로. 폐기가 실패해도 PC 쪽은 지운다 (내 판단). **(2026-12-24)** 웹 앱의 설정 화면에도 로그아웃이 생겼다(제품 설계 §15 S30) — 앱 안에서 누르면 같은 까닭으로 오프라인 토큰을 먼저 폐기하고 Keycloak의 세션을 끝낸다. 앱 메뉴의 것은 서비스 워커와 캐시까지 지우므로 그대로 둔다 | 공용 PC · 자리 바꿈에서 30일짜리 토큰을 남기지 않는다. 처음에는 웹 앱에 로그아웃이 없어 앱 메뉴에 두었다(브라우저 길은 그대로) |

## 5. 구조

```
┌ 윈도우 PC ─────────────────────────────────────────┐
│ Markdown (Electron, 사용자별 설치)                   │
│  main ── 창 · 메뉴 · 서버 주소 · 업데이트 · 로그아웃 │
│   ├─ auth-store.bin  (safeStorage = DPAPI)         │
│   └─ IPC: 보낸 프레임 origin == 서버일 때만         │
│  창 (sandbox · contextIsolation)                    │
│   └─ http://<server-ip>:<포트>/  ← 웹 앱 그대로 ────┼──→ 회사 서버(nginx → Next · FastAPI)
│       preload → window.smdeDesktop(authStore)      │
│       로그인 → Keycloak 로그인 화면(같은 창) ───────┼──→ Keycloak realm ai-portal
└────────────────────────────────────────────────────┘
```

### 5.1 처음 실행 · 로그인 한 번 · 다음 실행
1. 설치 → 시작 메뉴 "Markdown". 서버 주소는 빌드 기본값, 없으면 앱이 묻는다(`http(s)://호스트:포트`, 경로 없이).
2. 창이 서버를 연다 → 로그인 전이면 웹 앱 `/login` 카드 → 로그인 단추 → Keycloak 로그인 화면(같은 창) → 돌아와 문서 목록.
3. 웹 앱이 다리를 보면 사용자 저장소 = 다리(main이 DPAPI로 파일에), 범위 `openid offline_access`.
4. 다음 실행: 저장된 사용자(만료된 access + 오프라인 refresh) → 게이트가 로그인 화면 전에 refresh 갱신 → 바로 목록. 실패(30일 유휴 · 관리자가 끊음 · 계정 잠김)면 저장된 사용자를 지우고 로그인 카드.
5. 서버에 닿지 않으면 앱의 "연결 안 됨" 화면(다시 시도 · 서버 주소).

### 5.2 앱 폴더 `desktop/`
- `src/main.ts`(수명 · 창 · 메뉴) · `config.ts`(서버 주소 고르기 · 다듬기) · `navigation.ts`(창 안 · 기본 브라우저 · 막음 판정 한 곳) · `auth-store.ts`(DPAPI 파일) · `ipc.ts`(다리 · 보낸 쪽 대조) · `sign-out.ts`(W13) · `updater.ts`(W10) · `messages.ts`(앱 문구 en · ko — 윈도우 표시 언어를 따른다) · `preload.ts`(다리) · `pages/`(주소 · 연결 실패, CSP).
- `scripts/`: 빌드 설정 쓰기(env → 추적 안 하는 `build/app-config.json`), 서명 키 만들기 · 설치 파일 서명(업데이트용), 아이콘 만들기.
- 버전은 `desktop/package.json`(웹 앱 버전과 따로 — 앱 껍데기가 바뀔 때만 올린다).

### 5.3 업데이트 · 서명 · 배포
- 릴리스 = 맥에서 `dist:win` → `<설치 파일>.exe` · `.blockmap` · `latest.yml` + 우리 키로 `.sig` → 서버 `/desktop/`(또는 사내 웹 서버)에 올림 → 앱이 6시간 안에 받아 서명을 보고 끝낼 때 깐다.
- 처음 나눠 주기: 서버 `/desktop/`의 설치 파일 주소 또는 공유 폴더. 서명 없는 시범에서는 SmartScreen 한 번(W11).
- `/desktop/` 자리(nginx `location` + 서버 폴더 마운트)는 배포 단계에서 사용자가 정한다 — 이번엔 compose · nginx를 바꾸지 않는다.

### 5.4 프런트 변경 (W6)
- `src/lib/desktop-bridge.ts`(새) — `readDesktopBridge()`(모양을 보고 아니면 null) · 다리 저장소 꼴.
- `src/lib/keycloak-login.ts` — 다리가 있을 때만 `userStore` · `scope`.
- `src/lib/use-stored-session-renew.ts`(새) — 만료된 저장 사용자의 refresh 갱신 한 번(effect는 공용 훅에만 — 프런트 규칙).
- `src/components/auth-provider.tsx` — 게이트가 그 갱신을 기다린다.
- 다리가 없는 브라우저에서는 (2)의 갱신 한 번만 달라진다.

## 6. 회사 PC 정책 — IT에 물을 것
- 사용자 폴더(`%LOCALAPPDATA%\Programs`) exe 실행 허용(AppLocker · WDAC · 백신 오탐) — 막히면 서명(W11) + 게시자 규칙.
- SmartScreen · 내려받기 차단 정책, 서버 주소를 "로컬 인트라넷" 영역에 둘 수 있나(IP 주소는 기본 "인터넷" 영역이라 내려받은 파일에 Mark of the Web이 붙는다).
- 프록시(앱은 시스템 프록시를 따른다).
- 사내 코드 서명 · 내부 CA가 있나.
- Keycloak realm `ai-portal` 설정(`offline_access` · Offline Session Idle) — 다른 앱과 함께 쓰는 realm.

## 7. 사용자가 할 일 (되돌리기 어렵거나 밖으로 나가는 것)
- Keycloak: 클라이언트 `sop-md-editor-frontend`의 선택 범위에 `offline_access`가 있는지, 사용자 기본 역할에 `offline_access`가 있는지, realm Offline Session Idle(30일이면 그대로) — 새 redirect 등록은 필요 없다(브라우저와 같은 `<origin>/login`).
- 업데이트 서명 키 만들기(`npm run release:keygen`) · 비밀 키 보관, 공개 키를 빌드 env에.
- 코드 서명 인증서(Azure Artifact Signing 등) 사기 · 서명.
- 서버 `/desktop/` 자리 · 첫 배포 · 사내 공지.
- 원격 붙이기 · 푸시.

## 8. 아직 모르는 것
- 회사 PC 정책(§6).
- 서버 HTTPS — 평문 HTTP에서는 같은 망의 누군가가 토큰을 엿볼 수 있다(브라우저 길도 같다). HTTPS가 되면 W7 스위치는 필요 없어진다.
- 앱 이름은 Markdown, 아이콘은 그 로고로 정했다(2026-12-30, 제품 설계 §15 S42). `appId`는 첫 배포 뒤 바꾸지 않는다(설치 GUID가 여기서 나온다).
- 업데이트 파일을 둘 서버 자리.

## 9. 계획에서 옮긴 것 (2026-12-22)

구현 계획(DT1 껍데기 · DT2 로그인 한 번 · DT3 설치 파일과 서명 확인 업데이트 · DT4 맥에서 확인)은 2026-12-22에 끝났고 계획 파일은 지웠다(git 기록에 남는다). 결정은 W1~W13(§4) 그대로이고, 최종 검토로 바뀐 것은 W7 · W10 행에 날짜와 함께 적었다. 계획에서 남길 것만 여기로 옮긴다.

- **고정한 판**: Electron 45.8.2 · electron-builder 26.18.0(NSIS) · electron-updater 6.8.11 · TypeScript 5.9.3 · vitest 4.1.12(node 환경), 프런트 oidc-client-ts 3.5.0 · react-oidc-context 3.3.1, 맥 확인은 Playwright `_electron`(playwright-core 1.66.1, 메인 세션만). 정확한 판(`^` 없이)으로 두고 `desktop/package-lock.json`을 커밋한다.
- **판정은 순수 모듈 한 곳씩**(주소 `config` · 창 안/밖 `navigation` · 저장 `auth-store` · 폐기 `sign-out` · 서명 `updater` · 떠나기 물음 `unload-prompt`), main은 잇기만 — 창 없이 시험한다. 키 스크립트는 컴파일된 `dist/`의 같은 확인 함수를 쓴다(판정 사본 없음 — vitest globalSetup이 먼저 tsc).
- **토큰 · 사용자 객체를 평문으로 디스크 · 로그에 남기지 않는다** — 로그에는 클래스 이름 · 상태 코드 · 수만. 실서버 주소 · 키 · 인증서는 저장소 밖(주소는 빌드 env · 사용자 설정 파일).
- 앱 문구는 `desktop/src/messages.ts` en · ko 한 쌍(윈도우 표시 언어가 ko면 한국어). 프런트는 다리(`window.smdeDesktop`)가 없는 브라우저의 동작을 W6 (2) 말고 바꾸지 않는다.
- **하지 않은 것**: 서버 `/desktop/` 자리(nginx `location` · 폴더 마운트) · 첫 배포 · 공지(사용자, §7), 코드 서명 실제 적용(인증서가 생긴 뒤 — README에 jsign 절차만), 맥 · 리눅스 배포, 앱만의 기능(알림 · 파일 연결), 서버 HTTPS.
