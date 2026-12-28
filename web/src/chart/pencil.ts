import { barX, type Frame } from './frame';
import { clamp, toTick, valueAt, yOf } from './scale';
import { hitShape, indexOfTime, moveShape, moveTime, timeAt } from './shapes';
import type { Anchor, Measure, Part, Point, Project, Shape, Tool } from './shapes';
import { shapeStore } from './shapeStore';
import { indexAt } from './viewport';

export const TEXT_SIZE = 13;
/** 이만큼(px) 움직이면 누른 것이 아니라 끈 것으로 본다 */
export const DRAG = 4;

/** 그리기 도구가 차트에서 빌려 쓰는 것 */
export interface Desk {
  symbol(): string;
  frame(): Frame | null;
  /** 위 캔버스를 다시 그리게 한다 */
  redraw(): void;
  onTool(tool: Tool): void;
  /** 글자를 받을 입력 칸을 연다 */
  onType(at: Anchor, point: Point): void;
}

interface Grab {
  shape: Shape;
  part: Part;
  start: Anchor;
  /** 옮기는 중인 모습. 놓을 때 저장한다 */
  now: Shape;
}

/** 그리기 도구. 어떤 도구를 쥐고 있는지와 그리는 중인 모양을 기억하고, 다 그리면 저장한 뒤 커서로 돌아간다. */
export class Pencil {
  tool: Tool = 'cursor';
  selected: string | null = null;
  hovered: string | null = null;
  measure: Measure | null = null;
  private draft: { kind: 'trend' | 'rect' | 'measure'; a: Anchor; b: Anchor; pressedAt: Point } | null = null;
  private grab: Grab | null = null;

  constructor(private readonly desk: Desk) {}

  take(tool: Tool) {
    this.tool = tool;
    this.draft = null;
    this.measure = null;
    if (tool !== 'cursor') this.selected = null;
    this.desk.onTool(tool);
    this.desk.redraw();
  }

  /** 그리던 것이나 고른 것을 놓는다. 놓을 것이 없으면 false */
  cancel(): boolean {
    const busy = this.tool !== 'cursor' || this.selected !== null || this.measure !== null;
    this.selected = null;
    this.grab = null;
    if (busy) this.take('cursor');
    return busy;
  }

  // ---- 포인터 ----

  /** 손가락이 하나 더 닿거나 브라우저가 스크롤로 가져가면, 그리거나 옮기던 것을 없던 일로 한다. */
  drop() {
    this.draft = null;
    this.grab = null;
    this.desk.redraw();
  }

  /** 돌려준 값이 true 면 도구가 쓴 것이므로 차트를 끌지 않는다. */
  down(p: Point): boolean {
    this.measure = null;
    if (this.tool === 'cursor') {
      const hit = this.find(p);
      this.selected = hit?.shape.id ?? null;
      const start = this.anchor(p, false);
      this.grab = hit && start ? { ...hit, start, now: hit.shape } : null;
      this.desk.redraw();
      return hit !== null;
    }
    if (this.tool === 'eraser') {
      const hit = this.find(p);
      if (hit) this.remove(hit.shape.id);
      return true;
    }
    const at = this.anchor(p);
    if (!at || this.tool === 'text') return true;
    if (this.tool === 'hline') this.add({ id: crypto.randomUUID(), kind: 'hline', a: at });
    else if (this.draft) this.finish(at);
    else this.draft = { kind: this.tool, a: at, b: at, pressedAt: p };
    this.desk.redraw();
    return true;
  }

  move(p: Point) {
    if (this.grab) this.drag(p, this.grab);
    else if (this.draft) this.draft.b = this.anchor(p) ?? this.draft.b;
    else {
      const id = this.tool === 'cursor' || this.tool === 'eraser' ? (this.find(p)?.shape.id ?? null) : null;
      if (id === this.hovered) return;
      this.hovered = id;
    }
    this.desk.redraw();
  }

  up(p: Point) {
    if (this.grab) {
      const { shape, now } = this.grab;
      this.grab = null;
      if (now !== shape) this.replace(now);
    } else if (this.draft && Math.hypot(p.x - this.draft.pressedAt.x, p.y - this.draft.pressedAt.y) > DRAG) {
      this.finish(this.anchor(p) ?? this.draft.b); // 누른 채 끌어서 한 번에 그렸다
    }
    this.desk.redraw();
  }

  /** 글자 도구로 누른 자리에 입력 칸을 연다. */
  click(p: Point) {
    const at = this.tool === 'text' ? this.anchor(p) : null;
    if (at) this.desk.onType(at, p);
  }

  /** 포인터 아래에 고를 수 있는 것이 있으면 손 모양으로 바꾼다. */
  get mouse(): string {
    if (this.tool === 'text') return 'text';
    return this.hovered && (this.tool === 'cursor' || this.tool === 'eraser') ? 'pointer' : 'crosshair';
  }

  // ---- 바꾸기 ----

  addText(a: Anchor, text: string) {
    if (text.trim()) this.add({ id: crypto.randomUUID(), kind: 'text', a, text: text.trim() });
    else this.take('cursor');
  }

  /** 고른 그림을 지운다. 고른 것이 없거나 되돌리기로 이미 사라졌으면 false */
  removeSelected(): boolean {
    const shape = this.saved().find((s) => s.id === this.selected);
    if (shape) this.remove(shape.id);
    return shape !== undefined;
  }

  private add(shape: Shape) {
    shapeStore.set(this.desk.symbol(), [...this.saved(), shape]);
    this.take('cursor');
    this.selected = shape.id;
  }

  private replace(shape: Shape) {
    shapeStore.set(this.desk.symbol(), this.saved().map((s) => (s.id === shape.id ? shape : s)));
  }

  private remove(id: string) {
    this.selected = this.hovered = null;
    shapeStore.set(this.desk.symbol(), this.saved().filter((s) => s.id !== id));
  }

  private finish(b: Anchor) {
    const { kind, a } = this.draft!;
    this.draft = null;
    if (kind === 'measure') {
      this.take('cursor');
      this.measure = { a, b };
    } else this.add({ id: crypto.randomUUID(), kind, a, b });
  }

  private drag(p: Point, grab: Grab) {
    const f = this.desk.frame();
    const at = this.anchor(p, false);
    if (!f || !at) return;
    const { bars, tf } = f.model;
    const moved = indexOfTime(bars, tf, at.t) - indexOfTime(bars, tf, grab.start.t);
    const raw = moveShape(grab.shape, grab.part, (t) => moveTime(bars, tf, t, moved), at.price - grab.start.price);
    const snap = (a: Anchor): Anchor => ({ t: a.t, price: toTick(a.price) });
    grab.now = 'b' in raw ? { ...raw, a: snap(raw.a), b: snap(raw.b) } : { ...raw, a: snap(raw.a) };
  }

  // ---- 읽기 ----

  private saved() {
    return shapeStore.get(this.desk.symbol());
  }

  /** 지금 그려야 하는 모양. 옮기거나 그리는 중인 것까지 들어 있다. */
  shapes(): readonly Shape[] {
    const list = this.grab ? this.saved().map((s) => (s.id === this.grab!.now.id ? this.grab!.now : s)) : this.saved();
    if (!this.draft || this.draft.kind === 'measure') return list;
    return [...list, { id: 'draft', kind: this.draft.kind, a: this.draft.a, b: this.draft.b }];
  }

  measuring(): Measure | null {
    return this.draft?.kind === 'measure' ? this.draft : this.measure;
  }

  private find(p: Point): { shape: Shape; part: Part } | null {
    const f = this.desk.frame();
    if (!f || p.y > f.boxes[0]!.y1) return null;
    const project = projector(f);
    for (const shape of this.saved().toReversed()) {
      const width = shape.kind === 'text' ? f.pen.measure(shape.text, { size: TEXT_SIZE, weight: 600 }) : 0;
      const part = hitShape(shape, project, p, { width, height: TEXT_SIZE });
      if (part) return { shape, part };
    }
    return null;
  }

  /** 화면의 점을 봉의 시각과 가격으로. 가격은 호가에 맞추고, 첫 봉의 왼쪽은 첫 봉으로 친다. */
  private anchor(p: Point, onTick = true): Anchor | null {
    const f = this.desk.frame();
    if (!f || !f.model.bars.length) return null;
    const box = f.boxes[0]!;
    const price = valueAt(box, clamp(p.y, box.y0, box.y1));
    const index = Math.max(0, Math.round(indexAt(f.view, f.right - f.left, p.x - f.left)));
    return { t: timeAt(f.model.bars, f.model.tf, index), price: onTick ? toTick(price) : price };
  }
}

export const projector = (f: Frame): Project => (a) => ({
  x: barX(f, indexOfTime(f.model.bars, f.model.tf, a.t)),
  y: yOf(f.boxes[0]!, a.price),
});
