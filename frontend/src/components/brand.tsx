// 앱의 로고 — 모서리를 접은 종이 안의 MD(`BrandMark`)와 이름 글자(`BrandName`). 이름은 화면 언어와 상관없이 하나다(설계 §15 S42).

/** 48칸 판의 도형. 브라우저 탭의 app/icon.svg(brand.test.tsx가 대조)와 윈도우 앱의 desktop/scripts/make-icons.mjs가 같은 도형을 따로 적는다 — 바꾸면 셋을 함께 */
export const BRAND_PATHS = {
  page: "M5.3 0H33L48 15v27.7a5.3 5.3 0 0 1-5.3 5.3H5.3A5.3 5.3 0 0 1 0 42.7V5.3A5.3 5.3 0 0 1 5.3 0z",
  fold: "M33 0 48 15H36.5A3.5 3.5 0 0 1 33 11.5z",
  letters: "M5.4 39V21H10L14.4 28.6 18.8 21H23.4V39H19.2V28L15.9 33.6H12.9L9.6 28V39zM26.4 21H32.8a9 9 0 0 1 0 18H26.4zM30.6 25V35H32.6a5 5 0 0 0 0-10z",
} as const;

interface BrandMarkProps {
  className: string; // 크기는 쓰는 곳이 정한다
  label?: string; // 곁에 이름이 없을 때만 — 없으면 낭독에서 뺀다
  testId?: string;
}

export function BrandMark({ className, label, testId }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 48 48" data-testid={testId} className={className} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <path className="fill-primary" d={BRAND_PATHS.page} />
      <path className="fill-brand-fold" d={BRAND_PATHS.fold} />
      <path className="fill-on-primary" fillRule="evenodd" d={BRAND_PATHS.letters} />
    </svg>
  );
}

export function BrandName({ className }: { className: string }) {
  return (
    <span className={`font-bold tracking-tight ${className}`}>
      Docu<span className="text-brand-md">MD</span>
    </span>
  );
}
