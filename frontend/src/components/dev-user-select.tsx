// 개발 사용자 고르기 — dev 모드(로그인이 없다)에서만. 왼쪽 막대의 "나" 메뉴와 설정의 내 정보가 같은 것을 쓴다.
"use client";

import { Select } from "@/components/ui/select";
import { LOCAL_USERS, readDevUser, writeDevUser } from "@/lib/dev-auth";
import { useT } from "@/lib/i18n";

function switchDevUser(loginId: string): void {
  const switchUser = () => writeDevUser(loginId);
  window.addEventListener("pagehide", switchUser, { once: true }); // 정말 떠날 때 바꾼다 — 쓰던 글이 있어 브라우저가 묻고 사람이 머물면, 이 화면은 앞사람의 것 그대로다
  window.addEventListener("pointerdown", () => window.removeEventListener("pagehide", switchUser), { once: true }); // 머물렀다 — 나중에 새로 고칠 때 바뀌지 않게
  window.location.reload(); // 사용자가 바뀌면 화면이 읽은 것 전부가 낡는다 — 다시 불러오는 것이 가장 단순하고 확실하다
}

export function DevUserSelect({ testId }: { testId: string }) {
  const t = useT();
  return (
    <label className="flex flex-col gap-1 text-xs text-ink-3">
      {t("rail.dev-user")}
      <Select icon="person" data-testid={testId} value={readDevUser()} onChange={switchDevUser} options={LOCAL_USERS.map((user) => ({ value: user.loginId, label: user.name, hint: user.loginId }))} />
    </label>
  );
}
