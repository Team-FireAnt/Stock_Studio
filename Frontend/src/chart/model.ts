import type { Bars } from "@/lib/bars";
import type { ChartInterval, Side } from "@/lib/types";

// 차트가 그리는 것의 모양. 값만 담고 좌표는 담지 않는다(FE-CHART-01).

export type CandleKind = "candle" | "line" | "area";

export interface LineSeries {
  id: string;
  name: string;
  color: string;
  /** ""이면 가격 칸. 아니면 아래에 따로 둔 칸의 이름. */
  pane: string;
  /** 봉 i의 값은 values[i - offset]이다. 없으면 NaN. */
  values: Float64Array;
  offset: number;
  unit: string;
  /** area는 0과 선 사이를 옅게 칠한다. */
  shape?: "line" | "histogram" | "area";
  width?: number;
}

export interface LevelLine {
  value: number;
  color: string;
  pane: string;
  unit: string;
  dashed?: boolean;
  /** 가격 축에 값을 적을지. */
  label?: boolean;
  title?: string;
}

export interface ShapeMark {
  t: number;
  label: string;
  color: string;
  shape: "circle" | "star" | "up" | "down";
  price: number | null;
}

/** 사고판 점(FE-CHART-22). `price`가 null이면 그때의 선 위에 찍는다. */
export interface TradeDot {
  id: string;
  t: number;
  side: Side;
  price: number | null;
  title: string;
  /** 골라 둔 거래의 점. 크게 그린다. */
  picked?: boolean;
}

export interface OverlaySeries {
  code: string;
  name: string;
  kind: "line" | "candle";
  color: string;
  bars: Bars;
}

/** 지수와 견주기. 보이는 구간의 첫 봉을 같은 자리에 맞춘 선이다. */
export interface CompareSeries {
  code: string;
  name: string;
  color: string;
  bars: Bars;
}

export interface Anchor { t: number; price: number }
export type Drawing =
  | { id: string; kind: "trend"; a: Anchor; b: Anchor }
  | { id: string; kind: "hline"; price: number }
  | { id: string; kind: "rect"; a: Anchor; b: Anchor }
  | { id: string; kind: "text"; a: Anchor; text: string };
export type Tool = "cursor" | "trend" | "hline" | "rect" | "text" | "ruler" | "eraser";

export interface ChartData {
  bars: Bars;
  interval: ChartInterval;
  /** 이 값이 바뀌면 처음 보는 자리로 돌아간다. 종목과 봉 길이로 만든다. */
  viewKey: string;
  kind: CandleKind;
  /** 선이나 영역으로 그릴 때의 색. 없으면 테마의 선 색. */
  lineColor?: string;
  showVolume: boolean;
  lines: LineSeries[];
  levels: LevelLine[];
  marks: ShapeMark[];
  dots: TradeDot[];
  overlays: OverlaySeries[];
  compare: CompareSeries | null;
  drawings: Drawing[];
  previousClose: number | null;
  showLastPrice: boolean;
  showExtremes: boolean;
  /** 디버거가 멈춘 시각. 뒤의 봉을 흐리게 하거나 감춘다(FE-DBG-06). */
  cursor: { t: number; after: "dim" | "hide" } | null;
  /** 정해진 기간보다 더 축소하지 않는다(FE-CHART-24). */
  bounded: boolean;
  /** 봉 하나의 가장 큰 너비. 없으면 MAX_BAR_WIDTH다. 자산 곡선은 점 하나가 5분이라 더 넓게 둔다(FE-BT-09). */
  maxBarWidth?: number;
  /** 처음에 보일 봉의 수. 없으면 너비로 정한다. */
  initialCount?: number;
  /** 가격 칸의 값을 적는 방법. 없으면 가격으로 적는다. */
  format?: (value: number) => string;
  /** 칸의 이름과 높이. 차례대로 아래에 놓인다. */
  panes: PaneSpec[];
  loadingOlder: boolean;
  compact: boolean;
}

export interface PaneSpec {
  id: string;
  title: string;
  /** 가격 칸에 견준 높이. */
  weight: number;
  /** 세로축을 이 범위로 묶는다. RSI는 0~100이다. */
  range?: [number, number];
  format?: (value: number) => string;
}

export const VOLUME_PANE = "volume";

export interface HoverInfo {
  index: number;
  t: number;
  /** 마우스가 있는 곳(차트의 왼쪽 위에서). 다른 차트를 따라 움직인 것이면 null. */
  x: number | null;
  y: number | null;
  dots: TradeDot[];
}

export interface ViewRange { from: number; to: number; barWidth: number }
