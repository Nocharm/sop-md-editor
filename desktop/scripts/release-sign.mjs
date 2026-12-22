// Signs an update installer with the private key: writes <installer>.sig (base64 Ed25519 over the whole file) and checks it against the matching public key before finishing.
import { createPrivateKey, createPublicKey, sign } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);

/**
 * @param {string} privateKeyFile
 * @param {string} installerFile
 * @returns {string} the signature file written
 */
export function signInstaller(privateKeyFile, installerFile) {
  let privateKey;
  try {
    privateKey = createPrivateKey(readFileSync(privateKeyFile, "utf8"));
  } catch {
    throw new Error("the key file is not a PEM private key");
  }
  if (privateKey.asymmetricKeyType !== "ed25519") throw new Error("the key must be an Ed25519 private key");
  const data = readFileSync(installerFile);
  const signature = sign(null, data, privateKey).toString("base64");
  // The same check the app runs (dist/updater.js — run the build first): a signature the app would refuse is not shipped
  const { verifyInstallerSignature } = require("../dist/updater.js");
  const publicKeyPem = createPublicKey(privateKey).export({ type: "spki", format: "pem" }).toString();
  if (!verifyInstallerSignature(data, signature, publicKeyPem)) throw new Error("the signature did not verify");
  const signatureFile = `${installerFile}.sig`;
  writeFileSync(signatureFile, `${signature}\n`);
  return signatureFile;
}

function main() {
  const keyIndex = process.argv.indexOf("--key");
  const key = keyIndex === -1 ? undefined : process.argv[keyIndex + 1];
  const installer = process.argv.slice(2).filter((_, index, all) => all[index - 1] !== "--key" && all[index] !== "--key").at(0);
  if (key === undefined || installer === undefined) {
    console.error("usage: node scripts/release-sign.mjs --key <private key file> <installer.exe>");
    process.exitCode = 1;
    return;
  }
  try {
    console.log(`signature: ${signInstaller(key, installer)}`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : "installer not signed");
    process.exitCode = 1;
  }
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) main();
