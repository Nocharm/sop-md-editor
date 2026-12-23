// 작은 세로 막대 — 큰 숫자 곁에서 날마다의 수를 보인다. 진한 것이 오늘이다. 축과 말풍선이 없어 값은 label이 말한다(낭독, 올리면 브라우저의 설명).
const MIN_HEIGHT = 12; // % — 하나뿐인 날도 0인 날(회색 밑줄)과 갈리게
const WIDE_DAYS = 7; // 이보다 많으면 막대를 가늘게 — 카드의 좁은 폭에 큰 수와 함께 선다

interface MiniBarsProps {
  values: readonly number[]; // 오래된 날부터, 마지막이 오늘
  label: string;
}

export function MiniBars({ values, label }: MiniBarsProps) {
  const max = Math.max(1, ...values);
  const width = values.length > WIDE_DAYS ? "w-1.5" : "w-2";
  return (
    <span role="img" aria-label={label} title={label} className="flex h-7 shrink-0 items-end gap-[3px]">
      {values.map((value, index) => (
        <span
          key={index}
          data-value={value}
          className={`${width} rounded-t-[2px] ${value === 0 ? "h-[3px] bg-line-2" : index === values.length - 1 ? "bg-accent" : "bg-accent/50"}`}
          style={value === 0 ? undefined : { height: `${Math.max((value / max) * 100, MIN_HEIGHT)}%` }}
        />
      ))}
    </span>
  );
}
