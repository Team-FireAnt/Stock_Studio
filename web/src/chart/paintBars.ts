import { barDirection, CLOSE, HIGH, LOW, OPEN, TIME } from './bars';
import { inkOf } from './studies';
import { barX, type Box, type Frame } from './frame';
import type { Pen } from './pen';
import { yOf, type Scale } from './scale';
import type { Line } from './studies';
import type { Theme } from './theme';
import { dayOf, isPeriod } from './time';

/** 봉과 지표처럼 봉마다 하나씩 있는 것을 그린다. 봉 하나가 1px 보다 좁아도 느려지지 않게, 같은 픽셀에 겹치는 봉은 하나로 합친다. */

interface Column {
  /** 기기 픽셀로 센 가운데의 x */
  px: number;
  from: number;
  to: number;
}

function* columns(f: Frame, from: number, to: number): Generator<Column> {
  const { dpr } = f.pen;
  const step = f.view.barW * dpr;
  const zero = barX(f, 0) * dpr;
  for (let i = from; i <= to; ) {
    const px = Math.round(zero + i * step);
    let last = i;
    if (step < 1) while (last < to && Math.round(zero + (last + 1) * step) === px) last++;
    yield { px, from: i, to: last };
    i = last + 1;
  }
}

/** 몸통의 너비(기기 픽셀). 봉 사이에 1px 이상을 비우고, 심지가 몸통 한가운데에 오게 홀짝을 맞춘다. */
export function bodyWidth(barW: number, dpr: number): number {
  const wick = Math.max(1, Math.floor(dpr));
  const slot = barW * dpr;
  if (slot < 4) return wick;
  let body = Math.min(Math.round(slot * 0.74), Math.floor(slot) - 1, Math.round(26 * dpr));
  if ((body - wick) % 2) body--;
  return Math.max(body, wick);
}

const toneOf = (theme: Theme, direction: number) => (direction > 0 ? theme.up : direction < 0 ? theme.down : theme.flat);

/** 네모를 색별로 모아 두었다가 한 번에 칠한다. 색을 바꾸는 일이 네모를 그리는 일보다 느리다. 좌표는 기기 픽셀이다. */
class Boxes {
  private readonly byColor = new Map<string, number[]>();

  add(color: string, x: number, y: number, w: number, h: number) {
    let list = this.byColor.get(color);
    if (!list) this.byColor.set(color, (list = []));
    list.push(x, y, w, h);
  }

  paint({ ctx }: Pen, alpha = 1) {
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = alpha;
    for (const [color, rects] of this.byColor) {
      ctx.fillStyle = color;
      for (let k = 0; k < rects.length; k += 4) ctx.fillRect(rects[k]!, rects[k + 1]!, rects[k + 2]!, rects[k + 3]!);
    }
    ctx.restore();
  }
}

export function paintCandles(f: Frame, box: Box) {
  const { bars } = f.model;
  const { dpr, theme } = f.pen;
  const wick = Math.max(1, Math.floor(dpr));
  const body = bodyWidth(f.view.barW, dpr);
  const y = (price: number) => Math.round(yOf(box, price) * dpr);
  const boxes = new Boxes();
  for (const c of columns(f, f.from, f.to)) {
    const first = bars[c.from]!;
    const last = bars[c.to]!;
    let high = first[HIGH];
    let low = first[LOW];
    for (let i = c.from + 1; i <= c.to; i++) {
      high = Math.max(high, bars[i]![HIGH]);
      low = Math.min(low, bars[i]![LOW]);
    }
    const color = toneOf(theme, c.from === c.to ? barDirection(bars, c.from) : last[CLOSE] - first[OPEN]);
    const top = y(high);
    boxes.add(color, c.px - (wick >> 1), top, wick, Math.max(wick, y(low) - top));
    if (body > wick) {
      const upper = y(Math.max(first[OPEN], last[CLOSE]));
      boxes.add(color, c.px - (body >> 1), upper, body, Math.max(wick, y(Math.min(first[OPEN], last[CLOSE])) - upper));
    }
  }
  boxes.paint(f.pen);
}

/** 0 에서 자라는 막대. 거래량은 봉의 방향으로, 나머지는 선의 색으로 칠한다. */
export function paintColumns(f: Frame, box: Box, line: Line) {
  const { dpr, theme } = f.pen;
  const width = bodyWidth(f.view.barW, dpr);
  const zero = Math.round(yOf(box, 0) * dpr);
  const boxes = new Boxes();
  for (const c of columns(f, f.from, f.to)) {
    let v = 0;
    for (let i = c.from; i <= c.to; i++) if (Math.abs(line.values[i]!) > Math.abs(v)) v = line.values[i]!;
    if (!v) continue;
    const end = Math.round(yOf(box, v) * dpr);
    const height = Math.max(1, Math.abs(end - zero));
    const color = line.look === 'volume' ? toneOf(theme, barDirection(f.model.bars, c.to)) : inkOf(theme, line.color);
    boxes.add(color, c.px - (width >> 1), v > 0 ? zero - height : zero, width, height);
  }
  boxes.paint(f.pen, 0.5);
}

/** 값을 이은 선. 값없음(NaN)에서 끊기고, 양옆으로 화면 밖의 봉 하나까지 이어 그린다. */
function tracePath(f: Frame, scale: Scale, values: ArrayLike<number>, daily = false): Path2D {
  const { bars, tf } = f.model;
  const path = new Path2D();
  let drawing = false;
  for (const c of columns(f, Math.max(0, f.from - 1), Math.min(bars.length - 1, f.to + 1))) {
    let min = Infinity;
    let max = -Infinity;
    for (let i = c.from; i <= c.to; i++) {
      const v = values[i]!;
      if (v < min) min = v; // NaN 과 견주면 언제나 거짓이라 저절로 건너뛴다
      if (v > max) max = v;
    }
    const newDay = daily && !isPeriod(tf) && c.from > 0 && dayOf(bars[c.from]![TIME]) !== dayOf(bars[c.from - 1]![TIME]);
    if (min > max || newDay) drawing = false;
    if (min > max) continue;
    const x = c.px / f.pen.dpr;
    if (!drawing) path.moveTo(x - 0.1, yOf(scale, min)); // 값이 하나뿐이어도 점으로 보이게 아주 짧은 선을 만든다
    path.lineTo(x, yOf(scale, min));
    if (max > min) path.lineTo(x, yOf(scale, max));
    drawing = true;
  }
  return path;
}

export function paintLine(f: Frame, scale: Scale, line: Line, color: string, width = 1.5) {
  const { ctx } = f.pen;
  ctx.strokeStyle = color;
  ctx.lineWidth = line.look === 'thin' ? 1 : width;
  ctx.lineCap = line.look === 'dash' ? 'butt' : 'round';
  ctx.setLineDash(line.look === 'dash' ? [5, 4] : []);
  ctx.stroke(tracePath(f, scale, line.values, line.daily));
  ctx.setLineDash([]);
  ctx.lineCap = 'butt';
}

/** 두 선 사이를 옅게 칠한다(볼린저밴드). */
export function paintBetween(f: Frame, box: Box, upper: Float64Array, lower: Float64Array, color: string) {
  const { ctx } = f.pen;
  const to = Math.min(f.model.bars.length - 1, f.to + 1);
  let from = Math.max(0, f.from - 1);
  while (from <= to && Number.isNaN(upper[from]!)) from++;
  if (from > to) return;
  ctx.beginPath();
  for (let i = from; i <= to; i++) ctx.lineTo(barX(f, i), yOf(box, upper[i]!));
  for (let i = to; i >= from; i--) ctx.lineTo(barX(f, i), yOf(box, lower[i]!));
  ctx.fillStyle = color;
  ctx.globalAlpha = 0.09;
  ctx.fill();
  ctx.globalAlpha = 1;
}

/** 종가를 이은 선. area 면 그 아래를 옅게 칠한다. */
export function paintCloses(f: Frame, box: Box, color: string) {
  if (f.from > f.to) return;
  const { ctx } = f.pen;
  const path = tracePath(f, box, f.model.closes);
  if (f.kind === 'area') {
    const area = new Path2D(path);
    area.lineTo(barX(f, Math.min(f.model.bars.length - 1, f.to + 1)), box.y1);
    area.lineTo(barX(f, Math.max(0, f.from - 1)), box.y1);
    ctx.fillStyle = color;
    ctx.globalAlpha = 0.1;
    ctx.fill(area);
    ctx.globalAlpha = 1;
  }
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.lineCap = 'round';
  ctx.stroke(path);
  ctx.lineCap = 'butt';
}
