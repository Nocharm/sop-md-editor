// 고칠 수 없는 화면의 비스듬한 큰 글자 — 단추를 눌러 보기 전에 읽기 전용인 것이 보이게(BPM의 읽기 전용 캔버스와 같은 꼴). 글자는 화면 언어와 상관없이 영어다(상태 칩과 같게).
// 부르는 쪽 칸이 relative여야 한다. 글 위에 얹히지만 누름 · 고르기 · 읽어 주기에는 없는 것이다.
import type { RevisionState } from "@/lib/api-documents";

const MARKS: Record<RevisionState, { text: string; className: string }> = {
  draft: { text: "Read only", className: "text-ink opacity-[0.06]" }, // 남이 쓰는 초안
  frozen: { text: "Confirmed", className: "text-status-frozen-ink opacity-[0.09]" },
  published: { text: "Published", className: "text-status-published-ink opacity-[0.1]" },
};

export function StateMark({ state }: { state: RevisionState }) {
  const { text, className } = MARKS[state];
  return (
    <div aria-hidden="true" data-testid="state-mark" data-state={state} className="@container pointer-events-none absolute inset-0 z-10 flex items-center justify-center overflow-hidden">
      <span className={`-rotate-[18deg] select-none text-[clamp(3rem,13cqw,9rem)] leading-none font-semibold tracking-wide whitespace-nowrap ${className}`}>{text}</span>
    </div>
  );
}
