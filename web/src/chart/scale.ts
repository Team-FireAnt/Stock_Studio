/** 값과 세로 위치를 잇는 계산. 그리기와 섞지 않아 따로 시험할 수 있다. */

export interface Range {
  min: number;
  max: number;
}
export interface Scale extends Range {
  /** max 가 놓이는 y */
  top: number;
  /** min 이 놓이는 y */
  bottom: number;
}

export const yOf = (s: Scale, value: number) => s.bottom - ((value - s.min) / (s.max - s.min)) * (s.bottom - s.top);
export const valueAt = (s: Scale, y: number) => s.min + ((s.bottom - y) / (s.bottom - s.top)) * (s.max - s.min);

export const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

// ---- 범위 --------------------------------------------------------------------

/** values[from..to] 의 최솟값과 최댓값으로 범위를 넓힌다. NaN 은 건너뛴다. */
export function extend(range: Range | null, values: ArrayLike<number>, from: number, to: number): Range | null {
  let min = range?.min ?? Infinity;
  let max = range?.max ?? -Infinity;
  for (let i = from; i <= to; i++) {
    const v = values[i]!;
    if (v < min) min = v;
    if (v > max) max = v;
  }
  return min <= max ? { min, max } : null;
}

/** 값이 모두 같거나 거의 같아도 span 만큼은 벌린다. 한 호가 움직임이 화면 끝에서 끝까지 뛰는 것처럼 보이지 않게 한다. */
export function widen(range: Range, span: number): Range {
  const lack = span - (range.max - range.min);
  return lack > 0 ? { min: range.min - lack / 2, max: range.max + lack / 2 } : range;
}

/** 가까이 있는 선만 범위에 넣는다. 먼 선까지 넣으면 봉이 납작해진다. */
export function reach(range: Range, value: number): Range {
  const min = Math.min(range.min, value);
  const max = Math.max(range.max, value);
  return max - min <= (range.max - range.min) * 1.5 ? { min, max } : range;
}

/** 가운데를 두고 늘리거나 줄인다. 1 보다 크면 넓어진다. */
export function stretch(range: Range, factor: number): Range {
  const mid = (range.min + range.max) / 2;
  const half = ((range.max - range.min) / 2) * factor;
  return { min: mid - half, max: mid + half };
}

// ---- 눈금 --------------------------------------------------------------------

/** 호가 단위. 서버(Demo 브랜치의 demo/server/app/market/rules.py)와 같은 표다. */
export function tickSize(price: number): number {
  if (price < 2_000) return 1;
  if (price < 5_000) return 5;
  if (price < 20_000) return 10;
  if (price < 50_000) return 50;
  if (price < 200_000) return 100;
  if (price < 500_000) return 500;
  return 1_000;
}
/** 가장 가까운 호가 */
export const toTick = (price: number) => Math.round(price / tickSize(price)) * tickSize(price);

/** 1·2·5 로 시작하는 눈금 간격. span 을 많아야 count 칸으로 나누고 smallest 보다 잘게 나누지 않는다. */
export function niceStep(span: number, count: number, smallest = 0): number {
  const raw = Math.max(span / Math.max(1, count), smallest, Number.MIN_VALUE);
  const unit = 10 ** Math.floor(Math.log10(raw) + 1e-9);
  return ([1, 2, 5].find((m) => m * unit >= raw * (1 - 1e-9)) ?? 10) * unit;
}

/** 범위 안에 있는 step 의 배수 */
export function gridValues(range: Range, step: number): number[] {
  const out: number[] = [];
  for (let k = Math.ceil(range.min / step - 1e-9); k * step <= range.max + step * 1e-9; k++) out.push(k * step + 0); // 0 을 더해 -0 을 없앤다
  return out;
}

// ---- 이름표 -------------------------------------------------------------------

/**
 * 오른쪽 축의 이름표가 겹치지 않게 놓는다. 첫 이름표(현재가)는 제자리에 두고 나머지를 위아래로 민다.
 * top 과 bottom 을 주면 그 밖으로 넘치는 이름표를 안으로 들인다. 돌려주는 것은 이름표마다 가운데의 y 다.
 */
export function placeLabels(labels: { y: number; height: number }[], top = -Infinity, bottom = Infinity): number[] {
  const out = labels.map((l) => l.y);
  const first = labels[0];
  if (!first) return out;
  const order = labels.map((_, i) => i).slice(1).sort((a, b) => labels[a]!.y - labels[b]!.y);
  let edge = first.y - first.height / 2;
  for (const i of order.filter((k) => labels[k]!.y < first.y).reverse()) {
    out[i] = Math.min(labels[i]!.y, edge - labels[i]!.height / 2);
    edge = out[i] - labels[i]!.height / 2;
  }
  edge = first.y + first.height / 2;
  for (const i of order.filter((k) => labels[k]!.y >= first.y)) {
    out[i] = Math.max(labels[i]!.y, edge + labels[i]!.height / 2);
    edge = out[i] + labels[i]!.height / 2;
  }
  const down = labels.map((_, i) => i).sort((a, b) => out[a]! - out[b]!);
  edge = top;
  for (const i of down) {
    out[i] = Math.max(out[i]!, edge + labels[i]!.height / 2);
    edge = out[i] + labels[i]!.height / 2;
  }
  edge = bottom;
  for (const i of down.reverse()) {
    out[i] = Math.min(out[i]!, edge - labels[i]!.height / 2);
    edge = out[i] - labels[i]!.height / 2;
  }
  return out;
}
