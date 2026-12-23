# desktop — 윈도우 앱 (SOP Markdown Editor)

회사 서버의 웹 앱을 그대로 여는 Electron 설치 프로그램이다. 처음 한 번 로그인하면 다음부터는 켜자마자 문서 목록이 뜨고, 토큰은 윈도우 계정으로 잠근 파일(DPAPI)에만 둔다. 브라우저로 쓰는 길은 그대로다. 설계 [`docs/specs/2026-12-22-desktop-app-design.md`](../docs/specs/2026-12-22-desktop-app-design.md)(W1~W13), 구조 · 규칙 [`CLAUDE.md`](CLAUDE.md).

## 개발 실행

서버 주소는 env `SMDE_SERVER_URL`(패키지가 아닐 때만), 없으면 처음 화면이 묻는다.

```bash
cd desktop
npm install
npx vitest run && npm run typecheck && npm run build   # 커밋 전
SMDE_SERVER_URL=http://localhost:3787 npm start         # build 뒤 electron .
```

```powershell
cd desktop
npm install
npx vitest run; npm run typecheck; npm run build
$env:SMDE_SERVER_URL = "http://localhost:3787"; npm start
```

## 설치 파일 만들기

설치 파일은 맥에서도 Wine 없이 만들어진다(NSIS x64, 약 120 MB). 빌드 env는 `build/app-config.json`(추적 안 함)으로 쓰여 설치 파일의 `resources/app-config.json`이 된다.

| env | 뜻 |
|---|---|
| `SMDE_SERVER_URL` | 앱이 여는 서버 origin(`http://<server-ip>:<port>`, 경로 없음). 비우면 처음 화면이 묻는다 |
| `SMDE_UPDATE_PUBLIC_KEY` | 업데이트 서명 공개 키 — PEM 글(`\n` 글자 그대로도 됨) 또는 PEM 파일 경로. **비우면 그 빌드는 업데이트를 아예 시작하지 않는다** |
| `SMDE_UPDATE_URL` | 업데이트 피드 주소. 비우면 `<서버>/desktop/` |

```bash
npm run icons      # assets/icon.png · icon.ico (임시 아이콘 — 제품 이름이 정해지면 바꾼다)
SMDE_SERVER_URL=http://<server-ip>:<port> SMDE_UPDATE_PUBLIC_KEY=/path/to/smde-update-public.pem npm run dist:win
# → release/sop-md-editor-setup-<version>.exe · .exe.blockmap · latest.yml
```

```powershell
npm run icons
$env:SMDE_SERVER_URL = "http://<server-ip>:<port>"; $env:SMDE_UPDATE_PUBLIC_KEY = "C:\keys\smde-update-public.pem"; npm run dist:win
```

`appId`(`com.sop-md-editor.desktop`)는 첫 배포 뒤 바꾸지 않는다 — 설치 GUID가 여기서 나오고, 앱의 `APP_ID`(`src/config.ts`)와 같은 글이어야 한다(시험이 대조). Electron fuses(RunAsNode · NODE_OPTIONS · --inspect 끔, 쿠키 암호화 · asar 무결성 · asar에서만 로드)는 `package.json` `build.electronFuses`.

## 릴리스 (업데이트 서명)

평문 HTTP 망에서는 업데이트 목록(latest.yml)과 파일을 함께 바꿔치기할 수 있고, 우리가 예전에 서명한 옛 설치 파일도 그 `.sig`와 함께 새 판이라며 다시 내밀 수 있다. 그래서 `.sig`는 설치 파일 이름 · 판 · sha512를 담은 작은 매니페스트에 우리 ML-DSA-87 키로 서명하고, 앱은 받은 파일 이름 · latest.yml이 알린 판(지금 판보다 커야) · 받은 파일의 해시가 매니페스트와 모두 맞을 때만 깐다(W10).

1. **키 만들기(한 번)** — 저장소 밖 폴더에. 비밀 키 파일은 `0600`, 저장소 안 경로는 거절한다. 비밀 키는 잃으면 업데이트를 못 내고 새면 누구나 업데이트를 낼 수 있다 — 사용자가 보관한다.
   `npm run release:keygen -- --out ~/smde-keys` → 먼저 빌드(tsc)하고 ML-DSA-87 키 쌍을 만들어 공개 키 PEM(약 3.6 KB)을 찍는다(`SMDE_UPDATE_PUBLIC_KEY`에). 앱은 ML-DSA-87 키만 받는다 — 2026-12-22 전의 Ed25519 키는 빌드 설정이 거절한다.
2. **빌드** — `package.json` `version`을 올린 뒤 위 `dist:win` → `release/sop-md-editor-setup-<x.y.z>.exe` · `.exe.blockmap` · `latest.yml`. 판은 `x.y.z`만 쓴다 — 앱은 지금보다 큰 판만 깔고, `-beta` 같은 꼬리가 붙은 판의 앱은 업데이트를 켜지 않는다.
3. **서명** — `npm run release:sign -- --key ~/smde-keys/smde-update-private.pem --version <x.y.z> release/sop-md-editor-setup-<x.y.z>.exe` → `<설치 파일>.sig`(JSON `{ payload, signature }` — `payload`는 매니페스트 `{ format: 1, file, version, sha512 }`의 base64, `signature`는 그 바이트의 ML-DSA-87 서명 — 4,627바이트라 `.sig`는 약 6.4 KB). `--version`을 빼면 파일 이름의 판을 쓰고, 판을 못 읽거나 둘이 다르면 쓰지 않는다. 쓰기 전에 앱이 쓰는 확인 함수로 한 번 더 본다.
4. **올리기** — 서버 `/desktop/` 자리에 같은 빌드의 넷을 같이: `.exe` · `.exe.blockmap` · `latest.yml` · `.exe.sig`. (서버 자리 — nginx `location` · 폴더 마운트 — 는 배포 단계에서 사용자가 정한다.)
5. 앱이 켠 지 30초 뒤와 6시간마다 확인해 받아 두고(내려받기 · 확인 중에는 새 확인을 하지 않는다), 매니페스트가 맞으면 도움말에 "다시 시작해 업데이트"가 나타난다. 깔기는 그 메뉴나 앱을 끝낼 때뿐이고(메뉴면 깐 뒤 앱이 다시 뜨고, 끝낼 때면 뜨지 않는다), 둘 다 먼저 페이지를 보내고(저장하지 않은 변경이 있으면 나가기/머무르기 — 머무르면 깔지 않는다) 받은 파일을 다시 읽어 해시가 같을 때만 설치 프로그램을 띄운다 — 그 사이 바뀌었으면 깔지 않고 지우며, 끝낼 때는 그냥 끝낸다(다시 확인이 15초를 넘겨도 그냥 끝낸다). 서명이 없거나 틀리거나 이름 · 판 · 해시 하나라도 어긋나거나 지금보다 새 판이 아니면 깔지 않고 파일을 지운다.

코드 서명(W11): 시범은 서명 없이 — 처음 실행 때 SmartScreen "알 수 없는 게시자" → "추가 정보 → 실행" 한 번. 넓힐 때 Azure Artifact Signing 또는 회사 OV 인증서 · 내부 CA로, 맥에서 `jsign`으로 빌드 뒤에 서명한다(`jsign --keystore <저장소> --alias <별칭> release/<설치 파일>.exe` — 인증서가 생긴 뒤 이 절을 채운다). 코드 서명은 exe 바이트를 바꾸므로 `latest.yml`의 sha512와 `.sig` 매니페스트의 해시는 코드 서명한 파일로 만들어야 한다 — 차례는 빌드 → `jsign` → 코드 서명한 exe로 `latest.yml` · blockmap 갱신 → `release:sign` → 올리기. `release:sign`을 `jsign` 앞에 하면 앱이 해시가 다르다며 깔지 않는다.

## Keycloak 확인 (설계 §7)

새 redirect 등록은 필요 없다(브라우저와 같은 `<origin>/login`). 대신 realm `ai-portal`에서:
- 클라이언트 `sop-md-editor-frontend`의 선택 범위(optional scopes)에 `offline_access`
- 사용자 기본 역할에 `offline_access` — 없으면 앱 로그인의 토큰 교환이 거절될 수 있다
- realm Offline Session Idle(30일이면 그대로)

## 맥에서 확인한 것 (2026-12-22)

- **로그인 유지** — [`e2e/`](e2e/README.md)로 로컬 Keycloak에 대고 일곱 가지 통과(처음 로그인 · 브라우저 길 그대로 · SSO 세션이 끝난 뒤 다시 켜기 · 로그아웃 · 연결 실패 페이지 · 죽은 세션).
- **설치 파일** — `dist:win`이 맥에서 Wine 없이 NSIS x64(약 122 MB)를 만든다. `file`로 PE, `resources/app-config.json`에 넣은 값, asar의 `dist/*.js` · `pages/`, fuses 값을 봤다. 임시 키로 `release:sign` → 앱의 확인 함수가 받아들이고, 한 바이트를 바꾸면 `hash`, 더 큰 판이라 속이면 `version`으로 거절.
- **못 본 것**(아래 윈도우 PC 순서로): 설치 · 실행 자체, DPAPI(맥은 시험용 키체인), SmartScreen, 업데이트 내려받기 · 메뉴와 끝낼 때 깔기, 제거 때 앱 데이터 지우기, 파일 잠금 때 지우기 다시 시도, 창의 오른쪽 클릭 메뉴(편집기에서 실행 취소가 켜지는지), 회사 Keycloak의 `offline_access` 설정과 오프라인 세션 수명, 사내 PC 정책(AppLocker · 백신), 실제 서버 주소.

## 윈도우 PC 확인 순서

맥에서 못 보는 것(DPAPI · 설치 · 업데이트 설치 · SmartScreen)을 이 차례로 본다.

1. **설치** — exe 실행, 관리자 권한 창이 뜨지 않고 `%LOCALAPPDATA%\Programs\` 아래에 깔리며 시작 메뉴 · 바탕 화면 바로 가기가 생긴다.
2. **SmartScreen**(서명 전) — "알 수 없는 게시자" → 추가 정보 → 실행 한 번.
3. **처음 로그인** — 서버 주소가 들어 있으면 바로 로그인 카드, 없으면 주소 화면. 로그인하면 문서 목록.
4. **끄고 다시 켜기** — 로그인 화면 없이 문서 목록(로그인 화면이 번쩍이지 않는지).
5. **하루 뒤 · SSO 세션이 끝난 뒤 다시 켜기** — 여전히 로그인 없이 목록(오프라인 토큰 갱신).
6. **로그아웃**(파일 → 로그아웃) → 로그인 카드, 다시 켜도 카드.
7. **다시 로그인** → 목록.
8. **저장하지 않은 변경** — 편집기에 글을 치고 곧바로 창 닫기(X) · 파일 → 로그아웃 · 보기 → 새로 고침 · 파일 → 서버 주소…를 누르면 "저장하지 않은 변경 — 나가기/머무르기"를 묻는다. 머무르기면 그대로(로그아웃이면 로그인도 그대로), 나가기면 그 일을 한다.
9. **오른쪽 클릭** — 편집기 글 칸에서 실행 취소 · 다시 실행 · 잘라내기 · 복사 · 붙여넣기 · 모두 선택(할 수 없는 것은 흐리게), 페이지 글을 골랐으면 복사만, 링크 · 그림 · 빈 곳에는 메뉴가 없다.
10. **서버 주소 바꾸기**(파일 → 서버 주소… → 다른 주소) → 다시 시작 뒤 로그인 카드 — 옛 서버의 로그인은 폐기 · 삭제되어 새 서버로 넘어가지 않는다. 처음 주소로 돌아와도 다시 로그인.
11. **업데이트** — 더 큰 버전을 서명해 `/desktop/`에 올리고, 6시간 안(또는 도움말 → 업데이트 확인)에 "다시 시작해 업데이트"가 나타나는지, 그 메뉴로 깔면 앱이 다시 뜨고 앱을 끝내서 깔면 다시 뜨지 않는지. 서명을 지우거나 틀리게 하면, 옛 판의 exe · `.sig`를 `latest.yml`에서 새 판이라고 하면 나타나지 않는지. 나타난 뒤 `%LOCALAPPDATA%\sop-md-editor-desktop-updater\pending\`의 받은 exe를 바꾸고 끝내면 깔리지 않고 그냥 끝나는지.
12. **제거** — 설정 → 앱에서 제거하면 `%APPDATA%`의 앱 데이터(저장된 로그인)까지 지워진다.
13. 정보(도움말 → 정보)에 "이 PC에서는 로그인을 암호화해 둘 수 없어…"가 보이면 DPAPI를 못 쓰는 PC다 — 앱을 닫으면 다시 로그인한다.

## 문제가 생기면

- **서버에 연결할 수 없습니다** 화면: 네트워크 · 서버 주소(파일 → 서버 주소…)를 본다.
- **로그아웃을 마치지 못했습니다** 창: 저장된 로그인 파일을 지우지도 빈 것으로 덮지도 못했다(백신 · 색인이 파일을 잡고 있을 때 등) — 앱을 닫았다가 다시 열고 한 번 더 로그아웃한다.
- **설치가 막힘**: 사용자 폴더 exe 실행을 AppLocker · WDAC · 백신이 막는지 IT에 묻는다(설계 §6). 서명이 해결책이다.
- **업데이트가 안 나타남**: 그 빌드에 `SMDE_UPDATE_PUBLIC_KEY`가 들어갔는지(없으면 업데이트가 꺼져 있고 도움말에 "업데이트 확인"이 없다), `/desktop/`에 같은 빌드의 네 파일이 같이 있는지, 버전이 더 큰지, `.sig`를 올린 그 exe로 만들었는지(코드 서명 뒤에 `release:sign` — 로그의 `update rejected` `step`이 `name` · `version` · `hash` · `older`면 매니페스트가 그 파일 · 판과 어긋난 것).
- 로그는 클래스 이름 · 상태 코드만 남긴다(토큰 · 주소 없음). 개발 실행에서는 터미널에 나온다.
