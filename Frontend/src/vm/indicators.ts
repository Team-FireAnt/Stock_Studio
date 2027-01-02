import type { ColorName } from "@/chart/colors";
import { VOLUME_PANE, type PaneSpec } from "@/chart/model";
import { number } from "@/lib/format";

// 메뉴의 지표도 Alchemy 코드로 적어 VM으로 계산한다. 화면이 같은 지표를 따로 만들지 않는다(FE-VM-09).

export type IndicatorKind = "sma" | "ema" | "bollinger" | "vwap" | "volume" | "rsi" | "macd";
export interface Indicator {
  id: string; kind: IndicatorKind; length: number; color: ColorName; on: boolean;
  /** 거래량의 평균선을 그릴지. 적지 않으면 그린다. */
  average?: boolean;
}

export const LENGTH_MIN = 2;
export const LENGTH_MAX = 400;
export const clampLength = (value: number): number => Math.max(LENGTH_MIN, Math.min(LENGTH_MAX, Math.round(value) || LENGTH_MIN));

export const INDICATORS: Record<IndicatorKind, { label: string; length: number | null; color: ColorName; about: string }> = {
  sma: { label: "이동평균", length: 20, color: "yellow", about: "앞 봉들 종가의 평균이에요" },
  ema: { label: "지수이동평균", length: 20, color: "green", about: "가까운 봉을 더 무겁게 친 평균이에요" },
  bollinger: { label: "볼린저밴드", length: 20, color: "blue", about: "이동평균의 위아래로 표준편차 두 배만큼 떨어진 선이에요" },
  vwap: { label: "VWAP", length: null, color: "pink", about: "그날 거래된 값의 평균 가격이에요" },
  volume: { label: "거래량", length: 20, color: "orange", about: "봉마다의 거래량이에요. 평균선을 함께 그릴 수 있어요" },
  rsi: { label: "RSI", length: 14, color: "purple", about: "오른 폭과 내린 폭을 견준 값이에요. 0에서 100 사이예요" },
  macd: { label: "MACD", length: null, color: "blue", about: "12봉과 26봉 지수이동평균의 차이와 그 9봉 평균이에요" },
};

export const DEFAULT_INDICATORS: Indicator[] = [
  { id: "sma-5", kind: "sma", length: 5, color: "orange", on: true },
  { id: "sma-20", kind: "sma", length: 20, color: "purple", on: true },
  { id: "sma-60", kind: "sma", length: 60, color: "teal", on: true },
  { id: "volume", kind: "volume", length: 20, color: "orange", on: true },
];

export interface IndicatorLine {
  id: string;
  indicator: string;
  /** 범례에 적을 이름. */
  name: string;
  color: string;
  pane: string;
  unit: string;
  shape?: "line" | "histogram";
}
export interface IndicatorProgram {
  source: string | null;
  lines: IndicatorLine[];
  panes: PaneSpec[];
  levels: { value: number; pane: string }[];
  /** VWAP처럼 하루마다 새로 시작하는 값은 하루보다 긴 봉에 뜻이 없다. */
  skipped: string[];
}

export function indicatorName(indicator: Indicator): string {
  const { label, length } = INDICATORS[indicator.kind];
  return length === null || indicator.average === false ? label : `${label} ${indicator.length}`;
}

/** 켜 둔 지표를 코드 하나로 적는다. 선의 차례가 코드의 plot 차례와 같다. */
export function composeIndicators(indicators: Indicator[], intraday: boolean): IndicatorProgram {
  const lines: IndicatorLine[] = [];
  const panes: PaneSpec[] = [];
  const levels: IndicatorProgram["levels"] = [];
  const skipped: string[] = [];
  const body: string[] = [];
  let count = 0;
  const define = (expression: string) => {
    const name = `v${(count += 1)}`;
    body.push(`    ${name} = ${expression}`);
    return name;
  };
  const line = (variable: string, item: Omit<IndicatorLine, "id">) => {
    lines.push({ id: variable, ...item });
    return `plot(${variable})`;
  };
  const panel = (title: string, inside: string[]) => body.push(`    panel("${title}") {`, ...inside.map((text) => `        ${text}`), "    }");

  for (const indicator of indicators) {
    if (!indicator.on) continue;
    const { id, kind, length, color } = indicator;
    const name = indicatorName(indicator);
    const price = { indicator: id, pane: "", unit: "원" };
    if (kind === "sma" || kind === "ema") {
      body.push(`    ${line(define(`${kind}(close, ${length})`), { ...price, name, color })}`);
    } else if (kind === "bollinger") {
      const middle = define(`sma(close, ${length})`);
      const spread = define(`stdev(close, ${length}) * 2`);
      const upper = define(`${middle} + ${spread}`);
      const lower = define(`${middle} - ${spread}`);
      body.push(`    ${line(upper, { ...price, name: `${name} 위`, color })}`);
      body.push(`    ${line(middle, { ...price, name: `${name} 가운데`, color })}`);
      body.push(`    ${line(lower, { ...price, name: `${name} 아래`, color })}`);
    } else if (kind === "vwap") {
      if (!intraday) {
        skipped.push("VWAP은 분봉에서만 그려요.");
        continue;
      }
      body.push(`    ${line(define("day_traded_value / day_volume"), { ...price, name, color })}`);
    } else if (kind === "volume") {
      if (indicator.average === false) continue;
      panel("거래량", [line(define(`sma(volume, ${length})`), { indicator: id, pane: VOLUME_PANE, unit: "주", name: "평균", color })]);
    } else if (kind === "rsi") {
      const pane = `rsi:${id}`;
      panes.push({ id: pane, title: name, weight: 0.24, range: [0, 100], format: (value) => number(value, 0) });
      levels.push({ value: 70, pane }, { value: 30, pane });
      panel(name, [line(define(`rsi(close, ${length})`), { indicator: id, pane, unit: "", name, color })]);
    } else {
      const pane = `macd:${id}`;
      panes.push({ id: pane, title: "MACD", weight: 0.24 });
      const main = define("ema(close, 12) - ema(close, 26)");
      const signal = define(`ema(${main}, 9)`);
      const gap = define(`${main} - ${signal}`);
      panel("MACD", [
        line(gap, { indicator: id, pane, unit: "원", name: "차이", color: "gray", shape: "histogram" }),
        line(main, { indicator: id, pane, unit: "원", name: "MACD", color }),
        line(signal, { indicator: id, pane, unit: "원", name: "신호", color: "orange" }),
      ]);
    }
  }
  return { source: body.length ? `on candle(1m) {\n${body.join("\n")}\n}\n` : null, lines, panes, levels, skipped };
}
