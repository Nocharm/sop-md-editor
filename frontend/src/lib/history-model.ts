// 판 사건의 payload를 사람이 읽을 말로 — 차수 번호와 한 일, 어느 언어의 의견인지, 열린 채 남은 의견 수, Word를 다시 들여온 갈래, 되돌린 글이 어느 Word의 것인지. 모르는 꼴이면 비워 사건 이름만 보인다(서버가 먼저 올라간 때).
import type { DocLang } from "./api-documents";
import type { RevisionEvent } from "./api-revisions";
import type { TileTone } from "@/components/ui/icon-tile";
import type { IconName } from "@/components/ui/icons";

import { MESSAGES, type Translate } from "./i18n-messages";

export interface EventDetail {
  text: string | null; // 사건 이름 뒤에 붙인다
  thread: { lang: DocLang; id: number } | null; // 검토 화면의 그 의견으로 가는 고리
}

const NO_DETAIL: EventDetail = { text: null, thread: null };

const EVENT_LOOKS: Record<string, readonly [IconName, TileTone]> = {
  created: ["plus", "plain"],
  restore: ["undo", "plain"],
  author: ["person", "plain"],
  language: ["translate", "plain"],
  import: ["word", "plain"],
  import_confirm: ["compare", "ok"],
  review_round: ["people", "plain"],
  review_accept: ["check", "ok"],
  review_unaccept: ["undo", "warn"],
  freeze: ["lock", "accent"],
  unfreeze: ["undo", "warn"],
  publish: ["upload", "ok"],
};

/** 사건의 그림과 색 — 모르는 사건이면(서버가 먼저 올라간 때) 시계 */
export function pickEventLook(kind: string): readonly [IconName, TileTone] {
  return EVENT_LOOKS[kind] ?? ["clock", "plain"];
}

function readRoundText({ round_no: no, action }: RevisionEvent["payload"], t: Translate): string | null {
  if (typeof no !== "number") return null;
  const key = `history.event.round.${String(action)}`;
  return t(key in MESSAGES.en ? key : "history.event.round", { no });
}

export function describeEvent({ kind, payload }: RevisionEvent, t: Translate): EventDetail {
  if (kind === "review_round") return { ...NO_DETAIL, text: readRoundText(payload, t) };
  if (kind === "review_accept" || kind === "review_unaccept") {
    const { lang, thread_id: id } = payload;
    if ((lang === "en" || lang === "ko") && typeof id === "number") return { text: t(`lang.${lang}`), thread: { lang, id } };
  }
  if (kind === "freeze") {
    const { open_thread_ids: ids } = payload;
    if (Array.isArray(ids) && ids.length > 0) return { ...NO_DETAIL, text: t("history.event.open-threads", { n: ids.length }) };
  }
  if (kind === "publish" && typeof payload.approved_on === "string" && typeof payload.effective_on === "string") {
    return { ...NO_DETAIL, text: t("revision.dates", { approved: payload.approved_on, effective: payload.effective_on }) };
  }
  if (kind === "import" && (payload.mode === "replace" || payload.mode === "next")) return { ...NO_DETAIL, text: t(`history.event.import.${payload.mode}`) };
  // 지금 글과 다른 Word의 글로 되돌렸을 때만 import_id가 있다 — 들여오기 전의 글이면 null
  if (kind === "restore" && "import_id" in payload) return { ...NO_DETAIL, text: t(payload.import_id === null ? "history.event.restore.before-import" : "history.event.restore.import") };
  return NO_DETAIL;
}
