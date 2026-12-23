// 두 글의 다른 낱말 — 지움은 줄을 긋고 더함은 밑줄. 의견의 수정 제안과 점검 보고서의 AI 수정안이 같이 쓴다.
import type { DiffOp, DiffPiece } from "@/lib/review-model";

const DIFF_CLASS: Record<Exclude<DiffOp, "same">, string> = {
  // 옅은 바탕 + 낱말 사이 간격 — 바탕이 없으면 "방법을절차를"처럼 지움과 더함이 한 낱말로 붙어 읽힌다
  del: "mx-0.5 rounded-sm bg-diff-del-bg px-0.5 text-danger line-through",
  ins: "mx-0.5 rounded-sm bg-diff-ins-bg px-0.5 text-status-published-ink underline", // 비교 화면과 같은 더함 색 — 포인트 색은 사람마다 바뀌어 지움과 헷갈린다
};

interface DiffTextProps {
  pieces: readonly DiffPiece[];
}

export function DiffText({ pieces }: DiffTextProps) {
  return pieces.map((piece, index) => {
    if (piece.op === "same") return <span key={index}>{piece.text}</span>;
    const Tag = piece.op === "del" ? "del" : "ins";
    return (
      <Tag key={index} className={DIFF_CLASS[piece.op]}>
        {piece.text}
      </Tag>
    );
  });
}
