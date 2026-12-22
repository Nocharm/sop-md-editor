// Write a file through a temporary file and a rename, so a crash or a full disk mid-write leaves the old file whole.
import { mkdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

let tempCounter = 0; // two writes in the same millisecond still get different temporary names

export function writeFileAtomic(file: string, data: string | Uint8Array, mode = 0o600): void {
  mkdirSync(dirname(file), { recursive: true });
  const temp = `${file}.${process.pid}.${tempCounter++}.tmp`;
  try {
    writeFileSync(temp, data, { mode, flush: true }); // flush before the rename — otherwise a power cut can leave a renamed but empty file
    renameSync(temp, file);
  } catch (error) {
    rmSync(temp, { force: true });
    throw error;
  }
}
