import { describe, expect, it } from "vitest";
import { isValidPrice, number, percent, plainPercent, short, shortWon, signed, signedWon, snapPrice, stepPrice, tickSize, toneOf, withUnit, won } from "./format";

describe("숫자를 글로", () => {
  it("모르는 값은 지어내지 않고 줄표로 둔다", () => {
    for (const text of [number(null), percent(undefined), won(NaN), short(null), signedWon(Infinity)]) expect(text).toBe("–");
    expect(withUnit(null, "원")).toBe("값 없음");
  });
  it("부호를 붙인다. 반올림해서 0이면 부호가 없다", () => {
    expect(signed(1200)).toBe("+1,200");
    expect(signed(-1200)).toBe("−1,200");
    expect(percent(-0.001)).toBe("0.00%");
    expect(percent(1.236)).toBe("+1.24%");
    expect(plainPercent(18.04)).toBe("18.0%");
  });
  it("큰 수는 만, 억, 조로 줄인다", () => {
    expect(short(8_100)).toBe("8,100");
    expect(short(93_200_000)).toBe("9,320만");
    expect(short(774_100_000_000)).toBe("7,741억");
    expect(short(260_000_000)).toBe("2.6억");
    expect(short(3_000_000_000_000)).toBe("3조");
    expect(shortWon(-2_600_000_000_000)).toBe("−2.6조원");
  });
  it("값 없음과 0은 오르지도 내리지도 않은 것이다", () => {
    expect([toneOf(1), toneOf(-1), toneOf(0), toneOf(null)]).toEqual(["up", "down", "flat", "flat"]);
  });
});

describe("호가 단위", () => {
  it("가격대가 바뀌는 곳부터 새 단위를 쓴다", () => {
    expect([1_999, 2_000, 4_995, 5_000, 19_990, 20_000, 49_950, 50_000, 199_900, 200_000, 499_500, 500_000].map(tickSize)).toEqual([1, 5, 5, 10, 10, 50, 50, 100, 100, 500, 500, 1_000]);
  });
  it("맞지 않는 가격을 가린다", () => {
    expect(isValidPrice(12_340)).toBe(true);
    expect(isValidPrice(12_345)).toBe(false);
    expect(isValidPrice(0)).toBe(false);
    expect(snapPrice(12_346)).toBe(12_350);
  });
  it("한 호가 위와 아래로 옮긴다. 내려갈 때는 아래 가격대의 단위를 쓴다", () => {
    expect(stepPrice(20_000, 1)).toBe(20_050);
    expect(stepPrice(20_000, -1)).toBe(19_990);
    expect(stepPrice(12_345, 1)).toBe(12_350);
    expect(stepPrice(12_345, -1)).toBe(12_340);
    expect(stepPrice(1, -1)).toBe(1);
  });
});
