// 조건이 맞으면 한 번 이동하는 공용 훅 — effect는 여기에만 둔다(인증 게이트가 쓴다).
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** to가 null이 아니면 그 경로로 바꿔 이동한다(뒤로 가기에 남기지 않는다) */
export function useRedirect(to: string | null): void {
  const router = useRouter();
  useEffect(() => {
    if (to !== null) router.replace(to);
  }, [to, router]);
}
