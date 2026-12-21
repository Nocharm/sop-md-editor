// 가는 선 아이콘 — 막대 · 메뉴 · 알약에 쓰는 열 개 안팎이라 라이브러리 대신 인라인 SVG 하나(설계 6.7). 늘 aria-hidden — 뜻은 단추의 aria-label이 말한다.
export type IconName = "document" | "admin" | "person" | "more" | "chevron-down" | "chevron-up" | "checks" | "plus";

const PATHS: Record<IconName, string> = {
  document: "M4 1.75h5.5L12.25 4.5v9.75H4zM9.25 1.75V4.75h3M6 8h4.25M6 10.5h4.25",
  admin: "M2.5 4.5h7M12.5 4.5h1M2.5 11.5h1M6.5 11.5h7M11 3v3M5 10v3",
  person: "M8 7.25a2.75 2.75 0 1 0 0-5.5 2.75 2.75 0 0 0 0 5.5zM2.75 14.25c.6-2.6 2.75-4 5.25-4s4.65 1.4 5.25 4",
  more: "M3.5 8h.01M8 8h.01M12.5 8h.01",
  "chevron-down": "M4 6.25l4 4 4-4",
  "chevron-up": "M4 9.75l4-4 4 4",
  checks: "M2.75 8.25l2.5 2.5 5-5.5M9.5 10.75h3.75M11 13h2.25",
  plus: "M8 3.25v9.5M3.25 8h9.5",
};

interface IconProps {
  name: IconName;
  className?: string;
}

export function Icon({ name, className = "" }: IconProps) {
  const isDots = name === "more";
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
