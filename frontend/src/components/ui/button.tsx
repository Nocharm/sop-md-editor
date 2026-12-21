// 단추 한 벌 — primary · secondary · ghost. data-testid는 호출부가 `surface-role`로 넘긴다.
import type { ButtonHTMLAttributes } from "react";

type ButtonVariant = "primary" | "secondary" | "ghost";

const VARIANT_CLASS: Record<ButtonVariant, string> = {
  primary: "bg-primary text-on-primary hover:bg-primary-hover", // 주 단추는 검정 — 포인트 색이 아니다(설계 V2)
  secondary: "border border-line-2 bg-surface text-ink hover:bg-hover",
  ghost: "text-ink-2 hover:bg-hover",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
}

export function Button({ variant = "secondary", className = "", type = "button", ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex h-8 items-center justify-center rounded-md px-3 text-sm disabled:opacity-50 ${VARIANT_CLASS[variant]} ${className}`}
      {...rest}
    />
  );
}
