// 고르는 칸 — 진짜 <select>를 앱의 모양으로 그린다(app/controls.css `appearance: base-select` — Chrome · Edge 135부터, 앱의 Electron도). 키보드 · 첫 글자 찾기 · 화면 낭독은 브라우저의 것 그대로다.
// 그것을 모르는 브라우저에서는 닫힌 칸만 같은 모양이고 목록은 운영체제의 것이다. 항목에는 글만 둘 수 있어(요소를 넣으면 옛 파서가 버린다) 아이콘과 설명은 CSS가 그린다.
import type { ComponentProps, CSSProperties } from "react";

import { buildIconUrl, Icon, type IconName } from "./icons";

export interface SelectOption {
  value: string;
  label: string;
  hint?: string; // 이름 옆의 흐린 설명 — 닫힌 칸에는 보이지 않는다
  icon?: IconName;
  isDisabled?: boolean; // 닫힌 칸에 보일 이름뿐인 첫 항목 — 펼친 목록에는 없다
}

interface SelectProps extends Omit<ComponentProps<"select">, "onChange" | "size" | "value" | "children"> {
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  icon?: IconName; // 닫힌 칸 앞의 아이콘 — 무엇을 고르는 칸인지
  size?: "md" | "sm";
  look?: "box" | "ghost"; // ghost는 테두리 없이 — 도구 줄처럼 단추 사이에 설 때
}

export function Select({ value, options, onChange, icon, size = "md", look = "box", className = "", ...rest }: SelectProps) {
  return (
    <span className={`relative inline-flex min-w-0 ${className}`}>
      {icon ? <Icon name={icon} className="pointer-events-none absolute top-1/2 left-2.5 z-10 -translate-y-1/2 text-ink-3" /> : null}
      <select {...rest} value={value} data-size={size} data-look={look} data-icon={icon ? "true" : undefined} onChange={(event) => onChange(event.target.value)} className="ui-select w-full">
        {options.map((option) => (
          <option
            key={option.value}
            value={option.value}
            disabled={option.isDisabled}
            data-placeholder={option.isDisabled ? "true" : undefined}
            data-hint={option.hint}
            data-icon={option.icon ? "true" : undefined}
            style={option.icon ? ({ "--option-icon": buildIconUrl(option.icon) } as CSSProperties) : undefined}
          >
            {option.label}
          </option>
        ))}
      </select>
    </span>
  );
}
