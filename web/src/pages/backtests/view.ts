import { DAY_MINUTES, heightAt, type Line } from './curve';

/** 자산 곡선에서 지금 보는 가로 구간. 하루가 1이다(curve.ts 의 Axis) */
export interface View {
  from: number;
  to: number;
}

/** 가장 좁게 볼 수 있는 폭. 30분이다 */
export const MIN_SPAN = 30 / DAY_MINUTES;

/**
 * 종목 차트를 끝까지 확대했을 때 한 화면에 드는 시간만큼을 자산 곡선의 가장 좁은 폭으로 한다.
 * 종목 차트는 봉 하나를 widest(px)까지 넓히므로 width(px)에 드는 봉의 수에 봉의 길이(분)를 곱한다. 곡선의 점이 5분마다 있어서 10분보다 좁히지는 않는다.
 */
export const spanLike = (width: number, barMinutes: number, widest: number) =>
  Math.max(10, (Math.max(0, width) / widest) * barMinutes) / DAY_MINUTES;

/** 처음에 보여 주는 폭. 거래일 5일이다 */
export const RECENT = 5;

/** 마지막 며칠. 기록이 그보다 짧으면 전체다 */
export const recentView = (end: number): View => ({ from: Math.max(0, end - RECENT), to: end });

/** 처음부터 끝까지 */
export const wholeView = (end: number): View => ({ from: 0, to: end });

/** 구간을 기록이 있는 곳 안으로 들이고, 너무 좁거나 넓으면 폭을 고친다 */
export function fitView({ from, to }: View, end: number, least = MIN_SPAN): View {
  const span = Math.min(end, Math.max(Math.min(least, end), to - from));
  const start = Math.max(0, Math.min(end - span, from));
  return { from: start, to: start + span };
}

/** factor 배로 확대한다(1보다 작으면 축소). anchor 는 화면에서 제자리에 있을 가로 자리다 */
export function zoomView(view: View, end: number, factor: number, anchor: number, least = MIN_SPAN): View {
  const before = view.to - view.from;
  // 폭이 한계에 걸리면 걸린 만큼만 확대한다. 그래야 끝까지 확대한 뒤에 그림이 옆으로 밀리지 않는다
  const span = Math.min(end, Math.max(Math.min(least, end), before / factor));
  const from = anchor - ((anchor - view.from) * span) / before;
  return fitView({ from, to: from + span }, end, least);
}

/** by 만큼 옆으로 옮긴다. 양수면 뒤쪽을 본다 */
export const panView = (view: View, end: number, by: number, least = MIN_SPAN): View =>
  fitView({ from: view.from + by, to: view.to + by }, end, least);

/** 두 손가락으로: anchor 를 중심으로 factor 배 확대하고, 손가락이 shift 만큼 움직였으면 그림도 따라간다 */
export function pinchView(view: View, end: number, anchor: number, factor: number, shift: number, least = MIN_SPAN): View {
  const zoomed = zoomView(view, end, factor, anchor, least);
  return panView(zoomed, end, -shift / factor, least);
}

/** 두 구간이 같은지. 더 확대하거나 옮길 데가 없으면 고쳐도 그대로다 */
export const sameView = (a: View, b: View) => Math.abs(a.from - b.from) < 1e-9 && Math.abs(a.to - b.to) < 1e-9;

export const isWhole = (view: View, end: number) => view.to - view.from >= end - 1e-9;

/** 구간 안에서 선이 지나는 값들. 구간의 양끝에서 선이 지나는 높이도 넣는다 */
export function valuesIn(line: Line, { from, to }: View): number[] {
  if (line.length === 0) return [];
  const inside = line.filter(([x]) => x >= from && x <= to).map(([, v]) => v);
  return [heightAt(line, from), ...inside, heightAt(line, to)];
}
