// 원문을 읽는 동안의 편집 화면 — 넣기 막대와 두 칸이 설 자리. 언어를 바꿀 때마다 지나가므로 칸의 테두리가 제자리에 남아야 화면이 깜빡이지 않는다.
"use client";

import { Placeholder, Waiting } from "@/components/ui/placeholder";

export function EditorWaiting() {
  return (
    <Waiting testId="editor-loading" className="flex min-h-[20rem] flex-1 flex-col gap-3">
      <div aria-hidden="true" className="h-[3.25rem] border-y border-line" />
      <div aria-hidden="true" className="mb-10 grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
        {["source", "side"].map((pane) => (
          <div key={pane} className="flex min-h-0 flex-col gap-2">
            <span className="h-7" />
            <div className="flex flex-1 flex-col gap-3 rounded-md border border-line bg-surface px-6 py-5">
              <Placeholder className="h-5 w-2/5" />
              <Placeholder className="h-4 w-4/5" />
              <Placeholder className="h-4 w-3/5" />
            </div>
          </div>
        ))}
      </div>
    </Waiting>
  );
}
