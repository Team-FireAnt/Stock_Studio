import type { Anchor, Drawing } from "./model";

// 사용자가 차트에 그린 선과 글자의 자리 계산(FE-CHART-18). 좌표는 시각과 가격으로 저장한다.

export interface Point { x: number; y: number }
export type ToPoint = (anchor: Anchor) => Point;

export const HIT_DISTANCE = 7;
export const TEXT_LIMIT = 60;
export const UNDO_LIMIT = 50;

export function distanceToSegment(point: Point, a: Point, b: Point): number {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const size = dx * dx + dy * dy;
  const along = size === 0 ? 0 : Math.max(0, Math.min(1, ((point.x - a.x) * dx + (point.y - a.y) * dy) / size));
  return Math.hypot(point.x - (a.x + along * dx), point.y - (a.y + along * dy));
}

export type Grip = "a" | "b" | "all";
export interface Hit { drawing: Drawing; grip: Grip }

/** 마우스에 닿은 그림. 나중에 그린 것이 위에 있으므로 뒤에서부터 찾는다. */
export function hitDrawing(
  drawings: Drawing[], point: Point, toPoint: ToPoint, priceY: (price: number) => number, textWidth: (text: string) => number,
): Hit | null {
  for (let index = drawings.length - 1; index >= 0; index -= 1) {
    const drawing = drawings[index];
    if (drawing.kind === "hline") {
      if (Math.abs(point.y - priceY(drawing.price)) <= HIT_DISTANCE) return { drawing, grip: "all" };
      continue;
    }
    const a = toPoint(drawing.a);
    if (drawing.kind === "text") {
      const width = textWidth(drawing.text) + 12;
      if (point.x >= a.x - 4 && point.x <= a.x + width && Math.abs(point.y - a.y) <= 13) return { drawing, grip: "all" };
      continue;
    }
    const b = toPoint(drawing.b);
    if (Math.hypot(point.x - a.x, point.y - a.y) <= HIT_DISTANCE + 2) return { drawing, grip: "a" };
    if (Math.hypot(point.x - b.x, point.y - b.y) <= HIT_DISTANCE + 2) return { drawing, grip: "b" };
    if (drawing.kind === "trend") {
      if (distanceToSegment(point, a, b) <= HIT_DISTANCE) return { drawing, grip: "all" };
      continue;
    }
    const inside = point.x >= Math.min(a.x, b.x) && point.x <= Math.max(a.x, b.x) && point.y >= Math.min(a.y, b.y) && point.y <= Math.max(a.y, b.y);
    if (inside) return { drawing, grip: "all" };
  }
  return null;
}

export function moveDrawing(drawing: Drawing, grip: Grip, moved: (anchor: Anchor) => Anchor): Drawing {
  if (drawing.kind === "hline") return { ...drawing, price: moved({ t: 0, price: drawing.price }).price };
  if (drawing.kind === "text") return { ...drawing, a: moved(drawing.a) };
  return {
    ...drawing,
    a: grip === "b" ? drawing.a : moved(drawing.a),
    b: grip === "a" ? drawing.b : moved(drawing.b),
  };
}

/** 되돌리기를 50번까지 기억한다. */
export class DrawingHistory {
  private past: Drawing[][] = [];
  private future: Drawing[][] = [];
  now: Drawing[];
  constructor(initial: Drawing[]) {
    this.now = initial;
  }
  push(next: Drawing[]): void {
    this.past.push(this.now);
    if (this.past.length > UNDO_LIMIT) this.past.shift();
    this.future = [];
    this.now = next;
  }
  undo(): boolean {
    const before = this.past.pop();
    if (!before) return false;
    this.future.push(this.now);
    this.now = before;
    return true;
  }
  redo(): boolean {
    const next = this.future.pop();
    if (!next) return false;
    this.past.push(this.now);
    this.now = next;
    return true;
  }
  get canUndo(): boolean {
    return this.past.length > 0;
  }
  get canRedo(): boolean {
    return this.future.length > 0;
  }
}

let counter = 0;
export const newDrawingId = (): string => `${Date.now().toString(36)}-${(counter += 1)}`;
