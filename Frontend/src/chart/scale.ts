import type { ChartInterval } from "@/lib/types";
import { isIntraday } from "@/lib/intervals";

// 값을 좌표로 바꾸는 계산은 여기에만 둔다(FE-CHART-02). 캔버스를 모르는 순수한 함수들이다.

export const MAX_BAR_WIDTH = 48; // FE-CHART-19
const KST = 9 * 3600;

/**
 * 가로축의 상태. 봉은 번호로 같은 간격에 놓는다(FE-CHART-14).
 * `offset`은 마지막 봉의 오른쪽 끝에서 화면의 오른쪽 끝까지의 봉 수다. 0보다 작으면 지난 구간을 보는 중이다.
 * 마지막 봉을 기준으로 삼아서, 앞에 옛 봉을 붙여도 보던 자리가 움직이지 않는다.
 */
export interface View { barWidth: number; offset: number }

export function xOf(view: View, length: number, width: number, index: number): number {
  return width - (length - 0.5 + view.offset - index) * view.barWidth;
}

export function indexAt(view: View, length: number, width: number, x: number): number {
  return length - 0.5 + view.offset - (width - x) / view.barWidth;
}

/** 조금이라도 보이는 봉의 번호. `to`는 들지 않는다. */
export function visibleRange(view: View, length: number, width: number): [from: number, to: number] {
  const from = Math.max(0, Math.floor(indexAt(view, length, width, 0) + 0.5));
  const to = Math.min(length, Math.ceil(indexAt(view, length, width, width) + 0.5));
  return [Math.min(from, length), Math.max(to, 0)];
}

export function minBarWidth(length: number, width: number, bounded: boolean, widest = MAX_BAR_WIDTH): number {
  if (bounded) return Math.min(widest, width / Math.max(1, length));
  // 한 화면에 드는 봉이 너무 많으면 봉이 뭉개진다.
  return Math.min(MAX_BAR_WIDTH, Math.max(0.6, width / Math.max(1, length * 1.4)));
}

export function clampView(view: View, length: number, width: number, bounded: boolean, widest = MAX_BAR_WIDTH): View {
  const barWidth = Math.min(widest, Math.max(minBarWidth(length, width, bounded, widest), view.barWidth));
  const visible = width / barWidth;
  const highest = bounded ? 0 : Math.max(2, visible * 0.45);
  // 왼쪽으로는 첫 봉이 화면의 왼쪽 끝을 조금 넘는 데까지만 간다.
  const lowest = bounded ? Math.min(0, visible - length) : Math.min(highest, visible * 0.6 - length);
  return { barWidth, offset: Math.min(highest, Math.max(lowest, view.offset)) };
}

/** `x`에 있는 봉을 그 자리에 둔 채 확대하거나 축소한다. */
export function zoomAt(view: View, length: number, width: number, x: number, factor: number, bounded: boolean, widest = MAX_BAR_WIDTH): View {
  const anchor = indexAt(view, length, width, x);
  const barWidth = Math.min(widest, Math.max(minBarWidth(length, width, bounded, widest), view.barWidth * factor));
  return clampView({ barWidth, offset: anchor + (width - x) / barWidth - (length - 0.5) }, length, width, bounded, widest);
}

export interface Span { min: number; max: number }

export function emptySpan(): Span {
  return { min: Infinity, max: -Infinity };
}

export function include(span: Span, value: number): void {
  if (value < span.min) span.min = value; // NaN은 두 비교가 모두 거짓이라 들지 않는다
  if (value > span.max) span.max = value;
}

/** 위아래로 여유를 둬 맨 위와 맨 아래의 값이 칸의 끝에 붙지 않게 한다(FE-CHART-04). */
export function padSpan(span: Span, top: number, bottom: number): Span {
  if (!Number.isFinite(span.min) || !Number.isFinite(span.max)) return { min: 0, max: 1 };
  let size = span.max - span.min;
  if (size <= 0) size = Math.max(Math.abs(span.max) * 0.01, 1e-6);
  return { min: span.min - size * bottom, max: span.max + size * top };
}

export function yOf(span: Span, top: number, height: number, value: number): number {
  return top + ((span.max - value) / (span.max - span.min)) * height;
}

export function valueAt(span: Span, top: number, height: number, y: number): number {
  return span.max - ((y - top) / height) * (span.max - span.min);
}

/** 축에 적을 어림수. 1, 2, 5의 배수로 고른다. */
export function niceTicks(span: Span, height: number, gap = 44): number[] {
  const size = span.max - span.min;
  if (!(size > 0) || height <= 0) return [];
  const rough = (size * gap) / Math.max(gap, height); // 눈금 사이가 적어도 gap만큼 벌어지는 간격
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((unit) => unit * power).find((unit) => unit >= rough) ?? 10 * power;
  const ticks: number[] = [];
  for (let index = Math.ceil(span.min / step); index * step <= span.max; index += 1) ticks.push(index * step);
  return ticks;
}

export interface TimeLabel { index: number; text: string; strong: boolean }

// 눈금을 고를 때 보는 간격(초). 큰 것부터 자리를 준다.
const CLOCK_STEPS = [6 * 3600, 3 * 3600, 2 * 3600, 3600, 1800, 900, 600, 300, 60, 30, 10, 5, 1];

const two = (value: number) => String(value).padStart(2, "0");

/** 가로축의 글자. 해, 달, 날이 바뀌는 곳을 먼저 적고 남는 자리에 시각을 적는다. */
export function timeLabels(
  times: Float64Array, interval: ChartInterval, from: number, to: number, toX: (index: number) => number, gap = 72,
): TimeLabel[] {
  const labels: TimeLabel[] = [];
  const taken: number[] = [];
  const free = (x: number) => {
    let low = 0;
    let high = taken.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (taken[middle] < x) low = middle + 1;
      else high = middle;
    }
    if (low < taken.length && taken[low] - x < gap) return -1;
    if (low > 0 && x - taken[low - 1] < gap) return -1;
    return low;
  };
  const place = (index: number, text: string, strong: boolean) => {
    const x = toX(index);
    const slot = free(x);
    if (slot < 0) return;
    taken.splice(slot, 0, x);
    labels.push({ index, text, strong });
  };
  if (to <= from) return labels;

  const intraday = isIntraday(interval);
  const first = Math.max(from, 1);
  const dayNumber = (t: number) => Math.floor((t + KST - (intraday ? 1 : 0)) / 86_400);
  const years: number[] = [];
  const months: number[] = [];
  const days: number[] = [];
  let day = dayNumber(times[first - 1]);
  let date = new Date(day * 86_400_000);
  for (let index = first; index < to; index += 1) {
    const next = dayNumber(times[index]);
    if (next === day) continue;
    const nextDate = new Date(next * 86_400_000);
    if (nextDate.getUTCFullYear() !== date.getUTCFullYear()) years.push(index);
    else if (nextDate.getUTCMonth() !== date.getUTCMonth()) months.push(index);
    else days.push(index);
    day = next;
    date = nextDate;
  }
  const dateOf = (index: number) => new Date(dayNumber(times[index]) * 86_400_000);
  const dayText = (index: number) => {
    const value = dateOf(index);
    return `${two(value.getUTCMonth() + 1)}-${two(value.getUTCDate())}`;
  };
  if (intraday) {
    for (const index of [...years, ...months, ...days]) place(index, dayText(index), true);
    for (const step of CLOCK_STEPS) {
      if (labels.length * gap > (to - from) * Math.abs(toX(1) - toX(0))) break;
      let slot = Math.floor((times[first - 1] + KST) / step);
      for (let index = first; index < to; index += 1) {
        const next = Math.floor((times[index] + KST) / step);
        if (next === slot) continue;
        slot = next;
        const seconds = (times[index] + KST) % 86_400;
        const clock = `${two(Math.floor(seconds / 3600))}:${two(Math.floor((seconds % 3600) / 60))}`;
        place(index, step < 60 ? `${clock}:${two(seconds % 60)}` : clock, false);
      }
    }
  } else {
    for (const index of years) place(index, `${dateOf(index).getUTCFullYear()}년`, true);
    for (const index of months) place(index, `${dateOf(index).getUTCMonth() + 1}월`, false);
    if (interval === "1d" || interval === "1w") for (const index of days) place(index, dayText(index), false);
  }
  return labels.sort((a, b) => a.index - b.index);
}

export interface Cluster<T> { items: T[]; x: number; y: number }

/**
 * 모인 점을 세로로 펼쳤을 때의 자리. 한 줄에 다 서지 못하면 옆으로 줄을 더 세운다.
 * 자리는 `top`~`bottom`, `left`~`right`를 벗어나지 않는다. 다 설 수 없으면 null이다.
 */
export function spreadDots(count: number, x: number, y: number, step: number, bounds: { left: number; right: number; top: number; bottom: number }): { x: number; y: number }[] | null {
  const rows = Math.min(count, Math.floor((bounds.bottom - bounds.top) / step));
  if (rows < 1) return null;
  const columns = Math.ceil(count / rows);
  if (columns * step > bounds.right - bounds.left) return null;
  const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));
  const left = clamp(x - ((columns - 1) * step) / 2, bounds.left + step / 2, bounds.right - step / 2 - (columns - 1) * step);
  const top = clamp(y - ((rows - 1) * step) / 2, bounds.top + step / 2, bounds.bottom - step / 2 - (rows - 1) * step);
  return Array.from({ length: count }, (_, index) => ({ x: left + Math.floor(index / rows) * step, y: top + (index % rows) * step }));
}

/**
 * 70% 이상 겹친 점을 하나로 모은다(FE-CHART-22). 겹친 정도는 지름에 견준 겹친 길이다.
 * `points`는 x 순서여야 한다.
 */
export function clusterDots<T extends { x: number; y: number }>(points: T[], radius: number): Cluster<T>[] {
  const reach = radius * 2 * 0.3;
  const clusters: Cluster<T>[] = [];
  for (const point of points) {
    let home: Cluster<T> | undefined;
    for (let index = clusters.length - 1; index >= 0 && point.x - clusters[index].x <= reach; index -= 1) {
      if (Math.hypot(point.x - clusters[index].x, point.y - clusters[index].y) <= reach) {
        home = clusters[index];
        break;
      }
    }
    if (home) home.items.push(point);
    else clusters.push({ items: [point], x: point.x, y: point.y });
  }
  return clusters;
}
