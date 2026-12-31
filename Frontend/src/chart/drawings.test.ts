import { describe, expect, it } from "vitest";
import { distanceToSegment, DrawingHistory, hitDrawing, moveDrawing, UNDO_LIMIT } from "./drawings";
import type { Anchor, Drawing } from "./model";

const line: Drawing = { id: "1", kind: "trend", a: { t: 0, price: 0 }, b: { t: 100, price: 100 } };
const level: Drawing = { id: "2", kind: "hline", price: 50 };
const box: Drawing = { id: "3", kind: "rect", a: { t: 200, price: 0 }, b: { t: 300, price: 100 } };
const toPoint = (anchor: Anchor) => ({ x: anchor.t, y: anchor.price });
const hit = (drawings: Drawing[], x: number, y: number) => hitDrawing(drawings, { x, y }, toPoint, (price) => price, (text) => text.length * 8);

describe("차트에 그린 것", () => {
  it("선까지의 거리는 끝을 넘으면 끝점까지의 거리다", () => {
    expect(distanceToSegment({ x: 50, y: 0 }, { x: 0, y: 0 }, { x: 100, y: 0 })).toBe(0);
    expect(distanceToSegment({ x: 103, y: 4 }, { x: 0, y: 0 }, { x: 100, y: 0 })).toBe(5);
    expect(distanceToSegment({ x: 3, y: 4 }, { x: 0, y: 0 }, { x: 0, y: 0 })).toBe(5);
  });
  it("끝을 잡으면 끝만, 가운데를 잡으면 통째로 잡힌다", () => {
    expect(hit([line], 2, 2)?.grip).toBe("a");
    expect(hit([line], 99, 101)?.grip).toBe("b");
    expect(hit([line], 40, 42)?.grip).toBe("all");
    expect(hit([line], 80, 20)).toBeNull();
    expect(hit([box], 250, 50)?.grip).toBe("all");
  });
  it("겹치면 나중에 그린 것이 잡힌다", () => {
    expect(hit([line, level], 50, 50)?.drawing.id).toBe("2");
  });
  it("끝을 옮기면 다른 끝은 그대로다", () => {
    const shift = (anchor: Anchor) => ({ t: anchor.t + 10, price: anchor.price + 5 });
    expect(moveDrawing(line, "a", shift)).toMatchObject({ a: { t: 10, price: 5 }, b: { t: 100, price: 100 } });
    expect(moveDrawing(line, "all", shift)).toMatchObject({ a: { t: 10, price: 5 }, b: { t: 110, price: 105 } });
    expect(moveDrawing(level, "all", shift)).toMatchObject({ price: 55 });
  });
  it("되돌리고 다시 한다. 새로 그리면 다시 할 것이 사라지고, 한도까지만 기억한다", () => {
    const history = new DrawingHistory([]);
    history.push([line]);
    history.push([line, level]);
    expect(history.undo()).toBe(true);
    expect(history.now).toEqual([line]);
    expect(history.redo()).toBe(true);
    expect(history.now).toEqual([line, level]);
    history.undo();
    history.push([box]);
    expect(history.canRedo).toBe(false);
    for (let count = 0; count < UNDO_LIMIT + 10; count += 1) history.push([level]);
    let undone = 0;
    while (history.undo()) undone += 1;
    expect(undone).toBe(UNDO_LIMIT);
  });
});
