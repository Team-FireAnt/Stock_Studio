import { useEffect, useMemo, useRef, useState, type ReactNode, type Ref, useImperativeHandle } from "react";
import type { ChartFeed } from "@/lib/feed";
import { theme } from "@/lib/settings";
import { createStore, useStore, type Store } from "@/lib/store";
import { ChartEngine, type EngineEvents, type PaneBox } from "./engine";
import type { ChartData, HoverInfo, Tool } from "./model";

// 캔버스 차트를 React에 끼운다. 그리는 일은 모두 ChartEngine이 한다.

export interface ChartScene {
  hover: Store<HoverInfo | null>;
  /** 판을 새로 그릴 때마다 1씩 는다. 범례의 마지막 값을 고칠 때 본다. */
  painted: Store<number>;
  layout: Store<{ panes: PaneBox[]; plotWidth: number }>;
  atLatest: Store<boolean>;
  /** 범례의 높이. 그만큼 봉의 위를 비운다. */
  legendHeight: Store<number>;
}

export interface ChartViewProps {
  data: ChartData;
  /** 화면을 읽어 주는 프로그램에 알릴 이름. */
  label: string;
  feed?: ChartFeed | null;
  group?: string | null;
  tool?: Tool;
  engine?: Ref<ChartEngine | null>;
  children?: (scene: ChartScene) => ReactNode;
  className?: string;
  onView?: EngineEvents["view"];
  onNeedOlder?: EngineEvents["needOlder"];
  onBarClick?: EngineEvents["barClick"];
  onDotClick?: EngineEvents["dotClick"];
  onDrawings?: EngineEvents["drawings"];
  onAskText?: EngineEvents["askText"];
  onToolDone?: EngineEvents["toolDone"];
  onHover?: EngineEvents["hover"];
}

export function ChartView(props: ChartViewProps) {
  const { data, label, feed, group = null, tool = "cursor", engine: engineRef, children, className } = props;
  const root = useRef<HTMLDivElement>(null);
  const latest = useRef(props);
  latest.current = props;
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const scene = useMemo<ChartScene>(() => ({
    hover: createStore<HoverInfo | null>(null),
    painted: createStore(0),
    layout: createStore<{ panes: PaneBox[]; plotWidth: number }>({ panes: [], plotWidth: 0 }),
    atLatest: createStore(true),
    legendHeight: createStore(0),
  }), []);

  useEffect(() => {
    const next = new ChartEngine(root.current!, {
      hover: (info) => {
        scene.hover.set(info);
        latest.current.onHover?.(info);
      },
      view: (range, atLatest) => {
        scene.atLatest.set(atLatest);
        latest.current.onView?.(range, atLatest);
      },
      layout: (panes, plotWidth) => scene.layout.set({ panes, plotWidth }),
      painted: () => scene.painted.set((count) => count + 1),
      needOlder: () => latest.current.onNeedOlder?.(),
      barClick: (t, price) => latest.current.onBarClick?.(t, price),
      dotClick: (dots, x, y) => latest.current.onDotClick?.(dots, x, y),
      drawings: (drawings) => latest.current.onDrawings?.(drawings),
      askText: (anchor, x, y) => latest.current.onAskText?.(anchor, x, y),
      toolDone: () => latest.current.onToolDone?.(),
    });
    setEngine(next);
    return () => {
      next.destroy();
      setEngine(null);
    };
  }, [scene]);

  useImperativeHandle(engineRef, () => engine as ChartEngine, [engine]);
  useEffect(() => engine?.update(data), [engine, data]);
  useEffect(() => engine?.setTool(tool), [engine, tool]);
  const legendHeight = useStore(scene.legendHeight);
  useEffect(() => engine?.reserveTop(legendHeight), [engine, legendHeight]);
  useEffect(() => engine?.joinGroup(group), [engine, group]);
  // 틱마다 React를 다시 그리지 않고 차트에만 알린다.
  useEffect(() => (engine && feed ? feed.subscribe((change) => change === "last" && engine.touch()) : undefined), [engine, feed]);
  useEffect(() => (engine ? theme.subscribe(() => requestAnimationFrame(() => engine.requestDraw())) : undefined), [engine]);
  useEffect(() => {
    if (!engine || typeof document.fonts === "undefined") return;
    let alive = true;
    void document.fonts.ready.then(() => alive && engine.requestDraw());
    return () => {
      alive = false;
    };
  }, [engine]);

  return (
    <div className={`chart-view ${className ?? ""}`}>
      <div ref={root} className="chart-canvas" role="application" tabIndex={0} aria-label={`${label}. 화살표로 옮기고 위아래 화살표로 확대해요. Home과 End로 처음과 끝에 가요.`} />
      {children?.(scene)}
    </div>
  );
}

export function LatestButton({ scene, engine }: { scene: ChartScene; engine: ChartEngine | null }) {
  const atLatest = useStore(scene.atLatest);
  if (atLatest || !engine) return null;
  return <button type="button" className="chart-latest" onClick={() => engine.toLatest()}>최신 봉으로</button>;
}
