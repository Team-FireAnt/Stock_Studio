import { describe, expect, it } from "vitest";
import type { RankingRow } from "@/lib/types";
import { DEFAULT_SORT, nextSort, NO_FILTERS, readFilters, serverRanking, sortRows, VALUE_END, VALUE_STEPS, valuePlaces, valueRange, writeFilters } from "./filters";

const EOK = 1e8;

describe("순위의 조건", () => {
  it("주소에 적었다가 읽으면 그대로다", () => {
    const filters = { ...NO_FILTERS, sort: { key: "volume" as const, desc: false }, market: "KOSDAQ" as const, theme: "T1", change: [-5, null] as [number, null], value: [100 * EOK, 5000 * EOK] as [number, number] };
    expect(readFilters(writeFilters(filters))).toEqual(filters);
  });

  it("아무것도 적지 않은 주소는 거래대금이 큰 것부터다", () => {
    expect(readFilters(new URLSearchParams()).sort).toEqual(DEFAULT_SORT);
    expect(writeFilters({ ...NO_FILTERS, sort: DEFAULT_SORT }).toString()).toBe("");
  });

  it("같은 칸을 다시 누르면 순서를 뒤집고, 다른 칸을 누르면 큰 것부터 세운다", () => {
    expect(nextSort({ key: "value", desc: true }, "value")).toEqual({ key: "value", desc: false });
    expect(nextSort({ key: "value", desc: false }, "change")).toEqual({ key: "change", desc: true });
  });

  it("서버가 세워 주지 않는 순서는 화면에서 세운다", () => {
    expect(serverRanking({ key: "value", desc: true })).toBe("value");
    expect(serverRanking({ key: "change", desc: false })).toBe("fall");
    expect(serverRanking({ key: "volume", desc: false })).toBeNull();
  });

  it("값을 모르는 종목은 어느 순서에서나 맨 뒤다", () => {
    const row = (code: string, volume: number | null) => ({ code, volume }) as RankingRow;
    const rows = [row("990010", 30), row("990020", null), row("990030", 10)];
    expect(sortRows(rows, { key: "volume", desc: true }).map((item) => item.code)).toEqual(["990010", "990030", "990020"]);
    expect(sortRows(rows, { key: "volume", desc: false }).map((item) => item.code)).toEqual(["990030", "990010", "990020"]);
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
