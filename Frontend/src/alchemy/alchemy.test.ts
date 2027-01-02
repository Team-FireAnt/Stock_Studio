import { describe, expect, it } from "vitest";
import type { ConditionCard } from "@/lib/types";
import { diffLines, trimDiff } from "./diff";
import { plainSentence, sentenceOf } from "./sentence";
import { leaderOf, offsetOf, readToken, tokenizeLine, wordAt, WORDS } from "./words";

const kinds = (line: string) => tokenizeLine(line).filter((token) => token.kind !== "space").map((token) => [token.text, token.kind]);
const card = (text: string, values: [string, string][] = [], kind = "buy"): ConditionCard => ({
  kind, text, values: values.map(([number, unit]) => ({ text: number, unit, line: 1, column: 1, end_line: 1, end_column: 2 })),
});

describe("코드 색칠", () => {
  it("낱말의 종류를 가린다", () => {
    expect(kinds("on candle(1m) {")).toEqual([["on", "keyword"], ["candle", "function"], ["(", "sign"], ["1", "number"], ["m", "unit"], [")", "sign"], ["{", "sign"]]);
    expect(kinds("    base = sma(close[1], 20)").slice(0, 4)).toEqual([["base", "definition"], ["=", "sign"], ["sma", "function"], ["(", "sign"]]);
    expect(kinds("signal breakout = base")).toEqual([["signal", "keyword"], ["breakout", "definition"], ["=", "sign"], ["base", "name"]]);
    expect(kinds("if leader.close vs leader.last.close >= 3% { buy(10주) } // 사기").map(([, kind]) => kind)).toEqual(
      ["keyword", "field", "keyword", "field", "sign", "sign", "number", "unit", "sign", "output", "sign", "number", "unit", "sign", "sign", "comment"],
    );
    expect(kinds('leader = "990050"')).toEqual([["leader", "keyword"], ["=", "sign"], ['"990050"', "string"]]);
  });
  it("단위가 여러 글자여도 한 낱말이다", () => {
    for (const unit of ["%", "원", "KRW", "주", "shares", "m", "천원", "천주", "만원", "만주", "천만원", "천만주", "억원", "억주"]) {
      expect(kinds(`x > 3${unit}`).slice(-2)).toEqual([["3", "number"], [unit, "unit"]]);
    }
  });
  it("원이나 주가 빠진 한글 배수는 단위로 색칠하지 않는다", () => {
    for (const text of ["5천", "3만", "5천만", "1.5억", "3만 원"]) {
      expect(kinds(text).map(([, kind]) => kind)).not.toContain("unit");
    }
  });
  it("한 줄을 빠짐없이 덮는다", () => {
    const line = '  mark(close > open, "양\\"봉", "빨강") // 끝';
    expect(tokenizeLine(line).map((token) => token.text).join("")).toBe(line);
    expect(readToken('"닫지 않은 글', 0).end).toBe(8);
  });
  it("점으로 이어진 이름은 통째로 찾는다", () => {
    expect(wordAt("if my.ratio >= 5%", 7)?.text).toBe("my.ratio");
    expect(wordAt("if x", 2)).toBeNull();
  });
  it("사전에 같은 낱말이 두 번 있지 않다", () => {
    expect(new Set(WORDS.map((word) => word.name)).size).toBe(WORDS.length);
  });
});

describe("코드의 자리", () => {
  it("기준 종목을 찾는다", () => {
    const source = '// leader = "아님"\nleader = "990050"\non candle(1m) {\n}';
    const leader = leaderOf(source)!;
    expect(leader.text).toBe("990050");
    expect(source.slice(leader.from, leader.to)).toBe("990050");
    expect(leaderOf("on candle(1m) {\n}")).toBeNull();
  });
  it("줄과 칸을 글자 자리로 바꾼다", () => {
    const source = "가나 = 1\n다 = 23";
    expect(source.slice(offsetOf(source, 2, 5), offsetOf(source, 2, 7))).toBe("23");
    expect(offsetOf(source, 9, 1)).toBe(source.length);
  });
});

describe("조건 카드의 문장", () => {
  it.each([
    [card("close > sma(close[1], 3)", [["1", ""], ["3", ""]]), "종가가 1봉 전 종가의 3봉 평균보다 높음"],
    [card("rsi(close, 14) < 30", [["14", ""], ["30", ""]]), "RSI 14가 30보다 낮음"],
    [card("close vs last.close >= 3%", [["3", "%"]]), "전일 종가 대비 종가 변화율이 3% 이상"],
    [card("my.ratio >= 5%", [["5", "%"]], "sell"), "수익률이 5% 이상"],
    [card("cross_up(ema(close, 12), ema(close, 26))", [["12", ""], ["26", ""]]), "종가의 12봉 지수평균이 종가의 26봉 지수평균을 위로 넘는 순간"],
    [card("has(leader.suppliers, stock)"), "이 종목이 기준 종목의 공급사임"],
    [card("volume > sma(volume, 20) * 1.5", [["20", ""], ["1.5", ""]]), "거래량이 거래량의 20봉 평균 × 1.5보다 높음"],
    [card("within(stock.vi.started, 5m)", [["5", "m"]]), "5m 안에 VI가 걸림"],
    [card("not (close > open) and close[2] != 1000원", [["2", ""], ["1000", "원"]]), "(종가가 시가보다 높음)가 아님, 그리고 2봉 전 종가가 1000원과 다름"],
    [card("stop_loss = 3%", [["3", "%"]], "stop_loss"), "산 가격보다 3% 내리면 가진 것을 모두 팔아요"],
  ])("%#", (given, sentence) => {
    expect(plainSentence(given)).toBe(sentence);
  });
  it("값마다 몇 번째인지 안다", () => {
    expect(sentenceOf(card("sma(close, 20)[1] > 5000원", [["20", ""], ["1", ""], ["5000", "원"]]))).toEqual([{ value: 1 }, "봉 전 종가의 ", { value: 0 }, "봉 평균이 ", { value: 2 }, "보다 높음"]);
  });
  it("읽지 못하는 식은 코드 그대로 보여 준다", () => {
    expect(sentenceOf(card("close ?? 3% ??", [["3", "%"]]))).toEqual(["close ?? ", { value: 0 }, " ??"]);
  });
});

describe("코드 견주기", () => {
  it("더한 줄과 뺀 줄을 가린다", () => {
    const lines = diffLines("a\nb\nc\n", "a\nx\nc\nd\n");
    expect(lines.map((line) => `${line.kind}:${line.text}`)).toEqual(["same:a", "remove:b", "add:x", "same:c", "add:d"]);
    expect(lines[2]).toMatchObject({ before: null, after: 2 });
  });
  it("바뀐 곳의 둘레만 남긴다", () => {
    const before = Array.from({ length: 12 }, (_, index) => `줄 ${index}`).join("\n");
    const lines = trimDiff(diffLines(before, before.replace("줄 2", "새 줄").replace("줄 9", "딴 줄")));
    expect(lines.filter((line) => line === null)).toHaveLength(1);
    expect(lines.at(0)?.text).toBe("줄 1");
    expect(lines.at(-1)?.text).toBe("줄 10");
  });
  it("같은 코드면 남는 줄이 없다", () => {
    expect(trimDiff(diffLines("a\nb", "a\nb"))).toEqual([]);
  });
});
