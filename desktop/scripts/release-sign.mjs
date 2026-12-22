// Signs an update installer with the private key: writes <installer>.sig — our ML-DSA-87 signature over a small manifest of the installer's file name, version and sha512 (W10: a signature over the bytes alone would let an old signed installer pass as a newer version) — and checks it with the app's own verifier before writing.
import { createPrivateKey, createPublicKey, sign } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { basename } from "node:path";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const INSTALLER_NAME_PATTERN = /^sop-md-editor-setup-(.+)\.exe$/; // package.json build.artifactName
const USAGE = "usage: node scripts/release-sign.mjs --key <private key file> [--version <x.y.z>] <installer.exe>";

/**
 * @param {string[]} argv the arguments after the script
 * @returns {{ key: string, version: string | undefined, installer: string } | null} null when the command line is not one key, at most one version and one installer
 */
export function parseSignArguments(argv) {
  /** @type {Record<string, string>} */
  const options = {};
  const positional = [];
  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === "--key" || argument === "--version") {
      const value = argv[index + 1];
      if (value === undefined || value.startsWith("--") || argument in options) return null;
      options[argument] = value;
      index += 1;
    } else if (argument.startsWith("--")) {
      return null;
    } else {
      positional.push(argument);
    }
  }
  const key = options["--key"];
  if (key === undefined || positional.length !== 1) return null;
  return { key, version: options["--version"], installer: positional[0] };
}

/**
 * @param {string} privateKeyFile
 * @param {string} installerFile
 * @param {{ version?: string }} [options] the version, else the one in the file name (sop-md-editor-setup-<x.y.z>.exe)
 * @returns {string} the signature file written
 */
export function signInstaller(privateKeyFile, installerFile, options = {}) {
  // The app's own rules (dist/updater.js — run the build first): the version form, the manifest it accepts, the check it runs
  const { MANIFEST_FORMAT, UPDATE_KEY_TYPE, hashInstaller, parseReleaseVersion, verifyUpdateSignature } = require("../dist/updater.js");
  let privateKey;
  try {
    privateKey = createPrivateKey(readFileSync(privateKeyFile, "utf8"));
  } catch {
    throw new Error("the key file is not a PEM private key");
  }
  if (privateKey.asymmetricKeyType !== UPDATE_KEY_TYPE) throw new Error(`the key must be an ${UPDATE_KEY_TYPE.toUpperCase()} private key — make one with npm run release:keygen`);
  const fileName = basename(installerFile);
  const nameVersion = INSTALLER_NAME_PATTERN.exec(fileName)?.[1];
  const version = options.version ?? nameVersion;
  if (version === undefined) throw new Error("no version: pass --version <x.y.z> (the file name is not sop-md-editor-setup-<x.y.z>.exe)");
  if (parseReleaseVersion(version) === null) throw new Error(`the version must be x.y.z (no pre-release), not "${version}"`);
  if (nameVersion !== undefined && nameVersion !== version) throw new Error(`--version ${version} does not match the file name's ${nameVersion}`);
  const data = readFileSync(installerFile);
  const payload = Buffer.from(JSON.stringify({ format: MANIFEST_FORMAT, file: fileName, version, sha512: hashInstaller(data) }));
  const signatureText = JSON.stringify({ payload: payload.toString("base64"), signature: sign(null, payload, privateKey).toString("base64") });
  // A signature the app would refuse is not shipped
  const publicKeyPem = createPublicKey(privateKey).export({ type: "spki", format: "pem" }).toString();
  const verdict = verifyUpdateSignature(signatureText, { fileName, version, data }, publicKeyPem);
  if (!verdict.isValid) throw new Error(`the signature did not verify (${verdict.reason})`);
  const signatureFile = `${installerFile}.sig`;
  writeFileSync(signatureFile, `${signatureText}\n`);
  return signatureFile;
}

function main() {
  const parsed = parseSignArguments(process.argv.slice(2));
  if (parsed === null) {
    console.error(USAGE);
    process.exitCode = 1;
    return;
  }
  try {
    console.log(`signature: ${signInstaller(parsed.key, parsed.installer, { version: parsed.version })}`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : "installer not signed");
    process.exitCode = 1;
  }
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) main();
