import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { makeFrame, type FrameInput } from './frame';
import { buildModel } from './model';
import type { Pen } from './pen';
import { Pencil, projector } from './pencil';
import { shapeStore } from './shapeStore';
import type { Anchor, Point, Tool } from './shapes';

const open = kstEpoch('2026-12-24', '09:00');
const bars: BarTuple[] = Array.from({ length: 200 }, (_, i) => [open + i * 60, 165_000, 166_000, 164_000, 165_000, 1, 1]);
const model = buildModel({ symbol: 'A', tf: '1m', bars });
/** 봉 하나가 10px. 봉 199 가 오른쪽 끝(x=900)에 있다 */
const input: FrameInput = {
  pen: { measure: () => 60 } as unknown as Pen, model, kind: 'candle', compact: false, view: { right: 199, barW: 10 },
  width: 960, height: 600, left: 0, axisW: 60, axisH: 24, legendH: 0, legendW: 0, manual: { min: 160_000, max: 170_000 },
};
const frame = makeFrame(input);

let tools: Tool[];
let typed: Anchor | null;
let pencil: Pencil;
const shapes = () => shapeStore.get('A');
const press = (p: Point) => pencil.down(p);
const drag = (from: Point, to: Point) => {
  pencil.down(from);
  pencil.move(to);
  pencil.up(to);
};
const click = (p: Point) => drag(p, p);

beforeEach(() => {
  const saved = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => saved.set(k, v),
    removeItem: (k: string) => saved.delete(k),
  });
  shapeStore.set('A', []);
  tools = [];
  typed = null;
  pencil = new Pencil({ symbol: () => 'A', frame: () => frame, redraw: () => {}, onTool: (t) => tools.push(t), onType: (at) => (typed = at) });
});

describe('그리기', () => {
  it('끌어서 그리면 두 점이 봉의 시각과 호가에 붙고, 커서로 돌아간다', () => {
    pencil.take('trend');
    drag({ x: 703, y: 200 }, { x: 798, y: 301 });
    const [line] = shapes();
    expect(line).toMatchObject({ kind: 'trend', a: { t: open + 179 * 60 }, b: { t: open + 189 * 60 } });
    if (line?.kind !== 'trend') throw new Error('추세선이 아니다');
    expect([line.a.price % 100, line.b.price % 100]).toEqual([0, 0]);
    expect(line.a.price).toBeGreaterThan(line.b.price);
    expect([pencil.tool, pencil.selected]).toEqual(['cursor', line.id]);
    expect(tools).toEqual(['trend', 'cursor']);
  });

  it('두 번 눌러서도 그린다. 그리는 동안에는 저장하지 않고 모양만 보여 준다', () => {
    pencil.take('rect');
    click({ x: 700, y: 200 });
    pencil.move({ x: 760, y: 260 });
    expect(shapes()).toHaveLength(0);
    expect(pencil.shapes()).toHaveLength(1);
    click({ x: 800, y: 300 });
    expect(shapes()).toMatchObject([{ kind: 'rect' }]);
  });

  it('가로선은 한 번 누르면 된다', () => {
    pencil.take('hline');
    press({ x: 400, y: 300 });
    expect(shapes()).toMatchObject([{ kind: 'hline' }]);
  });

  it('글자는 누른 자리에 입력 칸을 열고, 빈 글자는 남기지 않는다', () => {
    pencil.take('text');
    click({ x: 500, y: 300 });
    expect(typed).toBeNull(); // 누르는 동안에는 열지 않는다. 브라우저가 초점을 뺏어 간다
    pencil.click({ x: 500, y: 300 });
    expect(typed).not.toBeNull();
    pencil.addText(typed!, '  여기서 다시 보기 ');
    pencil.addText(typed!, '   ');
    expect(shapes()).toMatchObject([{ kind: 'text', text: '여기서 다시 보기' }]);
  });

  it('재기는 화면에만 남고, 다음에 누르면 사라진다', () => {
    pencil.take('measure');
    drag({ x: 700, y: 300 }, { x: 800, y: 200 });
    expect(pencil.measuring()).not.toBeNull();
    expect(shapes()).toHaveLength(0);
    press({ x: 100, y: 500 });
    expect(pencil.measuring()).toBeNull();
  });

  it('그리다가 그만두면 아무것도 남지 않는다', () => {
    pencil.take('trend');
    press({ x: 700, y: 200 });
    expect(pencil.cancel()).toBe(true);
    pencil.up({ x: 800, y: 300 });
    expect([shapes().length, pencil.shapes().length, pencil.cancel()]).toEqual([0, 0, false]);
  });
});

it('두 손가락으로 벌리기 시작하면 그리던 것을 버리고 도구는 그대로 쥔다', () => {
  pencil.take('trend');
  press({ x: 700, y: 200 });
  pencil.drop();
  pencil.up({ x: 800, y: 300 });
  expect([shapes().length, pencil.shapes().length, pencil.tool]).toEqual([0, 0, 'trend']);
});

it('첫 봉의 왼쪽에 찍으면 첫 봉에 붙는다', () => {
  const few = makeFrame({ ...input, model: buildModel({ symbol: 'A', tf: '1m', bars: bars.slice(0, 5) }), view: { right: 40, barW: 10 } });
  const drawing = new Pencil({ symbol: () => 'A', frame: () => few, redraw: () => {}, onTool: () => {}, onType: () => {} });
  drawing.take('hline');
  drawing.down({ x: 20, y: 300 });
  expect(shapes()[0]!.a.t).toBe(open);
});

describe('고치고 지우기', () => {
  beforeEach(() => {
    pencil.take('trend');
    drag({ x: 700, y: 200 }, { x: 800, y: 300 });
  });
  const line = () => {
    const [s] = shapes();
    if (s?.kind !== 'trend') throw new Error('추세선이 아니다');
    return s;
  };

  it('몸통을 끌면 통째로 옮기고, 한 번에 되돌린다', () => {
    const before = line();
    pencil.down({ x: 750, y: 250 });
    for (let i = 1; i <= 5; i++) pencil.move({ x: 750 - i * 10, y: 250 });
    expect(line()).toEqual(before); // 놓기 전에는 저장하지 않는다
    pencil.up({ x: 700, y: 250 });
    expect([line().a.t - before.a.t, line().b.t - before.b.t]).toEqual([-300, -300]);
    shapeStore.undo('A');
    expect(line()).toEqual(before);
  });

  it('끝점을 끌면 그 점만 옮긴다', () => {
    const before = line();
    const end = projector(frame)(before.b);
    drag(end, { x: end.x + 50, y: end.y });
    expect(line().a).toEqual(before.a);
    expect(line().b.t).toBe(before.b.t + 300);
  });

  it('빈 자리를 누르면 차트를 끌 수 있게 놓아준다', () => {
    expect(press({ x: 100, y: 500 })).toBe(false);
    expect(pencil.selected).toBeNull();
    expect(press({ x: 750, y: 250 })).toBe(true);
  });

  it('고른 것이 되돌리기로 이미 사라졌으면 지울 것이 없다', () => {
    pencil.take('hline');
    press({ x: 400, y: 300 });
    shapeStore.undo('A');
    expect([pencil.selected !== null, pencil.removeSelected()]).toEqual([true, false]);
  });

  it('고른 것을 지우고, 지우개로도 지운다', () => {
    expect(pencil.removeSelected()).toBe(true);
    expect(shapes()).toHaveLength(0);
    expect(pencil.removeSelected()).toBe(false);
    shapeStore.undo('A');
    pencil.take('eraser');
    press({ x: 100, y: 500 });
    expect(shapes()).toHaveLength(1);
    press({ x: 750, y: 250 });
    expect(shapes()).toHaveLength(0);
  });
});
