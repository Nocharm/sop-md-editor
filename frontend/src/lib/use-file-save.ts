// 받은 파일을 브라우저 내려받기로 넘긴다 — 인증 헤더가 필요한 파일(PDF)은 apiFetchBlob으로 받은 뒤 이것으로 저장한다.
// 출처: sop-archivist frontend/src/lib/save-file.ts (2026-12-21 복사 후 수정 — 타이머가 공용 훅에만 있도록 훅으로, 떠날 때 남은 주소를 놓는다)
import { useEffect, useState } from "react";

const FILE_URL_KEEP_MS = 1000; // 클릭 뒤 object URL을 놓기까지 — 바로 놓으면 일부 브라우저가 받기 전에 주소를 잃는다

export function useFileSave(): (blob: Blob, fileName: string) => void {
  const [pending] = useState(() => new Map<string, ReturnType<typeof setTimeout>>()); // object URL → 놓을 타이머

  useEffect(() => {
    return () => {
      for (const [url, timer] of pending) {
        clearTimeout(timer);
        URL.revokeObjectURL(url);
      }
      pending.clear();
    };
  }, [pending]);

  return (blob, fileName) => {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    document.body.append(link);
    link.click();
    link.remove();
    pending.set(
      url,
      setTimeout(() => {
        pending.delete(url);
        URL.revokeObjectURL(url);
      }, FILE_URL_KEEP_MS),
    );
  };
}
