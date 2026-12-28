import { useState, type FocusEvent } from 'react';

/** 순서는 보던 그대로 두고 값만 새것으로 바꾼다. 새 목록에서 빠진 것도 자리를 지키고, 새로 들어온 것은 넣지 않는다 */
export function keepOrder<T>(shown: readonly T[], next: readonly T[], id: (item: T) => string): T[] {
  const fresh = new Map(next.map((item) => [id(item), item]));
  return shown.map((item) => fresh.get(id(item)) ?? item);
}

/**
 * 읽고 있거나 누르려던 줄이 갑자기 움직이지 않게, held 인 동안은 순서를 지킨다.
 * scope 가 바뀌면 다른 목록이므로 held 여도 새 순서로 보여 준다.
 */
export function useSteady<T>(next: readonly T[], id: (item: T) => string, held: boolean, scope = ''): readonly T[] {
  const [shown, setShown] = useState({ scope, next, items: next });
  if (shown.scope === scope && shown.next === next && (held || shown.items === next)) return shown.items;
  const items = held && shown.scope === scope ? keepOrder(shown.items, next, id) : next;
  setShown({ scope, next, items });
  return items;
}

/**
 * 마우스나 글자판 초점이 이 상자 안에 있는지. props 를 상자에 그대로 넘긴다.
 * 마우스로 누른 버튼에 남은 초점은 세지 않는다. 세면 마우스가 떠난 뒤에도 풀리지 않는다.
 */
export function useInside() {
  const [pointer, setPointer] = useState(false);
  const [keyboard, setKeyboard] = useState(false);
  const props = {
    onPointerEnter: () => setPointer(true),
    onPointerLeave: () => setPointer(false),
    onFocus: (e: FocusEvent) => setKeyboard(e.target.matches(':focus-visible')),
    onBlur: (e: FocusEvent) => !e.currentTarget.contains(e.relatedTarget) && setKeyboard(false),
  };
  return [pointer || keyboard, props] as const;
}
