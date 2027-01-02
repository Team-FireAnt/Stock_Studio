import { describe, expect, it } from "vitest";
import type { Stock } from "@/lib/types";
import { stringSlot } from "./CodeEditor";
import { conditionReader, definitions } from "./conditions";
import { matchLeader } from "./leader";

describe("편집기의 도움", () => {
  it("코드에서 정한 이름과 식을 찾는다. 견주기와 예약된 이름은 빼고 주석은 떼어 낸다", () => {
    const code = 'leader = "990010"\nstop_loss = 3%\nmax_buys = 2\non candle(5m) {\n    ma = sma(close, 20) // 20봉\n    above = close > ma\n    if close == ma { buy(1주) }\n}\n';
    expect([...definitions(code)]).toEqual([["ma", "sma(close, 20)"], ["above", "close > ma"]]);
  });

  it("괄호 안에서 줄을 바꾼 식도 끝까지 읽는다", () => {
    expect([...definitions("on candle(1m) {\n  ma = sma(\n    close, // 종가\n    20\n  )\n  base = ma * 2\n}")]).toEqual([["ma", "sma( close,  20 )"], ["base", "ma * 2"]]);
  });

  it("따옴표 안이면 어느 문장의 몇 번째 글자 칸인지 안다", () => {
    expect(stringSlot('    draw(ma, "b')).toEqual({ call: "draw", index: 0, from: 14 });
    expect(stringSlot('    mark(cond, "Up", "r')).toEqual({ call: "mark", index: 1, from: 22 });
    expect(stringSlot('    mark(cond, "돌\\"파", "')).toMatchObject({ call: "mark", index: 1 });
    expect(stringSlot('leader = "미')).toEqual({ call: "", index: 0, from: 10 });
  });

  it("따옴표가 닫혔거나 주석이면 글자 칸이 아니다", () => {
    expect(stringSlot('    draw(ma, "blue"')).toBeNull();
    expect(stringSlot('    // draw(ma, "b')).toBeNull();
  });
});

describe("기준 종목 찾기", () => {
  const stock = (code: string, name: string) => ({ code, name }) as Stock;
  const found = [stock("990010", "미리내반도체"), stock("990011", "미리내반도체우"), stock("990012", "미리내소재")];

  it("이름이나 코드가 똑같은 것이 하나면 그 종목이다", () => {
    expect(matchLeader(" 미리내반도체 ", found)).toEqual({ kind: "one", stock: found[0] });
    expect(matchLeader("990012", found)).toEqual({ kind: "one", stock: found[2] });
  });
  it("여럿이면 고르게 하고, 하나뿐이면 그것으로 본다", () => {
    expect(matchLeader("미리내", found)).toEqual({ kind: "many", stocks: found });
    expect(matchLeader("미리내소", [found[2]])).toEqual({ kind: "one", stock: found[2] });
    expect(matchLeader("없는 회사", [])).toEqual({ kind: "none" });
  });
});

describe("조건 견주기", () => {
  const source = "on candle(1m) {\n  ma = sma(volume[1], 3)\n  기준 = ma * 3\n  합 = close + open\n  if volume > 기준 and (합) / 2 > low { buy(1주) }\n}";
  const read = conditionReader(source);
  it("변수를 푼 글과 코드에 적힌 글이 같은 조건이면 같다", () => {
    expect(read("volume > 기준")).toBe(read("volume > sma(volume[1], 3) * 3"));
    expect(read("합 / 2 > low")).toBe(read("(close + open) / 2 > low"));
    expect(read("volume > 기준")).not.toBe(read("volume > sma(volume[1], 4) * 3"));
  });
  it("따옴표 안의 글자는 그대로 둔다", () => {
    expect(read('stock.code == "9 (9)"')).not.toBe(read('stock.code == "99"'));
  });
  it("자기를 부르거나 끝없이 길어지는 식은 풀지 않는다", () => {
    expect(conditionReader("a = b\nb = a")("a > 1")).toBe("a>1");
    const long = Array.from({ length: 40 }, (_, index) => `v${index + 1} = v${index} + v${index}`).join("\n");
    expect(conditionReader(long)("v40 > 1")).toBe("v40>1");
  });
});
