import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { loadAlchemy } from "@alchemy/alchemy.js";
import { WORDS } from "./words";

const alchemy = await loadAlchemy(readFileSync(new URL("../../../Alchemy/browser/alchemy.wasm", import.meta.url)));
const errorsOf = (source: string) => alchemy.check(source).errors;
/** 모르는 이름을 쓰면 컴파일러가 까닭 끝에 쓸 수 있는 이름을 모두 적어 준다. */
const namesIn = (source: string) => (/쓸 수 있는 (?:함수|이름): (.*)$/.exec(errorsOf(source)[0].message)?.[1] ?? "").replace(/\.$/, "").split(",").map((name) => name.trim()).sort();
const named = (kind: string) => WORDS.filter((word) => word.kind === kind).map((word) => word.name).sort();

// 언어에 낱말이 늘었는데 사전에 없으면 편집기가 색도 설명도 주지 못한다.
it("사전에 있는 함수는 컴파일러가 아는 함수와 같다", () => {
  expect(named("function")).toEqual(namesIn("on candle(1m) { x = missing_fn(close, 3) }"));
});

it("점으로 이은 이름도 컴파일러가 아는 것과 같다", () => {
  for (const group of ["stock", "market", "leader", "my", "fill", "day", "bar", "last"]) {
    expect(named("field").filter((name) => name.startsWith(`${group}.`))).toEqual(namesIn(`on candle(1m) { x = ${group}.missing_field }`));
  }
});

it("자동완성이 넣는 함수의 보기는 그대로 돌아간다", () => {
  for (const word of WORDS.filter((item) => item.kind === "function")) {
    const call = word.snippet!.replace(/#\{([^}]*)\}/g, "$1");
    const condition = /^cross_|^within$|^has$/.test(word.name);
    const source = `leader = "990010"\non candle(1m) {\n    ${condition ? "signal matched" : "result"} = ${call}\n${condition ? "" : "    draw(result)\n"}}`;
    expect(errorsOf(source), source).toEqual([]);
  }
});

it("가격 차트의 그리기 자동완성은 예시 그대로 실행된다", () => {
  for (const name of ["draw", "mark", "line"]) {
    const call = WORDS.find((item) => item.name === name)!.snippet!.replace(/#\{([^}]*)\}/g, "$1");
    expect(errorsOf("on candle(1m) { " + call + " }"), call).toEqual([]);
  }
});

it("매매 설정의 자동완성은 블록 없이 on 앞에 한 줄씩 들어간다", () => {
  const setting = (name: string) => WORDS.find((item) => item.name === name)?.snippet?.replace(/#\{([^}]*)\}/g, "$1");
  expect(WORDS.some((item) => item.name === "guard")).toBe(false);
  const source = [setting("stop_loss"), setting("max_buys"), "on candle(1m) { if close > open { buy(1주) } }"].join("\n");
  expect(errorsOf(source)).toEqual([]);
});
