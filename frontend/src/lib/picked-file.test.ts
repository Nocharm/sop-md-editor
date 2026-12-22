// 고른 파일 — 고르는 순간 읽기를 시작하고, 올릴 File은 그때 읽은 바이트로 만든다(회사 PC의 문서 보안은 늦게 읽으면 거절한다).
import { describe, expect, it, vi } from "vitest";

import { buildUploadFile, pickFile, PickedFileReadError } from "./picked-file";

describe("pickFile", () => {
  it("starts reading at once and uploads the bytes it read then, not a later read", async () => {
    const file = new File(["first read"], "a.docx", { type: "application/x" });
    const read = vi.spyOn(file, "arrayBuffer");
    const picked = pickFile(file);
    expect(read).toHaveBeenCalledOnce();
    read.mockRejectedValue(new Error("the protection closed the file")); // 나중에 읽었다면 이렇게 거절당했을 것
    const upload = await buildUploadFile(picked);
    expect(await upload.text()).toBe("first read");
    expect(upload.name).toBe("a.docx");
    expect(read).toHaveBeenCalledOnce();
  });

  it("turns a read that failed into an error without the file name or content", async () => {
    const file = new File(["x"], "secret-name.docx");
    vi.spyOn(file, "arrayBuffer").mockRejectedValue(new Error("secret-name.docx is locked"));
    const picked = pickFile(file);
    const error = await buildUploadFile(picked).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(PickedFileReadError);
    expect(String((error as Error).message)).not.toContain("secret-name");
  });
});
