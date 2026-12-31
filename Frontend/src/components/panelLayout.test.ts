import { describe, expect, it } from "vitest";
import { addPanel, checkLayout, movePanel, nudgePanel, panelsIn, removePanel, shiftSizes, type PanelLayout } from "./panelLayout";

type Id = "a" | "b" | "c" | "d";
const spot = (id: Id, size = 1) => ({ id, size });
const start: PanelLayout<Id> = [{ height: null, columns: [{ size: 2, panels: [spot("a"), spot("b")] }, { size: 1, panels: [spot("c")] }] }];
const shape = (layout: PanelLayout<Id>) => layout.map((row) => row.columns.map((column) => column.panels.map((panel) => panel.id).join("")).join("|")).join(" / ");

describe("패널 배치", () => {
  it("다른 패널의 위, 아래, 옆으로 옮긴다", () => {
    expect(shape(movePanel(start, "a", "c", "bottom"))).toBe("b|ca");
    expect(shape(movePanel(start, "a", "c", "top"))).toBe("b|ac");
    expect(shape(movePanel(start, "b", "c", "right"))).toBe("a|c|b");
  });
  it("비게 된 기둥은 없앤다", () => {
    expect(shape(movePanel(start, "c", "a", "top"))).toBe("cab");
    expect(shape(removePanel(start, "c"))).toBe("ab");
  });
  it("원래 배치를 고치지 않는다", () => {
    movePanel(start, "a", "c", "bottom");
    addPanel(start, "d");
    expect(shape(start)).toBe("ab|c");
  });
  it("화살표로 옮기고, 끝에서는 새 기둥으로 나간다", () => {
    expect(shape(nudgePanel(start, "b", "top"))).toBe("ba|c");
    expect(shape(nudgePanel(start, "a", "right"))).toBe("b|ac");
    expect(shape(nudgePanel(start, "b", "left"))).toBe("b|a|c");
    expect(shape(nudgePanel(start, "c", "right"))).toBe("ab|c");
    expect(shape(nudgePanel(start, "a", "top"))).toBe("ab|c");
  });
  it("새 패널은 패널이 적은 기둥에 놓고, 이미 있으면 더하지 않는다", () => {
    expect(shape(addPanel(start, "d"))).toBe("ab|cd");
    expect(addPanel(start, "a")).toBe(start);
    expect(panelsIn(addPanel([], "a" as Id))).toEqual(["a"]);
  });
  it("크기를 옮겨도 둘의 합은 같고 가장 작은 크기를 지킨다", () => {
    const [first, second, third] = shiftSizes([2, 1, 1], 0, 100, 400, 80);
    expect(first).toBeCloseTo(2.2); // 100px을 옮기려 했지만 둘째 칸이 80px에서 멈춘다
    expect(second).toBeCloseTo(0.8);
    expect(third).toBe(1);
    expect(shiftSizes([2, 1, 1], 0, -1000, 400, 80)[0]).toBeCloseTo(0.8);
  });
  it("모르는 패널과 겹친 패널이 저장돼 있으면 걸러 낸다", () => {
    const saved = [{ height: 10, columns: [{ size: 1, panels: [spot("a"), { id: "zzz", size: 1 }] }, { size: 0, panels: [spot("a"), spot("b", -1)] }] }];
    const checked = checkLayout<Id>(saved, ["a", "b", "c", "d"]);
    expect(checked && shape(checked)).toBe("a|b");
    expect(checked?.[0].height).toBeNull();
    expect(checkLayout<Id>([{ panels: [] }], ["a"])).toBeNull();
    expect(checkLayout<Id>(null, ["a"])).toBeNull();
  });
});
