import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { classes, Problem } from "@/components/ui";
import type { Bars } from "@/lib/bars";
import { feedOf, isIndexCode, type ChartFeed } from "@/lib/feed";
import { barLabel, isIntraday } from "@/lib/intervals";
import { nameOf, useStock } from "@/lib/stocks";
import { createStore, useStore } from "@/lib/store";
import type { ChartInterval, StrategyOrder } from "@/lib/types";
import { composeIndicators, type Indicator } from "@/vm/indicators";
import type { RunOutput } from "@/vm/run";
import { ChartView, LatestButton, type ChartScene } from "./ChartView";
import { DrawingHistory, newDrawingId, TEXT_LIMIT } from "./drawings";
import { EMPTY_DATA, type ChartEngine } from "./engine";
import { Legend, type LegendSignal } from "./Legend";
import type { Anchor, ChartData, Drawing, LevelLine, LineSeries, PaneSpec, ShapeMark, Tool, TradeDot } from "./model";
import { CHART_STRATEGY_LIMIT, chartSettings, readDrawings, readOverlays, saveDrawings, saveOverlays, type ChartSettings, type OverlaySetting } from "./settings";
import { useCompanions } from "./useCompanions";
import { useFeed, useRun } from "./useRun";

// 종목의 차트. 봉, 지표, 겹쳐 그리는 종목, 지수, 전략이 그리라고 한 것, 사용자가 그린 선을 한데 모은다.

export interface StrategyLayer {
  name: string;
  source: string;
  /** 켜 둔 매매 전략의 기록. 받지 못했으면 null(FE-RUN-05). */
  orders?: StrategyOrder[] | null;
  /** 고치는 중인 코드의 미리 보기. 범례에 신호등을 두지 않는다. */
  preview?: boolean;
}

const NO_LAYERS: StrategyLayer[] = [];
const LAYER_SLOTS = Array.from({ length: CHART_STRATEGY_LIMIT }, (_, index) => index);

export interface MarketChartProps {
  code: string;
  interval: ChartInterval;
  settings?: ChartSettings;
  indicators?: Indicator[];
  /** 정해진 기간만 볼 때. 없으면 실시간 봉이다. */
  feed?: ChartFeed;
  leaderFeed?: (code: string) => ChartFeed | null;
  strategy?: StrategyLayer | null;
  /** 켜 둔 차트 전략들. `strategy`를 주면 그것만 그린다. */
  layers?: StrategyLayer[];
  dots?: TradeDot[];
  levels?: LevelLine[];
  overlays?: OverlaySetting[];
  cursor?: ChartData["cursor"];
  group?: string | null;
  bounded?: boolean;
  compact?: boolean;
  /** 종목의 이름을 차트 밖에 적었으면 범례에는 적지 않는다. */
  untitled?: boolean;
  drawable?: boolean;
  initialCount?: number;
  toolbar?: ReactNode;
  className?: string;
  engineRef?: (engine: ChartEngine | null) => void;
  onBarClick?: (t: number, price: number) => void;
  onDotClick?: (dots: TradeDot[], x: number, y: number) => void;
  onRun?: (output: RunOutput | null, problem: string | null) => void;
  /** 범례 옆에 더 그릴 것. 마우스가 있는 곳을 알아야 하면 함수로 준다. */
  legendExtra?: ReactNode | ((scene: ChartScene) => ReactNode);
}

const NO_DOTS: TradeDot[] = [];
const NO_LEVELS: LevelLine[] = [];

export function MarketChart(props: MarketChartProps) {
  const { code, interval, strategy = null, dots = NO_DOTS, levels = NO_LEVELS, cursor = null, group = null, bounded = false, compact = false, drawable = false } = props;
  const saved = useStore(chartSettings);
  const settings = props.settings ?? saved;
  const indicators = props.indicators ?? settings.indicators;
  const stock = useStock(isIndexCode(code) ? null : code);
  const name = isIndexCode(code) ? nameOf(code) : stock?.name ?? nameOf(code);
  const feed = useMemo(() => props.feed ?? feedOf(code, interval), [props.feed, code, interval]);
  const version = useFeed(feed);
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const intraday = isIntraday(interval);

  // ---------------------------------------------------------------- 지표와 전략
  const program = useMemo(() => composeIndicators(isIndexCode(code) ? indicators.filter((item) => item.kind !== "volume" && item.kind !== "vwap") : indicators, intraday), [indicators, intraday, code]);
  const study = useRun(program.source, feed);
  const shown = useMemo(() => (strategy ? [strategy] : props.layers ?? NO_LAYERS), [strategy, props.layers]);
  // 훅의 수가 바뀌지 않게 자리 수만큼 늘 둔다. 빈 자리는 아무것도 돌리지 않는다.
  const runs = LAYER_SLOTS.map((index) => useRun(shown[index]?.source ?? null, feed, { orders: shown[index]?.orders, leaderFeed: props.leaderFeed }));
  const outputs = runs.map((run) => run.output);
  const problems = runs.map((run) => run.problem);
  const { onRun } = props;
  useEffect(() => onRun?.(outputs[0], problems[0]), [onRun, outputs[0], problems[0]]);

  // ---------------------------------------------------------------- 겹쳐 그리기
  const [ownOverlays, setOwnOverlays] = useOverlays(code);
  const overlays = (props.overlays ?? ownOverlays).filter((item) => item.code !== code);
  const compare = interval === "tick" || isIndexCode(code) ? null : settings.compare;
  const companions = useCompanions([...overlays.map((item) => item.code), ...(compare ? [compare] : [])], feed, interval, true, version);

  // ---------------------------------------------------------------- 그린 것
  const [tool, setTool] = useState<Tool>("cursor");
  const drawings = useDrawings(code, drawable);
  const [text, setText] = useState<{ anchor: Anchor; x: number; y: number } | null>(null);

  const showVolume = indicators.some((item) => item.kind === "volume" && item.on) && !isIndexCode(code);
  const { bars } = feed;
  const data = useMemo<ChartData>(() => {
    const lines: LineSeries[] = [];
    const panes: PaneSpec[] = [...program.panes]; // 거래량 칸은 엔진이 showVolume을 보고 둔다
    if (study.output && study.output.plots.length === program.lines.length) {
      const offset = study.output.start - bars.base;
      program.lines.forEach((line, index) => {
        lines.push({ id: `${line.indicator}:${index}`, name: line.name, color: line.color, pane: line.pane, values: study.output!.plots[index].values, offset, unit: line.unit, shape: line.shape });
      });
    }
    const allLevels: LevelLine[] = [...levels, ...program.levels.map((level) => ({ ...level, color: "gray", unit: "", dashed: true }))];
    const marks: ShapeMark[] = [];
    shown.forEach((_, slot) => {
      const output = outputs[slot];
      if (!output) return;
      const offset = output.start - bars.base;
      const own = slot === 0 ? "code" : `code${slot}`;
      for (const plot of output.plots) {
        const pane = plot.panel ? `code:${plot.panel}` : "";
        if (pane && !panes.some((item) => item.id === pane)) panes.push({ id: pane, title: plot.panel, weight: 0.26 });
        lines.push({ id: `${own}:${plot.panel}:${plot.name}`, name: plot.name, color: plot.color, pane, values: plot.values, offset, unit: plot.unit, width: 2 });
      }
      for (const level of output.hlines) {
        const pane = level.panel ? `code:${level.panel}` : "";
        if (pane && !panes.some((item) => item.id === pane)) panes.push({ id: pane, title: level.panel, weight: 0.26 });
        allLevels.push({ value: level.value, color: level.color, pane, unit: level.unit, dashed: true, label: true });
      }
      marks.push(...output.markers);
    });
    return {
      ...EMPTY_DATA,
      bars, interval, viewKey: `${code}|${interval}|${props.feed ? "range" : "live"}`,
      kind: interval === "tick" ? "line" : settings.kind, showVolume, lines, levels: allLevels, marks, dots,
      overlays: overlays.map((item, index) => ({ code: item.code, name: nameOf(item.code), kind: "line", color: item.color, bars: companions[index].bars })),
      compare: compare ? { code: compare, name: nameOf(compare), color: "gray", bars: companions[overlays.length].bars } : null,
      drawings: drawings.now,
      previousClose: !intraday ? null : cursor ? closeBefore(bars, cursor.t) : props.feed ? null : stock?.prev_close ?? null,
      showLastPrice: true, showExtremes: !compact && !cursor, cursor, bounded, initialCount: props.initialCount, panes,
      loadingOlder: feed.loadingOlder, compact,
    };
    // version은 봉이 붙거나 바뀐 것을 알린다. bars 객체는 그대로다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, bars, study.output, shown, ...outputs, program, settings, overlays.map((item) => item.code + item.kind + item.color).join(), compare, companions, drawings.now, dots, levels, cursor, bounded, compact, showVolume, stock?.prev_close, name, feed.loadingOlder]);

  const { show: showStudy } = study;
  const showLayers = runs.map((run) => run.show);
  const onView = useCallback((range: { from: number; to: number }) => {
    showStudy(range.from, range.to);
    for (const show of showLayers) show(range.from, range.to);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showStudy, ...showLayers]);
  const { engineRef } = props;
  const receiveEngine = useCallback((next: ChartEngine | null) => {
    setEngine(next);
    engineRef?.(next);
  }, [engineRef]);

  useEffect(() => {
    if (!drawable || tool === "cursor") return;
    const key = (event: KeyboardEvent) => event.key === "Escape" && setTool("cursor");
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [drawable, tool]);

  const signals = useMemo<LegendSignal[]>(
    () => shown.flatMap((item, slot) => (item.preview ? [] : [{ name: item.name, conditions: outputs[slot]?.conditions ?? [], problem: problems[slot] }])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [shown, ...outputs, ...problems],
  );
  const empty = feed.status === "ready" && bars.length === 0;

  return (
    <div className={classes("market-chart", compact && "compact", props.className)}>
      {props.toolbar}
      <div className="market-chart-body">
        {drawable && (
          <ToolRail
            tool={tool} onTool={setTool} canUndo={drawings.canUndo} hasDrawings={drawings.now.length > 0}
            onUndo={drawings.undo} onClear={() => drawings.change([])}
          />
        )}
        <ChartView
          data={data} label={`${name} ${barLabel(interval)} 차트`} feed={feed} group={group} tool={tool} engine={receiveEngine}
          onView={onView} onNeedOlder={() => void feed.loadOlder()} onBarClick={props.onBarClick} onDotClick={props.onDotClick}
          onDrawings={drawings.change} onToolDone={() => setTool("cursor")} onAskText={(anchor, x, y) => setText({ anchor, x, y })}
        >
          {(scene) => (
            <>
              {bars.length > 0 && (settings.legend || strategy) && (
                <Legend scene={scene} data={data} name={props.untitled ? null : name} signals={signals} notes={program.skipped} narrow={compact} onRemoveOverlay={props.overlays ? undefined : (removed) => setOwnOverlays((now) => now.filter((item) => item.code !== removed))} />
              )}
              {typeof props.legendExtra === "function" ? props.legendExtra(scene) : props.legendExtra}
              {feed.loadingOlder && <span className="chart-loading"><span className="spinner" /> 옛 봉을 불러오는 중</span>}
              {feed.status === "loading" && bars.length === 0 && <div className="chart-cover"><span className="spinner" /><span className="visually-hidden">차트를 불러오는 중</span></div>}
              {feed.status === "error" && bars.length === 0 && <div className="chart-cover"><Problem error={feed.error} onRetry={() => void feed.reload()} title="차트를 읽지 못했어요" /></div>}
              {empty && <div className="chart-cover"><div className="empty"><strong>아직 봉이 없어요</strong><span>{interval === "tick" ? "오늘 체결이 나오면 여기에 그려요." : "이 봉 길이로 저장된 시세가 없어요."}</span></div></div>}
              {!cursor && <LatestButton scene={scene} engine={engine} />}
              {text && (
                <input
                  className="chart-text" autoFocus maxLength={TEXT_LIMIT} style={{ left: text.x, top: text.y - 14 }} placeholder="글자 (60자까지)" aria-label="차트에 적을 글자"
                  onKeyDown={(event) => {
                    event.stopPropagation();
                    if (event.key === "Escape") setText(null);
                    if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
                    const value = event.currentTarget.value.trim();
                    if (value) drawings.change([...drawings.now, { id: newDrawingId(), kind: "text", a: text.anchor, text: value }]);
                    setText(null);
                    setTool("cursor");
                  }}
                  onBlur={() => setText(null)}
                />
              )}
            </>
          )}
        </ChartView>
      </div>
    </div>
  );
}

/** 멈춘 봉이 있는 날의 전일 종가. */
function closeBefore(bars: Bars, t: number): number | null {
  const value = bars.prevClose[bars.lowerBound(t + 1) - 1];
  return value > 0 ? value : null;
}

const TOOLS: { id: Tool; label: string; icon: "crosshair" | "trend" | "hline" | "rect" | "text" | "ruler" | "eraser" }[] = [
  { id: "cursor", label: "십자선", icon: "crosshair" },
  { id: "trend", label: "추세선", icon: "trend" },
  { id: "hline", label: "가로선", icon: "hline" },
  { id: "rect", label: "네모", icon: "rect" },
  { id: "text", label: "글자", icon: "text" },
  { id: "ruler", label: "재기", icon: "ruler" },
  { id: "eraser", label: "지우개", icon: "eraser" },
];

function ToolRail({ tool, onTool, onUndo, onClear, canUndo, hasDrawings }: {
  tool: Tool; onTool: (tool: Tool) => void; onUndo: () => void; onClear: () => void; canUndo: boolean; hasDrawings: boolean;
}) {
  return (
    <div className="tool-rail" role="toolbar" aria-label="그리기 도구" aria-orientation="vertical">
      {TOOLS.map((item) => (
        <button key={item.id} type="button" aria-pressed={tool === item.id} aria-label={item.label} title={item.label} onClick={() => onTool(item.id)}><Icon name={item.icon} size={18} /></button>
      ))}
      <button type="button" aria-label="되돌리기" title="되돌리기" disabled={!canUndo} onClick={onUndo}><Icon name="undo" size={18} /></button>
      {hasDrawings && <button type="button" aria-label="그린 것 모두 지우기" title="그린 것 모두 지우기" onClick={onClear}><Icon name="trash" size={18} /></button>}
    </div>
  );
}

// 같은 종목을 여러 칸에서 볼 때 그린 것이 함께 바뀌게 종목마다 하나만 둔다.
const histories = new Map<string, { history: DrawingHistory; version: ReturnType<typeof createStore<number>> }>();

function historyOf(code: string) {
  let entry = histories.get(code);
  if (!entry) {
    entry = { history: new DrawingHistory(readDrawings(code)), version: createStore(0) };
    histories.set(code, entry);
  }
  return entry;
}

function useDrawings(code: string, active: boolean) {
  const { history, version } = historyOf(code);
  useStore(version);
  const settle = useCallback(() => {
    saveDrawings(code, historyOf(code).history.now);
    historyOf(code).version.set((count) => count + 1);
  }, [code]);
  return {
    now: active || history.now.length ? history.now : NO_DRAWINGS,
    canUndo: history.canUndo,
    change: useCallback((next: Drawing[]) => {
      historyOf(code).history.push(next);
      settle();
    }, [code, settle]),
    undo: useCallback(() => {
      if (historyOf(code).history.undo()) settle();
    }, [code, settle]),
  };
}
const NO_DRAWINGS: Drawing[] = [];

const overlayStores = new Map<string, ReturnType<typeof createStore<OverlaySetting[]>>>();

/** 종목마다 따로 두는, 겹쳐 그리는 종목의 목록(FE-CHART-25). */
export function useOverlays(code: string): [OverlaySetting[], (next: (now: OverlaySetting[]) => OverlaySetting[]) => void] {
  let store = overlayStores.get(code);
  if (!store) {
    store = createStore(readOverlays(code));
    overlayStores.set(code, store);
  }
  const current = store;
  const value = useStore(current);
  const latest = useRef(current);
  latest.current = current;
  return [value, useCallback((next) => {
    latest.current.set(next);
    saveOverlays(code, latest.current.get());
  }, [code])];
}
