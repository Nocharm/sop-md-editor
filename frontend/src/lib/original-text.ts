// 원본 Word의 문단마다 글만 읽기 — 서버의 보기용 사본을 그리지 않고 읽어, 출력물(PDF)에 찍힌 글과 맞출 재료를 준다(print-match). React 없음.
// 사본을 쓰는 까닭: 자동 번호가 글로 적혀 있고 변경 추적 · 숨긴 글 · 필드를 서버가 이미 가려, 종이에 찍히는 글 그대로다. 문단 번호(책갈피 p<n>)도 블록의 표(marks)와 같은 것이다.
// 읽는 것은 그리개(docx-preview)의 읽기까지 — 그리는 것보다 훨씬 빠르다. 그리개는 import()로만 부른다(eslint.config.mjs가 막는다).
import type { WordParagraph } from "./print-match";

/** 그리개가 읽은 나무에서 쓰는 것만 — 꾸러미에 형이 없다 */
interface WordNode {
  type: string;
  text?: string;
  name?: string; // 책갈피
  char?: number; // 기호
  children?: WordNode[];
}

interface ParsedWord {
  documentPart: { body: WordNode };
  parts: { rootElement?: WordNode }[];
}

export interface OriginalText {
  paragraphs: WordParagraph[]; // 문서 차례
  margins: string[]; // 머리말 · 꼬리말의 문단 글
}

function readText({ type, text, char, children = [] }: WordNode): string {
  if (type === "text") return text ?? "";
  if (type === "symbol") return String.fromCharCode(char ?? 0);
  if (type === "tab" || type === "break") return " ";
  return children.map(readText).join("");
}

function readMark({ children = [] }: WordNode): number | null {
  const mark = children.find(({ type, name }) => type === "bookmarkStart" && /^p\d+$/.test(name ?? ""));
  return mark?.name ? Number(mark.name.slice(1)) : null;
}

export async function readOriginalText(file: Blob): Promise<OriginalText> {
  const [{ parseAsync }, data] = await Promise.all([import("docx-preview"), file.arrayBuffer()]);
  const { documentPart, parts } = (await parseAsync(data)) as ParsedWord;
  const paragraphs: WordParagraph[] = [];
  let tableCount = 0;

  function collect(node: WordNode, tables: readonly number[]): void {
    if (node.type === "paragraph") {
      const number = readMark(node);
      if (number !== null) paragraphs.push({ number, text: readText(node), tables });
      return;
    }
    const inside = node.type === "table" ? [...tables, (tableCount += 1)] : tables;
    for (const child of node.children ?? []) collect(child, inside);
  }

  collect(documentPart.body, []);
  const margins = parts.flatMap(({ rootElement }) => (rootElement?.type === "header" || rootElement?.type === "footer" ? listParagraphTexts(rootElement) : []));
  return { paragraphs, margins };
}

function listParagraphTexts(node: WordNode): string[] {
  return node.type === "paragraph" ? [readText(node)] : (node.children ?? []).flatMap(listParagraphTexts);
}
