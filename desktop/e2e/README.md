# desktop/e2e — 맥에서 로그인 유지 확인

앱 창을 실제로 띄워 로컬 Keycloak에 로그인하고, 로그인이 남는지 · 로그아웃이 끝까지 지우는지 · 브라우저로 쓰는 길이 그대로인지를 본다(설계 W5~W8 · W13). 맥 전용이고, Keycloak은 이 폴더의 스크립트가 띄운 시험용만 쓴다 — 회사 Keycloak에 대고 돌리지 않는다. 윈도우에서만 보이는 것(DPAPI · 설치 · 업데이트 깔기)은 [`../README.md`](../README.md) "윈도우 PC 확인 순서".

## 보는 것

| # | 확인 |
|---|---|
| 1 | 앱 창 처음 로그인 — 인가 요청에 PKCE S256 · scope `offline_access`, 평문 HTTP LAN 주소인데 secure context(`crypto.subtle` 있음) · 다리 `window.smdeDesktop`, 저장 파일에 토큰 · 사용자 이름 글이 없음, 오프라인 세션 1 |
| 2 | 브라우저(Chrome) 길은 그대로 — `offline_access` 없음 · 사용자는 sessionStorage · 새 탭은 다시 로그인 |
| 3 | 브라우저: access 토큰이 끝난 뒤 돌아와도 로그인 카드 없이 갱신 |
| 4 | SSO 세션이 끝난 뒤 앱을 다시 켜면 로그인 없이 문서 목록(refresh 토큰 교환만, `/login`을 거치지 않음) |
| 5 | 메뉴 로그아웃 — 오프라인 토큰 폐기(세션 0) · 저장 파일 없음 · Keycloak 쿠키 지움(다시 로그인하면 폼이 나옴) |
| 6 | 서버에 닿지 않으면 로컬 연결 실패 페이지 |
| 7 | 브라우저: 저장된 세션이 죽었으면 로그인 카드 한 번, 실패 줄 없이 |

## 준비

- Docker, 시스템 Chrome, `frontend/`에 `npm i --no-save playwright-core`, `backend/.venv`, `desktop/`에 `npm install`.
- 맥의 LAN 주소(아래 `<mac-lan-ip>`) — localhost로는 평문 HTTP의 secure context 문제가 드러나지 않는다. 이 주소는 추적 파일에 쓰지 않는다.
- 저장소 루트에서 돌린다. 비밀번호 · 그림은 `.dev/desktop-e2e/`(추적 안 함)에만 남는다.

## 돌리기 (bash)

```bash
LAN=<mac-lan-ip>
# 1) Keycloak 컨테이너 smde-kc-e2e — realm ai-portal · SSO 세션 최대 2분 · access 토큰 75초 · 합성 사용자 qa.member
KC_HOST_URL=http://$LAN:8080 desktop/e2e/keycloak-setup.sh http://$LAN:3797
# 2) backend(터미널 하나) — keycloak 모드, 새 sqlite
cd backend && AUTH_MODE=keycloak KEYCLOAK_ISSUER=http://$LAN:8080/realms/ai-portal KEYCLOAK_CLIENT_ID=sop-md-editor-frontend \
  DATABASE_URL=sqlite+aiosqlite:///$PWD/../.dev/desktop-e2e/e2e.db .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8797
# 3) frontend(터미널 하나) — production 빌드(BACKEND_URL은 빌드 때 들어간다). 같은 폴더의 next dev는 먼저 내린다
cd frontend && BACKEND_URL=http://localhost:8797 npm run build \
  && cp -R .next/static .next/standalone/.next/static && cp -R public .next/standalone/public \
  && (cd .next/standalone && PORT=3797 HOSTNAME=0.0.0.0 node server.js)
# 4) 앱 빌드 → 확인(약 2분 반 — 토큰 수명과 SSO 세션 최대를 기다린다). SHOTS=1이면 그림을 .dev/desktop-e2e/shots/에
(cd desktop && npm run build)
APP_ORIGIN=http://$LAN:3797 KC_URL=http://$LAN:8080 SHOTS=1 node desktop/e2e/login-keep.mjs
# 5) 치우기 — 띄운 서버 둘을 끈 뒤
docker rm -f smde-kc-e2e && rm -rf .dev/desktop-e2e
```

끝 줄이 `all 7 checks passed`면 통과다. 시작할 때 앞선 실행의 오프라인 세션을 지우고, 끝나면 띄운 앱 창과 임시 사용자 폴더를 지운다. 살아 있는 페이지는 만료 60초 전에 스스로 갱신하므로, "돌아와서 갱신"(3)은 페이지를 떠나 토큰 수명을 넘긴 뒤에 본다.
