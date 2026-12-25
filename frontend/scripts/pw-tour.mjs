// 사용 흐름 화면 찍기 — 문서 하나(합성 탱크 운전)가 Word에서 들어와 발행되고 다음 판이 열릴 때까지를 지금 화면으로 찍고, 누를 곳의 자리를 함께 적는다.
// 사용 흐름을 설명하는 페이지가 쓸 그림이다(시험이 아니다 — 시험은 pw-smoke.mjs). 서버 여섯을 새 DB로 직접 띄우고, 끝나면 제가 띄운 것만 끈다. 포트를 누가 쓰고 있으면 끄지 않고 멈춘다.
// 낼 것(.dev/tour/, git이 무시): page/img/<이름>.webp 화면 전체 · <이름>.part.webp 크게 볼 부분, page/shots.js 크기 · 부분 · 번호 자리 · 받은 메일, raw/ 원본 PNG · PDF
// 번역은 이 안의 작은 가짜 AI가 문장째 돌려준다(TRANSLATIONS) — 화면의 번역은 예시이고 사내 모델의 품질과 상관없다.
// 실행: node frontend/scripts/pw-tour.mjs   (FROM=<장면> 그 장면부터 · UNTIL=<장면> 그 장면까지 · MANUAL=1 매뉴얼 그림도 새것으로 · KEEP=1 서버를 켠 채 둠 · TOUR_WORK=<폴더> DB · 메일을 둘 곳) — scripts/README.md
import { spawn, spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, openSync, readdirSync, readFileSync, rmSync, truncateSync, utimesSync, writeFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const BACKEND = join(REPO_ROOT, "backend");
const FRONTEND = join(REPO_ROOT, "frontend");
const OUT = join(REPO_ROOT, ".dev", "tour");
const RAW = join(OUT, "raw");
const PAGE_IMG = join(OUT, "page", "img");
const WORK = process.env.TOUR_WORK ? resolve(process.env.TOUR_WORK) : mkdtempSync(join(tmpdir(), "smde-tour-"));
const DB = join(WORK, "tour.db");
const CHECKPOINTS = join(WORK, "checkpoints"); // 장면이 끝날 때마다의 DB와 id — FROM이 여기서 잇는다
const MAIL_DIR = join(WORK, "mail");
const BACKUP_DIR = join(WORK, "backups");
const ART = join(WORK, "art");

const PORTS = { backend: 8787, frontend: 3787, hr: 9787, smtp: 9788, ai: 9789, equis: 9790 };
const BASE_URL = "http://localhost:" + PORTS.frontend;
const VIEWPORT = { width: 1360, height: 850 }; // 노트북 창 하나 — 더 넓으면 페이지에서 글자가 작아진다
const SCALE = 2;
const TIMEOUT_MS = 15_000;
const SAVE_TIMEOUT_MS = 25_000; // 자동 저장은 3초 조용하면 보낸다
const START_TIMEOUT_MS = 90_000; // 서버가 뜰 때까지(처음 한 번은 Alembic과 Next 컴파일)
const WEBP_QUALITY = 0.92; // 가볍게 하려고 낮추지 않는다 — 또렷한 것이 먼저(사용자 결정 2026-12-23)
const AUTHOR = "qa.member"; // 품질담당 — 작성자
const REVIEWER = "prod.member"; // 생산담당 — 검토자
const ADMIN = "dev.admin"; // 개발관리자
const LEAD = "qa.lead";

const story = { docId: 0, revId: 0, nextRevId: 0, importId: 0, blankDocId: 0, blankRevId: 0, requestRevId: 0 };
const shots = {}; // 이름 → { w, h, part, marks } — 모두 CSS 화소
const extras = {}; // 그림이 아닌 것(메일 글 · PDF 이름)
const children = []; // 이 스크립트가 띄운 서버
let browser = null;
const people = new Map(); // 로그인 id → { context, page }

// ---------- 서버 ----------

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function sleep(ms) {
  return new Promise((done) => setTimeout(done, ms));
}

function isPortBusy(port) {
  const tryHost = (host) =>
    new Promise((done) => {
      const socket = net.connect({ port, host });
      const end = (isBusy) => {
        socket.destroy();
        done(isBusy);
      };
      socket.once("connect", () => end(true));
      socket.once("error", () => end(false));
    });
  return Promise.all([tryHost("127.0.0.1"), tryHost("::1")]).then((found) => found.some(Boolean));
}

async function checkPorts() {
  const busy = [];
  for (const [name, port] of Object.entries(PORTS)) if (await isPortBusy(port)) busy.push(port + " (" + name + ")");
  assert(busy.length === 0, "these ports are in use, so nothing was started: " + busy.join(", ") + " — stop what runs there first");
}

function findBackendPython() {
  const python = [join(BACKEND, ".venv", "bin", "python"), join(BACKEND, ".venv", "Scripts", "python.exe")].find((path) => existsSync(path));
  assert(python, "no Python in backend/.venv: make it first (README.md)");
  return python;
}

function startServer(name, command, args, { cwd, env = {} }) {
  const log = openSync(join(WORK, name + ".log"), "w");
  const child = spawn(command, args, { cwd, env: { ...process.env, ...env }, stdio: ["ignore", log, log], detached: process.platform !== "win32" }); // 묶음째 끄려고 — next dev는 자식을 하나 더 띄운다
  children.push({ name, child });
  child.once("exit", (code) => {
    if (!isStopping) console.log("  the " + name + " server stopped by itself (" + code + ") — see " + join(WORK, name + ".log"));
  });
}

let isStopping = false;

function stopServers() {
  isStopping = true;
  for (const { child } of children) {
    if (child.exitCode !== null || child.pid === undefined) continue;
    try {
      if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"]);
      else process.kill(-child.pid, "SIGTERM");
    } catch (error) {
      if (error.code !== "ESRCH") console.log("  could not stop a server: " + error.message); // ESRCH = 이미 끝났다
    }
  }
}

async function waitForUrl(url) {
  const deadline = Date.now() + START_TIMEOUT_MS;
  for (;;) {
    const isUp = await fetch(url).then((response) => response.ok, () => false);
    if (isUp) return;
    assert(Date.now() < deadline, url + " did not answer within " + START_TIMEOUT_MS / 1000 + " s — see the logs in " + WORK);
    await sleep(300);
  }
}

async function startServers() {
  const python = findBackendPython();
  startServer("hr", python, ["-m", "scripts.fake_hr_server", "--port", String(PORTS.hr)], { cwd: BACKEND });
  startServer("smtp", python, ["-m", "scripts.fake_smtp_server", "--out", MAIL_DIR, "--port", String(PORTS.smtp)], { cwd: BACKEND });
  startServer("equis", python, ["-m", "scripts.fake_equis_server", "--port", String(PORTS.equis)], { cwd: BACKEND });
  await startFakeAi();
  startServer("backend", python, ["-m", "uvicorn", "app.main:app", "--port", String(PORTS.backend)], {
    cwd: BACKEND,
    env: {
      DATABASE_URL: "sqlite+aiosqlite:///" + DB,
      AUTH_MODE: "dev",
      APP_SYSADMINS: ADMIN,
      APP_BACKUP_DIR: BACKUP_DIR,
      N8N_HR_URL: "http://127.0.0.1:" + PORTS.hr + "/webhook/hr",
      N8N_HR_TOKEN: "fake-hr-token",
      N8N_QUERY_URL: "http://127.0.0.1:" + PORTS.equis + "/webhook/query",
      EQUIS_EDW_TABLE: "fake.EQUIS_DOCUMENT",
      EQUIS_DOC_URL_BASE: "http://127.0.0.1:" + PORTS.equis,
      SMTP_HOST: "127.0.0.1",
      SMTP_PORT: String(PORTS.smtp),
      MAIL_FROM: "sop@example.test",
      MAIL_DOMAIN: "example.test",
      APP_PUBLIC_URL: BASE_URL,
      AI_ENABLED: "true",
      AI_BASE_URL: "http://127.0.0.1:" + PORTS.ai + "/v1",
      AI_MODEL: "in-house-model",
    },
  });
  startServer("frontend", process.execPath, [join(FRONTEND, "node_modules", "next", "dist", "bin", "next"), "dev", "-p", String(PORTS.frontend)], { cwd: FRONTEND });
  await waitForUrl("http://127.0.0.1:" + PORTS.backend + "/api/health");
  await waitForUrl(BASE_URL + "/");
}

// ---------- 문장째 번역하는 가짜 AI ----------
// 저장소의 가짜 AI(backend/scripts/fake_ai_server.py)는 낱말만 바꿔 화면의 영어가 이상하다. 여기서는 이 이야기에 나오는 문장만 안다 — 모르는 문장은 실패로 남겨 그림을 쓰지 않게 한다.

const TRANSLATIONS = new Map([
  ["세척", "Cleaning"],
  ["세척액 순환", "Circulate the cleaning solution"],
  [":icon[lockout] 배출 밸브에 잠금 표지를 건다.", ":icon[lockout] Hang the lockout tag on the drain valve."],
  ["세척액을 20분 동안 순환한다.", "Circulate the cleaning solution for 20 minutes."],
  ["20분보다 짧으면 탱크 벽에 배지가 남는다.", "If it runs for less than 20 minutes, medium stays on the tank wall."],
  ["배출 밸브를 열어 세척액을 뺀다.", "Open the drain valve and drain the cleaning solution."],
  ["헹굼 판정", "Accept the rinse"],
  ["헹굼수가 [표 2](#)의 기준에 들 때까지 헹군다.", "Rinse until the rinse water is within the limits in [Table 2](#)."], // 문서 안 링크의 주소는 뽑을 때마다 달라 비우고 견준다
  ["표 2. 헹굼수 기준", "Table 2. Limits for the rinse water"],
  ["항목", "Item"],
  ["기준", "Limit"],
  ["기록", "Record"],
  ["전도도", "Conductivity"],
  ["1.3 μS/cm 이하", "1.3 μS/cm or less"],
  ["500 ppb 이하", "500 ppb or less"],
  ["헹굼 시작", "Start the rinse"],
  ["헹굼수 채취", "Take a rinse sample"],
  ["표 2의 기준에 드는가?", "Within the limits in Table 2?"],
  ["탱크 건조", "Dry the tank"],
  ["세척 기록 작성", "Write the cleaning record"],
  ["다시 헹굼", "Rinse again"],
  ["예", "Yes"],
  ["아니오", "No"],
  ["세 번 헹궈도 기준에 들지 않으면 품질 부서에 알린다.", "If the rinse water is still outside the limits after three rinses, tell the Quality department."],
]);
// 번역 확인이 짚을 짝 하나 — 규칙 검사(숫자 · 단위)로는 보이지 않는 빠진 말
const SUSPECT = {
  ko: "로그북에서 청소 상태와 유효 기한을 확인한다.",
  word: "유효 기한",
  note_ko: "한국어에만 유효 기한을 확인하라는 말이 있습니다.",
  note_en: "Only the Korean text says to check the expiry date.",
};
// 점검 보고서의 도움 — 어긋난 자리의 고침 둘과, 두 가지로 옮긴 용어 하나
const CORRECTIONS = [
  { from: "30 min", to: "20 min", note_ko: "같은 조항의 문단에는 두 언어 모두 20분으로 적혀 있습니다.", note_en: "The paragraph of the same clause says 20 minutes in both languages." },
  { from: "Check the cleaning status in the logbook.", to: "Check the cleaning status and the expiry date in the logbook.", note_ko: "한국어에는 유효 기한을 확인하라는 말이 함께 있습니다.", note_en: "The Korean text also says to check the expiry date." },
];
const HELP_SUMMARY = { ko: "5장 절차에 할 일이 몰려 있습니다. 5.1 준비에서 시간 하나가 다르고, 영어에 빠진 말이 하나 있습니다.", en: "Most of the work is in chapter 5, Procedures. In 5.1, Preparation, one time differs and one phrase is missing in English." };
const SPLIT_TERM = { ko: "배지", en: ["media", "medium"] };
const ADDRESS_RE = /\(#b-[a-z0-9]+\)/g;
const DATA_RE = /<<<DATA (\w+)>>>\n([\s\S]*)\n<<<END DATA \1>>>/;
const unknownTexts = new Set();
let fakeAi = null;

function answerAi(data) {
  if (data.task === "ping") return { items: [{ n: 1, text: "ok" }] };
  if (data.task === "check") {
    return {
      items: data.pairs.map(({ key, ko, en }) =>
        ko.includes(SUSPECT.ko) && !/expiry/.test(en) ? { key, verdict: "missing", en: "", ko: SUSPECT.word, note_ko: SUSPECT.note_ko, note_en: SUSPECT.note_en } : { key, verdict: "ok" },
      ),
    };
  }
  if (data.task === "correct") {
    return {
      summary: HELP_SUMMARY,
      items: data.items.map(({ key, en }) => {
        const found = CORRECTIONS.find(({ from }) => en.includes(from));
        return found ? { key, side: "en", text: en.replace(found.from, found.to), note_ko: found.note_ko, note_en: found.note_en } : { key, side: "none", text: "", note_ko: "", note_en: "" };
      }),
    };
  }
  if (data.task === "terms") return { items: [SPLIT_TERM] };
  return {
    items: data.items.map(({ key, text }) => {
      const addresses = text.match(ADDRESS_RE) ?? [];
      const found = TRANSLATIONS.get(text.trim().replace(ADDRESS_RE, "(#)"));
      if (found === undefined) unknownTexts.add(text);
      return { key, text: addresses.reduce((translated, address) => translated.replace("(#)", address), found ?? text) };
    }),
  };
}

// 번역 점검의 진행을 찍으려고 — 정한 만큼 답한 뒤에는 놓아 줄 때까지 붙든다
let checksLeft = Infinity;
let releaseChecks = () => undefined;
let checksReleased = Promise.resolve();

function holdChecksAfter(count) {
  checksLeft = count;
  checksReleased = new Promise((done) => (releaseChecks = done));
}

async function letCheckPass() {
  if (checksLeft <= 0) await checksReleased;
  checksLeft -= 1;
}

function startFakeAi() {
  fakeAi = http.createServer((request, response) => {
    let body = "";
    request.on("data", (chunk) => (body += chunk));
    request.on("end", async () => {
      const messages = JSON.parse(body).messages;
      const data = JSON.parse(DATA_RE.exec(messages[messages.length - 1].content)[2]);
      if (data.task === "check") await letCheckPass();
      const content = JSON.stringify(answerAi(data));
      await sleep(400); // 사내 모델처럼 잠깐 걸리게 — 진행 줄이 눈에 보인다
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify({ id: "tour", object: "chat.completion", model: "in-house-model", choices: [{ index: 0, message: { role: "assistant", content }, finish_reason: "stop" }], usage: { prompt_tokens: 400, completion_tokens: 60, total_tokens: 460 } }));
    });
  });
  return new Promise((done) => fakeAi.listen(PORTS.ai, "127.0.0.1", done));
}

// ---------- 그림 재료 ----------

const ICON_HEAD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="96" height="96" fill="none" stroke="#111" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">';
const ICONS = {
  goggles: ["보안경", "Safety goggles", '<path d="M7 17h34a3 3 0 0 1 3 3v5a9 9 0 0 1-9 9h-3c-3.5 0-5-4-8-4s-4.5 4-8 4h-3a9 9 0 0 1-9-9v-5a3 3 0 0 1 3-3z"/><path d="M12 23h7M29 23h7"/>'],
  gloves: ["장갑", "Gloves", '<path d="M15 43V31l-7-8a3.2 3.2 0 0 1 5-4l4 4V10a3 3 0 0 1 6 0v10V7a3 3 0 0 1 6 0v13V10a3 3 0 0 1 6 0v12-5a3 3 0 0 1 6 0v12c0 6-3 9-4 14z"/><path d="M15 37h22"/>'],
  "face-shield": ["안면 보호구", "Face shield", '<path d="M11 17a13 13 0 0 1 26 0"/><path d="M8 17h32v11c0 9-7 16-16 16S8 37 8 28z"/><path d="M15 25h7"/>'],
  "two-person": ["2인 작업", "Two people", '<circle cx="16" cy="14" r="6.5"/><path d="M4 41v-5a12 12 0 0 1 24 0v5"/><circle cx="34" cy="16" r="5.5"/><path d="M33 27a11 11 0 0 1 11 9v5"/>'],
  "no-fire": ["화기 금지", "No open flame", '<circle cx="24" cy="24" r="20"/><path d="M24 12c1 6 8 8 8 15a8 8 0 0 1-16 0c0-4 3-5 4-9 2 1 3 2 4 4 1-3 1-6 0-10z"/><path d="M10 10l28 28"/>'],
  "hot-surface": ["고온 주의", "Hot surface", '<path d="M24 5L45 42H3z"/><path d="M16 35h16M18 29c-2-3 2-4 0-7M24 29c-2-3 2-4 0-7M30 29c-2-3 2-4 0-7"/>'],
  "hand-wash": ["손 씻기", "Wash hands", '<path d="M6 13h20a7 7 0 0 1 7 7v3M12 13V7M8 7h8"/><path d="M33 29v2M27 32v2M39 32v2"/><path d="M6 32c6-3 10 2 15 4h12c4 0 4 5 0 5H20c-5 0-9-3-14-2z"/>'],
  record: ["기록", "Record", '<rect x="9" y="9" width="30" height="35" rx="3"/><path d="M18 5h12v8H18zM16 22h16M16 29h16M16 36h9"/>'],
  balance: ["저울", "Balance", '<path d="M24 8v32M14 41h20M8 14h32"/><path d="M8 14L3 27a6 6 0 0 0 11 0zM40 14l-6 13a6 6 0 0 0 11 0z"/>'],
  lockout: ["잠금 표지", "Lockout tag", '<rect x="10" y="21" width="28" height="22" rx="3"/><path d="M16 21v-6a8 8 0 0 1 16 0v6M24 29v6"/>'],
};
const NEW_ICON = "lockout"; // 글을 쓰다 임시로 등록하고, 뒤에 관리자가 정식으로 올린다
const VALVE_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 600" width="480" height="320"><rect width="900" height="600" fill="#fff"/><g fill="none" stroke="#1b1b1f" stroke-width="7" stroke-linejoin="round" stroke-linecap="round">' +
  '<path d="M180 0v90c0 70 90 110 210 128M620 0v90c0 70-90 110-210 128"/><path d="M370 214h60v66h-60z" fill="#ececef"/><path d="M352 280h96" stroke-width="12"/><path d="M340 300l120 96V300L340 396z" fill="#fff"/><path d="M352 416h96" stroke-width="12"/>' +
  '<path d="M370 416v64a40 40 0 0 0 40 40h250v-60H430v-44z" fill="#ececef"/><path d="M460 348h96"/><path d="M556 300v96" stroke-width="16"/><path d="M700 490h92M764 460l32 30-32 30" stroke="#4b4b55"/></g>' +
  '<path d="M183 60h434v30c0 66-88 104-206 122h-22C271 194 183 156 183 90z" fill="#dfe3ea"/><g font-family="Helvetica, Arial, sans-serif" font-size="34" fill="#1b1b1f"><text x="600" y="360">DV-01</text><text x="352" y="150">TANK</text></g></svg>';
const SAMPLE_NAME = "SYNTHETIC_SOP-IMP-0101_tank-operation.docx"; // backend/scripts/make_import_samples.py의 "합성 탱크 운전"
const WORD_NAME = "SOP-IMP-0101_합성 탱크 운전_Ver.4.0.docx";
const PRINT_NAME = "SOP-IMP-0101_합성 탱크 운전_Ver.4.0.pdf";
const PRINT_SCRIPT = "import sys; from pathlib import Path; from scripts.make_import_samples import build_sop_print; Path(sys.argv[2]).write_bytes(build_sop_print(Path(sys.argv[1]).read_bytes()))"; // 그림을 바꿔 끼운 그 Word의 출력물
// 표본의 그림 둘은 자리만 채운 네모다 — 글은 그대로 두고 그 자리에 그린 그림을 끼운다
const SWAP_SCRIPT = [
  "import sys, zipfile",
  "source, target, *pairs = sys.argv[1:]",
  "swap = dict(pair.split('=', 1) for pair in pairs)",
  "with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as new:",
  "    for entry in old.infolist():",
  "        new.writestr(entry, open(swap[entry.filename], 'rb').read() if entry.filename in swap else old.read(entry))",
].join("\n");

function getIconSvg(key) {
  return ICON_HEAD + ICONS[key][2] + "</svg>";
}

function runPython(args, options = {}) {
  const result = spawnSync(findBackendPython(), args, { maxBuffer: 64 * 1024 * 1024, ...options });
  assert(result.status === 0, "a Python step failed: " + String(result.stderr).slice(0, 400));
  return result.stdout;
}

async function makeArt() {
  mkdirSync(ART, { recursive: true });
  const context = await browser.newContext({ deviceScaleFactor: 2 });
  const page = await context.newPage();
  for (const [name, svg] of [["valve.png", VALVE_SVG], ["two-person.png", getIconSvg("two-person")]]) {
    await page.setContent('<body style="margin:0;background:transparent"><div style="display:inline-block;line-height:0">' + svg + "</div></body>");
    await page.locator("svg").screenshot({ path: join(ART, name), omitBackground: true });
  }
  await context.close();
  writeFileSync(join(ART, NEW_ICON + ".svg"), getIconSvg(NEW_ICON));
  runPython(["-m", "scripts.make_import_samples", "--out", ART], { cwd: BACKEND });
  runPython(["-I", "-c", SWAP_SCRIPT, join(ART, SAMPLE_NAME), join(ART, WORD_NAME), "word/media/icon_unknown.png=" + join(ART, "two-person.png"), "word/media/photo1.png=" + join(ART, "valve.png")]);
  runPython(["-c", PRINT_SCRIPT, join(ART, WORD_NAME), join(ART, PRINT_NAME)], { cwd: BACKEND });
}

// ---------- 찍기 ----------

const BUSY_WORDS = ["불러오는 중", "그리는 중", "읽는 중", "저장 중", "저장 안 됨", "생성 중", "여는 중", "처리 중", "변환 중", "업로드 중", "다운로드 중"];
const SETTLE_MS = 350; // 마지막 그림 · 굴림이 자리 잡는 시간

// 화면에 남은 읽는 중 표시 · 덜 그린 그림 — 없으면 빈 글
function findUnrest(page, words) {
  return page.evaluate((busyWords) => {
    const isShown = (element) => element.checkVisibility({ visibilityProperty: true });
    const word = busyWords.find((text) => document.body.innerText.includes(text));
    if (word) return "the words " + word;
    const busy = [...document.querySelectorAll('[aria-busy="true"]')].find(isShown);
    if (busy) return "busy " + (busy.getAttribute("data-testid") ?? busy.tagName);
    const image = [...document.images].find((candidate) => isShown(candidate) && !candidate.matches(".cm-widgetBuffer") && !(candidate.complete && candidate.naturalWidth > 0)); // widgetBuffer는 CodeMirror가 커서 자리로 두는 빈 그림
    return image ? "a picture not drawn: " + image.outerHTML.slice(0, 120) : "";
  }, words);
}

async function waitCalm(page, allowed = []) {
  const words = BUSY_WORDS.filter((word) => !allowed.includes(word));
  const deadline = Date.now() + SAVE_TIMEOUT_MS;
  for (let unrest = await findUnrest(page, words); unrest; unrest = await findUnrest(page, words)) {
    assert(Date.now() < deadline, "the screen never came to rest: " + unrest);
    await page.waitForTimeout(100);
  }
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  await page.waitForTimeout(SETTLE_MS);
}

async function measure(target) {
  if (typeof target.boundingBox !== "function") return target;
  const box = await target.boundingBox();
  assert(box, "a marked place is not on the screen: " + target);
  return box;
}

function joinBoxes(boxes) {
  const left = Math.min(...boxes.map((box) => box.x));
  const top = Math.min(...boxes.map((box) => box.y));
  return { x: left, y: top, width: Math.max(...boxes.map((box) => box.x + box.width)) - left, height: Math.max(...boxes.map((box) => box.y + box.height)) - top };
}

function cutAround(boxes, pad, size) {
  const around = joinBoxes(boxes);
  const sides = typeof pad === "number" ? { left: pad, top: pad, right: pad, bottom: pad } : { left: 14, top: 14, right: 14, bottom: 14, ...pad };
  const left = Math.max(0, Math.round(around.x - sides.left));
  const top = Math.max(0, Math.round(around.y - sides.top));
  return [left, top, Math.min(size.width, Math.round(around.x + around.width + sides.right)) - left, Math.min(size.height, Math.round(around.y + around.height + sides.bottom)) - top];
}

// 화면 하나 — marks는 누를 곳(차례가 번호), part는 크게 볼 곳(폰은 이 부분만 읽히는 크기로 보인다). 둘 다 자리(locator)나 { x, y, width, height }
async function shoot(page, name, { marks = [], part, pad = 14, allowed = [], keepMouse = false } = {}) {
  if (!keepMouse) await page.mouse.move(28, 480); // 왼쪽 막대의 빈 곳 — 단추가 눌리려는 색으로 찍히지 않게
  await waitCalm(page, allowed);
  const size = page.viewportSize();
  const marked = [];
  for (const mark of marks) marked.push(await measure(mark));
  const cut = cutAround(await Promise.all((part ?? marks).map(measure)), pad, size);
  await page.screenshot({ path: join(RAW, name + ".png") });
  shots[name] = { w: size.width, h: size.height, part: cut, marks: marked.map((box) => [box.x, box.y, box.width, box.height].map((value) => Math.round(value * 10) / 10)) };
  console.log("  " + name + "  part " + cut.slice(2).join("x"));
}

function countPdfPages(path) {
  return Number(String(runPython(["-I", "-c", "import sys; from pypdf import PdfReader; print(len(PdfReader(sys.argv[1]).pages))", path])).trim());
}

// PDF는 크롬의 뷰어로 한 쪽씩 — 쪽 밖의 어두운 바탕은 옮길 때 잘라 낸다(배율 2에서는 뷰어가 반만 그려 배율 1 · 큰 창으로)
async function shootPdf(path, prefix) {
  const pages = countPdfPages(path);
  for (let number = 1; number <= pages; number += 1) {
    const context = await browser.newContext({ viewport: { width: 1180, height: 1660 }, deviceScaleFactor: 1 });
    const page = await context.newPage();
    await page.goto("file://" + path + "#toolbar=0&navpanes=0&view=Fit&page=" + number);
    await page.waitForTimeout(1500); // 뷰어에는 다 그렸다는 신호가 없다
    await page.screenshot({ path: join(RAW, prefix + "-" + number + ".png") });
    shots[prefix + "-" + number] = { pdf: true };
    await context.close();
  }
  return pages;
}

const SHOTS_FILE = join(OUT, "page", "shots.js");
const PAGE_FILE = join(OUT, "page", "index.html");

// 앞서 만든 것 — 한 장면만 다시 찍어도 나머지 그림의 자리가 남는다
function readMadeShots() {
  if (!existsSync(SHOTS_FILE)) return [{}, {}];
  return readFileSync(SHOTS_FILE, "utf8").trim().split(";\n").map((line) => JSON.parse(line.slice(line.indexOf("{")).replace(/;$/, "")));
}

// 원본 PNG → 페이지가 쓸 WebP(전체와 부분). 크롬의 canvas가 옮긴다
async function writeImages() {
  mkdirSync(PAGE_IMG, { recursive: true });
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.setContent("<canvas></canvas>");
  for (const [name, shot] of Object.entries(shots)) {
    const source = "data:image/png;base64," + readFileSync(join(RAW, name + ".png")).toString("base64");
    const made = await page.evaluate(
      async ([url, cut, isPdf, quality]) => {
        const image = new Image();
        image.src = url;
        await image.decode();
        const canvas = document.querySelector("canvas");
        const paint = canvas.getContext("2d", { willReadFrequently: true });
        const encode = ([x, y, width, height]) => {
          canvas.width = width;
          canvas.height = height;
          paint.drawImage(image, x, y, width, height, 0, 0, width, height);
          return canvas.toDataURL("image/webp", quality).split(",")[1];
        };
        let whole = [0, 0, image.naturalWidth, image.naturalHeight];
        if (isPdf) {
          encode(whole);
          const isPaper = (x, y) => paint.getImageData(x, y, 1, 1).data[0] > 200;
          const edges = { left: 0, right: whole[2] - 1, top: 0 };
          while (!isPaper(edges.left, 30)) edges.left += 1;
          while (!isPaper(edges.right, 30)) edges.right -= 1;
          while (!isPaper(edges.left + 8, edges.top)) edges.top += 1;
          let bottom = edges.top;
          while (bottom < whole[3] - 1 && isPaper(edges.left + 8, bottom + 1)) bottom += 1; // 여백 한 줄을 따라 이 쪽의 끝까지 — 아래에는 다음 쪽이 조금 보인다
          whole = [edges.left, edges.top, edges.right - edges.left + 1, bottom - edges.top + 1];
        }
        return { whole: encode(whole), part: cut ? encode(cut) : null, size: whole.slice(2) };
      },
      [source, shot.part ? shot.part.map((value) => value * SCALE) : null, shot.pdf === true, WEBP_QUALITY],
    );
    writeFileSync(join(PAGE_IMG, name + ".webp"), Buffer.from(made.whole, "base64"));
    if (made.part) writeFileSync(join(PAGE_IMG, name + ".part.webp"), Buffer.from(made.part, "base64"));
    if (shot.pdf) [shot.w, shot.h] = made.size;
  }
  await context.close();
  const [madeShots, madeExtras] = readMadeShots();
  const data = "window.SHOTS = " + JSON.stringify({ ...madeShots, ...shots }, null, 1) + ";\nwindow.EXTRAS = " + JSON.stringify({ ...madeExtras, ...extras }, null, 1) + ";\n";
  writeFileSync(SHOTS_FILE, data);
  if (!existsSync(PAGE_FILE)) return;
  // 지어 둔 페이지 안의 자리 정보도 새것으로 — 따로 받는 파일로 두면 망이 끊길 때 글까지 안 보인다
  const inline = "\n" + data.replaceAll("</", "<\\/"); // 자료의 글이 script를 닫지 않게
  writeFileSync(PAGE_FILE, readFileSync(PAGE_FILE, "utf8").replace(/(<script id="shots">)[^]*?(<\/script>)/, (_, open, close) => open + inline + close));
}

// 매뉴얼의 그림(MANUAL=1) — 어느 그림을 쓰는지는 매뉴얼 글이 정한다. 크게 볼 부분만 옮기고, 글이 쓰지 않게 된 그림은 지운다
function copyManualImages() {
  const folder = join(FRONTEND, "public", "manual", "img");
  const text = readFileSync(join(FRONTEND, "public", "manual", "user-manual.md"), "utf8");
  const names = Array.from(text.matchAll(/\]\(img\/([a-z0-9-]+)\.webp\)/g), ([, name]) => name);
  mkdirSync(folder, { recursive: true });
  for (const file of readdirSync(folder)) if (!names.includes(file.replace(/\.webp$/, ""))) rmSync(join(folder, file));
  for (const name of names) {
    const part = join(PAGE_IMG, name + ".part.webp");
    assert(existsSync(part), "the manual shows a picture that no scene takes: " + name);
    copyFileSync(part, join(folder, name + ".webp"));
  }
  console.log("copied " + names.length + " pictures to " + folder);
}

// ---------- 화면을 모는 도우미 — pw-smoke.mjs의 것을 한국어 화면에 맞춰 옮겼다 ----------

async function openAs(loginId) {
  if (!people.has(loginId)) {
    const context = await browser.newContext({ viewport: VIEWPORT, deviceScaleFactor: SCALE, acceptDownloads: true, locale: "ko-KR", timezoneId: "Asia/Seoul" });
    await context.addInitScript((user) => {
      window.localStorage.setItem("smde.devUser", user);
      window.localStorage.setItem("smde.lang", "ko");
    }, loginId);
    context.setDefaultTimeout(TIMEOUT_MS);
    await callApi(loginId, "PATCH", "/api/me/preferences", { is_tutorial_card_on: false }); // 첫 화면의 튜토리얼 카드는 처음 온 사람의 것이라 흐름의 그림에는 없다
    people.set(loginId, { context, page: await context.newPage() });
  }
  return people.get(loginId).page;
}

function byId(page, id) {
  return page.getByTestId(id);
}

async function callApi(loginId, method, path, data) {
  const isForm = data instanceof FormData;
  const response = await fetch("http://127.0.0.1:" + PORTS.backend + path, {
    method,
    headers: { "X-Dev-User": loginId, ...(data === undefined || isForm ? {} : { "Content-Type": "application/json" }) },
    body: data === undefined ? undefined : isForm ? data : JSON.stringify(data),
  });
  const text = await response.text();
  assert(response.ok, method + " " + path + " answered " + response.status + " " + text.slice(0, 300));
  return text ? JSON.parse(text) : null;
}

function getEditorUrl(revisionId = story.revId, lang = "ko") {
  return BASE_URL + "/documents/" + story.docId + "/revisions/" + revisionId + "?lang=" + lang;
}

function getPairsUrl() {
  return BASE_URL + "/documents/" + story.docId + "/revisions/" + story.revId + "/pairs";
}

function waitAttribute(page, testId, name, value) {
  return page.waitForFunction(([id, attribute, wanted]) => document.querySelector('[data-testid="' + id + '"]')?.getAttribute(attribute) === wanted, [testId, name, value]);
}

// 고친 뒤: 상태가 쉼을 떠났다가(고침을 봄) 저장됨으로 돌아온다
async function waitSaved(page) {
  const waitState = (wanted, timeout) =>
    page.waitForFunction((states) => states.includes(document.querySelector('[data-testid="editor-save-status"]')?.getAttribute("data-state")), wanted, { timeout });
  await waitState(["dirty", "saving", "saving-dirty"], 5_000);
  await waitState(["idle"], SAVE_TIMEOUT_MS);
}

async function openEditor(page, revisionId = story.revId, lang = "ko") {
  await page.goto(getEditorUrl(revisionId, lang));
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "lang-tab-" + lang, "aria-current", "page");
  await waitCalm(page);
}

function findLine(page, text) {
  return byId(page, "editor-source").locator(".cm-line", { hasText: text }).first();
}

// 원문은 보이는 줄만 그린다 — 그 글이 나올 때까지 굴리고, topGap을 주면 그 줄을 칸 위에서 그만큼에 세운다
async function showLine(page, text, topGap = null) {
  const scroller = byId(page, "editor-source").locator(".cm-scroller");
  const line = findLine(page, text);
  if ((await line.count()) === 0) await scroller.evaluate((element) => (element.scrollTop = 0));
  for (let step = 0; step < 80 && (await line.count()) === 0; step += 1) {
    await scroller.evaluate((element) => (element.scrollTop += 240));
    await page.waitForTimeout(40);
  }
  if (topGap !== null) {
    for (let step = 0; step < 3; step += 1) {
      const [at, frame] = [await line.boundingBox(), await scroller.boundingBox()];
      await scroller.evaluate((element, by) => (element.scrollTop += by), at.y - frame.y - topGap); // 굴리면 새로 그린 줄 때문에 높이가 조금 달라져 몇 번 맞춘다
      await page.waitForTimeout(120);
    }
  }
  return line;
}

async function putCursor(page, text, key = "End") {
  await (await showLine(page, text)).click();
  await page.keyboard.press(key);
}

// 여러 줄은 붙여넣기 사건으로 — keyboard.insertText로 줄바꿈이 든 글을 넣으면 CodeMirror가 화면을 되읽다가 아이콘이 든 줄 곁의 줄바꿈을 잃는다(사람은 그 길로 넣지 않는다)
function pasteText(page, text) {
  return byId(page, "editor-source").locator(".cm-content").evaluate((content, pasted) => {
    const data = new DataTransfer();
    data.setData("text/plain", pasted);
    content.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  }, text);
}

// 요소 안의 낱말을 마우스로 끌어 고른다
async function dragWord(page, element, word) {
  await element.scrollIntoViewIfNeeded();
  const box = await element.evaluate((root, wanted) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const at = node.data.indexOf(wanted);
      if (at < 0) continue;
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + wanted.length);
      const rect = range.getBoundingClientRect();
      return { left: rect.left, right: rect.right, y: rect.top + rect.height / 2 };
    }
    return null;
  }, word);
  assert(box, "no text to pick: " + word);
  await page.mouse.move(box.left + 0.5, box.y);
  await page.mouse.down();
  await page.mouse.move((box.left + box.right) / 2, box.y, { steps: 5 });
  await page.mouse.move(box.right - 0.5, box.y, { steps: 5 });
  await page.mouse.up();
  return { x: box.left, y: box.y - 10, width: box.right - box.left, height: 20 };
}

async function replaceWord(page, lineText, word, next) {
  await dragWord(page, await showLine(page, lineText), word);
  await page.keyboard.type(next);
}

async function openChecks(page) {
  if ((await byId(page, "check-panel").count()) === 0) await byId(page, "check-pill").click();
  await byId(page, "check-panel").waitFor();
}

function findCheck(page, text) {
  return byId(page, "check-panel").locator('[data-testid^="check-item-"]', { hasText: text }).first();
}

function formatDay(daysFromNow) {
  return new Date(Date.now() + daysFromNow * 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" }); // en-CA는 YYYY-MM-DD
}

// ---------- 심기 — 이야기 앞에 이미 있던 것 ----------

const LIBRARY = [
  { kind: "SOP", no: "SOP-QA-0012", title: "일탈 관리", dept: "TEAM-QA1", author: LEAD, rev: "3.0", state: "published", days: 41, time: "10:12" },
  { kind: "WI", no: "WI-QA-0203", title: "pH 측정기 사용", dept: "TEAM-QA1", author: AUTHOR, rev: "2.0", state: "published", days: 33, time: "16:40" },
  { kind: "SOP", no: "SOP-PR-0031", title: "배지 조제", dept: "TEAM-PROD1", author: REVIEWER, rev: "2.0", state: "published", days: 20, time: "09:25" },
  { kind: "SOP", no: "SOP-QA-0044", title: "계측기 교정 관리", dept: "TEAM-QA1", author: AUTHOR, rev: "4.0", state: "frozen", days: 6, time: "14:03" },
  { kind: "SOP", no: "SOP-PR-0058", title: "청정구역 출입", dept: "TEAM-PROD1", author: REVIEWER, rev: "1.0", state: "draft", days: 2, time: "17:18" },
  { kind: "WI", no: "WI-PR-0107", title: "저울 일상 점검", dept: "TEAM-PROD1", author: REVIEWER, rev: "1.0", state: "draft", days: 1, time: "11:36", ask: true },
];

async function addDocument({ kind, no, title, dept, author, rev, state, days, time, ask }) {
  const made = await callApi(author, "POST", "/api/documents", { kind, lang: "ko", title, dept_code: dept });
  const { source, version } = await callApi(author, "GET", "/api/revisions/" + made.revision_id + "/sources/ko");
  const filled = source.replace('doc_no: ""', 'doc_no: "' + no + '"').replace('rev: ""', 'rev: "' + rev + '"');
  await callApi(author, "PUT", "/api/revisions/" + made.revision_id + "/sources/ko", { source: filled, base_version: version });
  if (state !== "draft") await callApi(author, "POST", "/api/revisions/" + made.revision_id + "/freeze");
  if (state === "published") await callApi(author, "POST", "/api/revisions/" + made.revision_id + "/publish", { approved_on: formatDay(-days), effective_on: formatDay(7 - days) });
  if (ask) {
    await callApi(author, "POST", "/api/revisions/" + made.revision_id + "/review/rounds", { reviewers: [AUTHOR], due_on: formatDay(5), message: "저울 점검 주기를 바꿨습니다. 봐 주세요.", send: true });
    story.requestRevId = made.revision_id;
  }
  const db = new DatabaseSync(DB); // 고친 때는 API로 정할 수 없다 — 목록이 한순간에 생긴 것처럼 보이지 않게
  db.prepare("UPDATE revision_sources SET updated_at = ? WHERE revision_id = ?").run(formatDay(-days) + " " + time + ":00.000000", made.revision_id);
  db.close();
}

async function seedLibrary() {
  for (const key of Object.keys(ICONS)) {
    if (key === NEW_ICON) continue;
    const form = new FormData();
    form.set("key", key);
    form.set("name_ko", ICONS[key][0]);
    form.set("name_en", ICONS[key][1]);
    form.set("file", new Blob([getIconSvg(key)], { type: "image/svg+xml" }), key + ".svg");
    await callApi(ADMIN, "POST", "/api/icons", form);
    await callApi(ADMIN, "POST", "/api/admin/icons/" + key + "/promote");
  }
  for (const entry of LIBRARY) await addDocument(entry);
  for (const { author, no } of LIBRARY) await callApi(author, "GET", "/api/equis/lookup?number=" + encodeURIComponent(no)); // 목록의 EQUIS 칸 — 서버의 5분 고리를 기다리지 않고
}

// ---------- 장면 ----------

async function tourHome() {
  const page = await openAs(AUTHOR);
  await page.goto(BASE_URL + "/");
  await byId(page, "todos").waitFor();
  await byId(page, "docs-list").waitFor();
  const equis = page.locator('[data-testid^="docs-equis-"]');
  const filters = joinBoxes([await measure(byId(page, "docs-state-filter-all")), await measure(byId(page, "docs-mine"))]);
  await shoot(page, "home", { marks: [byId(page, "todos"), filters, joinBoxes([await measure(equis.first()), await measure(equis.last())]), byId(page, "new-doc-open")], part: [byId(page, "docs-header"), byId(page, "docs-list")] });
  const row = byId(page, "docs-list").locator("tr", { hasText: "계측기 교정 관리" });
  await row.hover();
  const actions = row.locator('[data-testid^="docs-open-"], [data-testid^="pdf-download"]');
  await shoot(page, "home-row", { marks: [joinBoxes([await measure(actions.first()), await measure(actions.last())])], part: [row], pad: { left: 0, top: 70, right: 0, bottom: 64 }, keepMouse: true });
  await byId(page, "rail-settings").click();
  await byId(page, "settings-mail-due").waitFor(); // 서버의 설정이 온 뒤 — 그 앞에는 고르는 것이 없다
  await shoot(page, "home-settings", { marks: [byId(page, "rail-settings"), byId(page, "settings-lang-ko"), byId(page, "settings-accent-indigo"), byId(page, "settings-look")], part: [byId(page, "settings-header"), byId(page, "settings-look"), byId(page, "settings-line-numbers"), byId(page, "settings-cursor-follow")] });
}

async function tourStart() {
  const page = await openAs(AUTHOR);
  await page.goto(BASE_URL + "/");
  await byId(page, "docs-list").waitFor();
  const openDialog = async () => {
    await byId(page, "new-doc-open").click();
    await byId(page, "new-doc-header").waitFor();
  };
  // 빈 문서
  await openDialog();
  await byId(page, "new-doc-kind-SOP").click();
  await byId(page, "new-doc-no").fill("SOP-QA-0012"); // 이 앱에 이미 있는 번호
  await byId(page, "number-taken").waitFor();
  await shoot(page, "start-taken", { marks: [byId(page, "number-taken")], part: [byId(page, "new-doc-no"), byId(page, "number-taken")], pad: { left: 14, top: 40, right: 14, bottom: 14 } });
  await byId(page, "new-doc-no").fill("SOP-QA-0990"); // EQUIS에 없는 번호
  await byId(page, "new-doc-look-up").click();
  await byId(page, "new-doc-equis-none").waitFor();
  await shoot(page, "start-unknown", { marks: [byId(page, "new-doc-look-up"), byId(page, "new-doc-equis-none")], part: [byId(page, "new-doc-no"), byId(page, "new-doc-look-up"), byId(page, "new-doc-equis-none")], pad: { left: 14, top: 40, right: 14, bottom: 14 } });
  await byId(page, "new-doc-no").fill("SOP-QA-0052"); // EQUIS에는 있고 이 앱에는 없는 번호
  await byId(page, "new-doc-look-up").click(); // 누를 때만 EQUIS에 묻는다
  await byId(page, "new-doc-equis-use").click(); // 제목 · 부서 · Rev.가 채워진다
  await byId(page, "new-doc-equis-rev").waitFor();
  const pictures = byId(page, "new-doc-preview").locator("xpath=ancestor::section[1]/.."); // 만들면 보일 종이와 그다음 할 일
  await shoot(page, "start-blank", { marks: [byId(page, "new-doc-mode-blank"), byId(page, "new-doc-look-up"), byId(page, "new-doc-equis"), pictures], part: [byId(page, "new-doc-mode-blank"), byId(page, "new-doc-submit"), pictures] });
  await byId(page, "new-doc-submit").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  [story.blankDocId, story.blankRevId] = /documents\/(\d+)\/revisions\/(\d+)/.exec(page.url()).slice(1).map(Number);
  await byId(page, "editor-source").waitFor();
  await byId(page, "preview-pane").getByText("절차").first().waitFor();
  await shoot(page, "start-skeleton", { marks: [findLine(page, "문서 번호"), findLine(page, "# 목적")], part: [byId(page, "editor-source")] });

  // Word에서
  await page.goto(BASE_URL + "/");
  await openDialog();
  await byId(page, "new-doc-mode-word").click();
  await byId(page, "import-dropzone").waitFor();
  await byId(page, "import-file-input").setInputFiles(join(ART, WORD_NAME));
  await byId(page, "import-file").waitFor();
  await byId(page, "import-print-input").setInputFiles(join(ART, PRINT_NAME));
  await byId(page, "import-print-file").waitFor();
  await shoot(page, "start-word", { marks: [byId(page, "new-doc-mode-word"), byId(page, "import-file").locator("xpath=.."), byId(page, "import-print"), byId(page, "import-read")], part: [byId(page, "new-doc-mode-blank"), byId(page, "import-read"), byId(page, "new-doc-word-steps")] });
  await byId(page, "import-read").click();
  await page.waitForURL(/\/import\/\d+$/, { timeout: SAVE_TIMEOUT_MS });
  story.importId = Number(/import\/(\d+)$/.exec(page.url())[1]);
  await byId(page, "import-layout-select").waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="import-create-waiting"]') === null && document.querySelector('[data-testid="import-images"]') === null, undefined, { timeout: 60_000 }); // 브라우저가 EMF를 PNG로 다 바꿀 때까지
  await byId(page, "import-preview").locator("img").first().waitFor();
  await shoot(page, "import-top", { marks: [byId(page, "import-preview"), byId(page, "import-layout-select"), byId(page, "import-report")], part: [byId(page, "import-preview"), byId(page, "import-layout"), byId(page, "import-report")], pad: { bottom: -140 } });

  // 모르는 아이콘 → 있는 아이콘에 잇기
  await byId(page, "import-icon-0-link").check();
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid="import-icon-0-pick"] option')].some((option) => option.value === "two-person"));
  await byId(page, "import-icon-0-pick").selectOption("two-person");
  await byId(page, "import-icons").evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 24));
  await shoot(page, "import-icon", { marks: [byId(page, "import-icon-0-link"), byId(page, "import-icon-0-pick"), byId(page, "import-icon-0-apply")], part: [byId(page, "import-icons")] });
  await byId(page, "import-icon-0-apply").click();
  await byId(page, "import-icon-0-saved").waitFor();

  // 문서 정보 → 만들기
  await byId(page, "import-meta-dept-code").selectOption("TEAM-QA1");
  await byId(page, "import-meta-ko-rev").fill("5.0");
  await byId(page, "import-meta-ko-dept").fill("품질보증1팀");
  await byId(page, "import-meta-en-dept").fill("QA Team 1");
  await page.evaluate(() => document.activeElement.blur());
  await byId(page, "import-create").evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().bottom - window.innerHeight + 40));
  await shoot(page, "import-meta", { marks: [byId(page, "import-meta-ko-rev"), byId(page, "import-create")], part: [byId(page, "import-meta-ko"), byId(page, "import-create")] });
  await byId(page, "import-create").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/, { timeout: SAVE_TIMEOUT_MS });
  [story.docId, story.revId] = /documents\/(\d+)\/revisions\/(\d+)/.exec(page.url()).slice(1).map(Number);
  await byId(page, "imported-chip").waitFor();
}

async function tourCompare() {
  const page = await openAs(AUTHOR);
  await openEditor(page, story.revId, "en"); // 대조는 두 언어를 다 연 사람만 끝낸다
  await openEditor(page);
  await byId(page, "editor-side-print").click();
  await waitAttribute(page, "print-pane", "data-traced", "true"); // 출력물에서 문단의 자리를 다 찾았다
  await putCursor(page, "### 필터 설치", "Home");
  await showLine(page, "### 장비 상태 확인", 60);
  const onPaper = byId(page, "print-mark").first();
  await onPaper.waitFor();
  await page.waitForTimeout(1200); // 종이가 커서를 따라간다
  await shoot(page, "compare", { marks: [byId(page, "editor-side-print"), findLine(page, "### 필터 설치"), onPaper], part: [byId(page, "editor-side-print"), byId(page, "editor-source"), byId(page, "print-pane")] });
  // 크게 대조 — 출력물과 미리보기를 화면 폭 전체로
  await byId(page, "original-compare").click();
  await byId(page, "preview-pane").getByText("필터 설치").first().waitFor();
  await page.waitForTimeout(1200);
  await shoot(page, "compare-large", { marks: [byId(page, "original-compare"), onPaper, byId(page, "preview-pane").getByText("필터 설치").first()], part: [byId(page, "original-compare"), byId(page, "print-pane"), byId(page, "preview-pane")] });
  await byId(page, "original-compare").click();
  // 출력물이 없을 때 — 잠깐 떼었다가 찍고 나서 다시 올린다
  await callApi(AUTHOR, "DELETE", "/api/imports/" + story.importId + "/print");
  await openEditor(page);
  await byId(page, "editor-side-word").click();
  await byId(page, "original-frame").waitFor();
  await waitAttribute(page, "original-pane", "aria-busy", "false");
  await putCursor(page, "### 필터 설치", "End");
  await showLine(page, "### 장비 상태 확인", 60);
  const picked = page.frameLocator('[data-testid="original-frame"]').locator(".original-picked").first();
  await picked.waitFor();
  await page.waitForTimeout(1200);
  await shoot(page, "compare-word", { marks: [byId(page, "editor-side-print"), byId(page, "print-choose"), picked], part: [byId(page, "editor-side-word"), byId(page, "original-frame")] });
  await byId(page, "print-file-input").setInputFiles(join(ART, PRINT_NAME));
  await page.waitForFunction(() => document.querySelector('[data-testid="editor-side-print"]')?.disabled === false, undefined, { timeout: SAVE_TIMEOUT_MS });
  await byId(page, "editor-side-print").click();
  await waitAttribute(page, "print-pane", "data-traced", "true");
  await byId(page, "import-check-toggle").click();
  await byId(page, "import-check-list").waitFor();
  const items = page.locator('[data-testid^="import-check-mark-"]');
  const must = Number(/\/ (\d+) 확인/.exec(await byId(page, "import-check-progress").innerText())[1]);
  await byId(page, "import-check-go-3").click();
  for (let index = 0; index < must - 2; index += 1) await items.nth(index).check();
  await page.waitForTimeout(900);
  await shoot(page, "compare-list", { marks: [byId(page, "import-check-go-3"), byId(page, "import-check-mark-3"), byId(page, "import-check-finish")], part: [byId(page, "import-check")] });
  for (let index = must - 2; index < must; index += 1) await items.nth(index).check();
  await byId(page, "import-check-finish").click();
  await byId(page, "imported-chip").waitFor({ state: "detached" });
}

const NEW_SECTION = /(?<!#)## 세척(?!액)/; // 새 조항의 줄 — 그 아래 "### 세척액 순환"이 아니라. 앞에는 앱이 센 번호가 서 있다
const NEW_SECTION_EN = /(?<!#)## Cleaning/;
const NEW_CLAUSE = ["", "", "### 세척액 순환", "", "1. 배출 밸브에 잠금 표지를 건다.", "2. 세척액을 20분 동안 순환한다.", "3. 배출 밸브를 열어 세척액을 뺀다.", "", "### 헹굼 판정", "", "헹굼수가 표 2의 기준에 들 때까지 헹군다."].join("\n");
const NEW_TABLE = [["항목", "기준", "기록"], ["전도도", "1.3 μS/cm 이하", "FRM-00075"], ["TOC", "500 ppb 이하", ""]];

async function tourWrite() {
  const page = await openAs(AUTHOR);
  await openEditor(page);
  // 이번 개정에서 고칠 두 곳(뒤의 두 언어 · 번역 확인 장면이 쓴다)
  await replaceWord(page, "30분 안에 설치한다", "30", "20");
  await replaceWord(page, "| 시간 | 30 min", "30", "20");
  await replaceWord(page, "로그북에서 청소 상태를 확인한다", "상태를", "상태와 유효 기한을");
  // 새 조항
  await putCursor(page, "시간과 이름을 적는다");
  await byId(page, "insert-heading").selectOption("2");
  await page.keyboard.type("세척");
  await page.keyboard.press("End");
  await pasteText(page, NEW_CLAUSE);
  await waitSaved(page);

  // 아이콘 — 사전에 없어 임시로 등록한다
  await putCursor(page, "배출 밸브에 잠금 표지를 건다", "Home");
  for (let step = 0; step < 3; step += 1) await page.keyboard.press("ArrowRight");
  await byId(page, "insert-icon").click();
  await byId(page, "icon-picker").waitFor();
  await byId(page, "icon-picker").locator("img").first().waitFor();
  await shoot(page, "write-icon", { marks: [byId(page, "icon-picker-search"), byId(page, "icon-picker-item-goggles"), byId(page, "icon-register-open")], part: [byId(page, "icon-picker")] });
  await byId(page, "icon-register-open").click();
  await byId(page, "icon-register").waitFor();
  await byId(page, "icon-register-key").fill(NEW_ICON);
  await byId(page, "icon-register-name-ko").fill(ICONS[NEW_ICON][0]);
  await byId(page, "icon-register-name-en").fill(ICONS[NEW_ICON][1]);
  await byId(page, "icon-register-file").setInputFiles(join(ART, NEW_ICON + ".svg"));
  await shoot(page, "write-register", { marks: [byId(page, "icon-register-file-choose"), byId(page, "icon-register-submit")], part: [byId(page, "icon-register")] });
  await byId(page, "icon-register-submit").click();
  await byId(page, "icon-register").waitFor({ state: "detached" });
  await page.keyboard.type(" ");

  // Why 상자
  await putCursor(page, "20분 동안 순환한다");
  await byId(page, "insert-why").click();
  await page.keyboard.type("20분보다 짧으면 탱크 벽에 배지가 남는다.");

  // 표 — 격자 창에서 칸을 합친다
  await putCursor(page, "기준에 들 때까지 헹군다");
  await pasteText(page, "\n\n표 2. 헹굼수 기준");
  await waitSaved(page);
  await putCursor(page, "표 2. 헹굼수 기준");
  await byId(page, "insert-table").click();
  await byId(page, "table-grid").waitFor();
  await byId(page, "table-grid-rows").fill(String(NEW_TABLE.length));
  await byId(page, "table-grid-cols").fill(String(NEW_TABLE[0].length));
  await byId(page, "table-grid-create").click();
  for (const [row, cells] of NEW_TABLE.entries()) for (const [col, text] of cells.entries()) if (text) await byId(page, "table-grid-cell-" + row + "-" + col).fill(text);
  await byId(page, "table-grid-cell-1-2").click();
  await byId(page, "table-grid-cell-2-2").click({ modifiers: ["Shift"] });
  await shoot(page, "write-table", { marks: [joinBoxes([await measure(byId(page, "table-grid-cell-1-2")), await measure(byId(page, "table-grid-cell-2-2"))]), byId(page, "table-grid-merge"), byId(page, "table-grid-apply")], part: [byId(page, "table-grid")] });
  await byId(page, "table-grid-merge").click();
  await byId(page, "table-grid-apply").click();
  await byId(page, "table-grid").waitFor({ state: "detached" });
  await waitSaved(page);

  // 표의 폭 — 미리보기의 열 경계를 끈다. 놓기 전에 찍고, 놓으면 원문의 구분 줄이 바뀐다
  await showLine(page, "표 2. 헹굼수 기준", 60);
  const border = page.locator('[data-testid^="table-border-"]').last(); // 이 표가 마지막이고, 그 둘째 경계
  await border.scrollIntoViewIfNeeded();
  const at = await border.boundingBox();
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await page.mouse.down();
  await page.mouse.move(at.x - 30, at.y + at.height / 2, { steps: 8 });
  await byId(page, "table-border-shares").waitFor();
  const widths = byId(page, "editor-source").locator(".cm-table-widths").last();
  await shoot(page, "write-widths", { marks: [border, widths], part: [byId(page, "editor-source"), byId(page, "preview-pane")], pad: { bottom: -220 }, keepMouse: true });
  await page.mouse.up();
  await waitSaved(page);

  // 줄 첫머리의 / 메뉴
  await putCursor(page, "500 ppb 이하");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("/");
  await page.locator(".cm-tooltip-autocomplete").waitFor();
  await waitCalm(page, ["저장 안 됨", "저장 중"]);
  await shoot(page, "write-slash", { marks: [page.locator(".cm-tooltip-autocomplete")], part: [page.locator(".cm-tooltip-autocomplete")], pad: { left: 60, top: 70, right: 120, bottom: 14 }, allowed: ["저장 안 됨", "저장 중"] });
  await page.keyboard.press("Escape");
  for (let step = 0; step < 3; step += 1) await page.keyboard.press("Backspace");
  await waitSaved(page);

  // 검사 알약 — 번호를 직접 쓰면 알려 주고 한 번에 지운다(번호는 앱이 센다)
  for (const [title, number] of [["### 세척액 순환", "5.3.1 "], ["### 헹굼 판정", "5.3.2 "]]) {
    await putCursor(page, title, "Home");
    for (let step = 0; step < 4; step += 1) await page.keyboard.press("ArrowRight");
    await page.keyboard.type(number);
  }
  await waitSaved(page);
  await showLine(page, NEW_SECTION, 6);
  await openChecks(page);
  const typed = findCheck(page, "직접 입력한 번호");
  const fix = byId(page, (await typed.getAttribute("data-testid")).replace("check-item-", "check-fix-"));
  await shoot(page, "write-check", { marks: [byId(page, "check-pill"), typed, fix], part: [byId(page, "check-panel"), byId(page, "check-pill")] });
  await fix.click();
  await waitSaved(page);
  await page.keyboard.press("Escape");
  await putCursor(page, "세척액을 20분 동안", "Home");
  await showLine(page, NEW_SECTION, 6);
  await shoot(page, "write", { marks: [findLine(page, "세척액을 20분 동안"), byId(page, "preview-pane").getByText("세척액을 20분 동안").first(), byId(page, "insert-toolbar")], part: [byId(page, "insert-toolbar"), byId(page, "editor-source"), byId(page, "preview-pane")], pad: { bottom: -70 } });
}

async function tourFlow() {
  const page = await openAs(AUTHOR);
  await openEditor(page);
  await putCursor(page, "500 ppb 이하");
  await page.setViewportSize({ width: VIEWPORT.width, height: 780 }); // 창을 꽉 채우는 창이라 빈 바탕을 조금 줄인다
  await byId(page, "insert-flowchart").click();
  await byId(page, "flow-dialog").waitFor();
  await byId(page, "flow-box-n3").waitFor();
  const waitDrawn = () => waitAttribute(page, "flow-canvas", "aria-busy", "false");
  const writeBox = async (id, text) => {
    await byId(page, "flow-box-" + id).click();
    await byId(page, "flow-box-text").fill(text);
    await waitDrawn();
  };
  await writeBox("n1", "헹굼 시작");
  await writeBox("n2", "헹굼수 채취");
  await byId(page, "flow-next-box").click(); // n4 — n2와 끝 사이에 들어간다
  await byId(page, "flow-box-n4").waitFor();
  await byId(page, "flow-box-kind-decision").click();
  await writeBox("n4", "표 2의 기준에 드는가?");
  await byId(page, "flow-arrow-insert-0").click(); // n5 — 판단과 끝 사이
  await byId(page, "flow-box-n5").waitFor();
  await writeBox("n5", "탱크 건조");
  await writeBox("n3", "세척 기록 작성");
  await byId(page, "flow-box-n4").click();
  await byId(page, "flow-next-box").click(); // n6 — 판단에서 나가는 새 갈래
  await byId(page, "flow-box-n6").waitFor();
  await writeBox("n6", "다시 헹굼");
  await byId(page, "flow-connect-target").selectOption("n2");
  await byId(page, "flow-connect").click();
  await byId(page, "flow-box-n4").click();
  await byId(page, "flow-arrow-text-0").fill("예");
  await byId(page, "flow-arrow-text-1").fill("아니오");
  await waitDrawn();
  await byId(page, "flow-box-n4").click();
    const answers = joinBoxes([await measure(byId(page, "flow-arrow-0")), await measure(byId(page, "flow-arrow-1"))]);
  const adders = joinBoxes([await measure(byId(page, "flow-add-process")), await measure(byId(page, "flow-add-terminal"))]);
  await shoot(page, "flow-draw", { marks: [adders, byId(page, "flow-box-n4"), answers, byId(page, "flow-apply")], part: [adders, byId(page, "flow-canvas"), byId(page, "flow-apply")] });
  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await page.setViewportSize(VIEWPORT);
  await waitSaved(page);
  const drawing = byId(page, "preview-pane").locator("svg.md-flow").first();
  await showLine(page, "flowchart TD", 60);
  await drawing.waitFor();
  await drawing.evaluate((element) => element.scrollIntoView({ block: "center" })); // 원문이 맨 아래에 닿으면 미리보기도 맨 아래로 가 있다
  await shoot(page, "flow-preview", { marks: [findLine(page, "n4 -->|"), drawing], part: [byId(page, "editor-source"), byId(page, "preview-pane")] });
}

async function openPairs(page) {
  await page.goto(getPairsUrl());
  await byId(page, "pairs-table").waitFor();
  await byId(page, "pairs-share").waitFor();
  await waitCalm(page);
}

// 짝 보기에서 그 글이 든 행의 차례 번호
async function findPairRow(page, text) {
  const row = page.locator('[data-testid^="pairs-row-"]', { hasText: text }).first();
  await row.waitFor();
  return Number((await row.getAttribute("data-testid")).replace("pairs-row-", ""));
}

// 붙은 머리에 가리지 않게 그 행을 칸 위에서 gap만큼에 세운다
async function showPairRow(page, index, gap = 220) {
  await byId(page, "pairs-row-" + index).evaluate((row, top) => window.scrollBy(0, row.getBoundingClientRect().top - top), gap);
  await page.waitForTimeout(150);
}

async function waitAiRun(page) {
  await page.waitForFunction(() => /완료/.test(document.querySelector('[data-testid="pairs-ai-progress"]')?.textContent ?? ""), undefined, { timeout: 60_000 });
  assert(unknownTexts.size === 0, "the tour's translations lack: " + [...unknownTexts].join(" | "));
  assert((await byId(page, "pairs-ai-failed").count()) === 0 && (await byId(page, "pairs-ai-error").count()) === 0, "an AI run left something undone");
}

// 문서 안 링크 — 글의 "표 2"와, 같은 표를 묻는 흐름도의 판단 상자에
async function tourLinks() {
  const page = await openAs(AUTHOR);
  await openEditor(page);
  const pick = async () => {
    await byId(page, "doc-link-picker").waitFor();
    await byId(page, "doc-link-search").fill("헹굼수");
    await page.locator('[data-testid^="doc-link-option-"]', { hasText: "표 2" }).first().waitFor();
  };
  await dragWord(page, await showLine(page, "기준에 들 때까지 헹군다"), "표 2");
  await byId(page, "insert-link").click();
  await pick();
  const target = page.locator('[data-testid^="doc-link-option-"]', { hasText: "표 2" }).first();
  await shoot(page, "link-pick", { marks: [byId(page, "doc-link-search"), target], part: [byId(page, "doc-link-picker")] });
  await target.click();
  await byId(page, "doc-link-picker").waitFor({ state: "detached" });
  await waitSaved(page);
  await showLine(page, "### 헹굼 판정", 40);
  await shoot(page, "link-done", { marks: [byId(page, "editor-source").locator(".cm-doc-link", { hasText: "표 2" }).first(), byId(page, "preview-pane").locator("a.md-ref", { hasText: "표 2" }).first()], part: [byId(page, "editor-source"), byId(page, "preview-pane")], pad: { bottom: -250 } });

  await page.setViewportSize({ width: VIEWPORT.width, height: 780 });
  const drawing = byId(page, "preview-pane").locator("svg.md-flow").first();
  await showLine(page, "flowchart TD", 60);
  await drawing.waitFor();
  const frame = await drawing.boundingBox();
  await drawing.dblclick({ position: { x: frame.width - 4, y: 4 } });
  await byId(page, "flow-dialog").waitFor();
  await byId(page, "flow-box-n4").click();
  await byId(page, "flow-tool-link").click();
  await pick();
  await page.keyboard.press("Enter");
  await byId(page, "doc-link-picker").waitFor({ state: "detached" });
  await waitAttribute(page, "flow-canvas", "aria-busy", "false");
  await shoot(page, "link-flow", { marks: [byId(page, "flow-tool-link"), byId(page, "flow-link-mark-n4"), byId(page, "flow-box-link")], part: [byId(page, "flow-canvas"), byId(page, "flow-inspector")] });
  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await page.setViewportSize(VIEWPORT);
  await waitSaved(page);

  // 한쪽 언어에서 빠진 링크 — 영어의 5.1.2를 링크가 아닌 글로 바꿔 두고, 검사가 알리고 넣어 주는 것을 찍는다
  const path = "/api/revisions/" + story.revId + "/sources/en";
  const { source, version } = await callApi(AUTHOR, "GET", path);
  const plain = source.replace(/\[(5\.1\.2)\]\(#b-[a-z0-9]+\)/, "$1");
  assert(plain !== source, "the English text has no link to 5.1.2");
  await callApi(AUTHOR, "PUT", path, { source: plain, base_version: version });
  await openEditor(page, story.revId, "en");
  await openChecks(page);
  const lost = findCheck(page, "다른 언어에만 있는 링크");
  const fix = byId(page, (await lost.getAttribute("data-testid")).replace("check-item-", "check-fix-"));
  await lost.evaluate((element) => element.scrollIntoView({ block: "center" })); // 막는 것이 먼저라 목록의 아래쪽에 있다
  await shoot(page, "links-missing", { marks: [lost, fix], part: [byId(page, "check-panel")] });
  await fix.click();
  await waitSaved(page);
  assert(/\[5\.1\.2\]\(#b-/.test((await callApi(AUTHOR, "GET", path)).source), "the fix did not put the link back");
}

async function tourLangs() {
  const page = await openAs(AUTHOR);
  await openEditor(page);
  await showLine(page, "### 필터 설치", 120);
  await putCursor(page, "20분 안에 설치한다");
  await waitCalm(page);
  await page.keyboard.press("Alt+KeyL");
  await page.waitForURL((url) => url.searchParams.get("lang") === "en");
  await waitAttribute(page, "lang-tab-en", "aria-current", "page");
  await byId(page, "editor-source").waitFor();
  const panes = [byId(page, "editor-source"), byId(page, "preview-pane")];
  await shoot(page, "langs-switch", { marks: [byId(page, "lang-tabs"), findLine(page, "within 30 minutes"), byId(page, "preview-pane").getByText("within 30 minutes").first()], part: [byId(page, "lang-tabs"), ...panes] });
  await openChecks(page);
  await shoot(page, "langs-missing", { marks: [byId(page, "check-pill"), findCheck(page, "한국어에만 있는 문단"), byId(page, "check-panel").locator('[data-testid^="check-fix-"]').first()], part: [byId(page, "check-panel"), byId(page, "check-pill")] });
  await page.keyboard.press("Escape");
  // 점검 보고서 — 두 언어에 남은 할 일을 한 장으로
  await byId(page, "lang-tab-report").click();
  await byId(page, "report-chapters").waitFor();
  const missing = byId(page, "report-group-pair_missing");
  await missing.waitFor();
  await shoot(page, "report", { marks: [byId(page, "lang-tab-report"), byId(page, "report-summary"), byId(page, "report-chapters"), byId(page, "report-make-drafts-pair_missing")], part: [byId(page, "report-header"), byId(page, "report-summary"), missing] });
  const numbers = byId(page, "report-group-pair_numbers");
  await numbers.evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 70));
  await shoot(page, "report-numbers", { marks: [byId(page, "report-item-pair_numbers-0"), byId(page, "report-item-pair_numbers-1")], part: [numbers] });
  await openPairs(page);
  const isNumberRow = async () => /숫자 불일치/.test((await page.locator('[data-testid^="pairs-row-"][data-selected="true"]').allInnerTexts()).join(" "));
  for (let step = 0; step < 40 && !(await isNumberRow()); step += 1) {
    await byId(page, "pairs-next").click();
    await page.waitForTimeout(120);
  }
  assert(await isNumberRow(), "no row with a different number");
  const numberRow = await findPairRow(page, "within 30 minutes");
  await showPairRow(page, numberRow, 330);
  await shoot(page, "pairs", { marks: [byId(page, "pairs-cell-" + numberRow + "-en"), page.locator('[data-testid^="pairs-chip-' + numberRow + '-"]').first()], part: [byId(page, "pairs-row-" + numberRow)], pad: { left: 0, top: 130, right: 0, bottom: 210 } });
  await byId(page, "pairs-cell-" + numberRow + "-en").dblclick();
  await page.waitForURL((url) => url.searchParams.get("lang") === "en" && /\/revisions\/\d+$/.test(url.pathname));
  await byId(page, "editor-source").waitFor();
  await waitCalm(page);
  await replaceWord(page, "within 30 minutes", "30", "20"); // 표의 30 min은 보고서의 AI 도움이 고친다
  await waitSaved(page);
}

async function tourAi() {
  const page = await openAs(AUTHOR);
  await openPairs(page);
  const looks = joinBoxes(await Promise.all(["untranslated", "differ"].map((kind) => measure(byId(page, "pairs-look-" + kind).locator("xpath=.."))))); // 누르는 칸 전체
  await shoot(page, "ai-make", { marks: [byId(page, "pairs-ai-draft-en"), looks, byId(page, "pairs-chapters")], part: [byId(page, "pairs-share"), byId(page, "pairs-chapters")] });
  const first = await findPairRow(page, /5\.3\s*세척(?!액)/); // 번호는 앱이 센 것이라 제목과 따로 그린다
  await showPairRow(page, first, 240);
  await byId(page, "pairs-row-" + first).hover();
  await shoot(page, "ai-make-row", { marks: [byId(page, "pairs-make-" + first)], part: [byId(page, "pairs-row-" + first), byId(page, "pairs-row-" + (first + 2))], pad: { left: 0, top: 50, right: 0, bottom: 10 }, keepMouse: true });
  await byId(page, "pairs-ai-draft-en").click();
  await waitAiRun(page);
  await byId(page, "pairs-look-draft").click();
  await page.waitForTimeout(700); // 옮겨 온 지 0.4초 안의 Enter는 듣지 않는다
  await showPairRow(page, first, 240);
  await shoot(page, "ai-drafts", { marks: [byId(page, "pairs-draft-" + (first + 1) + "-en"), byId(page, "pairs-confirm-" + first + "-en"), byId(page, "pairs-bar")], part: [byId(page, "pairs-row-" + first), byId(page, "pairs-row-" + (first + 3))] });

  // 초안 확인 화면 — 한 문단씩 크게
  await byId(page, "pairs-open-drafts").click();
  const list = byId(page, "draft-list");
  await list.waitFor();
  const showDraft = async (text) => {
    await list.locator('[data-testid^="draft-item-"]', { hasText: text }).first().click();
    await page.waitForFunction((wanted) => document.querySelector('[data-testid="draft-source"]')?.textContent.includes(wanted), text);
    await byId(page, "draft-facts").waitFor();
    await waitCalm(page);
  };
  await showDraft("세척액을 20분");
  await shoot(page, "drafts", { marks: [list, byId(page, "draft-source"), byId(page, "draft-piece-0"), byId(page, "draft-facts"), byId(page, "draft-confirm")], part: [list, byId(page, "draft-panel")] });
  for (let step = 0; step < 2; step += 1) {
    await page.waitForTimeout(700); // 새 글이 뜬 지 0.5초 안의 Enter는 듣지 않는다
    await byId(page, "draft-confirm").press("Enter"); // 확인하고 다음 초안으로
    await page.waitForTimeout(900);
  }
  await list.locator('[data-testid^="draft-chapter-all-"]').first().click();
  const yes = list.locator('[data-testid^="draft-chapter-yes-"]').first();
  await yes.waitFor();
  await shoot(page, "drafts-chapter", { marks: [yes], part: [list] });
  await yes.click();
  await byId(page, "drafts-done").waitFor();
  await openPairs(page);
  assert((await byId(page, "pairs-look-draft").getAttribute("data-count")) === "0", "some drafts are still not confirmed");

  // 번역 점검 → 다시 볼 곳 하나 → 영어를 고친다
  holdChecksAfter(1);
  await byId(page, "pairs-ai-check").click();
  await byId(page, "pairs-run").waitFor();
  await page.waitForFunction(() => Number(document.querySelector('[data-testid="pairs-run"] [role="progressbar"]')?.getAttribute("aria-valuenow")) > 0);
  await page.waitForTimeout(1200);
  await shoot(page, "ai-run", { marks: [byId(page, "pairs-run"), byId(page, "pairs-chapters")], part: [byId(page, "pairs-run"), byId(page, "pairs-chapters"), byId(page, "pairs-look-untranslated")] });
  releaseChecks();
  checksLeft = Infinity;
  await waitAiRun(page);
  const suspect = await findPairRow(page, "유효 기한을 확인한다");
  await byId(page, "pairs-suspect-" + suspect).waitFor();
  await showPairRow(page, suspect, 330);
  await shoot(page, "ai-check", { marks: [byId(page, "pairs-bar"), byId(page, "pairs-suspect-" + suspect), byId(page, "pairs-suspect-dismiss-" + suspect)], part: [byId(page, "pairs-row-" + suspect)], pad: { left: 0, top: 210, right: 0, bottom: 60 } });

  // 보고서의 AI 도움 — 무엇을 먼저 할지, 어느 쪽을 어떻게 고칠지, 두 가지로 옮긴 말
  await byId(page, "lang-tab-report").click();
  await byId(page, "report-help-ask").click();
  await byId(page, "report-help-summary").waitFor({ timeout: 30_000 });
  const apply = page.locator('[data-testid^="report-fix-apply-"]');
  assert((await apply.count()) === 2 && (await byId(page, "report-term-" + SPLIT_TERM.ko).count()) === 1, "the help shows " + (await apply.count()) + " fixes, expected two and the split term");
  await shoot(page, "report-help", { marks: [byId(page, "report-help-summary"), apply.first(), byId(page, "report-term-" + SPLIT_TERM.ko)], part: [byId(page, "report-help")] });
  for (let left = await apply.count(); left > 0; left -= 1) {
    await apply.first().click();
    await page.waitForFunction((count) => document.querySelectorAll('[data-testid^="report-fix-apply-"]').length === count, left - 1);
  }
  await waitCalm(page);
  await shoot(page, "report-after", { marks: [byId(page, "report-summary")], part: [byId(page, "report-header"), byId(page, "report-summary")] });
  await openEditor(page, story.revId, "en");
  await replaceWord(page, "medium stays on the tank wall", "medium", "media");
  await waitSaved(page);
}

// ---------- 메일 — 가짜 SMTP가 받은 파일을 읽는다(pw-smoke.mjs의 것) ----------

function decodeQuoted(text) {
  return Buffer.from(text.replace(/=\r?\n/g, "").replace(/=([0-9A-F]{2})/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16))), "latin1").toString("utf8");
}

function decodeHeader(text) {
  return text
    .replace(/(=\?utf-8\?[bq]\?[^?]*\?=)\s+(?==\?utf-8\?)/gi, "$1")
    .replace(/=\?utf-8\?([bq])\?([^?]*)\?=/gi, (_, kind, data) => (kind.toLowerCase() === "b" ? Buffer.from(data, "base64").toString("utf8") : decodeQuoted(data.replace(/_/g, " "))));
}

function parseMail(raw) {
  const text = raw.toString("latin1");
  const split = /\r?\n\r?\n/.exec(text);
  const headers = new Map();
  for (const line of text.slice(0, split.index).replace(/\r?\n[ \t]+/g, " ").split(/\r?\n/)) {
    const colon = line.indexOf(":");
    if (colon > 0) headers.set(line.slice(0, colon).toLowerCase(), line.slice(colon + 1).trim());
  }
  const body = text.slice(split.index + split[0].length);
  const encoding = (headers.get("content-transfer-encoding") ?? "").toLowerCase();
  const decoded = encoding === "quoted-printable" ? decodeQuoted(body) : encoding === "base64" ? Buffer.from(body, "base64").toString("utf8") : Buffer.from(body, "latin1").toString("utf8");
  return { to: headers.get("x-envelope-to") ?? headers.get("to") ?? "", from: decodeHeader(headers.get("from") ?? ""), subject: decodeHeader(headers.get("subject") ?? ""), body: decoded.replace(/\r\n/g, "\n").trim() };
}

async function waitForMail(isWanted) {
  const deadline = Date.now() + 40_000; // backend는 15초마다 보낸다
  for (;;) {
    const mails = existsSync(MAIL_DIR) ? readdirSync(MAIL_DIR).filter((name) => name.endsWith(".eml")).map((name) => parseMail(readFileSync(join(MAIL_DIR, name)))) : [];
    const found = mails.find(isWanted);
    if (found) return found;
    assert(Date.now() < deadline, "the review request mail did not arrive");
    await sleep(500);
  }
}

async function tourReview() {
  const page = await openAs(AUTHOR);
  await openEditor(page);
  await byId(page, "revision-more").click();
  await byId(page, "round-open-menu").waitFor();
  await shoot(page, "review-menu", { marks: [byId(page, "revision-more"), byId(page, "round-open-menu")], part: [byId(page, "pdf-download"), byId(page, "revision-more"), page.getByTestId("revision-more-menu")], pad: { left: 330, bottom: 40 } });
  await byId(page, "round-open-menu").click();
  await byId(page, "round-dialog").waitFor();
  await byId(page, "round-reviewer-search").fill("생산");
  await byId(page, "round-reviewer-option-" + REVIEWER).click();
  await byId(page, "round-reviewer-" + REVIEWER).waitFor();
  await byId(page, "round-reviewer-search").fill("");
  await byId(page, "round-due").fill(formatDay(5));
  await byId(page, "round-message").fill("세척 조항(5.3)을 새로 넣었습니다. 순환 시간과 헹굼 기준을 봐 주세요.");
  await shoot(page, "review-ask", { marks: [byId(page, "round-reviewer-" + REVIEWER), byId(page, "round-due"), byId(page, "round-message"), byId(page, "round-submit")], part: [byId(page, "round-dialog")] });
  await byId(page, "round-submit").click();
  await byId(page, "round-dialog").waitFor({ state: "detached" });
  await waitAttribute(page, "review-round-chip", "data-state", "open");
  extras.mail = await waitForMail((mail) => mail.subject.includes("합성 탱크 운전") && mail.to.includes(REVIEWER));

  // 검토자
  const reviewer = await openAs(REVIEWER);
  await reviewer.goto(BASE_URL + "/");
  const request = byId(reviewer, "todo-review-" + story.revId);
  await request.waitFor();
  await byId(reviewer, "docs-list").waitFor();
  await shoot(reviewer, "review-home", { marks: [byId(reviewer, "todos").locator("li").first()], part: [byId(reviewer, "docs-header"), byId(reviewer, "todos")] });
  await request.click();
  await reviewer.waitForURL((url) => url.pathname.endsWith("/review"));
  const doc = byId(reviewer, "review-doc");
  const sentence = doc.getByText("세척액을 20분 동안 순환한다").first();
  await sentence.waitFor();
  await waitCalm(reviewer);
  await sentence.evaluate((element) => element.scrollIntoView({ block: "center" }));
  const picked = await dragWord(reviewer, sentence, "세척액을");
  await byId(reviewer, "review-toolbar").waitFor();
  await shoot(reviewer, "review-pick", { marks: [picked, byId(reviewer, "review-toolbar-comment"), byId(reviewer, "review-toolbar-suggest")], part: [picked, byId(reviewer, "review-toolbar")], pad: { left: 60, top: 110, right: 260, bottom: 170 }, keepMouse: true });
  await byId(reviewer, "review-toolbar-suggest").click();
  await byId(reviewer, "review-compose-suggestion").fill("80 ℃ 세척액을");
  await byId(reviewer, "review-compose-body").fill("온도 조건이 빠져 있습니다.");
  await shoot(reviewer, "review-suggest", { marks: [byId(reviewer, "review-compose-suggestion"), byId(reviewer, "review-compose-submit")], part: [byId(reviewer, "review-compose")] });
  await byId(reviewer, "review-compose-submit").click();
  await byId(reviewer, "review-compose").waitFor({ state: "detached" });
  const box = doc.locator("g.md-flow-box", { hasText: "다시 헹굼" }).first();
  await box.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await box.click();
  await byId(reviewer, "review-toolbar").waitFor();
  await byId(reviewer, "review-toolbar-comment").click();
  await byId(reviewer, "review-compose-body").fill("몇 번까지 되풀이하는지 적어 주세요.");
  await byId(reviewer, "review-compose-submit").click();
  await byId(reviewer, "review-compose").waitFor({ state: "detached" });
  await reviewer.waitForFunction(() => document.querySelectorAll("article[data-thread-id]").length === 2);
  await shoot(reviewer, "review-cards", { marks: [box, reviewer.locator("article[data-thread-id]").first(), byId(reviewer, "review-done")], part: [byId(reviewer, "review-done"), byId(reviewer, "review-doc"), byId(reviewer, "review-panel")] });
  await byId(reviewer, "review-done").click();
  await byId(reviewer, "review-undo-done").waitFor();

  // 작성자 — 받기
  const threads = (await callApi(AUTHOR, "GET", "/api/revisions/" + story.revId + "/review/threads")).threads;
  const suggestion = threads.find((thread) => thread.kind === "suggestion").id;
  const comment = threads.find((thread) => thread.kind === "comment").id;
  await openEditor(page);
  await showLine(page, NEW_SECTION, 6);
  await byId(page, "editor-side-threads").click();
  await byId(page, "review-card-" + suggestion).click();
  await page.waitForTimeout(500);
  await showLine(page, NEW_SECTION, 6);
  await shoot(page, "review-author", { marks: [byId(page, "review-card-" + suggestion), byId(page, "review-action-accept-" + suggestion), findLine(page, "세척액을 20분 동안")], part: [byId(page, "editor-source"), byId(page, "review-panel")] });
  await byId(page, "review-action-accept-" + suggestion).click();
  await waitAttribute(page, "review-card-" + suggestion, "data-state", "accepted");
  await waitCalm(page);
  await showLine(page, NEW_SECTION, 6);
  await shoot(page, "review-accepted", { marks: [findLine(page, "80 ℃ 세척액을"), byId(page, "review-action-unaccept-" + suggestion)], part: [byId(page, "editor-source"), byId(page, "review-panel")] });

  // 의견은 글로 고치고 "반영 완료"
  await putCursor(page, "기준에 들 때까지 헹군다");
  await pasteText(page, "\n\n세 번 헹궈도 기준에 들지 않으면 품질 부서에 알린다.");
  await waitSaved(page);
  await byId(page, "review-card-" + comment).click();
  await byId(page, "review-reply-input-" + comment).fill("세 번까지로 적었습니다.");
  await byId(page, "review-action-apply-" + comment).click();
  await waitAttribute(page, "review-card-" + comment, "data-state", "resolved");

  // 영어에는 "함께 수정할 항목"이 열린다
  await openEditor(page, story.revId, "en");
  await showLine(page, NEW_SECTION_EN, 6);
  await byId(page, "editor-side-threads").click();
  const follow = page.locator('article[data-kind="follow_up"]', { hasText: "80 ℃" }).first();
  await follow.waitFor();
  await follow.click();
  await page.waitForTimeout(500);
  await showLine(page, NEW_SECTION_EN, 6);
  await shoot(page, "review-follow", { marks: [follow, findLine(page, "Circulate the cleaning solution for")], part: [byId(page, "editor-source"), byId(page, "review-panel")] });
}

async function pressFreeze(page) {
  await byId(page, "revision-action-freeze").click();
  const found = await page.waitForFunction(() => {
    if (document.querySelector('[data-testid="freeze-open-threads-dialog"]')) return "ask";
    if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
    return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
  });
  return found.jsonValue();
}

async function answerFreeze(page) {
  await byId(page, "freeze-open-threads-confirm").click();
  const found = await page.waitForFunction(() => {
    if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
    return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
  });
  return found.jsonValue();
}

async function tourFreeze() {
  const page = await openAs(AUTHOR);
  await callApi(AUTHOR, "GET", "/api/equis/lookup?number=SOP-IMP-0101"); // 서버의 5분 고리를 기다리지 않고 — 카드가 "확인 중"으로 찍히지 않게
  await openEditor(page);
  assert((await pressFreeze(page)) === "ask", "the freeze did not ask about the follow-ups");
  await shoot(page, "freeze-ask", { marks: [byId(page, "freeze-open-threads-view"), byId(page, "freeze-open-threads-confirm")], part: [byId(page, "freeze-open-threads-dialog")] });
  assert((await answerFreeze(page)) === "blocked", "nothing blocked the freeze");
  await shoot(page, "freeze-blocked", { marks: [byId(page, "freeze-blocked-item-0")], part: [byId(page, "freeze-blocked")] });
  await byId(page, "freeze-blocked-item-0").click();
  await byId(page, "freeze-blocked").waitFor({ state: "detached" });

  // 빠진 문단은 짝 보기에서 그 행만 초안 → 확인
  await openPairs(page);
  const row = await findPairRow(page, "세 번 헹궈도");
  await byId(page, "pairs-make-" + row).click();
  await waitAiRun(page);
  await byId(page, "pairs-confirm-" + row + "-en").click();
  await byId(page, "pairs-draft-" + row + "-en").waitFor({ state: "detached" });
  // 따라 고칠 것 둘을 닫는다
  await openEditor(page, story.revId, "en");
  await replaceWord(page, "Circulate the cleaning solution for", "the cleaning", "the 80 °C cleaning");
  await waitSaved(page);
  await byId(page, "editor-side-threads").click();
  for (;;) {
    const open = page.locator('article[data-kind="follow_up"][data-state="open"]').first();
    if ((await open.count()) === 0) break;
    const id = (await open.getAttribute("data-testid")).replace("review-card-", "");
    await open.click();
    await byId(page, "review-action-apply-" + id).click();
    await page.waitForFunction((testId) => document.querySelector('[data-testid="' + testId + '"]')?.getAttribute("data-state") !== "open", "review-card-" + id);
  }
  // 바뀐 짝을 AI에 한 번 더
  await openPairs(page);
  await byId(page, "pairs-ai-check").click();
  await waitAiRun(page);

  await openEditor(page);
  let outcome = await pressFreeze(page);
  if (outcome === "ask") outcome = await answerFreeze(page);
  assert(outcome === "frozen", "the freeze ended " + outcome + ": " + (await byId(page, "freeze-blocked").allInnerTexts()).join(" "));
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "editor-save-status", "data-state", "readonly");
  await showLine(page, NEW_SECTION, 6);
  await shoot(page, "frozen", { marks: [byId(page, "revision-state"), byId(page, "pdf-download"), byId(page, "revision-action-publish")], part: [byId(page, "editor-header"), byId(page, "editor-readonly-reason")] });
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), byId(page, "pdf-download").click()]);
  extras.pdfName = download.suggestedFilename();
  const pdf = join(RAW, "revision.pdf");
  await download.saveAs(pdf);
  extras.pdfPages = await shootPdf(pdf, "pdf");
  await page.goto(BASE_URL + "/documents/" + story.docId);
  await byId(page, "next-step").waitFor();
  await shoot(page, "progress", { marks: [byId(page, "step-track"), byId(page, "pdf-download"), byId(page, "equis-open-app"), byId(page, "equis-delay")], part: [byId(page, "step-track"), byId(page, "next-step")] });
}

async function setEquisMode(mode) {
  const response = await fetch("http://127.0.0.1:" + PORTS.equis + "/_mode", { method: "POST", body: JSON.stringify({ mode }) });
  assert(response.ok, "the fake EQUIS did not take the mode " + mode);
}

async function tourPublish() {
  const page = await openAs(AUTHOR);
  await setEquisMode("approved"); // EQUIS에서 5.0이 승인되었다
  await page.goto(BASE_URL + "/documents/" + story.docId);
  await byId(page, "equis-recheck").click();
  await waitAttribute(page, "next-step", "data-step", "publish");
  await shoot(page, "progress-approved", { marks: [byId(page, "next-step"), byId(page, "revision-action-publish")], part: [byId(page, "step-track"), byId(page, "next-step")] });
  await byId(page, "revision-action-publish").click();
  await byId(page, "publish-dialog").waitFor();
  await shoot(page, "publish", { marks: [byId(page, "publish-equis"), joinBoxes([await measure(byId(page, "publish-approved-on")), await measure(byId(page, "publish-effective-on"))]), byId(page, "publish-confirm")], part: [byId(page, "publish-dialog")] });
  await byId(page, "publish-confirm").click();
  await waitAttribute(page, "next-step", "data-step", "done");
  await openEditor(page);
  await byId(page, "published-banner").waitFor();
  await waitAttribute(page, "revision-state", "data-state", "published");
  await byId(page, "editor-source").waitFor();
  await showLine(page, NEW_SECTION, 6);
  await shoot(page, "published", { marks: [byId(page, "published-banner"), byId(page, "revision-action-open_next")], part: [byId(page, "editor-header"), byId(page, "published-banner")] });
  await byId(page, "history-toggle").click();
  await byId(page, "history-panel").waitFor();
  await waitCalm(page);
  await shoot(page, "history", { marks: [byId(page, "history-toggle")], part: [byId(page, "history-toggle"), byId(page, "history-panel")] });

  // 다음 판
  await page.reload();
  await byId(page, "revision-action-open_next").click();
  await byId(page, "next-revision-rev").waitFor();
  await shoot(page, "next-rev", { marks: [byId(page, "next-revision-rev"), byId(page, "next-revision-confirm")], part: [byId(page, "next-revision")] });
  await byId(page, "next-revision-confirm").click();
  await page.waitForURL((url) => /\/revisions\/\d+/.test(url.pathname) && !url.pathname.endsWith("/" + story.revId));
  story.nextRevId = Number(/revisions\/(\d+)/.exec(page.url())[1]);
  await openEditor(page, story.nextRevId);
  await shoot(page, "next", { marks: [byId(page, "revision-state"), findLine(page, 'Rev."6.0"')], part: [byId(page, "editor-header"), byId(page, "editor-source")], pad: { bottom: -330 } });
  await replaceWord(page, "80 ℃ 세척액을 20분", "20", "30");
  await replaceWord(page, "20분보다 짧으면", "20", "30");
  await waitSaved(page);
  const figure = byId(page, "preview-pane").locator("svg.md-flow").first();
  await showLine(page, "flowchart TD", 60);
  await figure.waitFor();
  const frame = await figure.boundingBox();
  await figure.dblclick({ position: { x: frame.width - 4, y: 4 } });
  await byId(page, "flow-dialog").waitFor();
  await byId(page, "flow-box-n5").click();
  await byId(page, "flow-box-text").fill("60 ℃ 이하로 탱크 건조");
  await waitAttribute(page, "flow-canvas", "aria-busy", "false");
  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await waitSaved(page);
  await page.goto(BASE_URL + "/documents/" + story.docId);
  await byId(page, "revision-list").waitFor();
  await shoot(page, "revisions", { marks: [byId(page, "revision-row-" + story.nextRevId), byId(page, "revision-row-" + story.revId)], part: [byId(page, "revision-list")] });
  // 앞 개정과의 비교 — 편집 화면의 ⋯ · 개정 목록 · 이력에서
  await openEditor(page, story.nextRevId);
  await byId(page, "revision-more").click();
  const toCompare = byId(page, "compare-previous-menu");
  await shoot(page, "next-compare", { marks: [byId(page, "revision-more"), toCompare], part: [byId(page, "revision-more"), byId(page, "revision-more-menu")], pad: { left: 330, bottom: 40 } });
  await toCompare.click();
  await byId(page, "compare-old-label").waitFor();
  const changed = page.locator('[data-testid^="compare-block-"][data-status="changed"]', { hasText: "세척액을" }).first();
  await changed.waitFor();
  await changed.evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 330));
  await shoot(page, "compare-words", { marks: [changed], part: [changed], pad: { left: 0, top: 120, right: 0, bottom: 150 } });
  await byId(page, "compare-mode-preview").click();
  const flowRow = page.locator('[data-testid^="compare-block-"]', { has: page.locator("svg.md-flow") }).first();
  await flowRow.locator("svg.md-flow").first().waitFor();
  await flowRow.evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 120));
  await shoot(page, "compare-preview", { marks: [flowRow.locator("g.md-flow-changed").last()], part: [flowRow] });
}

const DUMP_BYTES = [18_402_311, 18_455_902, 18_611_040, 18_790_517, 18_834_226]; // 하루에 하나, 끝이 가장 새것

function seedBackups() {
  writeFileSync(join(BACKUP_DIR, ".alive-sop-md-editor"), ""); // 사이드카가 살아 있다는 표지 — 120초 동안 유효하다
  const hour = Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Seoul", hour: "numeric", hourCycle: "h23" }));
  let day = "";
  for (const [index, bytes] of DUMP_BYTES.entries()) {
    day = formatDay(index - DUMP_BYTES.length + (hour >= 6 ? 1 : 0)); // 오늘 06:00이 지났으면 오늘 것까지
    const path = join(BACKUP_DIR, "sop-md-editor_" + day.replaceAll("-", "") + "-060000.dump");
    writeFileSync(path, "");
    truncateSync(path, bytes);
    utimesSync(path, new Date(day + "T06:00:12+09:00"), new Date(day + "T06:00:12+09:00"));
  }
  const db = new DatabaseSync(DB);
  db.prepare("INSERT OR REPLACE INTO batch_job_runs (job, outcome, ran_at, detail) VALUES ('db_backup', 'success', ?, ?)").run(day + " 06:00:12.000000", "sop-md-editor_" + day.replaceAll("-", "") + "-060000.dump");
  db.close();
}

const TEAMS = [["TEAM-QA1", "QA Team 1", "품질보증1팀", 8], ["TEAM-PROD1", "Production Team 1", "생산1팀", 6], ["TEAM-IT1", "IT Ops Team", "IT운영팀", 2]]; // 사용량 그림에 더할 사람 수
const USES = [["write", 0.55, 7], ["comment", 0.3, 3], ["translate", 0.25, 2], ["check", 0.2, 2], ["suggest", 0.08, 1], ["pdf", 0.25, 2], ["flow", 0.1, 2], ["word", 0.05, 1]]; // 기능 · 그날 쓸 가망 · 많으면 몇 번

// 사용량 — 여덟 주 동안 쓴 것처럼 채운다. 난수의 씨가 같아 늘 같은 그림이 나온다
function seedUsage() {
  let seed = 12;
  const random = () => (seed = (seed * 48_271) % 2_147_483_647) / 2_147_483_647;
  const stamp = (day, hour) => day + " " + String(hour).padStart(2, "0") + ":10:00.000000";
  const db = new DatabaseSync(DB);
  const addPerson = db.prepare("INSERT OR IGNORE INTO employees (login_id, name, korean_name, department, korean_dept, dept_code, active, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 1, 'dev', ?, ?)");
  const addUse = db.prepare("INSERT OR IGNORE INTO usage_days (day, login_id, feature, uses, last_at) VALUES (?, ?, ?, ?, ?)");
  const logins = [AUTHOR, LEAD, REVIEWER];
  db.exec("BEGIN IMMEDIATE");
  for (const [code, name, koreanName, count] of TEAMS) {
    for (let number = 1; number <= count; number += 1) {
      const login = "tour." + code.toLowerCase() + "." + number;
      const at = stamp(formatDay(-90), 9);
      addPerson.run(login, name + " " + number, koreanName + " " + number + "번", name, koreanName, code, at, at);
      logins.push(login);
    }
  }
  for (let back = 1; back < 60; back += 1) {
    const day = formatDay(-back);
    const isWeekend = [0, 6].includes(new Date(day).getUTCDay());
    for (const [order, login] of logins.entries()) {
      if (random() > (isWeekend ? 0.06 : 0.75 - order * 0.02 - back * 0.004)) continue;
      const at = stamp(day, 8 + Math.floor(random() * 10));
      addUse.run(day, login, "open", 1 + Math.floor(random() * 2), at);
      for (const [feature, chance, most] of USES) if (random() < chance) addUse.run(day, login, feature, 1 + Math.floor(random() * most), at);
    }
  }
  db.exec("COMMIT");
  db.close();
}

async function tourAdmin() {
  const page = await openAs(ADMIN);
  const NARROW = { width: 920, height: 820 }; // 반 폭으로 나란히 놓아도 글자가 읽히게
  const openTab = async (name) => {
    await page.goto(BASE_URL + "/admin?area=" + name);
    await waitCalm(page);
  };
  // 직원 동기화가 먼저 — 사람과 사용량이 채워진 뒤에 첫 화면을 찍는다
  await page.setViewportSize(NARROW);
  await openTab("directory");
  await byId(page, "directory-preview-run").click();
  await byId(page, "directory-preview-created").waitFor();
  await waitCalm(page);
  await shoot(page, "admin-directory", { marks: [byId(page, "directory-preview-run"), byId(page, "directory-sync-run"), byId(page, "directory-preview")], part: [byId(page, "admin-directory")] });
  await byId(page, "directory-sync-run").click();
  await byId(page, "directory-result").waitFor();
  seedUsage();
  seedBackups();

  await page.setViewportSize(VIEWPORT);
  await page.goto(BASE_URL + "/admin");
  await byId(page, "admin-overview").waitFor();
  await waitCalm(page);
  await shoot(page, "admin-home", { marks: [byId(page, "admin-attention"), byId(page, "admin-card-usage"), byId(page, "admin-card-equis")], part: [byId(page, "admin-attention"), byId(page, "admin-overview")] });
  await openTab("usage");
  await byId(page, "usage-content").waitFor();
  await waitCalm(page);
  await shoot(page, "admin-usage", { marks: [byId(page, "usage-tile-people"), byId(page, "usage-daily"), byId(page, "usage-features"), byId(page, "usage-departments"), byId(page, "usage-stuck")], part: [byId(page, "admin-usage")] });
  await openTab("templates");
  await byId(page, "admin-kind-SOP").waitFor();
  await byId(page, "template-preview").getByText("목적").first().waitFor();
  await shoot(page, "admin-templates", { marks: [byId(page, "template-mode-form"), page.locator('[data-testid^="template-chapter-guide-0"]').first(), byId(page, "template-preview"), joinBoxes([await measure(byId(page, "template-import")), await measure(byId(page, "template-export"))])], part: [byId(page, "admin-templates")] });
  await byId(page, "template-mode-text").click();
  await byId(page, "template-text").waitFor();
  await shoot(page, "admin-templates-text", { marks: [byId(page, "template-mode-text"), byId(page, "template-text"), byId(page, "template-preview")], part: [byId(page, "admin-templates")] });

  await page.setViewportSize(NARROW);
  await openTab("icons");
  await byId(page, "admin-icon-" + NEW_ICON).hover({ position: { x: 26, y: 20 } }); // 정하는 단추는 타일에 올렸을 때 키 자리에 선다 — 단추가 아니라 그림 위에 둔다
  await shoot(page, "admin-icons", { marks: [byId(page, "icon-promote-" + NEW_ICON), byId(page, "icon-merge-" + NEW_ICON)], part: [byId(page, "admin-icons-list")], keepMouse: true });
  await byId(page, "icon-promote-" + NEW_ICON).click();
  await byId(page, "icon-promote-" + NEW_ICON).waitFor({ state: "detached" });
  await openTab("backups");
  await waitAttribute(page, "backups-state", "data-state", "ready");
  await page.locator('[data-testid^="backups-row-"]').first().hover(); // 다운로드는 줄에 올렸을 때 보인다
  await shoot(page, "admin-backups", { marks: [byId(page, "backups-run"), page.locator('[data-testid^="backups-download-"]').first()], part: [byId(page, "admin-backups")], keepMouse: true });
  await openTab("mail");
  await byId(page, "mail-table").waitFor();
  await shoot(page, "admin-mail", { marks: [byId(page, "mail-test-run"), page.locator('[data-testid^="mail-row-"]').first()], part: [byId(page, "admin-mail")] });
  await openTab("ai");
  await byId(page, "ai-test-run-0").click();
  await byId(page, "ai-test-result-0").getByText("ok").waitFor();
  await waitCalm(page);
  await shoot(page, "admin-ai", { marks: [byId(page, "ai-test-run-0"), byId(page, "ai-copy")], part: [byId(page, "admin-ai")] });
}

// ---------- 차례 ----------

const SCENES = [
  ["home", tourHome],
  ["start", tourStart],
  ["compare", tourCompare],
  ["write", tourWrite],
  ["flow", tourFlow],
  ["links", tourLinks],
  ["langs", tourLangs],
  ["ai", tourAi],
  ["review", tourReview],
  ["freeze", tourFreeze],
  ["publish", tourPublish],
  ["admin", tourAdmin],
];

function getCheckpoint(name) {
  return { db: join(CHECKPOINTS, name + ".db"), notes: join(CHECKPOINTS, name + ".json") };
}

function saveCheckpoint(name) {
  const { db, notes } = getCheckpoint(name);
  rmSync(db, { force: true });
  const source = new DatabaseSync(DB);
  source.exec("VACUUM INTO '" + db.replace(/'/g, "''") + "'");
  source.close();
  writeFileSync(notes, JSON.stringify({ story, shots, extras }));
}

function loadCheckpoint(name) {
  const { db, notes } = getCheckpoint(name);
  assert(existsSync(db) && existsSync(notes), "no checkpoint " + name + " in " + CHECKPOINTS + ": run from the start with the same TOUR_WORK first");
  copyFileSync(db, DB);
  const kept = JSON.parse(readFileSync(notes, "utf8"));
  Object.assign(story, kept.story);
  Object.assign(shots, kept.shots);
  Object.assign(extras, kept.extras);
}

function findScene(name) {
  const index = SCENES.findIndex(([scene]) => scene === name);
  assert(index >= 0, "no scene " + name + ": " + SCENES.map(([scene]) => scene).join(", "));
  return index;
}

async function main() {
  const from = process.env.FROM ? findScene(process.env.FROM) : 0;
  const until = process.env.UNTIL ? findScene(process.env.UNTIL) : SCENES.length - 1;
  const isFresh = !process.env.FROM;
  if (isFresh) for (const folder of [MAIL_DIR, BACKUP_DIR]) rmSync(folder, { recursive: true, force: true }); // 같은 폴더로 다시 찍으면 앞의 메일이 먼저 잡힌다
  for (const folder of [RAW, PAGE_IMG, WORK, CHECKPOINTS, MAIL_DIR, BACKUP_DIR]) mkdirSync(folder, { recursive: true });
  await checkPorts();
  for (const signal of ["SIGINT", "SIGTERM"]) process.once(signal, () => { stopServers(); process.exit(130); });
  if (isFresh) rmSync(DB, { force: true });
  else loadCheckpoint(from === 0 ? "seed" : SCENES[from - 1][0]);
  let failure = null;
  browser = await chromium.launch({ channel: "chrome", headless: process.env.HEADED !== "1" });
  try {
    await startServers();
    if (isFresh) {
      await makeArt();
      await seedLibrary();
      saveCheckpoint("seed");
    }
    for (const [name, run] of SCENES.slice(from, until + 1)) {
      console.log(name);
      try {
        await run();
      } catch (error) {
        for (const [loginId, { page }] of people) await page.screenshot({ path: join(RAW, "FAIL-" + name + "-" + loginId + ".png") }).catch(() => undefined); // 못 찍으면 까닭만 남긴다
        throw new Error("scene " + name + ": " + error.message, { cause: error });
      }
      saveCheckpoint(name);
    }
    await writeImages();
    console.log("made " + Object.keys(shots).length + " pictures in " + PAGE_IMG);
    if (process.env.MANUAL === "1") copyManualImages();
  } catch (error) {
    failure = error;
    console.log("FAIL " + error.message);
    process.exitCode = 1;
  }
  if (process.env.KEEP === "1") {
    console.log("servers stay up (" + BASE_URL + ", DB " + DB + ") — stop with Ctrl+C");
    await new Promise(() => undefined);
  }
  await browser.close();
  stopServers();
  fakeAi?.close();
  if (failure) console.log("the servers' logs and the DB are in " + WORK);
}

await main();
