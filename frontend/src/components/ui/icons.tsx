// 가는 선 아이콘 — 라이브러리 대신 16×16 인라인 SVG 한 벌(설계 6.7). 늘 aria-hidden — 뜻은 곁의 글이나 단추의 aria-label이 말한다. 고르는 칸의 항목처럼 요소를 넣을 수 없는 곳은 buildIconUrl(CSS 가면).
export type IconName =
  | "document"
  | "admin" // 방패 — 관리 · 관리자
  | "person"
  | "more"
  | "chevron-down"
  | "chevron-up"
  | "checks"
  | "plus"
  | "minus"
  | "close"
  | "arrow-right"
  | "chevron-right"
  | "check"
  | "search"
  | "filter"
  | "building"
  | "download"
  | "upload"
  | "refresh"
  | "edit"
  | "trash"
  | "undo"
  | "redo"
  | "link"
  | "external"
  | "lock"
  | "clock"
  | "calendar"
  | "mail"
  | "people"
  | "database"
  | "translate" // 자동 번역 · 제안된 번역
  | "compare"
  | "chart"
  | "word"
  | "pdf"
  | "template"
  | "grip"
  | "warning"
  | "hint" // 안내 글
  | "eye" // 미리보기 · 다시 볼 곳
  | "chat" // 의견
  | "heading" // 넣기 — 제목 · 번호 목록 · 글머리 목록 · Why · 표 · 그림 · 아이콘 · 흐름도
  | "list-numbered"
  | "list-bullet"
  | "why"
  | "note"
  | "table"
  | "image"
  | "symbol"
  | "flowchart"
  | "help" // 매뉴얼
  | "settings" // 설정 화면(S30) — 톱니 · 화면 언어 · 포인트 색 · 글자 크기 · 줄 번호 · 로그아웃
  | "globe"
  | "drop"
  | "text-size"
  | "line-numbers"
  | "sign-out"
  | "flow-process" // 흐름도 상자 셋 — 그림의 모양 그대로
  | "flow-decision"
  | "flow-terminal";

const PATHS: Record<IconName, string> = {
  document: "M4 1.75h5.5L12.25 4.5v9.75H4zM9.25 1.75V4.75h3M6 8h4.25M6 10.5h4.25",
  admin: "M8 1.75l5.25 1.9v3.9c0 3.2-2.1 5.6-5.25 6.7-3.15-1.1-5.25-3.5-5.25-6.7v-3.9zM5.6 8l1.7 1.7 3.1-3.3",
  person: "M8 7.25a2.75 2.75 0 1 0 0-5.5 2.75 2.75 0 0 0 0 5.5zM2.75 14.25c.6-2.6 2.75-4 5.25-4s4.65 1.4 5.25 4",
  more: "M3.5 8h.01M8 8h.01M12.5 8h.01",
  "chevron-down": "M4 6.25l4 4 4-4",
  "chevron-up": "M4 9.75l4-4 4 4",
  checks: "M2.75 8.25l2.5 2.5 5-5.5M9.5 10.75h3.75M11 13h2.25",
  plus: "M8 3.25v9.5M3.25 8h9.5",
  minus: "M3.25 8h9.5",
  close: "M4.25 4.25l7.5 7.5M11.75 4.25l-7.5 7.5",
  "arrow-right": "M2.75 8h10M9.25 4.5L12.75 8l-3.5 3.5",
  "chevron-right": "M6.25 4l4 4-4 4",
  check: "M3 8.5l3.25 3.25L13 5",
  search: "M7.25 12a4.75 4.75 0 1 0 0-9.5 4.75 4.75 0 0 0 0 9.5zM10.75 10.75L13.5 13.5",
  filter: "M2.5 4h11M4.75 8h6.5M6.75 12h2.5",
  building: "M3.5 14V2.75h6V14M9.5 6.25h3V14M2 14h12M5.5 5.25h2M5.5 8h2M5.5 10.75h2",
  download: "M8 2.5v8M4.75 7.5L8 10.75l3.25-3.25M3 13.5h10",
  upload: "M8 11V3M4.75 6L8 2.75 11.25 6M3 13.5h10",
  refresh: "M13 8a5 5 0 1 1-1.5-3.55M13 2.5v2.75h-2.75",
  edit: "M10.5 2.75l2.75 2.75L6 12.75l-3.5.75.75-3.5z",
  trash: "M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.5 9h6l.5-9",
  undo: "M5.5 3L2.5 6l3 3M2.5 6h7a4 4 0 0 1 0 8H7",
  redo: "M10.5 3l3 3-3 3M13.5 6h-7a4 4 0 0 0 0 8H9",
  link: "M6.5 9.5l3-3M7 4.5l1.25-1.25a2.8 2.8 0 0 1 4 4L11 8.5M9 11.5l-1.25 1.25a2.8 2.8 0 0 1-4-4L5 7.5",
  external: "M9.25 2.75h4v4M13 3L7.5 8.5M11.25 9.25v4h-8.5v-8.5h4",
  lock: "M4 7.25h8v6.25H4zM5.5 7.25V5a2.5 2.5 0 0 1 5 0v2.25",
  clock: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM8 4.5V8l2.5 1.5",
  calendar: "M2.5 3.5h11v10h-11zM2.5 6.5h11M5.5 2v2.75M10.5 2v2.75",
  mail: "M2 4h12v8.5H2zM2.25 4.25L8 8.75l5.75-4.5",
  people: "M6 7.5a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5zM1.75 13c.4-2.2 2.1-3.5 4.25-3.5s3.85 1.3 4.25 3.5M10.5 3.25a2.25 2.25 0 0 1 0 4M11.5 9.75c1.5.4 2.5 1.6 2.75 3.25",
  database: "M8 6c2.9 0 5-.9 5-2s-2.1-2-5-2-5 .9-5 2 2.1 2 5 2zM3 4v8c0 1.1 2.1 2 5 2s5-.9 5-2V4M3 8c0 1.1 2.1 2 5 2s5-.9 5-2",
  translate: "M2 3.75h6.5M5.25 2.25v1.5M7 3.75c-.6 2.6-2.3 4.4-4.75 5.4M3.6 5.9c.8 1.5 2 2.5 3.6 3.1M8.25 13.75l2.75-7 2.75 7M9.2 11.5h3.6",
  compare: "M2 3.25h5v9.5H2zM9 3.25h5v9.5H9z",
  chart: "M2.25 13.75h11.5M4.25 10.75V8.5M8 10.75v-8M11.75 10.75V5.75",
  word: "M4 1.75h5.5L12.25 4.5v9.75H4zM5.75 7.5l1 4 1.25-3 1.25 3 1-4",
  pdf: "M4 1.75h5.5L12.25 4.5v9.75H4zM9.25 1.75V4.75h3M6 11.5v-4h1.1a1.2 1.2 0 0 1 0 2.4H6",
  template: "M2.5 2.75h11v2.5h-11zM2.5 7.75h4.5v5.5H2.5zM9.5 7.75h4v5.5h-4z",
  grip: "M6 4h.01M10 4h.01M6 8h.01M10 8h.01M6 12h.01M10 12h.01",
  warning: "M8 2.25l6.25 11.25H1.75zM8 6.5v3.25M8 11.75h.01",
  eye: "M1.5 8S4 3.75 8 3.75 14.5 8 14.5 8 12 12.25 8 12.25 1.5 8 1.5 8zM8 9.9a1.9 1.9 0 1 0 0-3.8 1.9 1.9 0 0 0 0 3.8z",
  chat: "M2.25 3h11.5v8H7.5L4.75 13.5V11h-2.5z",
  hint: "M5.75 11h4.5M6.25 13.5h3.5M5.9 11c0-1.5-1.9-2.2-1.9-4.75a4 4 0 0 1 8 0C12 8.8 10.1 9.5 10.1 11",
  heading: "M4 3v10M12 3v10M4 8h8",
  "list-numbered": "M6 4h8M6 8h8M6 12h8M2.5 3v2M2 8h1.25L2 10h1.25",
  "list-bullet": "M6 4h8M6 8h8M6 12h8M2.75 4h.01M2.75 8h.01M2.75 12h.01",
  why: "M8 11.5v.01M6 6a2 2 0 1 1 2.75 1.85c-.5.2-.75.6-.75 1.15v.5M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13z",
  note: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM8 7.5v3.75M8 5v.01",
  table: "M2 3.5h12v9H2zM2 6.5h12M6 6.5v6M10 6.5v6",
  image: "M2 3h12v10H2zM2.25 11l3.5-3.5 2.75 2.75 1.75-1.75 3.5 3.25M10.5 6h.01",
  symbol: "M8 1.75l5.5 3v6.5l-5.5 3-5.5-3v-6.5zM8 8l5.5-3.25M8 8v6.25M8 8L2.5 4.75",
  flowchart: "M5.5 2h5v3h-5zM5.5 11h5v3h-5zM8 5v6",
  help: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM6 6.25a2 2 0 1 1 2.75 1.85c-.5.2-.75.6-.75 1.15v.25M8 11.5v.01",
  settings:
    "M6.52 3.17L6.8 1.51L9.2 1.51L9.48 3.17L10.37 3.54L11.74 2.56L13.44 4.26L12.46 5.63L12.83 6.52L14.49 6.8L14.49 9.2L12.83 9.48L12.46 10.37L13.44 11.74L11.74 13.44L10.37 12.46L9.48 12.83L9.2 14.49L6.8 14.49L6.52 12.83L5.63 12.46L4.26 13.44L2.56 11.74L3.54 10.37L3.17 9.48L1.51 9.2L1.51 6.8L3.17 6.52L3.54 5.63L2.56 4.26L4.26 2.56L5.63 3.54zM8 10.1a2.1 2.1 0 1 0 0-4.2 2.1 2.1 0 0 0 0 4.2z",
  globe: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM1.75 8h12.5M8 1.5c-3.6 3.8-3.6 9.2 0 13M8 1.5c3.6 3.8 3.6 9.2 0 13",
  drop: "M8 1.9c2.6 3 4.25 5.1 4.25 7.4a4.25 4.25 0 0 1-8.5 0c0-2.3 1.65-4.4 4.25-7.4z",
  "text-size": "M1.75 12.5L5 4l3.25 8.5M2.9 9.75h4.2M9.75 12.5L12 6.75l2.25 5.75M10.5 10.6h3",
  "line-numbers": "M3 5.25L4.5 4v8M7.5 5.5c.2-1 .9-1.5 1.9-1.5 1.1 0 1.9.7 1.9 1.7 0 1.6-2.4 2.9-3.8 6.3h4.2",
  "sign-out": "M6.5 2.75h-4v10.5h4M10 5l3 3-3 3M13 8H6.25",
  "flow-process": "M2 4.25h12v7.5H2z",
  "flow-decision": "M8 2.5L14.5 8 8 13.5 1.5 8z",
  "flow-terminal": "M5.5 4.5h5a3.5 3.5 0 0 1 0 7h-5a3.5 3.5 0 0 1 0-7z",
};

const DOTTED: ReadonlySet<IconName> = new Set(["more", "grip"]); // 점만 있는 그림 — 선 굵기가 곧 점의 크기다

/** CSS 가면(mask)으로 쓸 주소 — 색은 쓰는 쪽의 바탕색이 정한다 */
export function buildIconUrl(name: IconName): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" stroke="black" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[name]}"/></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

interface IconProps {
  name: IconName;
  className?: string;
}

export function Icon({ name, className = "" }: IconProps) {
  const isDots = DOTTED.has(name);
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth={isDots ? 2.25 : 1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
