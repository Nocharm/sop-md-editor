// 첫 그림 전에 언어 · 색 · 글자 크기를 <html>에 다는 한 줄 — 루트 레이아웃 <head>에 넣는다. 하이드레이션 뒤에 달면 기본 모습이 잠깐 보였다가 바뀐다.
import { accentChoice } from "./accent";
import type { ChoiceSpec } from "./kept-choice";
import { langChoice } from "./screen-lang";
import { textSizeChoice } from "./text-size";

const PAINTED: readonly ChoiceSpec<string>[] = [langChoice, accentChoice, textSizeChoice];
const SPECS = JSON.stringify(PAINTED.map(({ key, values, fallback, attribute }) => [key, values, fallback, attribute])); // 코드의 상수뿐이라 끼워 넣을 남의 글이 없다

export const LOOK_BOOT_SCRIPT = `(function(){var d=document.documentElement;${SPECS}.forEach(function(c){var v=null;try{v=window.localStorage.getItem(c[0])}catch(e){}d.setAttribute(c[3],c[1].indexOf(v)>=0?v:c[2])})})();`;
