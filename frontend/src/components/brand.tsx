// 앱의 로고 — 왼쪽 막대와 탭의 M(`BrandMark`: 펼친 책과 만년필)과 로그인 화면의 이름(`BrandWord`: 같은 M + 문서 모양의 D). 글꼴이 아니라 도형이다(설계 §15 S42).

/** 48칸 판의 도형. 브라우저 탭의 app/icon.svg가 같은 도형을 적고(brand.test.tsx가 대조), 윈도우 앱의 아이콘은 그 파일을 읽어 만든다(desktop/scripts/make-icons.mjs) */
export const BRAND_PATHS = {
  board: "M10.5 0H37.5C43.3 0 48 4.7 48 10.5V37.5C48 43.3 43.3 48 37.5 48H10.5C4.7 48 0 43.3 0 37.5V10.5C0 4.7 4.7 0 10.5 0z",
  book: "M7.1 8.16C13.44 8.16 19.78 10.62 22.59 15.55V33.15C20.48 28.93 16.96 26.46 12.74 25.76V38.78H7.1zM24 15.55C26.11 11.68 29.28 9.57 33.15 8.69V25.76C29.28 26.46 26.11 28.93 24 33.15z",
  pen: "M34.56 9.57C34.56 7.81 35.97 6.4 37.73 6.4C39.49 6.4 40.9 7.81 40.9 9.57V25.41H34.56zM34.56 26.82H40.9V30.34C40.9 34.21 38.78 37.73 37.73 42.3C36.67 37.73 34.56 34.21 34.56 30.34zM37.41 40.19V32.34C36.99 32.17 36.74 31.81 36.74 31.39C36.74 30.83 37.16 30.41 37.73 30.41C38.29 30.41 38.71 30.83 38.71 31.39C38.71 31.81 38.47 32.17 38.04 32.34V40.19z",
} as const;

// 이름의 도형 — 기준선 100, 소문자 윗선 38, 대문자 윗선 12, 획 15. x는 글자의 왼쪽 끝
const WORD_BOOK = "M0 13C18 13 36 20 44 34V84C38 72 28 65 16 63V100H0zM48 34C54 23 63 17 74 14.5V63C63 65 54 72 48 84z";
const WORD_PEN = "M78 17C78 12 82 8 87 8C92 8 96 12 96 17V62H78zM78 66H96V76C96 87 90 97 87 110C84 97 78 87 78 76zM86.1 104V81.7C84.9 81.2 84.2 80.2 84.2 79C84.2 77.4 85.4 76.2 87 76.2C88.6 76.2 89.8 77.4 89.8 79C89.8 80.2 89.1 81.2 87.9 81.7V104z";
const RING = "M0 69a32 32 0 1 0 64 0a32 32 0 1 0-64 0zM15 69a17 17 0 1 1 34 0a17 17 0 1 1-34 0z";
const WORD_LETTERS = [
  { x: 107, d: `${RING}M49 38V100H64V38z` }, // a
  { x: 185, d: "M0 38V100H15V72C15 59 23 53 37 53V38C27 38 19.5 40.5 15 45V38z" }, // r
  { x: 230, d: "M0 12V100H15V12zM14 62V82L56 38H37zM21.5 73.5 40 100H58L32 62.5z" }, // k
  { x: 295, d: "M0 12H45V27H15V85H32A29 29 0 0 0 61 56V44H76V56A44 44 0 0 1 32 100H0zM23 44H42V51H23zM23 56H53V63H23zM23 68H45V75H23z" }, // D — 접은 모서리는 WORD_FOLD
  { x: 379, d: RING }, // o
  { x: 446, d: "M0 38H16L28.5 78 39 38H53L63.5 78 76 38H92L71 100H57L46 62 35 100H21z" }, // w
  { x: 547, d: "M0 38V100H15V68A15 15 0 0 1 45 68V100H60V68A30 30 0 0 0 15 42V38z" }, // n
];
const WORD_FOLD = "M343 12 371 40H343z";

interface BrandMarkProps {
  className: string; // 크기는 쓰는 곳이 정한다
  label?: string; // 곁에 이름이 없을 때만 — 없으면 낭독에서 뺀다
  testId?: string;
}

export function BrandMark({ className, label, testId }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 48 48" data-testid={testId} className={className} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <path className="fill-primary" d={BRAND_PATHS.board} />
      <path className="fill-on-primary" d={BRAND_PATHS.book} />
      <path className="fill-brand-pen-on-dark" fillRule="evenodd" d={BRAND_PATHS.pen} />
    </svg>
  );
}

interface BrandWordProps {
  className: string; // 높이만 준다 — 너비는 따라온다
  label: string; // 그림이라 이름을 낭독할 글이 따로 있어야 한다
  testId?: string;
}

export function BrandWord({ className, label, testId }: BrandWordProps) {
  return (
    <svg viewBox="0 8 607 102" data-testid={testId} className={className} role="img" aria-label={label}>
      <path className="fill-primary" d={WORD_BOOK} />
      {WORD_LETTERS.map(({ x, d }) => (
        <path key={x} className="fill-primary" transform={`translate(${x} 0)`} d={d} />
      ))}
      <path className="fill-brand-pen" fillRule="evenodd" d={WORD_PEN} />
      <path className="fill-brand-pen" d={WORD_FOLD} />
    </svg>
  );
}
