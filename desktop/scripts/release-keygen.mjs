// Makes the key pair that signs update installers — of the one type the app takes (dist/updater.js UPDATE_KEY_TYPE, ML-DSA-87 — run the build first): the private key file (0600) goes to a folder outside this repository, the public key PEM is printed for SMDE_UPDATE_PUBLIC_KEY.
import { generateKeyPairSync } from "node:crypto";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const REPOSITORY_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
export const PRIVATE_KEY_NAME = "smde-update-private.pem";
export const PUBLIC_KEY_NAME = "smde-update-public.pem";

/** @param {string} folder */
function isInsideRepository(folder) {
  const path = relative(REPOSITORY_ROOT, resolve(folder));
  // relative() gives an absolute path when the folder is on another drive — also outside
  return path === "" || !(path === ".." || path.startsWith(`..${sep}`) || isAbsolute(path));
}

/**
 * @param {string} outFolder
 * @returns {{ privateKeyFile: string, publicKeyFile: string, publicKeyPem: string }}
 */
export function createReleaseKeys(outFolder) {
  if (isInsideRepository(outFolder)) throw new Error("--out is inside this repository — keep the private key outside it");
  const privateKeyFile = join(outFolder, PRIVATE_KEY_NAME);
  const publicKeyFile = join(outFolder, PUBLIC_KEY_NAME);
  if (existsSync(privateKeyFile)) throw new Error("a private key is already there — keep it, it must not be replaced");
  const { privateKey, publicKey } = generateKeyPairSync(require("../dist/updater.js").UPDATE_KEY_TYPE);
  const publicKeyPem = publicKey.export({ type: "spki", format: "pem" }).toString();
  mkdirSync(outFolder, { recursive: true, mode: 0o700 });
  writeFileSync(privateKeyFile, privateKey.export({ type: "pkcs8", format: "pem" }), { mode: 0o600, flag: "wx" });
  writeFileSync(publicKeyFile, publicKeyPem);
  return { privateKeyFile, publicKeyFile, publicKeyPem };
}

function main() {
  const out = process.argv[process.argv.indexOf("--out") + 1];
  if (!process.argv.includes("--out") || out === undefined) {
    console.error("usage: node scripts/release-keygen.mjs --out <folder outside the repository>");
    process.exitCode = 1;
    return;
  }
  try {
    const keys = createReleaseKeys(out);
    console.log(`private key: ${keys.privateKeyFile}  (keep it safe, never commit it)`);
    console.log(`public key:  ${keys.publicKeyFile}  (give it to the build as SMDE_UPDATE_PUBLIC_KEY)\n`);
    console.log(keys.publicKeyPem);
  } catch (error) {
    console.error(error instanceof Error ? error.message : "key pair not made");
    process.exitCode = 1;
  }
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) main();
