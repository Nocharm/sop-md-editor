// 아이콘 고르기 창 — 사전을 한국어 · 영어 이름이나 키로 걸러 고르면 원문에 :icon[키]. 임시 아이콘은 점선 테, 합쳐진 아이콘은 목록에 없고 그 키로 찾으면 끝 아이콘이 나온다.
// 찾는 아이콘이 없으면 새로 등록하는 창으로(icon-register-dialog).
"use client";

import Image from "next/image";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { listIcons } from "@/lib/api-media";
import { buildIconImagePath } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { findIconChoices, type IconChoice } from "@/lib/insert-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useMediaUrl, type MediaLoader } from "@/lib/use-media-blobs";

const ICON_SIZE = 20; // px — 목록 한 줄 글 높이에 맞춘 h-5

interface IconPickerProps {
  loader: MediaLoader;
  onPick: (key: string) => void;
  onRegister: () => void;
  onClose: () => void;
}

export function IconPicker({ loader, onPick, onRegister, onClose }: IconPickerProps) {
  const t = useT();
  const [query, setQuery] = useState("");
  const { data, error } = useApiResource("icons", listIcons);
  const choices = data ? findIconChoices(data, query) : [];

  return (
    <Modal
      title={t("icon-picker.title")}
      onClose={onClose}
      testId="icon-picker"
      footer={
        <Button data-testid="icon-register-open" onClick={onRegister}>
          {t("icon-picker.register")}
        </Button>
      }
    >
      <input
        data-testid="icon-picker-search"
        type="search"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder={t("icon-picker.search")}
        aria-label={t("icon-picker.search")}
        className="mb-3 h-8 w-full rounded-md border border-line-2 px-2 text-sm"
      />
      {error ? (
        <p data-testid="icon-picker-error" role="status" className="text-sm text-danger">
          {describeApiError(error, t)}
        </p>
      ) : !data ? (
        <p className="text-sm text-ink-3">{t("common.loading")}</p>
      ) : choices.length === 0 ? (
        <p data-testid="icon-picker-empty" className="text-sm text-ink-3">
          {t("icon-picker.empty")}
        </p>
      ) : (
        <ul className="grid max-h-[50vh] grid-cols-2 gap-1 overflow-auto">
          {choices.map((choice) => (
            <li key={choice.icon.key}>
              <IconChoiceButton choice={choice} loader={loader} onPick={onPick} />
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

interface IconChoiceButtonProps {
  choice: IconChoice;
  loader: MediaLoader;
  onPick: (key: string) => void;
}

function IconChoiceButton({ choice: { icon, via }, loader, onPick }: IconChoiceButtonProps) {
  const t = useT();
  const url = useMediaUrl(loader, buildIconImagePath(icon.key));
  const isProvisional = icon.status === "provisional";
  return (
    <button
      type="button"
      data-testid={`icon-picker-item-${icon.key}`}
      onClick={() => onPick(icon.key)}
      className={`flex w-full items-center gap-2 rounded-md border px-2 py-1 text-left text-sm hover:bg-hover ${isProvisional ? "border-dashed border-line-2" : "border-transparent"}`}
    >
      {/* 이름이 옆에 있어 그림은 꾸밈. blob: 주소라 next/image가 최적화 없이 그대로 쓴다 */}
      {url ? <Image src={url} alt="" width={ICON_SIZE} height={ICON_SIZE} className="h-5 w-5 shrink-0 object-contain" /> : <span className="h-5 w-5 shrink-0" />}
      <span className="min-w-0">
        <span className="block truncate">
          {icon.name_ko} · {icon.name_en}
        </span>
        <span className="block truncate font-mono text-xs text-ink-3">
          {icon.key}
          {isProvisional ? ` · ${t("icon-picker.provisional")}` : ""}
          {via ? ` · ${t("icon-picker.merged-from", { key: via })}` : ""}
        </span>
      </span>
    </button>
  );
}
