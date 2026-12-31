/** 두 코드를 줄끼리 견준다 */

export interface LineRow {
  kind: 'same' | 'removed' | 'added';
  text: string;
  /** 예전 코드의 줄 번호. 더해진 줄이면 null */
  before: number | null;
  /** 새 코드의 줄 번호. 빠진 줄이면 null */
  after: number | null;
}

/** 순서를 지키며 두 코드에 함께 있는 줄을 가장 많이 남기고, 나머지를 빠진 줄과 더해진 줄로 본다 */
export function compareLines(before: string, after: string): LineRow[] {
  const a = before.trimEnd().split('\n');
  const b = after.trimEnd().split('\n');
  // most[i][j] = a 의 i 번째 뒤와 b 의 j 번째 뒤에 함께 있는 줄의 수
  const most = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      most[i]![j] = a[i] === b[j] ? most[i + 1]![j + 1]! + 1 : Math.max(most[i + 1]![j]!, most[i]![j + 1]!);

  const rows: LineRow[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      rows.push({ kind: 'same', text: a[i]!, before: ++i, after: ++j });
    } else if (j === b.length || (i < a.length && most[i + 1]![j]! >= most[i]![j + 1]!)) {
      rows.push({ kind: 'removed', text: a[i]!, before: ++i, after: null });
    } else {
      rows.push({ kind: 'added', text: b[j]!, before: null, after: ++j });
    }
  }
  return rows;
}

/** 바뀐 줄과 그 앞뒤 around 줄만 남긴다. 건너뛴 곳에는 몇 줄을 건너뛰었는지를 넣는다 */
export function foldSame(rows: readonly LineRow[], around = 2): (LineRow | number)[] {
  const near = rows.map((_, i) => rows.slice(Math.max(0, i - around), i + around + 1).some((r) => r.kind !== 'same'));
  const out: (LineRow | number)[] = [];
  rows.forEach((row, i) => {
    const last = out.at(-1);
    if (near[i]) out.push(row);
    else if (typeof last === 'number') out[out.length - 1] = last + 1;
    else out.push(1);
  });
  return out;
}
