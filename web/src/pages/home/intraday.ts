import type { Epoch } from '../../api/types';

type Line = readonly [Epoch, number][];
/** [가장 낮은 값, 가장 높은 값] */
export type Range = readonly [number, number];

/** 그림의 폭. 정규장 09:00~15:30 의 분 수라서 x 가 곧 몇 분째인지다 */
export const MINUTES = 390;
/** 그림의 높이. y 는 위에서부터의 퍼센트다 */
export const HEIGHT = 100;
const PAD = 4; // 선이 위아래 끝에서 잘리지 않을 만큼
const LEAST = 0.5; // 거의 움직이지 않은 날의 작은 흔들림이 크게 보이지 않게 한다(%)

/** 여러 시장의 선을 같은 눈금으로 그릴 범위. 0 이 언제나 안에 있다 */
export function rangeOf(lines: readonly Line[]): Range {
  const values = lines.flatMap((line) => line.map(([, v]) => v));
  const high = Math.max(0, ...values);
  const low = Math.min(0, ...values);
  const spare = Math.max(0, LEAST - (high - low)) / 2;
  return [low - spare, high + spare];
}

export const yOf = (v: number, [low, high]: Range) => PAD + ((high - v) / (high - low)) * (HEIGHT - PAD * 2);
export const xOf = (t: Epoch, openAt: Epoch) => Math.max(0, Math.min((t - openAt) / 60, MINUTES));

/** 선과, 선에서 0 까지를 채우는 면 */
export function dayPath(line: Line, openAt: Epoch, range: Range): { line: string; area: string } {
  const first = line[0];
  if (!first) return { line: '', area: '' };
  const d = line.map(([t, v], i) => `${i ? 'L' : 'M'}${xOf(t, openAt)} ${yOf(v, range).toFixed(2)}`).join('');
  return { line: d, area: `${d}V${yOf(0, range).toFixed(2)}H${xOf(first[0], openAt)}Z` };
}

/** x 자리(0~1)에서 가장 가까운 점. 아직 오지 않은 시각을 가리키면 마지막 점이다 */
export function pointAt(line: Line, openAt: Epoch, x: number): [Epoch, number] | undefined {
  const t = openAt + Math.round(x * MINUTES) * 60;
  return line.findLast(([at]) => at <= t) ?? line[0];
}
