import { describe, expect, it } from "vitest";
import { moveTo, placeAt } from "./reorder";

describe("전략의 자리 옮기기", () => {
  it("끌던 것만 옮기고 나머지의 순서는 그대로다", () => {
    expect(moveTo(["A", "B", "C", "D"], 0, 2)).toEqual(["B", "C", "A", "D"]);
    expect(moveTo(["A", "B", "C", "D"], 3, 1)).toEqual(["A", "D", "B", "C"]);
  });
  it("끝을 넘으면 끝에 놓고, 제자리면 같은 목록을 준다", () => {
    const items = ["A", "B", "C"];
    expect(moveTo(items, 0, 9)).toEqual(["B", "C", "A"]);
    expect(moveTo(items, 1, 1)).toBe(items);
  });
  it("포인터보다 위에 있는 줄의 수가 자리다", () => {
    expect(placeAt(5, [20, 60, 100])).toBe(0);
    expect(placeAt(61, [20, 60, 100])).toBe(2);
    expect(placeAt(500, [20, 60, 100])).toBe(3);
  });
});
