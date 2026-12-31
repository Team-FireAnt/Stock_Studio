import { useMemo, useState } from 'react';

export type SortDir = 'asc' | 'desc';
export type SortValue = number | string | null | undefined;

const korean = new Intl.Collator('ko', { numeric: true });

/** 값을 뽑아 정렬한 새 배열. 모르는 값(null)은 어느 방향이든 맨 뒤에 둔다. 값이 같으면 원래 순서를 지킨다 */
export function sortBy<T>(rows: readonly T[], value: (row: T) => SortValue, dir: SortDir): T[] {
  const sign = dir === 'asc' ? 1 : -1;
  return [...rows].sort((x, y) => {
    const a = value(x);
    const b = value(y);
    if (a == null || b == null) return Number(a == null) - Number(b == null);
    return sign * (typeof a === 'number' && typeof b === 'number' ? a - b : korean.compare(String(a), String(b)));
  });
}

/**
 * 표의 머리를 눌러 화면에 있는 줄을 정렬한다. 처음 누르면 숫자는 큰 것부터, 글자는 가나다순이고 다시 누르면 뒤집힌다.
 *
 *   const { sorted, th } = useSort(rows, { name: (r) => r.name, price: (r) => r.price });
 *   <Th num {...th('price')}>현재가</Th>
 */
export function useSort<T, K extends string>(
  rows: readonly T[],
  columns: Record<K, (row: T) => SortValue>,
  initial: { key: K; dir: SortDir } | null = null,
) {
  const [by, setBy] = useState(initial);
  // columns 는 부르는 쪽에서 그릴 때마다 새로 만들어지므로 의존성에 넣지 않는다. 열의 뜻은 바뀌지 않는다
  const sorted = useMemo(() => (by ? sortBy(rows, columns[by.key], by.dir) : [...rows]), [rows, by]);
  const th = (key: K) => {
    const now = by?.key === key ? by.dir : null;
    const down = now ? now === 'asc' : typeof rows.map(columns[key]).find((v) => v != null) !== 'string';
    return { sort: now, onSort: () => setBy({ key, dir: down ? 'desc' : 'asc' }) };
  };
  return { sorted, th };
}
