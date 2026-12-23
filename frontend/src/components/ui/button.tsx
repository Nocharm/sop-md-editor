// 단추 한 벌 — primary · secondary · ghost · accent(AI에게 시키는 일), 크기 md(화면 단추) · sm(카드 · 목록 안). data-testid는 호출부가 `surface-role`로 넘긴다. 같은 모양의 고리(Link)는 buttonClass를 쓴다.
import type { ComponentProps } from "react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "accent";
type ButtonSize = "md" | "sm";

const VARIANT_CLASS: Record<ButtonVariant, string> = {
  primary: "bg-primary text-on-primary hover:bg-primary-hover", // 주 단추는 검정 — 포인트 색이 아니다(설계 V2)
  secondary: "border border-line-2 bg-surface text-ink hover:bg-hover",
  ghost: "text-ink-2 hover:bg-hover",
  accent: "bg-accent text-on-accent hover:bg-accent-hover",
};
const SIZE_CLASS: Record<ButtonSize, string> = { md: "h-8.5 gap-1.5 px-3.5 text-sm", sm: "h-7 gap-1 px-2.5 text-xs" };

export function buttonClass(variant: ButtonVariant = "secondary", size: ButtonSize = "md"): string {
  return `inline-flex items-center justify-center rounded-md whitespace-nowrap disabled:opacity-50 ${SIZE_CLASS[size]} ${VARIANT_CLASS[variant]}`;
}

interface ButtonProps extends ComponentProps<"button"> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function Button({ variant = "secondary", size = "md", className = "", type = "button", ...rest }: ButtonProps) {
  return <button type={type} className={`${buttonClass(variant, size)} ${className}`} {...rest} />;
}
