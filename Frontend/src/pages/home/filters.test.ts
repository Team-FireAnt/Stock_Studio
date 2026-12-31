import { describe, expect, it } from "vitest";
import { NO_FILTERS, readFilters, VALUE_END, VALUE_STEPS, valuePlaces, valueRange, writeFilters } from "./filters";

const EOK = 1e8;

describe("순위의 조건", () => {
  it("주소에 적었다가 읽으면 그대로다", () => {
    const filters = { ...NO_FILTERS, by: "rise" as const, market: "KOSDAQ" as const, theme: "T1", change: [-5, null] as [number, null], value: [100 * EOK, 5000 * EOK] as [number, number] };
    expect(readFilters(writeFilters(filters))).toEqual(filters);
  });

  it("거래대금은 100억부터 5,000억까지 거르고, 끝까지 민 손잡이는 거르지 않는다", () => {
    expect(valueRange([0, VALUE_END])).toEqual([null, null]);
    expect(valueRange([1, VALUE_STEPS.length])).toEqual([100 * EOK, 5000 * EOK]);
  });

  it("두 손잡이를 한쪽 끝에 모아도 그 끝의 눈금으로 거른다", () => {
    expect(valueRange([VALUE_END, VALUE_END])).toEqual([5000 * EOK, null]);
    expect(valueRange([0, 0])).toEqual([null, 100 * EOK]);
  });

  it("고른 조건으로 손잡이의 자리를 다시 찾는다", () => {
    for (let low = 1; low <= VALUE_STEPS.length; low += 1) expect(valuePlaces(valueRange([low, VALUE_END]))).toEqual([low, VALUE_END]);
    expect(valuePlaces([null, null])).toEqual([0, VALUE_END]);
  });
});
