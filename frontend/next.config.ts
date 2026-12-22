// Next 설정 — standalone 산출물 · 버전 인라인 · 로컬 /api 프록시.
// 출처: sop-archivist frontend/next.config.ts (2026-12-21 복사 후 수정 — 포트 8787)
import type { NextConfig } from "next";

import { version } from "./package.json";

const nextConfig: NextConfig = {
  // Docker 멀티스테이지 빌드에서 node_modules 없이 실행 가능한 산출물을 만든다
  output: "standalone",
  // 상단 바 서비스 버전 — package.json "version"을 빌드 때 번들에 인라인한다
  env: { APP_VERSION: version },
  // 홈 디렉터리에 package.json이 있는 PC에서 Next가 작업 공간 루트를 홈으로 오인해 홈 전체를 감시하므로 고정한다
  turbopack: { root: import.meta.dirname },
  // 개발 표시(왼쪽 아래 N 단추)는 왼쪽 막대의 "나" 단추를 덮고 누름을 가로챈다 — 끈다. 컴파일 · 런타임 오류는 그대로 뜬다(개발 때만 걸리는 설정)
  devIndicators: false,
  // 아래 로컬 프록시가 답을 기다리는 끝(ms) — AI 초안은 묶음 하나에 4분까지 걸리는데 없으면 30초에 끊긴다. nginx `/api/ai/`의 270초와 같게.
  // 공식 문서에는 없다 — 이름과 단위는 16.4.5의 형(server/config-shared.d.ts)과 server/lib/router-utils/proxy-request.js(기본 30000 = 30초)에서. Next를 올리면 거기서 다시 본다
  // proxyClientMaxBodySize는 그 프록시가 넘기는 본문의 끝 — 기본 10MB면 그보다 큰 Word(25 MB까지)와 10 MiB 그림이 앞부분만 가고 backend가 나머지를 기다리며 멈춘다. nginx `/api/imports`의 26m보다 조금 크게
  experimental: { proxyTimeout: 270_000, proxyClientMaxBodySize: "28mb" },
  // 로컬 네이티브 개발(Docker/nginx 없음)에서 /api를 backend로 프록시. 서버에서는 nginx가 직접 라우팅해 여기에 닿지 않는다
  async rewrites() {
    const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8787";
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
