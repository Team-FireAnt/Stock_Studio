import { dayOf, momentLabel, shortDay, timeLabel } from "@/lib/clock";
import { number, short, snapPrice } from "@/lib/format";
import { isIntraday, minutesOf } from "@/lib/intervals";
import { fade, palette, resolveColor, type ColorName, type Palette } from "./colors";
import { hitDrawing, moveDrawing, newDrawingId, type Grip, type Point } from "./drawings";
import {
  VOLUME_PANE, type Anchor, type ChartData, type Drawing, type HoverInfo, type LevelLine, type LineSeries,
  type OverlaySeries, type PaneSpec, type ShapeMark, type Tool, type TradeDot, type ViewRange,
} from "./model";
import {
  clampView, clusterDots, emptySpan, include, indexAt, MAX_BAR_WIDTH, niceTicks, padSpan, spreadDots, timeLabels, valueAt,
  visibleRange, xOf, yOf, zoomAt, type Cluster, type Span, type View,
} from "./scale";

// 캔버스에 그리는 차트 하나. 값을 받아 좌표로 바꾸고, 한 프레임에 한 번만 그린다(FE-CHART-03, 07).
// 판은 둘이다. 아래 판에는 봉과 지표를, 위 판에는 마우스를 따라다니는 십자선을 그린다.

export interface EngineEvents {
  hover(info: HoverInfo | null): void;
  view(range: ViewRange, atLatest: boolean): void;
  needOlder(): void;
  barClick(t: number, price: number): void;
  dotClick(dots: TradeDot[], x: number, y: number): void;
  drawings(next: Drawing[]): void;
  askText(anchor: Anchor, x: number, y: number): void;
  toolDone(): void;
  /** 칸의 자리가 바뀌었을 때. 범례를 칸 위에 올리는 데 쓴다. */
  layout(panes: PaneBox[], plotWidth: number): void;
  /** 아래 판을 새로 그린 뒤. 범례의 마지막 값을 고치는 데 쓴다. */
  painted(): void;
}

export interface PaneBox { id: string; title: string; top: number; height: number }

interface Pane extends PaneSpec {
  top: number;
  height: number;
  span: Span;
  ticks: number[];
}

const DEFAULT_WIDTH = 7;
const DOT_RADIUS = 5;
/** 펼친 점 사이의 거리. */
const SPREAD_STEP = DOT_RADIUS * 2 + 6;
const SPREAD_MS = 140;
const OLDER_MARGIN = 120; // 왼쪽 끝에서 이만큼 남으면 옛 봉을 더 읽는다(FE-CHART-06)
const CLICK_SLOP = 4;
const PRICE_PANE = "";

export const EMPTY_DATA: Omit<ChartData, "bars" | "interval" | "viewKey"> = {
  kind: "candle", showVolume: false, lines: [], levels: [], marks: [], dots: [], overlays: [], compare: null, drawings: [],
  previousClose: null, showLastPrice: false, showExtremes: false, cursor: null, bounded: false, panes: [],
  loadingOlder: false, compact: false,
};

type Drag =
  | { kind: "pan"; x: number; y: number; offset: number; span: Span | null }
  | { kind: "axis"; y: number; span: Span }
  | { kind: "draw"; a: Anchor; b: Anchor }
  | { kind: "move"; id: string; grip: Grip; from: Anchor; original: Drawing; now: Drawing }
  | { kind: "pinch"; distance: number; barWidth: number; x: number };

// 같은 이름으로 묶인 차트끼리 십자선, 보는 구간, 가격 축의 너비를 맞춘다(FE-CHART-21).
const groups = new Map<string, Set<ChartEngine>>();

/** 봉의 위아래 여유를 봉이 차지하는 높이의 비율로. 범례와 "최고", "최저" 글자가 봉을 가리거나 잘리지 않을 만큼 비운다. */
function margins(height: number, legend: number, labelled: boolean, marked: Marked): [top: number, bottom: number] {
  const bottom = Math.min(height * 0.3, (labelled ? 24 : Math.max(6, height * 0.07)) + (marked.below ? MARK_STEP : 0));
  const top = Math.min(height * 0.42, Math.max(legend + (labelled ? 26 : 10), Math.min(16, height * 0.12)) + (marked.above ? MARK_STEP : 0));
  const inner = Math.max(1, height - top - bottom);
  return [top / inner, bottom / inner];
}

const LABEL_HEIGHT = 13;
const MARK_STEP = 14; // 한 봉에 쌓인 표시 사이의 거리
/** 보이는 봉의 위와 아래에 표시가 있는지. */
interface Marked { above: boolean; below: boolean }
/** 차트에 적은 글자의 가운데와 너비의 절반. */
interface Label { x: number; y: number; half: number }

/** 위를 가리키는 모양은 봉의 아래에, 나머지는 위에 둔다. */
const laneOf = (mark: ShapeMark): keyof Marked => (mark.shape === "up" ? "below" : "above");
const markSize = (data: ChartData): number => (data.compact ? 4 : 5.5);
interface PlacedMark { mark: ShapeMark; index: number; lane: keyof Marked; x: number; y: number }

/** 아래 칸은 왼쪽 위에 값을 적는다. 선과 막대가 그 글자를 지나가지 않게 위를 비운다. */
function paneMargins(height: number, bottom: number): [top: number, bottom: number] {
  const top = Math.min(height * 0.4, 24);
  const inner = Math.max(1, height - top - bottom);
  return [top / inner, bottom / inner];
}

export class ChartEngine {
  private readonly root: HTMLElement;
  private readonly base: HTMLCanvasElement;
  private readonly top: HTMLCanvasElement;
  private readonly events: Partial<EngineEvents>;
  private readonly observer: ResizeObserver;
  private data: ChartData | null = null;
  private view: View = { barWidth: DEFAULT_WIDTH, offset: 4 };
  private endId = 0;
  private viewKey = "";
  private fresh = true;
  private width = 0;
  private height = 0;
  private ratio = 1;
  private axisWidth = 58;
  private ownAxis = 58;
  private panes: Pane[] = [];
  private manual: Span | null = null;
  /** 겹쳐 그린 종목마다 따로 쓰는 세로 범위(FE-CHART-25). */
  private overlaySpans = new Map<string, Span>();
  private legendHeight = 0;
  private frame = 0;
  private dirtyBase = false;
  private hover: { index: number; x: number | null; y: number | null } | null = null;
  private pointers = new Map<number, Point>();
  private drag: Drag | null = null;
  private moved = false;
  private downAt: Point = { x: 0, y: 0 };
  private tool: Tool = "cursor";
  private clusters: Cluster<Point & { dot: TradeDot }>[] = [];
  private spreadBounds: { left: number; right: number; top: number; bottom: number } | null = null;
  private hoveredCluster: Cluster<Point & { dot: TradeDot }> | null = null;
  /** 마우스를 올려 세로로 펼친 점들(FE-CHART-22). `at`은 그 가운데 마우스가 올라간 점이다. */
  private spread: { cluster: Cluster<Point & { dot: TradeDot }>; spots: (Point & { dot: TradeDot })[]; at: number; born: number } | null = null;
  /** 글자가 겹쳐 모양만 그린 표식. 마우스를 올리면 글자를 적는다. */
  private quietMarks: { index: number; label: string; x: number; y: number }[] = [];
  private farLevels = { above: 0, below: 0 };
  private groupName: string | null = null;
  private lastView = "";
  private lastLayout = "";
  private askedOlder = { base: NaN, time: 0, times: 0 };
  private gestureWidth = 0;
  private pendingRange: { from: number; to: number } | null = null;
  private pendingCenter: number | null = null;

  constructor(root: HTMLElement, events: Partial<EngineEvents>) {
    this.root = root;
    this.events = events;
    this.base = document.createElement("canvas");
    this.top = document.createElement("canvas");
    for (const canvas of [this.base, this.top]) {
      canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block";
      root.append(canvas);
    }
    this.top.style.touchAction = "pan-y";
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(root);
    this.listen();
    this.resize();
  }

  destroy(): void {
    this.observer.disconnect();
    cancelAnimationFrame(this.frame);
    this.joinGroup(null);
    this.root.removeEventListener("keydown", this.onKey);
    this.root.removeEventListener("blur", this.onBlur);
    window.removeEventListener("pointermove", this.onPointerMove);
    window.removeEventListener("pointerup", this.onPointerUp);
    window.removeEventListener("pointercancel", this.onPointerUp);
    this.base.remove();
    this.top.remove();
  }

  // ---------------------------------------------------------------- 값과 보는 자리

  update(data: ChartData): void {
    const endId = data.bars.base + data.bars.length;
    if (data.viewKey !== this.viewKey) {
      this.viewKey = data.viewKey;
      this.fresh = true;
      this.manual = null;
      this.askedOlder.base = NaN;
    } else if (this.data && this.data.bars !== data.bars && this.data.bars.length === 0) {
      this.fresh = true;
    } else {
      const grown = endId - this.endId;
      // 지난 구간을 보고 있으면 새 봉이 붙어도 보던 자리를 지킨다.
      if (grown > 0 && this.view.offset < -0.5) this.view = { ...this.view, offset: this.view.offset - grown };
    }
    this.endId = endId;
    this.data = data;
    this.requestDraw();
  }

  /** 봉의 값만 바뀌었을 때. 틱마다 불러도 한 프레임에 한 번만 그린다(FE-TICK-04). */
  touch(): void {
    if (this.data) this.update(this.data);
  }

  /** 범례가 차지하는 높이. 봉이 그 아래에서 시작하게 한다. */
  reserveTop(height: number): void {
    if (height === this.legendHeight) return;
    this.legendHeight = height;
    this.requestDraw();
  }

  setTool(tool: Tool): void {
    this.tool = tool;
    this.drag = null;
    this.setCursor();
    this.requestDraw(false);
  }

  joinGroup(name: string | null): void {
    if (this.groupName) {
      const old = groups.get(this.groupName);
      old?.delete(this);
      if (old?.size === 0) groups.delete(this.groupName);
    }
    this.groupName = name;
    if (!name) return;
    const group = groups.get(name) ?? new Set();
    group.add(this);
    groups.set(name, group);
    const settled = this.settledOther();
    if (settled && this.length > 0) this.follow(settled);
  }

  /** 함께 묶인 차트 가운데 보는 자리가 이미 정해진 것. */
  private settledOther(): ChartEngine | undefined {
    return this.others().find((other) => !other.fresh && other.length > 0 && other.width > 0);
  }

  /** 그림의 너비가 바뀔 때. 묶인 차트는 보이는 봉의 수를 그대로 둬야 보는 구간이 어긋나지 않는다(FE-CHART-21). */
  private keepRange(resize: () => void): void {
    const before = this.plotWidth;
    resize();
    if (this.fresh || this.plotWidth === before || this.others().length === 0) return;
    this.view = { ...this.view, barWidth: this.view.barWidth * (this.plotWidth / before) };
  }

  private others(): ChartEngine[] {
    const group = this.groupName ? groups.get(this.groupName) : undefined;
    return group ? [...group].filter((engine) => engine !== this) : [];
  }

  private get plotWidth(): number {
    return Math.max(10, this.width - this.axisWidth);
  }

  private get length(): number {
    return this.data?.bars.length ?? 0;
  }

  private setView(view: View, tellGroup = true): void {
    this.view = clampView(view, this.length, this.plotWidth, this.data?.bounded ?? false, this.data?.maxBarWidth);
    this.requestDraw();
    if (tellGroup) for (const other of this.others()) other.follow(this);
  }

  private follow(leader: ChartEngine): void {
    const bars = this.data?.bars;
    const leading = leader.data?.bars;
    if (!bars?.length || !leading?.length) return;
    const barWidth = this.plotWidth / (leader.plotWidth / leader.view.barWidth);
    const right = indexAt(leader.view, leading.length, leader.plotWidth, leader.plotWidth);
    let offset = leader.view.offset;
    if (offset < 0) {
      const whole = Math.max(0, Math.min(leading.length - 1, Math.floor(right)));
      const mine = Math.min(bars.length - 1, bars.lowerBound(leading.t[whole]));
      offset = mine + (right - whole) - (bars.length - 0.5);
    }
    this.fresh = false;
    this.setView({ barWidth, offset }, false);
  }

  toLatest(): void {
    this.setView({ ...this.view, offset: this.data?.bounded ? 0 : 4 });
  }

  toOldest(): void {
    this.setView({ ...this.view, offset: -Infinity });
  }

  zoom(factor: number): void {
    this.setView(zoomAt(this.view, this.length, this.plotWidth, this.plotWidth * 0.75, factor, this.data?.bounded ?? false, this.data?.maxBarWidth));
  }

  resetPriceScale(): void {
    this.manual = null;
    this.requestDraw();
  }

  /** 이 시각이 화면 안에 들게 옮긴다. 이미 보이면 그대로 둔다. */
  reveal(t: number, center = false): void {
    const bars = this.data?.bars;
    if (!bars?.length || !this.width) {
      this.pendingCenter = t;
      return;
    }
    const index = Math.min(bars.length - 1, bars.lowerBound(t));
    const [from, to] = visibleRange(this.view, bars.length, this.plotWidth);
    const margin = Math.min(6, (to - from) * 0.1);
    if (!center && !this.fresh && index >= from + margin && index < to - margin) return;
    const visible = this.plotWidth / this.view.barWidth;
    this.fresh = false;
    this.setView({ ...this.view, offset: index + visible * (center ? 0.5 : 0.35) - (bars.length - 0.5) });
  }

  /** 이 구간이 화면에 꽉 차게 한다. */
  showRange(from: number, to: number): void {
    const bars = this.data?.bars;
    if (!bars?.length || !this.width) {
      this.pendingRange = { from, to };
      return;
    }
    const first = bars.lowerBound(from);
    const last = Math.min(bars.length - 1, bars.lowerBound(to));
    const count = Math.max(4, last - first + 1);
    this.fresh = false;
    this.setView({ barWidth: Math.min(MAX_BAR_WIDTH, this.plotWidth / count), offset: last + 0.5 - (bars.length - 0.5) });
  }

  visibleTimes(): { from: number; to: number } | null {
    const bars = this.data?.bars;
    if (!bars?.length) return null;
    const [from, to] = visibleRange(this.view, bars.length, this.plotWidth);
    return to > from ? { from: bars.t[from], to: bars.t[to - 1] } : null;
  }

  private startView(): void {
    const data = this.data;
    if (!data || !this.fresh || data.bars.length === 0 || this.width === 0) return;
    this.fresh = false;
    const width = this.plotWidth;
    const count = data.initialCount ?? width / (data.compact ? 5 : DEFAULT_WIDTH);
    const barWidth = Math.min(data.bounded ? data.maxBarWidth ?? MAX_BAR_WIDTH : 12, width / Math.max(8, Math.min(count, data.bounded ? data.bars.length : count)));
    this.view = clampView({ barWidth, offset: data.bounded ? 0 : data.compact ? 1 : 4 }, data.bars.length, width, data.bounded, data.maxBarWidth);
    const settled = this.settledOther();
    if (settled) this.follow(settled);
    if (this.pendingRange) {
      const range = this.pendingRange;
      this.pendingRange = null;
      this.showRange(range.from, range.to);
    } else if (this.pendingCenter !== null) {
      const t = this.pendingCenter;
      this.pendingCenter = null;
      this.reveal(t, true);
    }
  }

  // ---------------------------------------------------------------- 그리기

  private resize(): void {
    const width = this.root.clientWidth;
    const height = this.root.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    if (width === this.width && height === this.height && ratio === this.ratio) return;
    this.keepRange(() => {
      this.width = width;
    });
    this.height = height;
    this.ratio = ratio;
    for (const canvas of [this.base, this.top]) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    // 크기가 바뀐 순간 빈 판이 보이지 않게 바로 그린다.
    this.dirtyBase = true;
    this.paint();
  }

  requestDraw(base = true): void {
    if (base) this.dirtyBase = true;
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.paint();
    });
  }

  private paint(): void {
    if (this.width < 20 || this.height < 20 || !this.data) return;
    if (this.dirtyBase) {
      this.dirtyBase = false;
      this.startView();
      this.drawBase(this.data);
      this.tellView();
      this.tellLayout();
      this.events.painted?.();
    }
    this.drawTop(this.data);
  }

  private tellView(): void {
    const data = this.data;
    if (!data) return;
    const [from, to] = visibleRange(this.view, data.bars.length, this.plotWidth);
    const latest = this.view.offset > -1;
    const key = `${data.bars.base + from}|${data.bars.base + to}|${this.view.barWidth.toFixed(3)}|${latest}|${data.viewKey}`;
    if (key !== this.lastView) {
      this.lastView = key;
      this.events.view?.({ from, to, barWidth: this.view.barWidth }, latest);
    }
    if (from < OLDER_MARGIN && data.bars.length > 0 && !data.loadingOlder) this.askOlder(data.bars.base);
  }

  /** 물었는데 봉이 늘지 않았으면 읽지 못한 것이다. 2초, 4초, 8초처럼 사이를 벌려 다시 묻는다. */
  private askOlder(base: number): void {
    const now = performance.now();
    const asked = this.askedOlder;
    if (asked.base === base && now - asked.time < Math.min(30_000, 1_000 * 2 ** asked.times)) return;
    this.askedOlder = { base, time: now, times: asked.base === base ? asked.times + 1 : 1 };
    this.events.needOlder?.();
  }

  private tellLayout(): void {
    const boxes = this.panes.map(({ id, title, top, height }) => ({ id, title, top: Math.round(top), height: Math.round(height) }));
    const key = JSON.stringify(boxes) + this.plotWidth;
    if (key === this.lastLayout) return;
    this.lastLayout = key;
    this.events.layout?.(boxes, this.plotWidth);
  }

  private x = (index: number): number => xOf(this.view, this.length, this.plotWidth, index);

  private layout(data: ChartData): void {
    const time = data.compact ? 18 : 24;
    const specs: PaneSpec[] = [
      { id: PRICE_PANE, title: "", weight: 1, format: data.format },
      ...(data.showVolume ? [{ id: VOLUME_PANE, title: "거래량", weight: data.compact ? 0.2 : 0.24 }] : []),
      ...data.panes,
    ];
    const total = specs.reduce((sum, spec) => sum + spec.weight, 0);
    const room = this.height - time;
    let top = 0;
    this.panes = specs.map((spec) => {
      const height = (room * spec.weight) / total;
      const pane = { ...spec, top, height, span: { min: 0, max: 1 }, ticks: [] };
      top += height;
      return pane;
    });
  }

  private paneOf(id: string): Pane | undefined {
    return this.panes.find((pane) => pane.id === id);
  }

  private lastVisible(data: ChartData): number {
    return data.cursor?.after === "hide" ? this.lastKnown(data) : data.bars.length;
  }

  /** 디버거가 멈춘 봉의 다음 자리. 멈추지 않았으면 봉의 수다. */
  private lastKnown(data: ChartData): number {
    return data.cursor ? data.bars.lowerBound(data.cursor.t + 1) : data.bars.length;
  }

  private measure(data: ChartData, from: number, to: number): void {
    const { bars } = data;
    const marked = { above: false, below: false };
    const overlaid = new Map<string, Span>();
    for (const pane of this.panes) {
      const span = emptySpan();
      if (pane.id === PRICE_PANE) {
        if (data.kind === "candle") {
          for (let index = from; index < to; index += 1) {
            include(span, bars.high[index]);
            include(span, bars.low[index]);
          }
        } else {
          for (let index = from; index < to; index += 1) include(span, bars.close[index]);
        }
        for (const overlay of data.overlays) {
          const own = emptySpan();
          this.eachAligned(data, overlay.bars, from, to, (_, other) => {
            include(own, overlay.kind === "candle" ? overlay.bars.high[other] : overlay.bars.close[other]);
            include(own, overlay.kind === "candle" ? overlay.bars.low[other] : overlay.bars.close[other]);
          });
          overlaid.set(overlay.code, own);
        }
        this.eachCompared(data, from, to, (_, value) => include(span, value));
        for (const dot of data.dots) {
          if (dot.price === null) continue;
          const index = bars.lowerBound(dot.t);
          if (index >= from && index < to) include(span, dot.price);
        }
        for (const mark of data.marks) {
          const index = bars.lowerBound(mark.t);
          if (index < from || index >= to) continue;
          if (mark.price !== null) include(span, mark.price);
          else marked[laneOf(mark)] = true;
        }
        if (to > from && data.showLastPrice && data.previousClose !== null) {
          // 전일 종가는 멀지 않을 때만 범위에 넣는다. 멀면 봉이 납작해진다.
          const size = span.max - span.min;
          if (data.previousClose < span.max + size * 0.6 && data.previousClose > span.min - size * 0.6) include(span, data.previousClose);
        }
      } else if (pane.id === VOLUME_PANE) {
        include(span, 0);
        for (let index = from; index < to; index += 1) include(span, bars.volume[index]);
      }
      for (const line of data.lines) {
        if (line.pane !== pane.id) continue;
        const start = Math.max(from, line.offset);
        const end = Math.min(to, line.offset + line.values.length);
        for (let index = start; index < end; index += 1) include(span, line.values[index - line.offset]);
        if (line.shape === "histogram" || line.shape === "area") include(span, 0);
      }
      for (const level of data.levels) {
        if (level.pane !== pane.id) continue;
        if (pane.id !== PRICE_PANE) {
          include(span, level.value);
          continue;
        }
        const size = span.max - span.min;
        if (level.value < span.max + size && level.value > span.min - size) include(span, level.value);
      }
      if (pane.range) pane.span = { min: pane.range[0], max: pane.range[1] };
      else if (pane.id === VOLUME_PANE) pane.span = padSpan(span, ...paneMargins(pane.height, 0));
      else if (pane.id === PRICE_PANE) {
        const edges = margins(pane.height, this.legendHeight, data.showExtremes, marked);
        pane.span = this.manual ?? padSpan(span, ...edges);
        this.overlaySpans.clear();
        for (const [code, own] of overlaid) if (Number.isFinite(own.min)) this.overlaySpans.set(code, padSpan(own, ...edges));
      }
      else pane.span = padSpan(span, ...paneMargins(pane.height, pane.height * 0.08));
      pane.ticks = niceTicks(pane.span, pane.height, pane.id === PRICE_PANE ? 44 : 30);
    }
  }

  private formatOf(pane: Pane): (value: number) => string {
    if (pane.format) return pane.format;
    if (pane.id === VOLUME_PANE) return short;
    const step = pane.ticks.length > 1 ? pane.ticks[1] - pane.ticks[0] : 1;
    const digits = step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step)));
    return (value) => number(value, digits);
  }

  private drawBase(data: ChartData): void {
    const context = this.base.getContext("2d");
    if (!context) return;
    const colors = palette();
    const font = data.compact ? 10 : 11;
    context.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    context.clearRect(0, 0, this.width, this.height);
    context.font = `${font}px ${colors.font}`;
    context.textBaseline = "middle";
    this.layout(data);
    const end = this.lastVisible(data);

    // 가격 축의 너비는 적을 글자의 길이로 정한다. 너비가 바뀌면 보이는 구간도 조금 바뀌므로 한 번 더 잰다.
    let range: [number, number] = [0, 0];
    for (let pass = 0; pass < 2; pass += 1) {
      this.view = clampView(this.view, data.bars.length, this.plotWidth, data.bounded, data.maxBarWidth);
      const [from, to] = visibleRange(this.view, data.bars.length, this.plotWidth);
      range = [from, Math.min(to, end)];
      this.measure(data, range[0], range[1]);
      let widest = data.compact ? 34 : 44;
      for (const pane of this.panes) {
        const format = this.formatOf(pane);
        for (const tick of pane.ticks) widest = Math.max(widest, context.measureText(format(tick)).width);
      }
      for (const overlay of data.overlays) {
        const own = this.overlaySpans.get(overlay.code);
        if (own) widest = Math.max(widest, context.measureText(number(Math.round(own.max))).width);
      }
      const last = data.bars.length ? data.bars.close[data.bars.length - 1] : 0;
      if (data.showLastPrice) widest = Math.max(widest, context.measureText(this.formatOf(this.panes[0])(last)).width);
      this.ownAxis = Math.ceil(widest / 4) * 4 + 16;
      const shared = Math.max(this.ownAxis, ...this.others().map((other) => other.ownAxis));
      if (shared === this.axisWidth) break;
      this.keepRange(() => {
        this.axisWidth = shared;
      });
      for (const other of this.others()) if (other.axisWidth < shared) other.requestDraw();
    }
    const [from, to] = range;

    this.drawBackground(context, data, colors, from, to);
    const price = this.panes[0];
    context.save();
    context.beginPath();
    context.rect(0, 0, this.plotWidth, this.height);
    context.clip();
    this.clip(context, price, () => {
      this.drawRects(context, data, colors);
      for (const overlay of data.overlays) this.drawOverlay(context, data, overlay, price, from, to);
      this.drawPrices(context, data, colors, price, from, to);
      this.drawCompare(context, data, price, from, to);
    });
    const volume = this.paneOf(VOLUME_PANE);
    if (volume) this.clip(context, volume, () => this.drawVolume(context, data, colors, volume, from, to));
    for (const pane of this.panes) {
      this.farLevels = { above: 0, below: 0 };
      this.clip(context, pane, () => {
        for (const level of data.levels) if (level.pane === pane.id) this.drawLevel(context, colors, level, pane);
        data.lines.forEach((line, order) => {
          if (line.pane === pane.id) this.drawLine(context, line, pane, from, to, colors, order);
        });
      });
    }
    this.clip(context, price, () => {
      const marks = this.placeMarks(data, price, from, to);
      for (const { mark, x, y } of marks) this.drawShape(context, colors, mark, x, y, markSize(data));
      const labels = data.showExtremes ? this.drawExtremes(context, data, colors, price, from, to, marks) : [];
      this.drawMarkLabels(context, data, colors, price, marks, labels);
    });
    this.drawDim(context, data, colors, from, to);
    this.clip(context, price, () => {
      this.drawDots(context, data, colors, price, from, to);
      this.drawDrawings(context, data, colors, price);
    });
    context.restore();
    this.drawPriceLines(context, data, colors, price, end);
    this.drawAxes(context, data, colors, from, to);
  }

  private clip(context: CanvasRenderingContext2D, pane: Pane, draw: () => void): void {
    context.save();
    context.beginPath();
    context.rect(0, pane.top, this.plotWidth, pane.height);
    context.clip();
    draw();
    context.restore();
  }

  private drawBackground(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, from: number, to: number): void {
    const { bars } = data;
    const bottom = this.panes.at(-1)!.top + this.panes.at(-1)!.height;
    const half = this.view.barWidth / 2;
    if (minutesOf(data.interval) !== null && !data.compact) {
      // 장 시작 전과 마감 뒤는 바탕을 조금 다르게 한다(FE-CHART-15).
      context.fillStyle = fade(colors.muted, 0.045);
      let start = -1;
      for (let index = from; index <= to; index += 1) {
        const outside = index < to && (bars.session[index] === 1 || bars.session[index] === 3);
        if (outside && start < 0) start = index;
        if (!outside && start >= 0) {
          const left = Math.max(0, this.x(start) - half);
          context.fillRect(left, 0, Math.min(this.plotWidth, this.x(index - 1) + half) - left, bottom);
          start = -1;
        }
      }
    }
    context.fillStyle = colors.border;
    for (const pane of this.panes) {
      for (const tick of pane.ticks) {
        const y = Math.round(yOf(pane.span, pane.top, pane.height, tick));
        if (y > pane.top + 1 && y < pane.top + pane.height - 1) context.fillRect(0, y, this.plotWidth, 1);
      }
    }
    for (const label of this.timeMarks(data, from, to)) {
      const x = Math.round(this.x(label.index) - (label.strong ? half : 0));
      context.fillStyle = label.strong ? colors.borderStrong : colors.border;
      context.fillRect(x, 0, 1, bottom);
    }
    context.fillStyle = colors.border;
    for (const pane of this.panes.slice(1)) context.fillRect(0, Math.round(pane.top) - 1, this.width, 2);
  }

  private timeMarks(data: ChartData, from: number, to: number) {
    return timeLabels(data.bars.t, data.interval, from, to, this.x, data.compact ? 58 : 76);
  }

  private toneAt(data: ChartData, index: number): "up" | "down" | "flat" {
    const { open, close } = data.bars;
    if (close[index] !== open[index]) return close[index] > open[index] ? "up" : "down";
    if (index > 0 && close[index] !== close[index - 1]) return close[index] > close[index - 1] ? "up" : "down";
    return "flat";
  }

  private drawPrices(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, from: number, to: number): void {
    const { bars } = data;
    if (data.kind !== "candle" || this.view.barWidth < 1) {
      const color = data.lineColor ? resolveColor(data.lineColor) : colors.chartLine;
      this.strokeValues(context, bars.close, 0, pane, from, to, color, data.compact ? 1.3 : 1.6, data.kind === "area" ? color : null);
      return;
    }
    this.drawCandles(context, pane, from, to, bars, (index) => index, (index) => {
      const tone = this.toneAt(data, index);
      return tone === "up" ? colors.up : tone === "down" ? colors.down : colors.muted;
    });
  }

  private drawCandles(
    context: CanvasRenderingContext2D, pane: Pane, from: number, to: number, bars: ChartData["bars"],
    source: (index: number) => number, colorOf: (index: number) => string,
  ): void {
    const ratio = this.ratio;
    const crisp = (value: number) => Math.round(value * ratio) / ratio;
    const body = Math.max(1 / ratio, crisp(this.view.barWidth * (this.view.barWidth > 14 ? 0.62 : 0.7)));
    const wick = Math.max(1, Math.round(ratio * 1.1)) / ratio;
    let color = "";
    for (let index = from; index < to; index += 1) {
      const other = source(index);
      if (other < 0) continue;
      const next = colorOf(other);
      if (next !== color) context.fillStyle = color = next;
      const x = this.x(index);
      const high = crisp(yOf(pane.span, pane.top, pane.height, bars.high[other]));
      const low = crisp(yOf(pane.span, pane.top, pane.height, bars.low[other]));
      context.fillRect(crisp(x - wick / 2), high, wick, Math.max(1 / ratio, low - high));
      if (this.view.barWidth < 2) continue;
      const open = crisp(yOf(pane.span, pane.top, pane.height, bars.open[other]));
      const close = crisp(yOf(pane.span, pane.top, pane.height, bars.close[other]));
      context.fillRect(crisp(x - body / 2), Math.min(open, close), body, Math.max(1, Math.abs(open - close)));
    }
  }

  /** 봉이 점보다 촘촘하면 한 점에 드는 값들의 위아래만 그린다. */
  private strokeValues(
    context: CanvasRenderingContext2D, values: ArrayLike<number>, offset: number, pane: Pane, from: number, to: number,
    color: string, lineWidth: number, fill: string | null, dash: number[] = [], base: number | null = null,
  ): void {
    const start = Math.max(from - 1, offset, 0);
    const end = Math.min(to + 1, offset + values.length, this.data ? this.lastVisible(this.data) : 0);
    const toY = (value: number) => yOf(pane.span, pane.top, pane.height, value);
    const dense = this.view.barWidth < 0.5;
    context.beginPath();
    let open = false;
    let firstX = 0;
    let lastX = 0;
    let column = NaN;
    let high = 0;
    let low = 0;
    let last = 0;
    const flush = () => {
      if (Number.isNaN(column)) return;
      if (open) context.lineTo(column, high);
      else context.moveTo(column, high);
      if (low !== high) context.lineTo(column, low);
      context.lineTo(column, last);
      open = true;
    };
    for (let index = start; index < end; index += 1) {
      const value = values[index - offset];
      if (Number.isNaN(value) || value === undefined) {
        if (dense) flush();
        column = NaN;
        open = false;
        continue;
      }
      const x = this.x(index);
      const y = toY(value);
      if (!open && Number.isNaN(column)) firstX = x;
      lastX = x;
      if (!dense) {
        if (open) context.lineTo(x, y);
        else context.moveTo(x, y);
        open = true;
        continue;
      }
      const pixel = Math.round(x);
      if (pixel !== column) {
        flush();
        column = pixel;
        high = low = last = y;
      } else {
        high = Math.min(high, y);
        low = Math.max(low, y);
        last = y;
      }
    }
    if (dense) flush();
    context.strokeStyle = color;
    context.lineWidth = lineWidth;
    context.lineJoin = "round";
    context.lineCap = "round";
    context.setLineDash(dash);
    context.stroke();
    context.setLineDash([]);
    if (fill) {
      const floor = base === null ? pane.top + pane.height : toY(base);
      context.lineTo(lastX, floor);
      context.lineTo(firstX, floor);
      context.closePath();
      context.fillStyle = fade(fill, base === null ? 0.1 : 0.2);
      context.fill();
    }
  }

  private drawLine(context: CanvasRenderingContext2D, line: LineSeries, pane: Pane, from: number, to: number, colors: Palette, order: number): void {
    const fallback: ColorName[] = ["orange", "purple", "teal", "yellow", "green", "pink", "blue", "red", "gray"];
    const color = resolveColor(line.color, fallback[order % fallback.length]);
    if (line.shape === "histogram") {
      const zero = yOf(pane.span, pane.top, pane.height, 0);
      const width = Math.max(1, Math.min(24, this.view.barWidth * 0.6));
      const start = Math.max(from, line.offset);
      const end = Math.min(to, line.offset + line.values.length);
      for (let index = start; index < end; index += 1) {
        const value = line.values[index - line.offset];
        if (Number.isNaN(value)) continue;
        const y = yOf(pane.span, pane.top, pane.height, value);
        context.fillStyle = fade(value >= 0 ? colors.up : colors.down, 0.55);
        context.fillRect(this.x(index) - width / 2, Math.min(y, zero), width, Math.max(1, Math.abs(y - zero)));
      }
      return;
    }
    this.strokeValues(context, line.values, line.offset, pane, from, to, color, line.width ?? 1.6, line.shape === "area" ? color : null, [], line.shape === "area" ? 0 : null);
  }

  private drawLevel(context: CanvasRenderingContext2D, colors: Palette, level: LevelLine, pane: Pane): void {
    const y = Math.round(yOf(pane.span, pane.top, pane.height, level.value)) + 0.5;
    if (y < pane.top || y > pane.top + pane.height) {
      // 멀리 있는 선까지 넣으면 봉이 납작해진다. 코드가 그은 선은 어느 쪽에 있는지 가장자리에 적는다(FE-CHART-26).
      if (!level.label) return;
      const above = y < pane.top;
      const side = above ? "above" : "below";
      const row = this.farLevels[side];
      this.farLevels[side] += 1;
      const text = `${above ? "▲" : "▼"} ${this.formatOf(pane)(level.value)}`;
      const color = level.color ? resolveColor(level.color, "gray") : colors.soft;
      this.haloText(context, colors, text, this.plotWidth - 6, above ? pane.top + 12 + row * 14 : pane.top + pane.height - 10 - row * 14, "right", color);
      return;
    }
    context.strokeStyle = level.color ? resolveColor(level.color, "gray") : colors.muted;
    context.lineWidth = 1;
    context.setLineDash(level.dashed === false ? [] : [6, 4]);
    context.beginPath();
    context.moveTo(0, y);
    context.lineTo(this.plotWidth, y);
    context.stroke();
    context.setLineDash([]);
    if (level.title) this.haloText(context, colors, level.title, this.plotWidth - 6, y - 9, "right", colors.soft);
  }

  private drawVolume(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, from: number, to: number): void {
    const width = Math.max(1 / this.ratio, this.view.barWidth * 0.7);
    const bottom = pane.top + pane.height;
    const up = fade(colors.up, 0.5);
    const down = fade(colors.down, 0.5);
    const flat = fade(colors.muted, 0.45);
    for (let index = from; index < to; index += 1) {
      const volume = data.bars.volume[index];
      if (!volume) continue;
      const tone = this.toneAt(data, index);
      context.fillStyle = tone === "up" ? up : tone === "down" ? down : flat;
      const y = yOf(pane.span, pane.top, pane.height, volume);
      context.fillRect(this.x(index) - width / 2, y, width, Math.max(1, bottom - y));
    }
  }

  /** 다른 종목의 봉을 같은 시각의 봉에 맞춘다. 그 시각에 봉이 없으면 바로 앞의 것을 쓴다. */
  private eachAligned(data: ChartData, other: ChartData["bars"], from: number, to: number, use: (index: number, other: number) => void): void {
    if (other.length === 0 || to <= from) return;
    let cursor = Math.max(0, other.lowerBound(data.bars.t[from]) - 1);
    for (let index = from; index < to; index += 1) {
      const t = data.bars.t[index];
      while (cursor + 1 < other.length && other.t[cursor + 1] <= t) cursor += 1;
      if (other.t[cursor] <= t) use(index, cursor);
    }
  }

  private drawOverlay(context: CanvasRenderingContext2D, data: ChartData, overlay: OverlaySeries, price: Pane, from: number, to: number): void {
    const span = this.overlaySpans.get(overlay.code);
    if (!span) return;
    const pane: Pane = { ...price, span };
    const map = new Int32Array(Math.max(0, to - from)).fill(-1);
    this.eachAligned(data, overlay.bars, from, to, (index, other) => {
      map[index - from] = other;
    });
    if (overlay.kind === "candle") {
      const colors = palette();
      context.save();
      context.globalAlpha = 0.42; // 겹쳐 그린 캔들은 색을 바꾸지 않고 반투명하게 그린다(FE-CHART-25)
      this.drawCandles(context, pane, from, to, overlay.bars, (index) => map[index - from] ?? -1, (index) => {
        const { open, close } = overlay.bars;
        return close[index] > open[index] ? colors.up : close[index] < open[index] ? colors.down : colors.muted;
      });
      context.restore();
      return;
    }
    const values = new Float64Array(map.length);
    map.forEach((other, index) => {
      values[index] = other < 0 ? NaN : overlay.bars.close[other];
    });
    this.strokeValues(context, values, from, pane, from, to, resolveColor(overlay.color, "blue"), 1.6, null);
  }

  /** 보이는 구간의 첫 봉에서 지수를 종목의 가격에 맞춘다. 세로축은 하나다. */
  private eachCompared(data: ChartData, from: number, to: number, use: (index: number, value: number) => void): void {
    if (!data.compare) return;
    let scale = NaN;
    const { bars } = data.compare;
    this.eachAligned(data, bars, from, to, (index, other) => {
      if (Number.isNaN(scale)) scale = data.bars.close[index] / bars.close[other];
      use(index, bars.close[other] * scale);
    });
  }

  private drawCompare(context: CanvasRenderingContext2D, data: ChartData, pane: Pane, from: number, to: number): void {
    if (!data.compare) return;
    const values = new Float64Array(Math.max(0, to - from)).fill(NaN);
    this.eachCompared(data, from, to, (index, value) => {
      values[index - from] = value;
    });
    this.strokeValues(context, values, from, pane, from, to, resolveColor(data.compare.color, "gray"), 1.4, null);
  }

  private haloText(
    context: CanvasRenderingContext2D, colors: Palette, text: string, x: number, y: number, align: CanvasTextAlign, color: string, halo = colors.surface,
  ): void {
    context.textAlign = align;
    context.lineJoin = "round";
    context.lineWidth = 3;
    context.strokeStyle = halo;
    context.strokeText(text, x, y);
    context.fillStyle = color;
    context.fillText(text, x, y);
  }

  /** 보이는 구간의 최고와 최저를 적고, 적은 자리를 준다. 표시와 겹치면 표시의 바깥에 적는다. */
  private drawExtremes(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, from: number, to: number, marks: PlacedMark[]): Label[] {
    if (to - from < 2) return [];
    const { bars } = data;
    const high = data.kind === "candle" ? bars.high : bars.close;
    const low = data.kind === "candle" ? bars.low : bars.close;
    let top = from;
    let bottom = from;
    for (let index = from; index < to; index += 1) {
      if (high[index] > high[top]) top = index;
      if (low[index] < low[bottom]) bottom = index;
    }
    const format = this.formatOf(pane);
    const write = (title: string, index: number, value: number, below: boolean) => {
      const text = `${title} ${format(value)}`;
      const half = context.measureText(text).width / 2 + 4;
      const x = Math.max(half, Math.min(this.plotWidth - half, this.x(index)));
      const reach = markSize(data) + LABEL_HEIGHT / 2;
      const isCovered = (y: number) => marks.some((mark) => Math.abs(mark.x - x) < half && Math.abs(mark.y - y) < reach);
      const first = yOf(pane.span, pane.top, pane.height, value) + (below ? 12 : -11);
      const steps = [0, 1, 2, 3].map((step) => first + (below ? step : -step) * MARK_STEP);
      const y = steps.find((step) => !isCovered(step)) ?? first;
      this.haloText(context, colors, text, x, y, "center", colors.soft);
      return { x, y, half };
    };
    return [write("최고", top, high[top], false), write("최저", bottom, low[bottom], true)];
  }

  /** 멈춘 때보다 뒤에 그린 것을 모두 흐리게 한다. 거래량과 지표 칸, 코드의 표식도 뒤의 사실이다(FE-DBG-06). */
  private drawDim(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, from: number, to: number): void {
    if (data.cursor?.after !== "dim") return;
    const next = this.lastKnown(data);
    if (next >= to) return;
    const left = Math.max(0, this.x(Math.max(next, from)) - this.view.barWidth / 2);
    context.fillStyle = fade(colors.surface, 0.68);
    context.fillRect(left, 0, this.plotWidth - left, this.height);
  }

  /** 보이는 표시의 자리. 한 봉에 여럿이면 바깥으로 쌓는다. */
  private placeMarks(data: ChartData, pane: Pane, from: number, to: number): PlacedMark[] {
    const { bars } = data;
    const high = data.kind === "candle" ? bars.high : bars.close;
    const low = data.kind === "candle" ? bars.low : bars.close;
    const edge = markSize(data) + 2;
    const stacks = new Map<string, number>();
    const placed: PlacedMark[] = [];
    for (const mark of data.marks) {
      const index = bars.lowerBound(mark.t);
      if (index < from || index >= to || bars.t[index] !== mark.t) continue;
      const lane = laneOf(mark);
      const key = `${index}${mark.price === null ? lane : `@${mark.price}`}`;
      const depth = stacks.get(key) ?? 0;
      stacks.set(key, depth + 1);
      const base = yOf(pane.span, pane.top, pane.height, mark.price ?? (lane === "below" ? low[index] : high[index]));
      const away = mark.price !== null ? -depth * MARK_STEP : lane === "below" ? 12 + depth * MARK_STEP : -12 - depth * MARK_STEP;
      placed.push({ mark, index, lane, x: this.x(index), y: Math.max(pane.top + edge, Math.min(pane.top + pane.height - edge, base + away)) });
    }
    return placed;
  }

  /** 표시의 글자. 겹치거나 잘리거나 칸이 좁으면 적지 않는다. 그 봉에 마우스를 올리면 보인다. */
  private drawMarkLabels(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, marks: PlacedMark[], labels: Label[]): void {
    const labelEnds = new Map<string, number>();
    this.quietMarks = [];
    for (const { mark, index, lane, x, y } of marks) {
      if (!mark.label) continue;
      const half = context.measureText(mark.label).width / 2;
      const row = mark.price !== null ? "at" : lane;
      const labelY = lane === "below" ? y + 14 : y - 13;
      const isCut = labelY + LABEL_HEIGHT / 2 > pane.top + pane.height;
      const isCovered = labels.some((label) => Math.abs(label.x - x) < label.half + half && Math.abs(label.y - labelY) < LABEL_HEIGHT);
      if (data.compact || isCut || isCovered || x - half < (labelEnds.get(row) ?? -Infinity)) {
        if (index < this.lastKnown(data)) this.quietMarks.push({ index, label: mark.label, x, y: labelY });
        continue;
      }
      labelEnds.set(row, x + half + 6);
      this.haloText(context, colors, mark.label, x, labelY, "center", colors.text);
    }
  }

  private drawShape(context: CanvasRenderingContext2D, colors: Palette, mark: ShapeMark, x: number, y: number, size: number): void {
    context.beginPath();
    if (mark.shape === "circle") context.arc(x, y, size, 0, Math.PI * 2);
    else if (mark.shape === "star") {
      for (let point = 0; point < 10; point += 1) {
        const reach = point % 2 === 0 ? size * 1.45 : size * 0.6;
        const angle = -Math.PI / 2 + (point * Math.PI) / 5;
        context[point === 0 ? "moveTo" : "lineTo"](x + Math.cos(angle) * reach, y + Math.sin(angle) * reach);
      }
      context.closePath();
    } else {
      const up = mark.shape === "up" ? -1 : 1;
      context.moveTo(x, y + up * size * 1.15);
      context.lineTo(x + size * 1.1, y - up * size * 0.85);
      context.lineTo(x - size * 1.1, y - up * size * 0.85);
      context.closePath();
    }
    context.lineWidth = 3;
    context.strokeStyle = colors.surface;
    context.stroke();
    context.fillStyle = resolveColor(mark.color, "yellow");
    context.fill();
  }

  /** 한 봉의 값. 선 위에 점을 찍을 때 쓴다. */
  private closeAt(data: ChartData, index: number): number {
    return data.bars.close[Math.max(0, Math.min(data.bars.length - 1, index))];
  }

  private drawDots(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, from: number, to: number): void {
    const radius = data.compact ? 3.5 : DOT_RADIUS;
    const points: (Point & { dot: TradeDot })[] = [];
    for (const dot of data.dots) {
      const index = data.bars.lowerBound(dot.t);
      if (index < from || index >= to) continue;
      points.push({ x: this.x(index), y: yOf(pane.span, pane.top, pane.height, dot.price ?? this.closeAt(data, index)), dot });
    }
    points.sort((a, b) => a.x - b.x);
    this.clusters = clusterDots(points, radius);
    this.spreadBounds = { left: SPREAD_STEP, right: this.plotWidth - SPREAD_STEP, top: pane.top + 2, bottom: pane.top + pane.height - 2 };
    if (this.spread) {
      // 다시 그리면서 점이 옮겨졌으면 펼친 것을 접는다.
      const { x, y, items } = this.spread.cluster;
      const same = this.clusters.find((cluster) => cluster.x === x && cluster.y === y && cluster.items.length === items.length);
      if (same) {
        // 고른 거래가 바뀌었을 수 있으니 펼친 점도 새 점으로 바꾼다.
        this.spread.cluster = this.hoveredCluster = same;
        this.spread.spots.forEach((spot, index) => { spot.dot = same.items[index].dot; });
      }
      else this.spread = this.hoveredCluster = null;
    }
    for (const cluster of this.clusters) this.drawCluster(context, colors, cluster, radius, cluster.items.some((item) => item.dot.picked));
  }

  private drawCluster(context: CanvasRenderingContext2D, colors: Palette, cluster: Cluster<Point & { dot: TradeDot }>, radius: number, strong: boolean, ring = strong): void {
    const size = cluster.items.length > 1 ? radius + 1.5 : radius;
    const reach = strong ? size + 1.5 : size;
    const buys = cluster.items.filter((item) => item.dot.side === "buy").length;
    context.beginPath();
    context.arc(cluster.x, cluster.y, reach + 2, 0, Math.PI * 2);
    context.fillStyle = colors.surface;
    context.fill();
    const wedge = (start: number, end: number, color: string) => {
      context.beginPath();
      context.arc(cluster.x, cluster.y, reach, start, end);
      context.closePath();
      context.fillStyle = color;
      context.fill();
    };
    if (buys === 0 || buys === cluster.items.length) wedge(0, Math.PI * 2, buys ? colors.up : colors.down);
    else {
      // 산 것과 판 것이 함께 모였으면 태극 모양이다. 위가 매수, 아래가 매도다.
      const { x, y } = cluster;
      wedge(0, Math.PI * 2, colors.down);
      context.beginPath();
      context.arc(x, y, reach, Math.PI, Math.PI * 2);
      context.arc(x + reach / 2, y, reach / 2, 0, Math.PI);
      context.arc(x - reach / 2, y, reach / 2, 0, Math.PI, true);
      context.closePath();
      context.fillStyle = colors.up;
      context.fill();
    }
    if (ring) {
      context.beginPath();
      context.arc(cluster.x, cluster.y, reach + 2.5, 0, Math.PI * 2);
      context.strokeStyle = colors.text;
      context.lineWidth = 1.5;
      context.stroke();
    }
  }

  /** 모인 점을 세로로 펼쳐 하나씩 그린다. */
  private drawSpread(context: CanvasRenderingContext2D, colors: Palette, radius: number): void {
    const spread = this.spread;
    if (!spread) return;
    // 모인 자리에서 제자리로 잠깐 사이에 펼쳐진다.
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const passed = still ? 1 : Math.min(1, (performance.now() - spread.born) / SPREAD_MS);
    const open = 1 - (1 - passed) ** 3;
    if (passed < 1) this.requestDraw(false);
    const { cluster } = spread;
    const spots = spread.spots.map((spot) => ({ ...spot, x: cluster.x + (spot.x - cluster.x) * open, y: cluster.y + (spot.y - cluster.y) * open }));
    const xs = spots.map((spot) => spot.x);
    const ys = spots.map((spot) => spot.y);
    const pad = SPREAD_STEP / 2 + 1;
    const left = Math.min(...xs) - pad;
    const top = Math.min(...ys) - pad;
    context.beginPath();
    context.roundRect(left, top, Math.max(...xs) + pad - left, Math.max(...ys) + pad - top, pad);
    context.fillStyle = colors.surface;
    context.fill();
    context.strokeStyle = colors.borderStrong;
    context.lineWidth = 1;
    context.stroke();
    spots.forEach((spot, index) => this.drawCluster(context, colors, { items: [spot], x: spot.x, y: spot.y }, radius, index === spread.at || spot.dot.picked === true, spot.dot.picked === true));
  }

  // ---------------------------------------------------------------- 그린 선과 글자

  private timeToIndex(t: number): number {
    const { bars } = this.data!;
    if (bars.length === 0) return 0;
    const last = bars.length - 1;
    if (t > bars.t[last]) return last + (t - bars.t[last]) / this.secondsPerBar();
    if (t < bars.t[0]) return -((bars.t[0] - t) / this.secondsPerBar());
    return bars.lowerBound(t);
  }

  private indexToTime(index: number): number {
    const { bars } = this.data!;
    if (bars.length === 0) return 0;
    const last = bars.length - 1;
    const whole = Math.round(index);
    if (whole > last) return bars.t[last] + (whole - last) * this.secondsPerBar();
    if (whole < 0) return bars.t[0] + whole * this.secondsPerBar();
    return bars.t[whole];
  }

  private secondsPerBar(): number {
    const interval = this.data!.interval;
    const minutes = minutesOf(interval);
    if (minutes !== null) return minutes * 60;
    return { "1d": 86_400, "1w": 604_800, "1mo": 2_629_800, "1y": 31_557_600 }[interval as "1d"] ?? 1;
  }

  private anchorAt(point: Point): Anchor {
    const pane = this.panes[0];
    const price = valueAt(pane.span, pane.top, pane.height, point.y);
    const index = indexAt(this.view, this.length, this.plotWidth, point.x);
    return { t: this.indexToTime(index), price: this.data?.format ? price : snapPrice(Math.max(1, price)) };
  }

  private pointOf = (anchor: Anchor): Point => {
    const pane = this.panes[0];
    return { x: this.x(this.timeToIndex(anchor.t)), y: yOf(pane.span, pane.top, pane.height, anchor.price) };
  };

  private currentDrawings(data: ChartData): Drawing[] {
    const drag = this.drag;
    if (drag?.kind !== "move") return data.drawings;
    return data.drawings.map((drawing) => (drawing.id === drag.id ? drag.now : drawing));
  }

  private drawRects(context: CanvasRenderingContext2D, data: ChartData, colors: Palette): void {
    for (const drawing of this.currentDrawings(data)) {
      if (drawing.kind !== "rect") continue;
      const a = this.pointOf(drawing.a);
      const b = this.pointOf(drawing.b);
      context.fillStyle = fade(colors.muted, 0.12);
      context.strokeStyle = colors.muted;
      context.lineWidth = 1;
      const box: [number, number, number, number] = [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(a.x - b.x), Math.abs(a.y - b.y)];
      context.fillRect(...box);
      context.strokeRect(...box);
    }
  }

  private drawDrawings(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane): void {
    for (const drawing of this.currentDrawings(data)) {
      if (drawing.kind === "rect") continue;
      context.strokeStyle = colors.soft;
      context.lineWidth = 1.5;
      if (drawing.kind === "hline") {
        const y = Math.round(yOf(pane.span, pane.top, pane.height, drawing.price)) + 0.5;
        context.beginPath();
        context.moveTo(0, y);
        context.lineTo(this.plotWidth, y);
        context.stroke();
        this.haloText(context, colors, number(drawing.price), 6, y - 9, "left", colors.soft);
      } else if (drawing.kind === "trend") {
        const a = this.pointOf(drawing.a);
        const b = this.pointOf(drawing.b);
        context.beginPath();
        context.moveTo(a.x, a.y);
        context.lineTo(b.x, b.y);
        context.stroke();
        for (const end of [a, b]) this.knob(context, colors, end);
      } else {
        const a = this.pointOf(drawing.a);
        context.font = `600 12px ${colors.font}`;
        this.haloText(context, colors, drawing.text, a.x, a.y, "left", colors.text);
        context.font = `11px ${colors.font}`;
      }
    }
  }

  private knob(context: CanvasRenderingContext2D, colors: Palette, point: Point): void {
    context.beginPath();
    context.arc(point.x, point.y, 3, 0, Math.PI * 2);
    context.fillStyle = colors.surface;
    context.fill();
    context.stroke();
  }

  // ---------------------------------------------------------------- 축

  /** 가격 축에 크게 적을 가격. 멈춘 봉이 있으면 흐리게 보이는 뒤의 봉이 아니라 그 봉의 가격이다. */
  private shownPrice(data: ChartData, end: number): number {
    return data.bars.close[data.cursor ? Math.max(0, data.bars.lowerBound(data.cursor.t + 1) - 1) : Math.max(0, end - 1)];
  }

  private drawPriceLines(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, pane: Pane, end: number): void {
    if (!data.showLastPrice || end === 0) return;
    const format = this.formatOf(pane);
    const last = this.shownPrice(data, end);
    const before = data.previousClose;
    const inside = (y: number) => y >= pane.top && y <= pane.top + pane.height;
    const lastY = yOf(pane.span, pane.top, pane.height, last);
    if (before !== null) {
      const y = yOf(pane.span, pane.top, pane.height, before);
      if (inside(y)) {
        context.strokeStyle = colors.muted;
        context.lineWidth = 1;
        context.setLineDash([7, 5]);
        context.beginPath();
        context.moveTo(0, Math.round(y) + 0.5);
        context.lineTo(this.plotWidth, Math.round(y) + 0.5);
        context.stroke();
        context.setLineDash([]);
        if (!data.compact) this.haloText(context, colors, "전일 종가", this.plotWidth - 8, y + (lastY > y ? -9 : 9), "right", colors.soft);
        if (Math.abs(lastY - y) > 15) this.axisLabel(context, colors, format(before), y, null, colors.borderStrong, colors.soft);
      }
    }
    if (!inside(lastY)) return;
    const reference = before ?? data.bars.open[end - 1];
    const tone = last > reference ? colors.up : last < reference ? colors.down : colors.muted;
    context.strokeStyle = tone;
    context.lineWidth = 1.2;
    context.setLineDash([1.5, 4]);
    context.beginPath();
    context.moveTo(0, Math.round(lastY) + 0.5);
    context.lineTo(this.plotWidth, Math.round(lastY) + 0.5);
    context.stroke();
    context.setLineDash([]);
    this.axisLabel(context, colors, format(last), lastY, tone, null, colors.onTone, true);
  }

  private axisLabel(
    context: CanvasRenderingContext2D, colors: Palette, text: string, y: number, fill: string | null, stroke: string | null, color: string, strong = false,
  ): void {
    const height = 18;
    const left = this.plotWidth + 2.5;
    const width = this.axisWidth - 5;
    const top = Math.round(y - height / 2) + 0.5;
    context.beginPath();
    context.roundRect(left, top, width, height, 4);
    context.fillStyle = fill ?? colors.surface;
    context.fill();
    if (stroke) {
      context.strokeStyle = stroke;
      context.lineWidth = 1;
      context.stroke();
    }
    context.font = `${strong ? 700 : 500} 11px ${colors.font}`;
    context.textAlign = "left";
    context.fillStyle = color;
    context.fillText(text, this.plotWidth + 8, top + height / 2 + 0.5, width - 8);
    context.font = `11px ${colors.font}`;
  }

  private drawAxes(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, from: number, to: number): void {
    const size = data.compact ? 10 : 11;
    context.font = `${size}px ${colors.font}`;
    context.textAlign = "left";
    const price = this.panes[0];
    const lastY = data.showLastPrice && data.bars.length
      ? yOf(price.span, price.top, price.height, this.shownPrice(data, this.lastVisible(data))) : NaN;
    const beforeY = data.showLastPrice && data.previousClose !== null ? yOf(price.span, price.top, price.height, data.previousClose) : NaN;
    for (const pane of this.panes) {
      const format = this.formatOf(pane);
      context.fillStyle = colors.muted;
      for (const tick of pane.ticks) {
        const y = yOf(pane.span, pane.top, pane.height, tick);
        if (y < pane.top + 7 || y > pane.top + pane.height - 5) continue;
        if (pane === price && (Math.abs(y - lastY) < 15 || Math.abs(y - beforeY) < 15)) continue;
        context.fillText(format(tick), this.plotWidth + 8, y);
      }
    }
    this.drawOverlayValues(context, data, colors, price, [lastY, beforeY]);
    context.font = `${size}px ${colors.font}`;
    const bottom = this.height - (data.compact ? 9 : 12);
    for (const label of this.timeMarks(data, from, to)) {
      context.font = `${label.strong ? 600 : 400} ${size}px ${colors.font}`;
      context.fillStyle = label.strong ? colors.text : colors.muted;
      const half = context.measureText(label.text).width / 2;
      const x = Math.max(half + 2, Math.min(this.plotWidth - half - 2, this.x(label.index)));
      context.textAlign = "center";
      context.fillText(label.text, x, bottom);
    }
    if (data.loadingOlder) {
      context.font = `11px ${colors.font}`;
      this.haloText(context, colors, "옛 봉을 불러오는 중", 8, this.panes[0].top + this.panes[0].height - 12, "left", colors.muted);
    }
  }

  /** 겹쳐 그린 종목은 제 세로 범위를 쓴다. 가격 눈금 아래에 그 높이의 값을 그 선의 색으로 흐리게 적는다(FE-CHART-25). */
  private drawOverlayValues(context: CanvasRenderingContext2D, data: ChartData, colors: Palette, price: Pane, taken: number[]): void {
    const shown = data.overlays.filter((overlay) => this.overlaySpans.has(overlay.code));
    if (shown.length === 0 || price.ticks.length === 0) return;
    const row = 11;
    const ys = price.ticks.map((tick) => yOf(price.span, price.top, price.height, tick));
    const gap = ys.length > 1 ? Math.abs(ys[1] - ys[0]) : price.height;
    const rows = Math.min(shown.length, Math.floor((gap - 13) / row));
    context.font = `10px ${colors.font}`;
    for (const y of ys) {
      if (y < price.top + 7) continue;
      for (let index = 0; index < rows; index += 1) {
        const at = y + 12 + index * row;
        if (at > price.top + price.height - 5 || taken.some((other) => Math.abs(at - other) < 14)) continue;
        const overlay = shown[index];
        const value = valueAt(this.overlaySpans.get(overlay.code)!, price.top, price.height, y);
        context.fillStyle = fade(overlay.kind === "line" ? resolveColor(overlay.color, "blue") : colors.muted, 0.6);
        context.fillText(number(Math.round(value)), this.plotWidth + 8, at);
      }
    }
  }

  // ---------------------------------------------------------------- 위 판: 십자선

  private drawTop(data: ChartData): void {
    const context = this.top.getContext("2d");
    if (!context) return;
    const colors = palette();
    context.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    context.clearRect(0, 0, this.width, this.height);
    context.font = `11px ${colors.font}`;
    context.textBaseline = "middle";
    if (data.cursor) this.drawStop(context, data, colors);
    this.drawSketch(context, data, colors);
    const hover = this.hover;
    if (!hover || data.bars.length === 0) return;
    const x = this.x(hover.index);
    const bottom = this.panes.at(-1)!.top + this.panes.at(-1)!.height;
    context.strokeStyle = colors.muted;
    context.lineWidth = 1;
    context.setLineDash([4, 4]);
    context.beginPath();
    if (x >= 0 && x <= this.plotWidth) {
      context.moveTo(Math.round(x) + 0.5, 0);
      context.lineTo(Math.round(x) + 0.5, bottom);
    }
    if (hover.y !== null && hover.y < bottom) {
      context.moveTo(0, Math.round(hover.y) + 0.5);
      context.lineTo(this.plotWidth, Math.round(hover.y) + 0.5);
    }
    context.stroke();
    context.setLineDash([]);
    if (this.spread) this.drawSpread(context, colors, data.compact ? 3.5 : DOT_RADIUS);
    else if (this.hoveredCluster) this.drawCluster(context, colors, this.hoveredCluster, data.compact ? 3.5 : DOT_RADIUS, true);
    for (const mark of this.quietMarks) {
      if (mark.index !== hover.index) continue;
      const half = context.measureText(mark.label).width / 2 + 4;
      this.haloText(context, colors, mark.label, Math.max(half, Math.min(this.plotWidth - half, mark.x)), mark.y, "center", colors.text);
    }
    if (hover.y !== null && hover.y < bottom) {
      const pane = this.panes.find((item) => hover.y! >= item.top && hover.y! < item.top + item.height);
      if (pane) {
        const value = valueAt(pane.span, pane.top, pane.height, hover.y);
        const text = pane.id === PRICE_PANE && !pane.format ? number(snapPrice(Math.max(1, value))) : this.formatOf(pane)(value);
        this.axisLabel(context, colors, text, hover.y, colors.inverse, null, colors.inverseText);
      }
    }
    if (hover.index >= 0 && x >= 0 && x <= this.plotWidth) this.timeBox(context, colors, this.timeText(data, hover.index), x, colors.inverse, colors.inverseText);
  }

  private timeText(data: ChartData, index: number): string {
    const t = this.indexToTime(index);
    if (data.interval === "tick") return timeLabel(t, true);
    if (isIntraday(data.interval)) return momentLabel(t);
    const day = dayOf(t);
    if (data.interval === "1y") return `${day.slice(0, 4)}년`;
    if (data.interval === "1mo") return day.slice(0, 7);
    return this.width > 360 ? day : shortDay(day);
  }

  private timeBox(context: CanvasRenderingContext2D, colors: Palette, text: string, x: number, fill: string, color: string): void {
    context.font = `500 11px ${colors.font}`;
    const width = context.measureText(text).width + 12;
    const left = Math.max(0, Math.min(this.plotWidth - width, x - width / 2));
    const height = Math.min(20, this.data?.compact ? 16 : 20);
    context.beginPath();
    context.roundRect(left, this.height - height - 1, width, height, 4);
    context.fillStyle = fill;
    context.fill();
    context.fillStyle = color;
    context.textAlign = "center";
    context.fillText(text, left + width / 2, this.height - height / 2 - 0.5);
  }

  /** 디버거가 멈춘 봉. */
  private drawStop(context: CanvasRenderingContext2D, data: ChartData, colors: Palette): void {
    const index = data.bars.lowerBound(data.cursor!.t);
    if (index >= data.bars.length) return;
    const x = this.x(index);
    if (x < 0 || x > this.plotWidth) return;
    const bottom = this.panes.at(-1)!.top + this.panes.at(-1)!.height;
    context.strokeStyle = colors.text;
    context.lineWidth = 1.2;
    context.setLineDash([5, 4]);
    context.beginPath();
    context.moveTo(Math.round(x) + 0.5, 0);
    context.lineTo(Math.round(x) + 0.5, bottom);
    context.stroke();
    context.setLineDash([]);
    this.timeBox(context, colors, this.timeText(data, index), x, colors.inverse, colors.inverseText);
  }

  /** 그리는 중인 선과 재기. */
  private drawSketch(context: CanvasRenderingContext2D, data: ChartData, colors: Palette): void {
    const drag = this.drag;
    if (drag?.kind !== "draw") return;
    const a = this.pointOf(drag.a);
    const b = this.pointOf(drag.b);
    context.save();
    context.beginPath();
    context.rect(0, 0, this.plotWidth, this.panes[0].height);
    context.clip();
    context.strokeStyle = colors.text;
    context.lineWidth = 1.5;
    if (this.tool === "trend") {
      context.beginPath();
      context.moveTo(a.x, a.y);
      context.lineTo(b.x, b.y);
      context.stroke();
    } else {
      context.fillStyle = fade(this.tool === "ruler" ? (b.y < a.y ? colors.up : colors.down) : colors.muted, 0.14);
      context.fillRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(a.x - b.x), Math.abs(a.y - b.y));
      context.strokeRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(a.x - b.x), Math.abs(a.y - b.y));
    }
    if (this.tool === "ruler") {
      const gap = drag.b.price - drag.a.price;
      const count = Math.round(this.timeToIndex(drag.b.t) - this.timeToIndex(drag.a.t));
      const change = drag.a.price ? (gap / drag.a.price) * 100 : 0;
      const sign = gap > 0 ? "+" : gap < 0 ? "−" : "";
      const text = data.format
        ? `${sign}${data.format(Math.abs(gap))}, ${Math.abs(count)}봉`
        : `${sign}${number(Math.abs(gap))}원 (${sign}${number(Math.abs(change), 2)}%), ${Math.abs(count)}봉`;
      context.font = `600 12px ${colors.font}`;
      const width = context.measureText(text).width;
      const x = Math.max(width / 2 + 8, Math.min(this.plotWidth - width / 2 - 8, (a.x + b.x) / 2));
      this.haloText(context, colors, text, x, Math.max(12, Math.min(a.y, b.y) - 12), "center", colors.text);
    }
    context.restore();
  }

  // ---------------------------------------------------------------- 마우스, 손가락, 키

  private listen(): void {
    this.top.addEventListener("pointerdown", this.onPointerDown);
    this.top.addEventListener("pointerleave", () => {
      if (!this.drag) this.setHover(null);
    });
    this.top.addEventListener("dblclick", (event) => {
      if (this.pointOfEvent(event).x > this.plotWidth) this.resetPriceScale();
    });
    this.top.addEventListener("wheel", this.onWheel, { passive: false });
    // Safari의 트랙패드 오므리기는 wheel이 아니라 gesture로 온다.
    this.top.addEventListener("gesturestart", (event) => {
      event.preventDefault();
      this.gestureWidth = this.view.barWidth;
    });
    this.top.addEventListener("gesturechange", (event) => {
      event.preventDefault();
      const gesture = event as unknown as { scale: number; clientX: number };
      const x = Math.min(this.plotWidth, gesture.clientX - this.root.getBoundingClientRect().left);
      this.setView(zoomAt(this.view, this.length, this.plotWidth, x, (this.gestureWidth * gesture.scale) / this.view.barWidth, this.data?.bounded ?? false, this.data?.maxBarWidth));
    });
    window.addEventListener("pointermove", this.onPointerMove);
    window.addEventListener("pointerup", this.onPointerUp);
    window.addEventListener("pointercancel", this.onPointerUp);
    this.root.addEventListener("keydown", this.onKey);
    this.root.addEventListener("blur", this.onBlur);
  }

  private pointOfEvent(event: { clientX: number; clientY: number }): Point {
    const box = this.root.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  private onPointerDown = (event: PointerEvent): void => {
    if (event.button !== 0 || !this.data) return;
    const point = this.pointOfEvent(event);
    this.pointers.set(event.pointerId, point);
    // 테두리는 키보드로 온 사람에게만 보인다. 누른 채로도 화살표 키는 쓸 수 있다.
    this.root.dataset.pressed = "";
    this.root.focus({ preventScroll: true });
    this.moved = false;
    this.downAt = point;
    if (this.pointers.size === 2) {
      const [a, b] = [...this.pointers.values()];
      this.drag = { kind: "pinch", distance: Math.max(20, Math.hypot(a.x - b.x, a.y - b.y)), barWidth: this.view.barWidth, x: (a.x + b.x) / 2 };
      this.moved = true;
      return;
    }
    if (point.x > this.plotWidth) {
      this.drag = { kind: "axis", y: point.y, span: { ...this.panes[0].span } };
      return;
    }
    const inPrice = point.y < this.panes[0].height;
    if (inPrice && this.startDrawing(point)) return;
    this.drag = { kind: "pan", x: point.x, y: point.y, offset: this.view.offset, span: this.manual ? { ...this.manual } : null };
    this.setCursor("grabbing");
  };

  /** 도구를 쥐고 있거나 그려 둔 것을 잡았으면 true. */
  private startDrawing(point: Point): boolean {
    const data = this.data!;
    const anchor = this.anchorAt(point);
    if (this.tool === "trend" || this.tool === "rect" || this.tool === "ruler") {
      this.drag = { kind: "draw", a: anchor, b: anchor };
      return true;
    }
    if (this.tool === "hline") {
      this.events.drawings?.([...data.drawings, { id: newDrawingId(), kind: "hline", price: anchor.price }]);
      this.events.toolDone?.();
      return true;
    }
    if (this.tool === "text") {
      this.events.askText?.(anchor, point.x, point.y);
      return true;
    }
    const hit = this.hit(point);
    if (!hit) return this.tool === "eraser";
    if (this.tool === "eraser") {
      this.events.drawings?.(data.drawings.filter((drawing) => drawing.id !== hit.drawing.id));
      return true;
    }
    this.drag = { kind: "move", id: hit.drawing.id, grip: hit.grip, from: anchor, original: hit.drawing, now: hit.drawing };
    return true;
  }

  private hit(point: Point) {
    const data = this.data;
    if (!data?.drawings.length || !this.panes.length) return null;
    const pane = this.panes[0];
    const context = this.top.getContext("2d");
    return hitDrawing(data.drawings, point, this.pointOf, (price) => yOf(pane.span, pane.top, pane.height, price), (text) => context?.measureText(text).width ?? 60);
  }

  private onPointerMove = (event: PointerEvent): void => {
    const point = this.pointOfEvent(event);
    if (this.pointers.has(event.pointerId)) this.pointers.set(event.pointerId, point);
    if (!this.drag) {
      if (event.target === this.top) this.hoverAt(point);
      return;
    }
    if (!this.pointers.has(event.pointerId)) return;
    if (Math.hypot(point.x - this.downAt.x, point.y - this.downAt.y) > CLICK_SLOP) this.moved = true;
    const drag = this.drag;
    if (drag.kind === "pinch") {
      const [a, b] = [...this.pointers.values()];
      if (!a || !b) return;
      const factor = (drag.barWidth * Math.hypot(a.x - b.x, a.y - b.y)) / drag.distance / this.view.barWidth;
      this.setView(zoomAt(this.view, this.length, this.plotWidth, drag.x, factor, this.data?.bounded ?? false, this.data?.maxBarWidth));
    } else if (drag.kind === "pan") {
      if (!this.moved) return;
      this.setView({ ...this.view, offset: drag.offset - (point.x - drag.x) / this.view.barWidth });
      if (drag.span) {
        const pane = this.panes[0];
        const shift = ((point.y - drag.y) / pane.height) * (drag.span.max - drag.span.min);
        this.manual = { min: drag.span.min + shift, max: drag.span.max + shift };
      }
      this.hoverAt(point);
    } else if (drag.kind === "axis") {
      const middle = (drag.span.min + drag.span.max) / 2;
      const half = ((drag.span.max - drag.span.min) / 2) * Math.exp((point.y - drag.y) / 180);
      this.manual = { min: middle - half, max: middle + half };
      this.requestDraw();
    } else if (drag.kind === "draw") {
      drag.b = this.anchorAt(point);
      this.requestDraw(false);
    } else if (drag.kind === "move") {
      const here = this.anchorAt(point);
      const steps = Math.round(this.timeToIndex(here.t) - this.timeToIndex(drag.from.t));
      const gap = here.price - drag.from.price;
      drag.now = moveDrawing(drag.original, drag.grip, (anchor) => ({
        t: anchor.t === 0 ? 0 : this.indexToTime(this.timeToIndex(anchor.t) + steps),
        price: this.data?.format ? anchor.price + gap : snapPrice(Math.max(1, anchor.price + gap)),
      }));
      this.requestDraw();
    }
  };

  private onPointerUp = (event: PointerEvent): void => {
    if (!this.pointers.delete(event.pointerId)) return;
    const drag = this.drag;
    if (!drag || this.pointers.size > 0) return;
    this.drag = null;
    this.setCursor();
    const point = this.pointOfEvent(event);
    if (drag.kind === "draw") {
      if (this.moved && this.tool !== "ruler") {
        const kind = this.tool as "trend" | "rect";
        this.events.drawings?.([...this.data!.drawings, { id: newDrawingId(), kind, a: drag.a, b: drag.b }]);
        this.events.toolDone?.();
      }
      this.requestDraw(false);
      return;
    }
    if (drag.kind === "move") {
      if (this.moved) this.events.drawings?.(this.data!.drawings.map((drawing) => (drawing.id === drag.id ? drag.now : drawing)));
      this.requestDraw();
      return;
    }
    if (drag.kind === "pan" && !this.moved && event.type === "pointerup") this.click(point);
    if (event.pointerType !== "mouse") this.setHover(null);
  };

  private click(point: Point): void {
    const spot = this.spread?.spots[this.spread.at];
    if (spot) {
      this.events.dotClick?.([spot.dot], spot.x, spot.y);
      return;
    }
    const cluster = this.spread?.cluster ?? this.clusterAt(point);
    if (cluster) {
      this.events.dotClick?.(cluster.items.map((item) => item.dot), cluster.x, cluster.y);
      return;
    }
    const data = this.data;
    if (!data || data.bars.length === 0) return;
    const index = Math.round(indexAt(this.view, data.bars.length, this.plotWidth, point.x));
    if (index < 0 || index >= this.lastVisible(data)) return;
    const pane = this.panes[0];
    this.events.barClick?.(data.bars.t[index], snapPrice(Math.max(1, valueAt(pane.span, pane.top, pane.height, point.y))));
  }

  private clusterAt(point: Point): Cluster<Point & { dot: TradeDot }> | null {
    let best: Cluster<Point & { dot: TradeDot }> | null = null;
    let near = 11; // 점보다 넓게 잡아야 누르기 쉽다
    for (const cluster of this.clusters) {
      const distance = Math.hypot(cluster.x - point.x, cluster.y - point.y);
      if (distance < near) {
        near = distance;
        best = cluster;
      }
    }
    return best;
  }

  /** 펼친 점들 위에 마우스가 있으면 그 묶음을 주고, 어느 점 위인지 적어 둔다. 벗어났으면 접는다. */
  private spreadAt(point: Point): Cluster<Point & { dot: TradeDot }> | null {
    const spread = this.spread;
    if (!spread) return null;
    const reach = SPREAD_STEP / 2 + 4;
    const inside = [...spread.spots, spread.cluster].some((spot) => Math.abs(spot.x - point.x) <= reach && Math.abs(spot.y - point.y) <= reach);
    if (!inside) {
      this.spread = null;
      return null;
    }
    let near = SPREAD_STEP / 2 + 1;
    spread.at = -1;
    spread.spots.forEach((spot, index) => {
      const distance = Math.hypot(spot.x - point.x, spot.y - point.y);
      if (distance < near) {
        near = distance;
        spread.at = index;
      }
    });
    return spread.cluster;
  }

  private hoverAt(point: Point): void {
    const data = this.data;
    if (!data || data.bars.length === 0) return;
    if (point.x > this.plotWidth || point.y > this.height) {
      this.setHover(null);
      this.setCursor(point.x > this.plotWidth ? "ns-resize" : undefined);
      return;
    }
    this.hoveredCluster = this.spreadAt(point) ?? this.clusterAt(point);
    if (!this.spread && this.hoveredCluster && this.hoveredCluster.items.length > 1 && this.spreadBounds) {
      const { x, y, items } = this.hoveredCluster;
      const places = spreadDots(items.length, x, y, SPREAD_STEP, this.spreadBounds);
      if (places) this.spread = { cluster: this.hoveredCluster, spots: items.map((item, at) => ({ ...item, ...places[at] })), at: -1, born: performance.now() };
      this.spreadAt(point);
    }
    const index = Math.round(indexAt(this.view, data.bars.length, this.plotWidth, point.x));
    const last = this.lastVisible(data) - 1;
    this.setHover({ index: Math.max(0, this.tool === "cursor" ? Math.min(last, index) : index), x: point.x, y: point.y });
    const drawing = this.tool === "cursor" || this.tool === "eraser" ? this.hit(point) : null;
    this.setCursor(this.hoveredCluster || drawing ? "pointer" : undefined);
  }

  private setHover(hover: { index: number; x: number | null; y: number | null } | null, tellGroup = true): void {
    const data = this.data;
    if (hover === null) this.hoveredCluster = this.spread = null;
    if (hover === null && this.hover === null) return;
    this.hover = hover;
    this.requestDraw(false);
    if (hover && data && hover.index < data.bars.length) {
      this.events.hover?.({
        index: hover.index, t: data.bars.t[hover.index], x: hover.x, y: hover.y,
        dots: this.spread?.spots[this.spread.at] ? [this.spread.spots[this.spread.at].dot] : this.hoveredCluster?.items.map((item) => item.dot) ?? [],
      });
    } else {
      this.events.hover?.(null);
    }
    if (!tellGroup) return;
    const t = hover && data && hover.index < data.bars.length ? data.bars.t[hover.index] : null;
    for (const other of this.others()) other.pointTo(t);
  }

  /** 다른 차트의 십자선을 따라간다. */
  pointTo(t: number | null): void {
    const bars = this.data?.bars;
    if (t === null || !bars?.length) {
      this.setHover(null, false);
      return;
    }
    const index = bars.lowerBound(t);
    const found = index < bars.length && bars.t[index] === t ? index : index - 1;
    this.setHover(found >= 0 ? { index: found, x: null, y: null } : null, false);
  }

  private onWheel = (event: WheelEvent): void => {
    if (!this.data || this.data.bars.length === 0) return;
    event.preventDefault();
    const point = this.pointOfEvent(event);
    const unit = event.deltaMode === 1 ? 16 : 1;
    const dx = event.deltaX * unit;
    const dy = event.deltaY * unit;
    if (!event.ctrlKey && (Math.abs(dx) > Math.abs(dy) || event.shiftKey)) {
      const distance = event.shiftKey && dx === 0 ? dy : dx;
      this.setView({ ...this.view, offset: this.view.offset + distance / this.view.barWidth });
      return;
    }
    const factor = Math.exp(-dy * (event.ctrlKey ? 0.01 : 0.0022));
    this.setView(zoomAt(this.view, this.length, this.plotWidth, Math.min(point.x, this.plotWidth), factor, this.data.bounded, this.data.maxBarWidth));
  };

  private onBlur = (): void => {
    delete this.root.dataset.pressed;
  };

  private onKey = (event: KeyboardEvent): void => {
    delete this.root.dataset.pressed;
    if (event.target !== this.root || event.metaKey || event.ctrlKey || event.altKey || !this.data) return;
    const step = event.shiftKey ? 20 : 3;
    switch (event.key) {
      case "ArrowLeft": this.setView({ ...this.view, offset: this.view.offset - step }); break;
      case "ArrowRight": this.setView({ ...this.view, offset: this.view.offset + step }); break;
      case "ArrowUp": this.zoom(1.2); break;
      case "ArrowDown": this.zoom(1 / 1.2); break;
      case "Home": this.toOldest(); break;
      case "End": this.toLatest(); break;
      case "Escape":
        if (this.drag) this.drag = null;
        else if (this.tool !== "cursor") this.events.toolDone?.();
        else return;
        this.requestDraw();
        break;
      default: return;
    }
    event.preventDefault();
    event.stopPropagation();
  };

  private setCursor(cursor?: string): void {
    this.top.style.cursor = cursor ?? (this.tool === "text" ? "text" : "crosshair");
  }

  /** 시험과 접근성 설명에 쓴다. */
  describe(): { visible: number; axisWidth: number; view: View } {
    const [from, to] = visibleRange(this.view, this.length, this.plotWidth);
    return { visible: to - from, axisWidth: this.axisWidth, view: this.view };
  }
}
