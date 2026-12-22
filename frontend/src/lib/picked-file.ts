// 사람이 고르거나 놓은 파일 — 고르는 그 순간 바이트 읽기를 시작해 그 바이트를 올린다.
// 왜: 회사 PC의 문서 보안(DRM)은 파일을 늦게 읽으면 거절한다(sop-archivist에서 겪음). 올리기 단추를 누를 때 처음 읽으면 이미 늦다.
export interface PickedFile {
  name: string;
  size: number;
  type: string;
  bytes: Promise<ArrayBuffer>; // 고른 순간 시작한 읽기 — 읽지 못하면 거절된다(PickedFileReadError)
}

export class PickedFileReadError extends Error {
  constructor() {
    super("the picked file could not be read");
    this.name = "PickedFileReadError";
  }
}

export function pickFile(file: File): PickedFile {
  const bytes = file.arrayBuffer().catch(() => Promise.reject(new PickedFileReadError())); // 파일 이름 · 내용은 오류에 싣지 않는다
  bytes.catch(() => undefined); // 올리기를 누르기 전에 거절돼도 처리 안 된 거절로 남지 않게 — 누르면 같은 약속이 다시 거절을 준다
  return { name: file.name, size: file.size, type: file.type, bytes };
}

/** 고를 때 읽은 바이트로 올릴 File을 만든다 */
export async function buildUploadFile(picked: PickedFile): Promise<File> {
  return new File([await picked.bytes], picked.name, { type: picked.type });
}
