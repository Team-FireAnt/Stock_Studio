import type { ColorName } from "./colors";
import type { CandleKind, Drawing } from "./model";
import { createSavedStore, readSaved, writeSaved } from "@/lib/store";
import { DEFAULT_INDICATORS, type Indicator } from "@/vm/indicators";

// 차트의 설정은 서버에 보내지 않고 브라우저에 둔다(명세 9장).

export interface OverlaySetting { code: string; kind: "line" | "candle"; color: ColorName; on: boolean }
export interface ChartSettings {
  kind: CandleKind;
  /** 쓰지 않는다. 장 시작 전과 마감 뒤의 봉은 늘 넣는다(FE-CHART-15). 저장해 둔 설정에 남아 있어 자리만 둔다. */
  extended: boolean;
  legend: boolean;
  indicators: Indicator[];
  compare: "KOSPI" | "KOSDAQ" | null;
}

export const DEFAULT_CHART: ChartSettings = { kind: "candle", extended: true, legend: true, indicators: DEFAULT_INDICATORS, compare: null };
export const chartSettings = createSavedStore<ChartSettings>("chart:settings", DEFAULT_CHART);
export const patchChart = (patch: Partial<ChartSettings>) => chartSettings.set((now) => ({ ...now, ...patch }));

/** 겹쳐 그리는 종목은 보는 종목마다 따로 둔다. */
export const readOverlays = (code: string): OverlaySetting[] => readSaved<OverlaySetting[]>(`overlay:${code}`, []);
export const saveOverlays = (code: string, overlays: OverlaySetting[]) => writeSaved(`overlay:${code}`, overlays.length ? overlays : undefined);

export const readDrawings = (code: string): Drawing[] => readSaved<Drawing[]>(`drawings:${code}`, []);
export const saveDrawings = (code: string, drawings: Drawing[]) => writeSaved(`drawings:${code}`, drawings.length ? drawings : undefined);

/** 켜 둔 차트 전략. 어느 것을 켰는지는 브라우저에 둔다(명세 8.2). `CHART_STRATEGY_LIMIT`개까지다(FE-STRAT-11). `owner`는 켠 사람의 id다. */
export interface ChartStrategy { id: number; owner: number; name: string; source: string; since: number }
export const CHART_STRATEGY_LIMIT = 5;
const formerChartStrategy = readSaved<ChartStrategy | null>("chart:strategy", null);
export const chartStrategies = createSavedStore<ChartStrategy[]>("chart:strategies", formerChartStrategy ? [formerChartStrategy] : []);
