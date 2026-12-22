// Writes build/app-config.json (untracked) from the build environment; the installer copies it to resources/ (extraResources). Prints only what is set, never the values.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { buildAppConfig } from "./app-config.mjs";

const target = join(dirname(fileURLToPath(import.meta.url)), "..", "build", "app-config.json");

try {
  const config = buildAppConfig(process.env);
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, `${JSON.stringify(config, null, 2)}\n`);
  console.log("app-config.json written", { serverUrl: config.serverUrl !== null, updatePublicKey: config.updatePublicKey !== null, updateUrl: config.updateUrl !== null });
} catch (error) {
  console.error(error instanceof Error ? error.message : "app-config.json not written");
  process.exitCode = 1;
}
