// 원래 Word의 글꼴이 이 컴퓨터에 없을 때 대신할 글꼴 — 같은 갈래(고딕 · 명조 · 고정폭)이고 폭이 비슷한 것부터. 회사 PC(Windows)에는 거의 다 있지만, 없으면 브라우저가 갈래를 가리지 않고 골라
// 명조 문서가 고딕으로 보이고 줄이 딴 데서 넘어간다. 글꼴 파일은 받지 않는다 — 이름만 이어 적는다.

type FontKind = "gothic" | "myeongjo" | "mono";

// 폭을 맞춰 만든 글꼴(Liberation · Carlito · Caladea)이 먼저다 — 글자마다 폭이 같아 줄이 같은 데서 넘어간다
const SIMILAR: Record<string, readonly string[]> = {
  "times new roman": ["Liberation Serif", "Tinos", "Times"],
  arial: ["Liberation Sans", "Arimo", "Helvetica"],
  helvetica: ["Arial", "Liberation Sans"],
  calibri: ["Carlito"],
  cambria: ["Caladea"],
  "courier new": ["Liberation Mono", "Cousine", "Courier"],
};
const KOREAN: Record<FontKind, readonly string[]> = {
  gothic: ["Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", "Noto Sans KR", "Noto Sans CJK KR"],
  myeongjo: ["Batang", "바탕", "AppleMyungjo", "Nanum Myeongjo", "Noto Serif KR", "Noto Serif CJK KR"],
  mono: ["GulimChe", "굴림체", "D2Coding", "Noto Sans Mono CJK KR"],
};
const GENERIC: Record<FontKind, string> = { gothic: "sans-serif", myeongjo: "serif", mono: "monospace" };

const SYMBOL_RE = /wingdings|webdings|symbol/i; // 글자가 아니라 그림이다 — 딴 글꼴로 그리면 틀린 글자가 된다
const MONO_RE = /체$|che$|courier|consolas|mono|coding/i; // 굴림체 · BatangChe … — 뒤에 "체"가 붙은 한글 글꼴은 폭이 모두 같다
const MYEONGJO_RE = /명조|바탕|궁서|신명|batang|myeongjo|myungjo|gungsuh|serif|roman|cambria|georgia|garamond|palatino|mincho|ming|song/i;

function pickKind(name: string): FontKind {
  if (MONO_RE.test(name)) return "mono";
  return MYEONGJO_RE.test(name) && !/sans/i.test(name) ? "myeongjo" : "gothic";
}

const known = new Map<string, string>(); // 문단마다 적힌 글꼴이 몇 가지뿐이다

/** CSS font-family 글에 대신할 글꼴을 이어 적는다 — 한글은 맨 뒤에 적힌 것(동아시아 글꼴)의 갈래를 따른다 */
export function addFallbacks(families: string): string {
  const found = known.get(families);
  if (found !== undefined) return found;
  const names = families.split(",").map((name) => name.trim().replace(/^["']|["']$/g, "")).filter((name) => name !== "");
  const last = names.at(-1);
  const kind = last === undefined ? null : pickKind(last);
  const isSymbol = names.some((name) => SYMBOL_RE.test(name));
  const all = kind === null || isSymbol ? [] : [...names.flatMap((name) => [name, ...(SIMILAR[name.toLowerCase()] ?? [])]), ...KOREAN[kind]];
  const written = kind === null || isSymbol ? families : [...Array.from(new Set(all), (name) => JSON.stringify(name)), GENERIC[kind]].join(", ");
  known.set(families, written);
  return written;
}
