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
  expect(named("function")).toEqual(namesIn("on candle(1m) { x = 없는함수(close, 3) }"));
});

it("점으로 이은 이름도 컴파일러가 아는 것과 같다", () => {
  for (const group of ["stock", "market", "leader", "position", "fill"]) {
    expect(named("field").filter((name) => name.startsWith(`${group}.`))).toEqual(namesIn(`on candle(1m) { x = ${group}.없는이름 }`));
  }
});

it("자동완성이 넣는 함수의 보기는 그대로 돌아간다", () => {
  for (const word of WORDS.filter((item) => item.kind === "function")) {
    const call = word.snippet!.replaceAll("빠른선", "sma(close, 5)").replaceAll("느린선", "sma(close, 20)").replace(/#\{([^}]*)\}/g, "$1");
    const condition = /crosses|within|contains/.test(word.name);
    const source = `leader = "990010"\non candle(1m) {\n    ${condition ? "signal 표시" : "값"} = ${call}\n${condition ? "" : "    plot(값)\n"}}`;
    expect(errorsOf(source), source).toEqual([]);
  }
});
