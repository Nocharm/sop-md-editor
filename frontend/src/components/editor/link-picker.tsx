// 문서 안 링크 고르기 창 — 보인 미리보기의 제목 · 단계 · 표 · 그림 · 흐름도를 번호의 앞부분이나 낱말로 걸러 고른다(설계 S13). 원문에 넣을 때와 흐름도 상자에 달 때 함께 쓴다.
// 목록은 열린 동안에도 살아 있다 — 방금 저장해 표지가 붙은 문단은 새 미리보기가 오면 나타난다. 글쇠: ↑ ↓ 고르기 · Enter 넣기.
"use client";

import { useId, useRef, useState, type KeyboardEvent } from "react";

import { Icon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import type { LinkTarget } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { filterLinkTargets, TARGET_ICONS } from "@/lib/link-model";
import { useMountFocus } from "@/lib/use-mount-focus";

const SHOWN_TARGETS = 200; // 목록에 그리는 수 — 긴 문서는 단계가 천 개를 넘어, 칠 때마다 다 그리면 글쇠가 밀린다

/** 고른 줄이 바뀌면 보이는 곳으로 — 함수가 모듈에 하나라 다시 그릴 때는 불리지 않는다 */
function keepInView(element: HTMLElement | null): void {
  element?.scrollIntoView?.({ block: "nearest" }); // jsdom에는 없다
}

interface LinkPickerProps {
  targets: readonly LinkTarget[];
  onPick: (target: LinkTarget) => void;
  onClose: () => void;
}

export function LinkPicker({ targets, onPick, onClose }: LinkPickerProps) {
  const t = useT();
  const listId = useId();
  const search = useRef<HTMLInputElement | null>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  useMountFocus(() => search.current?.focus());
  const found = filterLinkTargets(targets, query);
  const shown = found.slice(0, SHOWN_TARGETS);
  const at = Math.min(active, shown.length - 1);

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return; // 한글을 만드는 중의 Enter
    if (event.key === "Enter" && shown[at]) onPick(shown[at]);
    else if (event.key === "ArrowDown") setActive(Math.min(at + 1, shown.length - 1));
    else if (event.key === "ArrowUp") setActive(Math.max(at - 1, 0));
    else return;
    event.preventDefault();
  }

  return (
    <Modal title={t("doc-link.title")} onClose={onClose} testId="doc-link-picker">
      <input
        ref={search}
        data-testid="doc-link-search"
        type="search"
        role="combobox"
        aria-expanded="true"
        aria-controls={listId}
        aria-activedescendant={shown[at] ? `${listId}-${shown[at].id}` : undefined}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
        }}
        onKeyDown={handleKeyDown}
        placeholder={t("doc-link.search")}
        aria-label={t("doc-link.search")}
        className="mb-3 h-8 w-full rounded-md border border-line-2 px-2 text-sm"
      />
      {shown.length === 0 ? (
        <p data-testid="doc-link-empty" className="text-sm text-ink-3">
          {t(targets.length === 0 ? "doc-link.none" : "doc-link.empty")}
        </p>
      ) : (
        <ul id={listId} role="listbox" aria-label={t("doc-link.title")} className="flex max-h-[50vh] flex-col overflow-auto">
          {shown.map((target, index) => (
            <li
              key={target.id}
              ref={index === at ? keepInView : undefined}
              id={`${listId}-${target.id}`}
              role="option"
              aria-selected={index === at}
              data-testid={`doc-link-option-${target.id}`}
              onClick={() => onPick(target)}
              className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-hover aria-selected:bg-accent-soft"
            >
              <span title={t(`doc-link.kind.${target.kind}`)} className="flex shrink-0 text-ink-3">
                <Icon name={TARGET_ICONS[target.kind]} />
              </span>
              <span className="sr-only">{t(`doc-link.kind.${target.kind}`)}</span>
              {target.label ? <span className="shrink-0 font-medium text-accent tabular-nums">{target.label}</span> : null}
              <span className="min-w-0 truncate" title={target.text}>
                {target.text}
              </span>
            </li>
          ))}
        </ul>
      )}
      {found.length > shown.length ? <p className="mt-2 text-xs text-ink-3">{t("doc-link.more", { n: found.length - shown.length })}</p> : null}
    </Modal>
  );
}
