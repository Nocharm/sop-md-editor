// 흐름도 오른쪽 칸 — 고른 상자의 종류 · 글 · 문서 안 링크 · 나가는 화살표(글 · 도착 상자 · 사이에 끼우기 · 지우기) · 다음 상자 · 잇기 · 지우기. 아무것도 안 골랐으면 상자 목록(적힌 차례) · 방향.
// 그림을 끌지 않고 이 칸만으로도 다 그릴 수 있다. 칸은 받은 그래프를 보이고 고침을 부탁하기만 한다 — 그래프와 되돌리기는 flow-dialog가 든다.
"use client";

import { useImperativeHandle, useRef, useState, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Select } from "@/components/ui/select";
import type { FlowArrow, FlowBox, FlowDirection, FlowGraph } from "@/lib/api-flowchart";
import { FLOW_KINDS, listOutgoing, MAX_FLOW_TEXT_LENGTH, type BoxPatch, type OutgoingArrow } from "@/lib/flow-model";
import { useT, type Translate } from "@/lib/i18n";
import { describePlace, type LinkPlaces } from "@/lib/link-model";

const DIRECTIONS: readonly FlowDirection[] = ["TD", "LR"];
const FIELD_CLASS = "w-full min-w-0 rounded-md border border-line-2 bg-surface px-2";
const ICON_BUTTON_CLASS = "inline-flex size-7 shrink-0 items-center justify-center rounded-md text-ink-2 hover:bg-hover";

export interface FlowInspectorHandle {
  focusText: (options?: { isReplacing: boolean }) => void; // 고른 상자의 글 칸 — isReplacing이면 글을 모두 골라 바로 갈아 쓰게
  focusArrow: (index: number) => void; // 그 화살표(graph.arrows의 자리)의 글 칸
  focusLink: () => void; // 고른 상자의 링크 — 고르는 창을 닫은 뒤
}

interface InspectorActions {
  onSelectArrow: (index: number) => void;
  onUpdateBox: (patch: BoxPatch) => void;
  onLink: () => void; // 링크를 고르는 창을 연다
  onUpdateArrow: (index: number, patch: Partial<Pick<FlowArrow, "target" | "text">>) => void;
  onInsertOnArrow: (index: number) => void;
  onDeleteArrow: (index: number) => void;
  onAddNext: () => void;
  onConnect: (target: string) => void;
  onDeleteBox: () => void;
}

interface FlowInspectorProps extends InspectorActions {
  handleRef: Ref<FlowInspectorHandle>;
  graph: FlowGraph;
  places: LinkPlaces; // 상자의 링크가 갈 수 있는 곳
  boxId: string | null;
  arrowIndex: number | null; // 고른 화살표 — 그 줄에 표시
  onSelectBox: (id: string) => void;
  onDirection: (direction: FlowDirection) => void;
  onReturn: () => void; // 이 칸의 처음에서 Shift+Tab — 그림의 고른 상자로(그냥 두면 그림의 마지막 상자가 골라진다)
}

/** 목록 · 고르기에 쓰는 상자 이름 — 글의 첫 줄, 글이 없으면 그렇다고 하고 id를 붙인다 */
function describeBox({ id, text }: FlowBox, t: Translate): string {
  return text.split("\n").find((line) => line.trim() !== "")?.trim() ?? `${t("flow.no-text")} ${id}`;
}

export function FlowInspector({ handleRef, graph, places, boxId, arrowIndex, onSelectBox, onDirection, onReturn, ...actions }: FlowInspectorProps) {
  const t = useT();
  const root = useRef<HTMLDivElement | null>(null);
  const box = graph.boxes.find(({ id }) => id === boxId);

  useImperativeHandle(handleRef, () => {
    function focusField(field: HTMLTextAreaElement | HTMLInputElement | null | undefined, isReplacing: boolean) {
      field?.focus();
      field?.setSelectionRange(isReplacing ? 0 : field.value.length, field.value.length);
    }
    return {
      focusText: ({ isReplacing } = { isReplacing: false }) => focusField(root.current?.querySelector("textarea"), isReplacing),
      focusArrow: (index) => focusField(root.current?.querySelector<HTMLInputElement>(`[data-arrow="${index}"] input`), true),
      focusLink: () => root.current?.querySelector<HTMLElement>(LINK_BUTTON)?.focus(),
    };
  }, []);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Tab" || !event.shiftKey || !box || event.target !== root.current?.querySelector("button")) return;
    event.preventDefault();
    onReturn();
  }

  return (
    <div
      ref={root}
      role="region"
      aria-label={t(box ? "flow.inspector" : "flow.box-list")}
      data-testid="flow-inspector"
      onKeyDown={handleKeyDown}
      className="flex min-h-0 min-w-0 flex-col gap-3.5 overflow-auto border-l border-line bg-surface p-4 text-sm"
    >
      {box ? (
        <PickedBox key={box.id} graph={graph} places={places} box={box} arrowIndex={arrowIndex} {...actions} />
      ) : (
        <WholeChart graph={graph} onSelectBox={onSelectBox} onDirection={onDirection} />
      )}
    </div>
  );
}

const CAPTION_CLASS = "text-xs font-medium text-ink-2";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className={CAPTION_CLASS}>{label}</span>
      {children}
    </label>
  );
}

const LINK_BUTTON = "[data-box-link]"; // 링크를 고르는 단추 — 링크가 있든 없든 하나다

interface BoxLinkProps {
  box: FlowBox;
  places: LinkPlaces;
  onLink: () => void;
  onRemove: () => void;
}

/** 상자의 문서 안 링크 — 없으면 다는 단추, 있으면 어디로 가는지(누르면 바꾼다)와 떼는 단추 */
function BoxLink({ box, places, onLink, onRemove }: BoxLinkProps) {
  const t = useT();
  const root = useRef<HTMLDivElement | null>(null);
  const place = box.link === null ? null : describePlace(places, box.link, t);

  function handleRemove() {
    flushSync(onRemove);
    root.current?.querySelector<HTMLElement>(LINK_BUTTON)?.focus(); // 누른 단추가 사라진다
  }

  return (
    <div ref={root} className="flex flex-col gap-1">
      <p className={CAPTION_CLASS}>{t("flow.link")}</p>
      {place === null ? (
        <Button data-testid="flow-box-link" data-box-link="" className="gap-1.5" onClick={onLink}>
          <Icon name="link" />
          {t("insert.link")}
        </Button>
      ) : (
        <div className="flex items-center gap-1 rounded-md border border-line-2 py-0.5 pr-0.5">
          <button
            type="button"
            data-testid="flow-box-link"
            data-box-link=""
            title={`${place.text} - ${t("flow.link-change")}`}
            onClick={onLink}
            className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1 text-left hover:underline"
          >
            <Icon name="link" className="text-ink-3" />
            <span className={`min-w-0 truncate ${place.isMissing ? "text-danger" : ""}`}>{place.text}</span>
          </button>
          <button type="button" data-testid="flow-box-link-remove" title={t("flow.link-remove")} aria-label={t("flow.link-remove")} onClick={handleRemove} className={ICON_BUTTON_CLASS}>
            <Icon name="close" />
          </button>
        </div>
      )}
    </div>
  );
}

interface PickedBoxProps extends InspectorActions {
  graph: FlowGraph;
  places: LinkPlaces;
  box: FlowBox;
  arrowIndex: number | null;
}

function PickedBox({ graph, places, box, arrowIndex, onUpdateBox, onLink, onAddNext, onConnect, onDeleteBox, ...arrowActions }: PickedBoxProps) {
  const t = useT();
  const [target, setTarget] = useState(""); // 이을 상자 — 고른 상자가 바뀌면(key) 처음으로
  const targetRef = useRef<HTMLSelectElement | null>(null);
  const outgoing = listOutgoing(graph, box.id);
  const others = graph.boxes.filter(({ id }) => id !== box.id);

  function handleConnect() {
    if (target === "") {
      targetRef.current?.focus(); // 막힌 단추 대신 무엇이 모자란지로 — 막으면 글쇠로 누르던 포커스를 잃는다
      return;
    }
    setTarget("");
    onConnect(target);
  }

  return (
    <>
      <h3 className="font-semibold">{t("flow.inspector")}</h3>
      <div className="flex flex-col gap-1">
        <p className={CAPTION_CLASS}>{t("flow.box-kind")}</p>
        <div role="group" aria-label={t("flow.box-kind")} className="flex divide-x divide-line-2 overflow-hidden rounded-md border border-line-2">
          {FLOW_KINDS.map((kind) => (
            <button
              key={kind}
              type="button"
              data-testid={`flow-box-kind-${kind}`}
              aria-pressed={box.kind === kind}
              onClick={() => onUpdateBox({ kind })}
              className="h-8 min-w-0 flex-1 px-1.5 whitespace-nowrap text-ink-2 hover:bg-hover aria-pressed:bg-accent-soft aria-pressed:font-medium aria-pressed:text-accent-soft-ink"
            >
              {t(`flow.kind.${kind}`)}
            </button>
          ))}
        </div>
      </div>
      <Field label={t("flow.box-text")}>
        <textarea
          data-testid="flow-box-text"
          value={box.text}
          maxLength={MAX_FLOW_TEXT_LENGTH}
          rows={3}
          onChange={(event) => onUpdateBox({ text: event.target.value })}
          className={`${FIELD_CLASS} field-sizing-content max-h-40 min-h-18 resize-none py-1.5 [overflow-wrap:anywhere]`}
        />
      </Field>
      <BoxLink box={box} places={places} onLink={onLink} onRemove={() => onUpdateBox({ link: null })} />
      <div className="flex flex-col gap-1.5">
        <p className={CAPTION_CLASS}>{t("flow.arrows")}</p>
        {outgoing.length === 0 ? <p className="text-xs text-ink-3">{t("flow.arrows-none")}</p> : null}
        {outgoing.length > 0 ? (
          <ul className="flex flex-col gap-1.5">
            {outgoing.map((item, position) => (
              <ArrowRow key={position} item={item} position={position} graph={graph} box={box} isPicked={item.index === arrowIndex} {...arrowActions} />
            ))}
          </ul>
        ) : null}
        <Button data-testid="flow-next-box" className="gap-1.5" onClick={onAddNext}>
          <Icon name="plus" />
          {t("flow.next-box")}
        </Button>
      </div>
      <div className="flex items-end gap-1.5">
        <div className="min-w-0 flex-1">
          <Field label={t("flow.connect-target")}>
            <Select ref={targetRef} data-testid="flow-connect-target" value={target} onChange={setTarget} options={[{ value: "", label: t("flow.connect-choose") }, ...others.map((other) => ({ value: other.id, label: describeBox(other, t), icon: `flow-${other.kind}` as const }))]} />
          </Field>
        </div>
        <Button data-testid="flow-connect" onClick={handleConnect}>
          {t("flow.connect")}
        </Button>
      </div>
      <Button data-testid="flow-box-delete" className="self-start" onClick={onDeleteBox}>
        {t("flow.box-delete")}
      </Button>
    </>
  );
}

interface ArrowRowProps extends Pick<InspectorActions, "onSelectArrow" | "onUpdateArrow" | "onInsertOnArrow" | "onDeleteArrow"> {
  item: OutgoingArrow;
  position: number; // 이 상자에서 나가는 몇째(0부터) — testid
  graph: FlowGraph;
  box: FlowBox;
  isPicked: boolean;
}

function ArrowRow({ item: { arrow, index }, position, graph, box, isPicked, onSelectArrow, onUpdateArrow, onInsertOnArrow, onDeleteArrow }: ArrowRowProps) {
  const t = useT();
  const targets = graph.boxes.filter(({ id }) => id !== box.id || id === arrow.target); // 자기 자신은 이미 그렇게 적힌 화살표에만
  const goal = graph.boxes.find(({ id }) => id === arrow.target);
  const name = goal ? describeBox(goal, t) : arrow.target;

  return (
    <li
      data-testid={`flow-arrow-${position}`}
      data-arrow={index}
      aria-current={isPicked ? "true" : undefined}
      onFocus={() => onSelectArrow(index)}
      className="flex flex-col gap-1.5 rounded-md border border-line-2 p-2 aria-[current=true]:border-accent"
    >
      <div className="flex items-start gap-1">
        {/* 답은 한 줄이다 — 여러 줄 칸이면 한글을 치다 누른 Enter가 빈 줄을 남긴다. 원문에 이미 있는 줄바꿈은 빈칸으로 보이고, 고치기 전에는 그대로다 */}
        <input
          data-testid={`flow-arrow-text-${position}`}
          aria-label={t("flow.arrow-text", { box: name })}
          placeholder={t(box.kind === "decision" ? "flow.arrow-answer" : "flow.arrow-placeholder")}
          value={arrow.text.replaceAll("\n", " ")}
          maxLength={MAX_FLOW_TEXT_LENGTH}
          onChange={(event) => onUpdateArrow(index, { text: event.target.value })}
          className={`${FIELD_CLASS} h-7`}
        />
        <button type="button" data-testid={`flow-arrow-insert-${position}`} title={t("flow.arrow-insert")} aria-label={t("flow.arrow-insert-to", { box: name })} onClick={() => onInsertOnArrow(index)} className={ICON_BUTTON_CLASS}>
          <Icon name="plus" />
        </button>
        <button type="button" data-testid={`flow-arrow-delete-${position}`} title={t("flow.arrow-delete")} aria-label={t("flow.arrow-delete-to", { box: name })} onClick={() => onDeleteArrow(index)} className={ICON_BUTTON_CLASS}>
          <Icon name="close" />
        </button>
      </div>
      <div className="flex items-center gap-1.5">
        <Icon name="arrow-right" className="text-ink-3" />
        <Select
          size="sm"
          className="flex-1"
          data-testid={`flow-arrow-target-${position}`}
          aria-label={t("flow.arrow-target")}
          value={arrow.target}
          onChange={(value) => onUpdateArrow(index, { target: value })}
          options={targets.map((other) => ({ value: other.id, label: describeBox(other, t), icon: `flow-${other.kind}` as const }))}
        />
      </div>
    </li>
  );
}

interface WholeChartProps {
  graph: FlowGraph;
  onSelectBox: (id: string) => void;
  onDirection: (direction: FlowDirection) => void;
}

function WholeChart({ graph, onSelectBox, onDirection }: WholeChartProps) {
  const t = useT();
  return (
    <>
      <div className="flex flex-col gap-1">
        <h3 className="font-semibold">{t("flow.box-list")}</h3>
        {/* 상자가 많아도 아래의 방향 · 쓰는 법이 보이게 목록만 굴린다 */}
        <ol data-testid="flow-box-list" className="-mx-1.5 flex max-h-72 flex-col overflow-auto">
          {graph.boxes.map((box) => (
            <li key={box.id}>
              <button type="button" data-testid={`flow-box-list-${box.id}`} onClick={() => onSelectBox(box.id)} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-hover">
                <Icon name={`flow-${box.kind}`} className="text-ink-3" />
                <span className="sr-only">{t(`flow.kind.${box.kind}`)}</span>
                <span className="min-w-0 truncate" title={box.text}>
                  {describeBox(box, t)}
                </span>
              </button>
            </li>
          ))}
        </ol>
      </div>
      <Field label={t("flow.direction")}>
        <Select
          data-testid="flow-direction"
          value={graph.direction}
          onChange={(value) => {
            const direction = DIRECTIONS.find((each) => each === value);
            if (direction) onDirection(direction);
          }}
          options={DIRECTIONS.map((direction) => ({ value: direction, label: t(`flow.direction.${direction}`) }))}
        />
      </Field>
    </>
  );
}
