import type { Epoch, Timeframe } from '../api/types';
import type { Bars } from './bars';
import { lastAtOrBefore, TIME } from './bars';
import { clamp } from './scale';

/** 화면에 보이는 구간. 봉은 시각이 아니라 번호로 같은 간격에 놓는다. 그래서 밤이나 동시호가 시간에 빈칸이 없다. */
export interface Viewport {
  /** 그림의 오른쪽 끝에 오는 봉 번호. 소수이고, 마지막 봉보다 크면 그만큼 오른쪽이 빈다 */
  right: number;
  /** 봉 하나가 차지하는 너비(px) */
  barW: number;
}

/** 봉 하나의 가장 넓은 너비(px). 이보다 더 확대하지 못한다 */
export const WIDEST = 48;
const NARROWEST = 0.1;

/** 봉 가운데의 x. width 는 봉을 그리는 곳의 너비다. */
export const xOf = (v: Viewport, width: number, index: number) => width - (v.right - index) * v.barW;
/** x 에 있는 봉 번호(소수) */
export const indexAt = (v: Viewport, width: number, x: number) => v.right - (width - x) / v.barW;

/** 조금이라도 보이는 첫 봉과 마지막 봉. 하나도 없으면 from > to */
export function visibleRange(v: Viewport, width: number, count: number): { from: number; to: number } {
  return {
    from: Math.max(0, Math.ceil(v.right - width / v.barW - 0.5)),
    to: Math.min(count - 1, Math.floor(v.right + 0.5)),
  };
}

const usualWidth = (width: number) => clamp(width / 130, 4, 8);
/** 마지막 봉을 화면 오른쪽 끝에 붙이지 않고 비워 두는 봉 수 */
const margin = (width: number, barW: number) => clamp((width * 0.06) / barW, 1.5, 12);

/** 마지막 봉을 보여 주는 구간. barW 를 주지 않으면 너비에 맞게 정하고, 봉이 몇 개뿐이면 굵게 그린다. */
export function latestView(width: number, count: number, barW = clamp((width * 0.9) / Math.max(count, 1), usualWidth(width), 40)): Viewport {
  return { barW, right: Math.max(count - 1, 0) + margin(width, barW) };
}

/** first 번 봉부터 마지막 봉까지가 한 화면에 들 때의 봉 너비. 그런 봉이 없으면 0 */
export const widthSince = (width: number, count: number, first: number) => (first < count ? Math.min(40, (width * 0.94) / (count - first)) : 0);

/** first 번 봉부터 마지막 봉까지 모두 보이는 구간. 오른쪽에는 margin 이 비우는 만큼(너비의 6%까지)을 남긴다. 그런 봉이 없으면 latestView 다. */
export const sinceView = (width: number, count: number, first: number) =>
  latestView(width, count, widthSince(width, count, first) || undefined);

/** 봉이 모두 화면 밖으로 나가거나, 화면의 절반보다 작게 줄지 않게 막는다. least 를 주면 봉을 그 너비보다 좁게 줄이지 못한다. */
export function clampView(v: Viewport, width: number, count: number, least = 0): Viewport {
  const smallest = Math.max(least, Math.min(usualWidth(width), Math.max(NARROWEST, (width * 0.5) / Math.max(count, 1))));
  const barW = clamp(v.barW, Math.min(smallest, WIDEST), WIDEST);
  const half = width / barW / 2;
  const last = Math.max(count - 1, 0);
  return { barW, right: clamp(v.right, Math.min(last, half), last + half) };
}

/** x 에 있는 봉을 그 자리에 두고 확대하거나 줄인다. 다만 줄이느라 마지막 봉의 오른쪽이 전보다 넓게 비지는 않게 한다. */
export function zoomAt(v: Viewport, width: number, count: number, x: number, factor: number, least = 0): Viewport {
  const anchor = indexAt(v, width, x);
  const { barW } = clampView({ ...v, barW: v.barW * factor }, width, count, least);
  const last = count - 1;
  const empty = Math.max(((v.right - last) * v.barW) / barW, margin(width, barW));
  return clampView({ barW, right: Math.min(anchor + (width - x) / barW, last + empty) }, width, count, least);
}

/** 오른쪽으로 dx 만큼 끈다. 옛 봉이 나온다. */
export const panBy = (v: Viewport, width: number, count: number, dx: number, least = 0) =>
  clampView({ ...v, right: v.right - dx / v.barW }, width, count, least);

/** 마지막 봉이 화면 안에 있는지. 이때는 새 봉이 생기면 따라간다. */
export const atLatest = (v: Viewport, count: number) => v.right >= count - 1;

/** 무엇을 보는 차트인지. 보는 구간은 이것이 바뀔 때 처음부터 다시 맞춘다 */
export interface Scene {
  symbol: string;
  tf: Timeframe;
  since: Epoch | null;
  /** 멈춘 봉이 있는지 */
  paused: boolean;
}

/**
 * 보던 자리를 버리고 처음부터 다시 맞출지. moved 는 사용자가 끌거나 확대해 놓았는지다.
 * 보던 재생이 끝나서 since 가 생겼을 때는 옮겨 놓은 자리를 지킨다. 멈춘 봉에서 돌아온 것이면 하루 전체를 보려고 누른 것이다.
 */
export function startsOver(before: Scene, after: Scene, moved: boolean): boolean {
  if (before.symbol !== after.symbol || before.tf !== after.tf) return true;
  const ended = before.since === null && !before.paused;
  return before.since !== after.since && !(ended && moved);
}

/** 봉이 새로 생기거나 앞에 옛 봉이 붙어도 보던 자리를 지킨다. 마지막 봉을 보고 있었으면 새 마지막 봉을 따라간다. */
export function carryView(v: Viewport, width: number, before: Bars, after: Bars): Viewport {
  if (!before.length || !after.length) return latestView(width, after.length);
  if (atLatest(v, before.length)) return clampView({ ...v, right: v.right + (after.length - before.length) }, width, after.length);
  const anchor = clamp(Math.round(v.right), 0, before.length - 1);
  const moved = lastAtOrBefore(after, before[anchor]![TIME]);
  return clampView({ ...v, right: v.right + (moved - anchor) }, width, after.length);
}

/** index 가 화면 밖이나 가장자리에 있으면 보이게 옮긴다. place(0 왼쪽 끝 ~ 1 오른쪽 끝)를 주지 않으면 가까운 쪽 끝에 둔다. */
export function reveal(v: Viewport, width: number, count: number, index: number, place?: number): Viewport {
  const at = xOf(v, width, index) / width;
  if (at >= 0.03 && at <= 0.97) return v;
  const target = place ?? clamp(at, 0.03, 0.97);
  return clampView({ ...v, right: index + ((1 - target) * width) / v.barW }, width, count);
}
