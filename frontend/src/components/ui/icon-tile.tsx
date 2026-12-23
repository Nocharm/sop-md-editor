// 네모 바탕의 아이콘 — 카드 · 줄 앞에서 무엇에 관한 것인지 먼저 보이게(설계 S33). 색은 Tag와 같은 뜻으로만 쓴다. 뜻은 곁의 글이 말한다.
import { Icon, type IconName } from "./icons";

export type TileTone = "plain" | "accent" | "ok" | "warn" | "bad";

const TONE_CLASS: Record<TileTone, string> = {
  plain: "border border-line bg-sunken text-ink-2",
  accent: "bg-accent-soft text-accent-soft-ink",
  ok: "bg-status-published-bg text-status-published-ink",
  warn: "bg-status-draft-bg text-status-draft-ink",
  bad: "bg-danger-bg text-danger",
};
const SIZE_CLASS = { md: "size-8", sm: "size-6.5" } as const;

export function IconTile({ name, tone = "plain", size = "md" }: { name: IconName; tone?: TileTone; size?: keyof typeof SIZE_CLASS }) {
  return (
    <span aria-hidden="true" className={`inline-flex shrink-0 items-center justify-center rounded-md ${SIZE_CLASS[size]} ${TONE_CLASS[tone]}`}>
      <Icon name={name} className={size === "md" ? "size-4" : "size-3.5"} />
    </span>
  );
}
