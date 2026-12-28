/** 전략 이름의 가장 긴 길이. 서버도 이보다 길면 받지 않는다 */
export const NAME_MAX = 60;

// 이미 있는 이름이면 서버가 뒤에 번호를 붙인다. 그 자리로 네 글자를 남긴다
const named = (name: string, kind: string) => `${name.slice(0, NAME_MAX - 5 - kind.length)} ${kind}`;

/** 코드에 `strategy "이름"`으로 적힌 이름. 저장하면 이것이 전략의 이름이 된다. 적지 않았으면 null */
export function nameIn(source: string): string | null {
  const found = /^[ \t]*strategy[ \t]+"((?:[^"\\\n]|\\.)*)"/m.exec(source);
  return found?.[1]!.replace(/\\(.)/g, '$1').trim() || null;
}

export const copyName = (name: string) => named(name, '사본');
/** 공유한 차트를 가져온 전략의 이름. 매매 규칙이 없어서, 같은 이름의 사고파는 전략과 섞이지 않게 한다 */
export const chartName = (title: string) => (title.endsWith('차트') ? title.slice(0, NAME_MAX - 4) : named(title, '차트'));

/** 앞서 보여 주던 순서대로 놓는다. 고친 전략이 저장될 때마다 위로 튀어 오르면 다른 줄을 잘못 누른다. 새것은 맨 위다 */
export function keepOrder<T extends { id: number }>(rows: readonly T[], shown: readonly number[]): T[] {
  const place = new Map(shown.map((id, i) => [id, i]));
  return rows.toSorted((a, b) => (place.get(a.id) ?? -1) - (place.get(b.id) ?? -1));
}
