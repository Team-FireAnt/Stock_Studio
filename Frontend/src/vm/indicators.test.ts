import { readFileSync } from "node:fs";
import { loadAlchemy } from "@alchemy/alchemy.js";
import { describe, expect, it } from "vitest";
import { composeIndicators, DEFAULT_INDICATORS, indicatorName, INDICATORS, type Indicator, type IndicatorKind } from "./indicators";

const make = (kind: IndicatorKind, length = 20): Indicator => ({ id: `${kind}-${length}`, kind, length, color: "orange", on: true });

describe("지표를 코드로 바꾸기", () => {
  it("선의 차례와 코드의 draw 차례가 같다", () => {
    const { source, lines } = composeIndicators([make("sma", 5), make("bollinger"), make("macd")], true);
    const plots = [...source!.matchAll(/draw\((v\d+)\)/g)].map((found) => found[1]);
    expect(plots).toEqual(lines.map((line) => line.id));
    expect(lines.map((line) => line.name)).toEqual(["이동평균 5", "볼린저밴드 20 위", "볼린저밴드 20 가운데", "볼린저밴드 20 아래", "차이", "MACD", "신호"].map((name) => name.replace("볼린저밴드 20", indicatorName(make("bollinger")))));
  });
  it("꺼 둔 지표는 빼고, 켠 것이 없으면 코드도 없다", () => {
    expect(composeIndicators([{ ...make("sma"), on: false }], true).source).toBeNull();
    expect(composeIndicators([], true).lines).toEqual([]);
  });
  it("하루 단위의 봉에서는 VWAP을 그리지 않고 까닭을 알린다", () => {
    expect(composeIndicators([make("vwap")], false)).toMatchObject({ source: null, skipped: ["VWAP은 분봉에서만 그려요."] });
    expect(composeIndicators([make("vwap")], true).lines).toHaveLength(1);
  });
  it("처음 켜는 지표와 고를 수 있는 지표가 모두 코드가 된다", async () => {
    const alchemy = await loadAlchemy(readFileSync(new URL("../../../Alchemy/browser/alchemy.wasm", import.meta.url)));
    expect(composeIndicators(DEFAULT_INDICATORS, true).skipped).toEqual([]);
    for (const kind of Object.keys(INDICATORS) as IndicatorKind[]) {
      const { source } = composeIndicators([make(kind)], true);
      expect(source, kind).toMatch(/^on candle\(1m\) \{\n[\s\S]+\n\}\n$/);
      expect(alchemy.check(source!).errors, kind).toEqual([]);
    }
  });
});
