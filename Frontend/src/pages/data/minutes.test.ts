import { expect, it } from "vitest";
import { everyMinute } from "./minutes";

it("받지 못한 1분은 0건으로 채우고, 받은 것은 그대로 둔다", () => {
  expect(everyMinute([[60, 5, 1], [240, 7, 2], [300, 1, 1]], 1_000)).toEqual([[60, 5, 1], [120, 0, 0], [180, 0, 0], [240, 7, 2], [300, 1, 1]]);
  expect(everyMinute([], 1_000)).toEqual([]);
});

it("아직 끝나지 않은 1분은 그리지 않는다", () => {
  expect(everyMinute([[60, 5, 1], [120, 4, 1], [180, 1, 0]], 125)).toEqual([[60, 5, 1], [120, 4, 1]]);
});
