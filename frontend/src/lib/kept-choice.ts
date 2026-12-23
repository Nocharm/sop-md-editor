// 이 브라우저에도 두는 고름 하나(화면 언어 · 포인트 색 · 글자 크기 · 줄 번호 · 커서 따라가기) — localStorage에 저장하고 <html> 속성으로 칠하며, 바뀌면(다른 탭에서도) 알린다. 원본은 서버의 설정이지만(me-store.ts) 첫 그림은 그 답을 기다리지 않는다.
// React를 들이지 않는다 — 서버 컴포넌트인 루트 레이아웃이 이것으로 지은 머리 스크립트(look-boot.ts)를 읽는데, Next는 React 훅을 부르는 모듈을 서버 컴포넌트에 들이지 못하게 한다. 훅은 use-kept-choice.ts.

export interface ChoiceSpec<Value extends string> {
  key: string; // localStorage의 열쇠
  values: readonly Value[];
  fallback: Value;
  attribute?: string; // <html>의 이 속성에 값을 단다 — CSS와 첫 그림(머리 스크립트)이 본다
}

export interface KeptChoice<Value extends string> extends ChoiceSpec<Value> {
  /** 이 브라우저에서 고른 것 — 고른 적이 없거나 모르는 값이면 null */
  readKept: () => Value | null;
  read: () => Value;
  write: (value: Value) => void;
  subscribe: (listener: () => void) => () => void;
}

export function createKeptChoice<Value extends string>(spec: ChoiceSpec<Value>): KeptChoice<Value> {
  const { key, values, fallback, attribute } = spec;
  const listeners = new Set<() => void>();

  function readKept(): Value | null {
    try {
      const kept = window.localStorage.getItem(key);
      return values.find((value) => value === kept) ?? null;
    } catch {
      return null; // 사생활 모드 등 저장소 접근이 던지는 브라우저 — 기본값으로 그린다
    }
  }

  const read = () => readKept() ?? fallback;

  function announce(value: Value): void {
    if (attribute) document.documentElement.setAttribute(attribute, value);
    listeners.forEach((listener) => listener());
  }

  // 다른 탭에서 바꿨다 — key가 null이면 저장소를 통째로 비운 것이다
  function handleStorage(event: StorageEvent): void {
    if (event.key === key || event.key === null) announce(read());
  }

  return {
    ...spec,
    readKept,
    read,
    write(value) {
      try {
        window.localStorage.setItem(key, value);
      } catch (error) {
        console.warn("a choice was not kept in this browser", { key, error: error instanceof Error ? error.name : "unknown" }); // 저장하지 못해도 칠하기는 한다
      }
      announce(value);
    },
    subscribe(listener) {
      if (listeners.size === 0) window.addEventListener("storage", handleStorage);
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) window.removeEventListener("storage", handleStorage);
      };
    },
  };
}
