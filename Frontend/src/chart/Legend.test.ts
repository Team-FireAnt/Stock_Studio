import { expect, it } from "vitest";
import type { ConditionValue } from "@/lib/types";
import { signalText } from "./Legend";

const conditions = (...passed: (boolean | null)[]) => passed.map((value) => ({ text: "", passed: value }) as ConditionValue);

it("하나만 맞은 것을 모두 맞은 것처럼 적지 않는다", () => {
  expect(signalText(conditions(true))).toBe("조건이 맞았어요");
  expect(signalText(conditions(false))).toBe("조건이 맞지 않아요");
  expect(signalText(conditions(true, true))).toBe("조건 2개가 모두 맞았어요");
  expect(signalText(conditions(true, false, null))).toBe("조건 3개 가운데 1개만 맞았어요");
  expect(signalText(conditions(false, null))).toBe("맞은 조건이 없어요");
  expect(signalText(conditions(null, null))).toBe("값 없음");
});
