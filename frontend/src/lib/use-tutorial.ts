// 튜토리얼의 진행 — 연습 문서를 보는 동안 화면을 조금씩 읽어, 할 일이 됐으면 다음 단계로 넘기고 밝힐 곳과 카드의 자리를 잰다. 어디까지 했는지(장면)는 그 사람의 설정에 있고(me-store), 장면 안의 단계는 이 화면이 든다.
"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from "react";

import type { TutorialPlace } from "./api-me";
import { settlePractice } from "./api-practice";
import { changePreferences } from "./me-store";
import { placeCard, type Box } from "./tutorial-place";
import { buildStepHref, getStepLang, isAt, isInPractice, listScenes, readStepScreen, type StepStart, type TutorialScene, type TutorialStep } from "./tutorial-scenes";
import { findEditor, findHost, findTarget, readFacts, revealTargets, showBlock } from "./tutorial-screen";
import { useIntervalWhile } from "./use-interval";
import { useMe } from "./use-me";

const TICK_MS = 150; // 화면을 읽는 간격 — 늘리면 카드가 늦게 따라온다
const CARD_SIZE = { width: 340, height: 230 }; // px — 아직 그려지지 않았을 때

export interface TutorialSpot {
  host: Element;
  ring: Box | null;
  card: { left: number; top: number };
  isAway: boolean; // 이 단계를 하는 화면이 아니다
  isDetour: boolean;
}

export interface Tutorial {
  place: TutorialPlace;
  scenes: readonly TutorialScene[];
  scene: TutorialScene;
  step: TutorialStep;
  spot: TutorialSpot;
  isBusy: boolean;
  error: unknown; // 남은 오류를 정리하지 못한 까닭
  next: () => void;
  skipScene: () => void;
  goBack: () => void;
  quit: () => void;
  finish: () => void;
  settle: () => Promise<void>;
}

const isSameBox = (a: Box | null, b: Box | null) => a === b || (a !== null && b !== null && Math.abs(a.left - b.left) + Math.abs(a.top - b.top) + Math.abs(a.width - b.width) + Math.abs(a.height - b.height) < 1);
const isSameSpot = (a: TutorialSpot | null, b: TutorialSpot) =>
  a !== null && a.host === b.host && a.isAway === b.isAway && a.isDetour === b.isDetour && Math.abs(a.card.left - b.card.left) + Math.abs(a.card.top - b.card.top) < 1 && isSameBox(a.ring, b.ring);

export function useTutorial(): Tutorial | null {
  const { me } = useMe();
  const pathname = usePathname();
  const router = useRouter();
  const place = me?.preferences?.tutorial ?? null;
  const [at, setAt] = useState({ key: "", index: 0 });
  const [spot, setSpot] = useState<TutorialSpot | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = useRef<{ key: string; start: StepStart }>({ key: "", start: { source: "", cards: 0 } }); // 연 단계와 그때의 화면
  const clicked = useRef(new Set<Element>());

  const scenes = place ? listScenes(place.role) : [];
  const scene = place ? scenes.at(place.scene - 1) : undefined;
  const sceneKey = place ? `${place.revision_id}-${place.scene}` : "";
  const index = at.key === sceneKey ? at.index : 0;
  const step = scene?.steps.at(index);
  const isOn = place !== null && !place.is_paused && step !== undefined && isInPractice(pathname, place);

  useEffect(() => {
    if (!isOn) return;
    const note = (event: MouseEvent) => {
      if (event.target instanceof Element) clicked.current.add(event.target);
    };
    document.addEventListener("click", note, true);
    return () => document.removeEventListener("click", note, true);
  }, [isOn]);

  function openStep(next: TutorialStep) {
    if (!place) return;
    const facts = readFacts(readStepScreen(pathname, place), clicked.current);
    if (!isAt(facts, { screen: next.screen, lang: getStepLang(next, place.lang) })) router.push(buildStepHref(next, place));
  }

  function openScene(number: number) {
    const next = scenes.at(number - 1)?.steps.at(0);
    if (!place || !next) return;
    changePreferences({ tutorial: { ...place, scene: number } });
    openStep(next);
  }

  function next() {
    if (!place || !scene) return;
    const following = scene.steps.at(index + 1);
    if (!following) {
      openScene(place.scene + 1);
      return;
    }
    setAt({ key: sceneKey, index: index + 1 });
    if (!step?.leadsTo) openStep(following); // 그 화면에 막 닿은 것이면 옮길 것이 없다
  }

  function tick() {
    if (!place || !step) return;
    const facts = readFacts(readStepScreen(pathname, place), clicked.current);
    const isHere = isAt(facts, { screen: step.screen, lang: getStepLang(step, place.lang) });
    const isAway = !isHere && (facts.screen !== step.screen || facts.lang !== null); // 언어 탭이 아직 없으면 그 화면을 읽는 중이다
    const runKey = `${sceneKey}-${index}`;
    const isLoading = isHere && !facts.isReady;
    if (isHere && !isLoading && run.current.key !== runKey) {
      const view = findEditor();
      const shown = step.cursor ?? step.show;
      if (view && shown) showBlock(view, shown, { hasCursor: step.cursor !== undefined, hasSpace: step.hasSpace === true });
      else revealTargets(step.targets);
      run.current = { key: runKey, start: facts };
      clicked.current.clear();
    } else if (run.current.key === runKey) {
      const to = step.leadsTo;
      const isDone = to ? isAt(facts, { screen: to.screen, lang: getStepLang({ ...step, isOther: to.isOther }, place.lang) }) : isHere && !isLoading && step.isDone?.(facts, run.current.start) === true;
      if (isDone) {
        next();
        return;
      }
    }
    if ((!isHere && !isAway) || isLoading) {
      setSpot(null);
      return;
    }
    const isDetour = step.detour !== undefined && facts.has(step.detour.css);
    const found = isHere && !isDetour ? step.targets.map(findTarget).find((each) => each !== null) : null;
    const card = document.querySelector<HTMLElement>('[data-testid="tutorial-card"]');
    const size = card ? { width: card.offsetWidth, height: card.offsetHeight } : CARD_SIZE;
    const read: TutorialSpot = {
      host: findHost(),
      ring: found?.box ?? null,
      card: placeCard(found?.box ?? null, size, { width: window.innerWidth, height: window.innerHeight }),
      isAway,
      isDetour,
    };
    setSpot((shown) => (isSameSpot(shown, read) ? shown : read));
  }
  useIntervalWhile(isOn, TICK_MS, tick);
  // 새 단계의 카드가 보이기 전에 커서와 자리를 놓는다 — 다음 간격까지 기다리면 그 사이 누른 것이 앞 단계의 커서에 들어가고, 이미 늘어난 글을 "연 때의 것"으로 센다
  const openNow = useEffectEvent(tick);
  useLayoutEffect(() => {
    if (isOn) openNow();
  }, [isOn, sceneKey, index]);

  if (!isOn || !scene || !step || !spot) return null;

  return {
    place,
    scenes,
    scene,
    step,
    spot,
    isBusy,
    error,
    next,
    skipScene: () => {
      if (place.scene < scenes.length) openScene(place.scene + 1);
      else setAt({ key: sceneKey, index: scene.steps.length - 1 }); // 마지막 장면이면 끝 카드로
    },
    goBack: () => router.push(buildStepHref(step, place)),
    quit: () => changePreferences({ tutorial: { ...place, is_paused: true } }),
    finish: () => {
      changePreferences({ tutorial: null });
      router.push("/");
    },
    settle: async () => {
      setIsBusy(true);
      setError(null);
      try {
        await settlePractice();
        window.location.reload(); // 두 언어의 원문이 바뀌었다 — 확정 앞에서 친 글은 이미 저장됐다
      } catch (caught) {
        setError(caught);
        setIsBusy(false);
      }
    },
  };
}
