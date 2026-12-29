import { CLOSE } from './bars';
import { inkOf } from './studies';
import { barX, type Box, type Frame } from './frame';
import { paintBetween, paintCandles, paintCloses, paintColumns, paintLine } from './paintBars';
import { closeColor, paintBands, paintCursor, paintLastPrice, paintLevels, paintNotes, type DealBox } from './paintNotes';
import { clamp, gridValues, niceStep, placeLabels, tickSize, valueAt, yOf, type Scale } from './scale';
import { clock, isPeriod } from './time';
import { timeTicks, type TimeTick } from './timeAxis';

/**
 * 아래 캔버스 한 장을 처음부터 다시 그린다. 봉, 지표, 축처럼 봉이나 보이는 구간이 바뀔 때만 달라지는 것이 여기에 있다.
 * rest 는 마지막 봉이 끝날 때까지 남은 시간("00:32")이다.
 */
export function paintBase(f: Frame, rest: string | null): DealBox[] {
  const { pen, model } = f;
  const { ctx, theme } = pen;
  const ticks = timeTicks(model.bars, model.days, model.tf, f.from, f.to, f.view.barW);
  pen.fill(0, 0, f.width, f.height, theme.bg);

  ctx.save();
  ctx.beginPath();
  ctx.rect(f.left, 0, f.right - f.left, f.bottom);
  ctx.clip();
  paintBands(f);
  paintGrid(f, ticks);
  for (const box of f.boxes) paintPane(f, box);
  paintLevels(f);
  if (f.compare && model.compare) paintLine(f, f.compare, model.compare.lines[0]!, theme.text2);
  const tone = closeColor(f);
  paintLastPrice(f, tone);
  const deals = paintNotes(f);
  const cursorX = paintCursor(f);
  ctx.restore();

  for (const box of f.boxes.slice(1)) pen.horizontal(box.y0, 0, f.width, theme.grid, [], pen.hair * 2);
  paintTimeAxis(f, ticks, cursorX);
  paintPriceAxis(f, tone, rest);
  if (f.compare && f.left) paintCompareAxis(f, f.compare);
  return deals;
}

// ---- 칸 ---------------------------------------------------------------------

/** 눈금 글자가 겹치지 않게 칸의 높이에 맞춘 간격 */
function stepOf(f: Frame, box: Scale & { y0: number; y1: number }, smallest = 0) {
  const height = box.y1 - box.y0;
  const span = (box.max - box.min) * (height / (box.bottom - box.top));
  return niceStep(span, height / (height < 130 ? 22 : f.compact ? 40 : 46), smallest);
}

/** 칸의 위아래 끝까지 채운 눈금 값 */
const gridOf = (box: Box, step: number) => gridValues({ min: valueAt(box, box.y1), max: valueAt(box, box.y0) }, step);
const smallestStep = (box: Box) => (box.pane.unit === 'price' ? tickSize(box.max) : 0);
const labelValues = (f: Frame, box: Box) => (box.blank ? [] : box.pane.fixed ? box.pane.guides : gridOf(box, stepOf(f, box, smallestStep(box))));

function paintGrid(f: Frame, ticks: TimeTick[]) {
  const { pen, model } = f;
  for (const box of f.boxes) {
    if (box.pane.fixed) continue;
    for (const v of labelValues(f, box)) pen.horizontal(yOf(box, v), f.left, f.right, pen.theme.grid);
  }
  for (const tick of ticks) if (!tick.major) pen.vertical(barX(f, tick.index), 0, f.bottom, pen.theme.grid);
  if (isPeriod(model.tf)) return;
  // 날짜가 바뀌는 자리. 하루가 너무 좁게 보일 때는 선이 봉을 가리므로 긋지 않는다
  const starts = model.days.filter((i) => i > 0 && i >= f.from && i <= f.to);
  if (starts.length * 90 < f.right - f.left) for (const i of starts) pen.vertical(barX(f, i) - f.view.barW / 2, 0, f.bottom, pen.theme.line);
}

function paintPane(f: Frame, box: Box) {
  const { pen } = f;
  const { ctx, theme } = pen;
  ctx.save();
  ctx.beginPath();
  ctx.rect(f.left, box.y0, f.right - f.left, box.y1 - box.y0);
  ctx.clip();
  for (const v of box.blank ? [] : box.pane.guides) pen.horizontal(yOf(box, v), f.left, f.right, theme.cross, v === 0 ? [] : [4, 4]);
  for (const layer of box.pane.layers) {
    if (layer.filled) paintBetween(f, box, layer.lines[0]!.values, layer.lines.at(-1)!.values, inkOf(theme, layer.lines[0]!.color));
  }
  if (box.pane.id === 'price') {
    if (f.kind === 'candle') paintCandles(f, box);
    else paintCloses(f, box, f.dots ? theme.result : closeColor(f)); // 빨강과 파랑 점이 묻히지 않게 진한 회색으로 긋는다
  }
  for (const layer of box.pane.layers) {
    for (const line of layer.lines) {
      if (line.look === 'bars' || line.look === 'volume') paintColumns(f, box, line);
      else paintLine(f, box, line, inkOf(theme, line.color));
    }
  }
  ctx.restore();
}

// ---- 축 ---------------------------------------------------------------------

function paintTimeAxis(f: Frame, ticks: TimeTick[], cursorX: number | null) {
  const { pen } = f;
  const { cursor } = f.model;
  const y = f.bottom + (f.height - f.bottom) / 2;
  let stop: { text: string; x: number; half: number } | null = null;
  if (cursor && cursorX !== null) {
    const text = clock(cursor.t);
    const half = pen.measure(text, { weight: 600 }) / 2 + 6;
    stop = { text, half, x: clamp(cursorX, f.left + half, f.right - half) };
  }
  let end = f.left; // 마지막으로 적은 글자의 오른쪽 끝
  for (const tick of ticks) {
    const weight = tick.major ? 600 : 500;
    const half = pen.measure(tick.label, { weight }) / 2;
    const x = Math.max(barX(f, tick.index), tick.major ? f.left + half + 4 : 0); // 날짜는 왼쪽 끝에 걸려도 안으로 들여 적는다
    if (x - half < end || x + half > f.right + 8 || (stop && Math.abs(x - stop.x) < half + stop.half + 4)) continue;
    pen.text(tick.label, x, y, { color: tick.major ? pen.theme.text : pen.theme.axis, weight, align: 'center' });
    end = x + half + 6;
  }
  if (stop) {
    pen.round(stop.x - stop.half, f.bottom + 2, stop.half * 2, 18, 4, pen.theme.bg, pen.theme.ink); // 속을 칠한 이름표는 십자선이 쓴다
    pen.text(stop.text, stop.x, f.bottom + 11, { color: pen.theme.text, weight: 600, align: 'center' });
  }
}

interface Tag {
  y: number;
  text: string;
  sub?: string;
  fill: string;
  ink: string;
  border?: string;
}

function paintPriceAxis(f: Frame, tone: string, rest: string | null) {
  const { pen, model } = f;
  const { theme } = pen;
  if (!model.bars.length) return;
  for (const [i, box] of f.boxes.entries()) {
    const tags: Tag[] = [];
    if (i === 0) {
      const last = model.bars[model.now]?.[CLOSE];
      const base = model.base[model.now];
      if (last !== undefined) tags.push({ y: yOf(box, last), text: box.pane.axis(last), sub: rest ?? undefined, fill: tone, ink: theme.onInk });
      if (base) tags.push({ y: yOf(box, base), text: box.pane.axis(base), fill: theme.bg, ink: theme.text2, border: theme.line });
    }
    for (const { pane, value, color } of model.levels) {
      if (pane === i) tags.push({ y: yOf(box, value), text: box.pane.axis(value), fill: theme.bg, ink: theme.text, border: inkOf(theme, color) });
    }
    const shown = tags.filter((t) => t.y > box.y0 && t.y < box.y1);
    const at = placeLabels(shown.map((t) => ({ y: t.y, height: t.sub ? 34 : 19 })), box.y0 + 1, box.y1 - 1);
    const lowest = box.y1 - (i === f.boxes.length - 1 ? 2 : 7);
    for (const v of labelValues(f, box)) {
      const y = yOf(box, v);
      const covered = shown.some((t, k) => Math.abs(at[k]! - y) < (t.sub ? 24 : 16));
      if (y > box.y0 + 9 && y < lowest && !covered) pen.text(box.pane.axis(v), f.right + 8, y, { color: theme.axis });
    }
    shown.forEach((tag, k) => {
      const height = tag.sub ? 34 : 18;
      pen.round(f.right + 3, at[k]! - height / 2, f.width - f.right - 5, height, 4, tag.fill, tag.border);
      pen.text(tag.text, f.right + 8, at[k]! - (tag.sub ? 7 : 0), { color: tag.ink, weight: 600 });
      if (tag.sub) pen.text(tag.sub, f.right + 8, at[k]! + 8, { color: tag.ink, size: 11 });
    });
  }
}

function paintCompareAxis(f: Frame, scale: Scale) {
  const box = f.boxes[0]!;
  const step = stepOf(f, { ...scale, y0: box.y0, y1: box.y1 });
  const text = f.model.compare!.text;
  for (const v of gridValues(scale, step)) f.pen.text(text(v), f.left - 6, yOf(scale, v), { color: f.pen.theme.axis, align: 'right', size: 11 });
}
