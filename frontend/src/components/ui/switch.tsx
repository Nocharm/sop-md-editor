// 켬 · 끔 — 하나를 그 자리에서 바꾸는 단추. 뜻은 label(보이지 않는 이름)이나 곁의 글이 말한다.
interface SwitchProps {
  label: string;
  isOn: boolean;
  onChange: (isOn: boolean) => void;
  testId: string;
}

export function Switch({ label, isOn, onChange, testId }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={isOn}
      aria-label={label}
      data-testid={testId}
      onClick={() => onChange(!isOn)}
      className="inline-flex h-5 w-9 shrink-0 items-center rounded-full bg-line-2 px-0.5 transition-colors after:size-4 after:rounded-full after:bg-surface after:shadow-sm after:transition-transform after:content-[''] aria-checked:bg-primary aria-checked:after:translate-x-4"
    />
  );
}
