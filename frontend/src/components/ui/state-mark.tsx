// 고칠 수 없는 화면의 비스듬한 큰 글자 — 단추를 눌러 보기 전에 읽기 전용인 것이 보이게(BPM의 읽기 전용 캔버스와 같은 꼴). 글자는 화면 언어와 상관없이 영어다(상태 칩과 같게).
// 확정 · 발행된 글은 왼쪽 여백에 막대도 선다(칸의 이름 글을 덮지 않게 10px 밖) — 방금 바뀌었으면(isNew) 막대가 내려오고 글자가 뒤따른다(설계 §15 S37).
// 부르는 쪽 칸이 relative여야 한다. 글 위에 얹히지만 누름 · 고르기 · 읽어 주기에는 없는 것이다.
import type { RevisionState } from "@/lib/api-documents";

const MARKS: Record<RevisionState, { text: string; className: string; bar: string | null }> = {
  draft: { text: "Read only", className: "text-ink opacity-[0.06]", bar: null }, // 남이 쓰는 초안
  frozen: { text: "Confirmed", className: "text-status-frozen-ink opacity-[0.09]", bar: "bg-status-frozen-ink" },
  published: { text: "Published", className: "text-status-published-ink opacity-[0.1]", bar: "bg-status-published-ink" },
};

interface StateMarkProps {
  state: RevisionState;
  isNew?: boolean;
}

export function StateMark({ state, isNew = false }: StateMarkProps) {
  const { text, className, bar } = MARKS[state];
  return (
    <div aria-hidden="true" data-testid="state-mark" data-state={state} className={`${isNew ? "state-enter " : ""}@container pointer-events-none absolute inset-y-0 right-0 -left-2.5 z-10 flex items-center justify-center overflow-hidden`}>
      {bar ? <span className={`state-bar absolute inset-y-0 left-0 w-[3px] ${bar}`} /> : null}
      <span className={`state-word -rotate-[18deg] select-none text-[clamp(3rem,13cqw,9rem)] leading-none font-semibold tracking-wide whitespace-nowrap ${className}`}>{text}</span>
    </div>
  );
}
