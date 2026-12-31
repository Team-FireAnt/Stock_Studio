import { describe, expect, it } from "vitest";
import { areasOf, cellsOf, commonInterval, divide, fillCells, loadBoard, patchCell, removeCell, saveBoard, setIntervals, SPLITS, splitFor, splitOf, type Board } from "./board";

const board = (split: string, ...codes: (string | null)[]): Board => ({ split, sync: true, cells: codes.map((code, index) => ({ id: index + 1, code, interval: "5m" })) });
const codesOf = (value: Board) => cellsOf(value).map((cell) => cell.code);

describe("칸 나누기", () => {
  it("1칸부터 9칸까지 빈 자리도 겹침도 없이 놓는다", () => {
    for (const id of [...SPLITS.map((item) => item.id), "5", "7", "8"]) {
      const { areas, rows } = areasOf(id);
      expect(areas).toHaveLength(splitOf(id).count);
      const used = new Set<string>();
      for (const area of areas) {
        const [left, width] = area.column.split(" / span ").map(Number);
        const [top, height = 1] = area.row.split(" / span ").map(Number);
        for (let x = left; x < left + width; x += 1) {
          for (let y = top; y < top + height; y += 1) {
            expect(used.has(`${x},${y}`)).toBe(false);
            used.add(`${x},${y}`);
          }
        }
      }
      expect(used.size).toBe(6 * rows);
    }
  });

  it("줄였다가 다시 늘리면 보던 종목이 돌아온다", () => {
    const four = board("4", "A", "B", "C", "D");
    const one = divide(four, "1");
    expect(codesOf(one)).toEqual(["A"]);
    expect(codesOf(divide(one, "4"))).toEqual(["A", "B", "C", "D"]);
  });

  it("모자란 칸은 빈 칸으로 두고 번호가 겹치지 않는다", () => {
    const nine = divide(board("2-columns", "A", "B"), "9");
    expect(codesOf(nine)).toEqual(["A", "B", null, null, null, null, null, null, null]);
    expect(new Set(nine.cells.map((cell) => cell.id)).size).toBe(9);
  });

  it("칸을 빼면 남은 칸에 맞게 다시 나누고 마지막 한 칸은 빼지 않는다", () => {
    const left = removeCell(board("6", "A", "B", "C", "D", "E", "F"), 2);
    expect(left.split).toBe("5");
    expect(codesOf(left)).toEqual(["A", "C", "D", "E", "F"]);
    const one = board("1", "A");
    expect(removeCell(one, 1)).toBe(one);
  });
});

describe("칸 채우기와 저장", () => {
  it("종목의 수에 맞게 나누고 아홉 개까지만 넣는다", () => {
    const codes = Array.from({ length: 12 }, (_, index) => `C${index}`);
    expect(codesOf(fillCells(board("2-columns", "A", "B"), codes))).toEqual(codes.slice(0, 9));
    const three = fillCells(board("9", ...codes.slice(0, 9)), ["X", "Y", "X", "Z"]);
    expect(three.split).toBe("3");
    expect(codesOf(three)).toEqual(["X", "Y", "Z"]);
    expect(splitFor(2)).toBe("2-columns");
  });

  it("고를 종목이 없으면 그대로 둔다", () => {
    const now = board("2-columns", "A", "B");
    expect(fillCells(now, [])).toBe(now);
  });

  it("모든 칸의 봉 길이를 한 번에 바꾼다", () => {
    const mixed = patchCell(board("2-columns", "A", "B"), 2, { interval: "1d" });
    expect(commonInterval(cellsOf(mixed))).toBeNull();
    expect(commonInterval(cellsOf(setIntervals(mixed, "30m")))).toBe("30m");
  });

  it("이름은 20자까지고 같은 이름은 덮어쓴다", () => {
    const first = saveBoard([], "  가나다라마바사아자차카타파하가나다라마바사  ", board("1", "A"));
    expect(first[0].name).toBe("가나다라마바사아자차카타파하가나다라마바");
    const again = saveBoard(first, first[0].name, board("2-columns", "B", "C"));
    expect(again).toHaveLength(1);
    expect(codesOf(loadBoard(board("9"), again[0]))).toEqual(["B", "C"]);
    expect(saveBoard(again, "  ", board("1", "A"))).toBe(again);
  });
});
