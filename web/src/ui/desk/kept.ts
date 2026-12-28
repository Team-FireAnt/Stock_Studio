import { createSavedStore, type Store } from '../../state/store';

/**
 * 이 브라우저에 기억하는 배치 하나. 고치지 않았으면 null 이다. 쓸 때 다시 살펴보므로 여기서는 모양을 따지지 않는다.
 * 보고 있는 화면은 다른 탭에서 고쳤다고 바뀌지 않지만, 다른 탭을 보고 돌아오면 그사이 고친 배치를 따라간다.
 * 그러지 않으면 옛 배치에서 패널의 탭 하나만 눌러도 새 배치가 지워진다.
 */
export function createKept(key: string): Store<unknown> {
  const read = () => createSavedStore<unknown>(key, null, (_): _ is unknown => true);
  const kept = read();
  let left: string | undefined; // 이 탭을 떠날 때 저장되어 있던 모양
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', () => {
      const saved = read().get();
      if (document.visibilityState === 'hidden') left = shapeOf(saved);
      else if (shapeOf(saved) !== left) kept.set(saved);
    });
  }
  return kept;
}

/** 어느 탭이 앞에 있는지는 빼고 견준다. 그것만 다르면 이 화면에서 보던 탭을 그대로 둔다 */
const shapeOf = (arrangement: unknown): string =>
  JSON.stringify(arrangement, (name, value: unknown) => (name === 'shown' ? undefined : value));
