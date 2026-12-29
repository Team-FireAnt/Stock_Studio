import { paintOpenDeals, type DealBox } from './paintNotes';
import { num, pct, signedWon } from '../format';
import { shownTime } from './bars';
import { barX, boxAt, type Frame } from './frame';
import { projector, TEXT_SIZE, type Pencil } from './pencil';
import { clamp, toTick, valueAt } from './scale';
import { measured, type Measure, type Shape } from './shapes';
import { barTime } from './time';

/** 십자선. y 가 null 이면 다른 차트에서 맞춰 온 것이라 세로선만 긋는다. */
export interface Cross {
  index: number;
  y: number | null;
}

/** 위 캔버스. 포인터가 움직일 때마다 여기만 다시 그리고 아래의 봉은 건드리지 않는다. */
export function paintOverlay(f: Frame, cross: Cross | null, pencil: Pencil | null, opened: readonly DealBox[] = []) {
  const { ctx } = f.pen;
  ctx.clearRect(0, 0, f.width, f.height);
  if (!f.model.bars.length) return;
  if (pencil) paintShapes(f, pencil);
  if (cross) paintCross(f, cross);
  paintOpenDeals(f, opened);
}

function paintCross(f: Frame, { index, y }: Cross) {
  const { pen } = f;
  const { theme } = pen;
  const x = barX(f, index);
  if (x >= f.left && x <= f.right) {
    pen.vertical(x, 0, f.bottom, theme.cross, [4, 4]);
    const bar = f.model.bars[index];
    if (bar) {
      const text = barTime(shownTime(bar, f.model.tf), f.model.tf);
      const half = pen.measure(text, { weight: 600 }) / 2 + 7;
      const at = clamp(x, half, f.width - half);
      pen.round(at - half, f.bottom + 2, half * 2, 18, 4, theme.label);
      pen.text(text, at, f.bottom + 11, { color: theme.labelText, weight: 600, align: 'center' });
    }
  }
  const box = y === null ? undefined : f.boxes[boxAt(f, y)];
  if (y === null || !box) return;
  pen.horizontal(y, f.left, f.right, theme.cross, [4, 4]);
  const value = valueAt(box, y);
  axisLabel(f, y, box.pane.unit === 'price' ? num(toTick(value)) : box.pane.axis(value));
  if (f.compare && f.left && box === f.boxes[0]) {
    const text = pct(valueAt(f.compare, y));
    pen.round(2, y - 9, f.left - 4, 18, 4, theme.label);
    pen.text(text, f.left - 6, y, { color: theme.labelText, size: 11, weight: 600, align: 'right' });
  }
}

function axisLabel(f: Frame, y: number, text: string) {
  f.pen.round(f.right + 3, y - 9, f.width - f.right - 5, 18, 4, f.pen.theme.label);
  f.pen.text(text, f.right + 8, y, { color: f.pen.theme.labelText, weight: 600 });
}

// ---- 사용자가 그린 것 ----------------------------------------------------------------

function paintShapes(f: Frame, pencil: Pencil) {
  const { ctx } = f.pen;
  const box = f.boxes[0]!;
  ctx.save();
  ctx.beginPath();
  ctx.rect(f.left, box.y0, f.width - f.left, box.y1 - box.y0);
  ctx.clip();
  for (const shape of pencil.shapes()) {
    const erasing = pencil.tool === 'eraser' && shape.id === pencil.hovered;
    ctx.globalAlpha = erasing ? 0.35 : 1; // 누르면 지워진다는 뜻
    paintShape(f, shape, !erasing && (shape.id === pencil.hovered || shape.id === pencil.selected));
    ctx.globalAlpha = 1;
  }
  const measure = pencil.measuring();
  if (measure) paintMeasure(f, measure);
  ctx.restore();
}

function paintShape(f: Frame, shape: Shape, touched: boolean) {
  const { pen } = f;
  const { ctx, theme } = pen;
  const project = projector(f);
  const a = project(shape.a);
  const width = touched ? 2.25 : 1.5;
  if (shape.kind === 'hline') {
    pen.line(f.left, a.y, f.right, a.y, theme.ink, [], width);
    pen.round(f.right + 3, a.y - 9, f.width - f.right - 5, 18, 4, theme.bg, theme.ink);
    pen.text(num(shape.a.price), f.right + 8, a.y, { color: theme.text, weight: 600 });
    return;
  }
  ctx.save();
  ctx.beginPath();
  ctx.rect(f.left, 0, f.right - f.left, f.bottom);
  ctx.clip();
  if (shape.kind === 'text') {
    if (touched) pen.round(a.x - 5, a.y - 12, pen.measure(shape.text, { size: TEXT_SIZE, weight: 600 }) + 10, 24, 5, theme.bg, theme.line);
    pen.text(shape.text, a.x, a.y, { color: theme.text, size: TEXT_SIZE, weight: 600, halo: true });
  } else {
    const b = project(shape.b);
    if (shape.kind === 'trend') pen.line(a.x, a.y, b.x, b.y, theme.ink, [], width);
    else {
      pen.fill(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y), theme.ink, 0.07);
      ctx.strokeStyle = theme.ink;
      ctx.lineWidth = width;
      ctx.strokeRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y));
    }
    if (touched) for (const p of [a, b]) pen.dot(p.x, p.y, 4, theme.bg, theme.ink, 3);
  }
  ctx.restore();
}

/** 두 점 사이를 잰 상자. 오른 폭이면 오름 색, 내린 폭이면 내림 색으로 칠하고 부호를 함께 적는다. */
function paintMeasure(f: Frame, m: Measure) {
  const { pen } = f;
  const { theme } = pen;
  const project = projector(f);
  const a = project(m.a);
  const b = project(m.b);
  const got = measured(m, f.model.bars, f.model.tf);
  const tone = got.price > 0 ? theme.up : got.price < 0 ? theme.down : theme.flat;
  pen.fill(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y), tone, 0.14);
  const midX = (a.x + b.x) / 2;
  const midY = (a.y + b.y) / 2;
  const headY = Math.sign(b.y - a.y) * 5;
  const headX = Math.sign(b.x - a.x) * 5;
  pen.line(midX, a.y, midX, b.y, tone);
  pen.line(midX - 4, b.y - headY, midX, b.y, tone);
  pen.line(midX + 4, b.y - headY, midX, b.y, tone);
  pen.line(a.x, midY, b.x, midY, tone);
  pen.line(b.x - headX, midY - 4, b.x, midY, tone);
  pen.line(b.x - headX, midY + 4, b.x, midY, tone);

  const count = num(Math.abs(got.bars));
  const lines = [`${signedWon(got.price)} (${pct(got.pct)})`, f.model.tf === 'tick' ? `체결 ${count}건` : `봉 ${count}개`];
  const half = Math.max(...lines.map((t) => pen.measure(t, { weight: 600 }))) / 2 + 10;
  const box = f.boxes[0]!;
  const x = clamp(midX, f.left + half + 4, f.right - half - 4);
  const below = b.y > a.y;
  const y = clamp(below ? b.y + 26 : b.y - 26, box.top + 6, box.y1 - 22); // 위쪽은 범례에 가리지 않게
  pen.round(x - half, y - 19, half * 2, 38, 6, theme.bg, tone);
  pen.text(lines[0]!, x, y - 8, { color: tone, weight: 600, align: 'center' });
  pen.text(lines[1]!, x, y + 9, { color: theme.text2, align: 'center', size: 11 });
}
