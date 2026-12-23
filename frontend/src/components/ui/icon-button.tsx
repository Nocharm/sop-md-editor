// 아이콘만 있는 단추와 고리 — 이름은 aria-label로, 눈에는 올렸을 때 뜨는 이름표(controls.css [data-tip])로. 글이 있는 단추는 Button이다.
import Link from "next/link";
import type { ComponentProps } from "react";

import { Icon, type IconName } from "./icons";

type TipSide = "above" | "below" | "left" | "right";
type IconButtonSize = "md" | "sm" | "xs";

const SIZE_CLASS: Record<IconButtonSize, string> = { md: "size-8.5", sm: "size-7", xs: "size-6" };

export function iconButtonClass(size: IconButtonSize = "sm"): string {
  return `inline-flex shrink-0 items-center justify-center rounded-md text-ink-2 hover:bg-hover hover:text-ink disabled:opacity-40 aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink ${SIZE_CLASS[size]}`;
}

interface IconButtonLook {
  icon: IconName;
  label: string;
  size?: IconButtonSize;
  tipSide?: TipSide; // 스크롤 칸의 가장자리면 잘리지 않는 쪽으로
}

export function IconButton({ icon, label, size = "sm", tipSide = "above", className = "", type = "button", ...rest }: IconButtonLook & Omit<ComponentProps<"button">, "aria-label" | "children">) {
  return (
    <button type={type} aria-label={label} data-tip={label} data-tip-side={tipSide} className={`${iconButtonClass(size)} ${className}`} {...rest}>
      <Icon name={icon} />
    </button>
  );
}

export function IconLink({ icon, label, size = "sm", tipSide = "above", className = "", ...rest }: IconButtonLook & Omit<ComponentProps<typeof Link>, "aria-label" | "children">) {
  return (
    <Link aria-label={label} data-tip={label} data-tip-side={tipSide} className={`${iconButtonClass(size)} ${className}`} {...rest}>
      <Icon name={icon} />
    </Link>
  );
}
