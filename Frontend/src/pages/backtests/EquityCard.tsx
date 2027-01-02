import { useMemo, useState } from "react";
import { ChartView, LatestButton, type ChartScene } from "@/chart/ChartView";
import { EMPTY_DATA, type ChartEngine } from "@/chart/engine";
import type { ChartData, TradeDot } from "@/chart/model";
import { Segmented } from "@/components/ui";
import { dayLabel, momentLabel } from "@/lib/clock";
import { percent, signedWon, toneOf, won } from "@/lib/format";
import { nameOf } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import type { BacktestResult } from "@/lib/types";
import { curveOf, dailyRows, dotsOf, equityBarWidth, equityMinutes, fillsOf, lastDays, tradeOfDot, type Curve } from "./curve";
import { DotMenu, type DotSpot } from "./DotMenu";

const withIndex = createSavedStore("backtest:index", true);

/** 자산 곡선(FE-BT-06~11). 종목 차트와 같은 엔진으로 그려 확대와 옮기기가 같다. */
export function EquityCard({ result, cash, interval, picked, onPick }: {
  result: BacktestResult; cash: number; /** 돌릴 때 고른 곡선의 간격. */ interval: string | undefined; picked: number | null; onPick: (no: number) => void;
}) {
  const minutes = equityMinutes(interval);
  const [view, setView] = useState<"graph" | "table">("graph");
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const [spot, setSpot] = useState<DotSpot | null>(null);
  const curve = useMemo(() => curveOf(result, cash), [result, cash]);
  const showIndex = useStore(withIndex) && curve.index !== null;
  const dots = useMemo(() => dotsOf(fillsOf(result.orders), result.trades, picked, true, nameOf), [result, picked]);
  const data = useMemo<ChartData>(() => ({
    ...EMPTY_DATA,
    bars: curve.bars, interval: `${minutes}m`, viewKey: "equity", kind: "line", dots, bounded: true, maxBarWidth: equityBarWidth(minutes),
    initialCount: lastDays(curve.bars.t, curve.bars.length, 5), format: (value) => percent(value), showLastPrice: true, previousClose: null,
    levels: [{ value: 0, color: "gray", pane: "", unit: "%", dashed: true }],
    lines: [
      ...(curve.index && showIndex ? [{ id: "index", name: "코스피", color: "teal", pane: "", values: curve.index, offset: 0, unit: "%", width: 1.4 }] : []),
      { id: "drawdown", name: "낙폭", color: "blue", pane: "drawdown", values: curve.drawdown, offset: 0, unit: "%", shape: "area" as const, width: 1.2 },
    ],
    panes: [{ id: "drawdown", title: "낙폭", weight: 0.28, format: (value) => percent(value, 1) }],
  }), [curve, dots, showIndex, minutes]);
  const click = (hit: TradeDot[], x: number, y: number) => (hit.length === 1 ? onPick(tradeOfDot(hit[0].id)) : setSpot({ dots: hit, x, y }));
  return (
    <section className="card equity-card" aria-label="자산 곡선">
      <div className="card-head">
        <h2>자산 곡선 <small className="muted">시작한 때와 견준 수익률</small></h2>
        <Segmented label="자산 곡선을 보는 방법" value={view} onChange={setView} options={[{ value: "graph", label: "그래프" }, { value: "table", label: "날짜별 표" }]} />
      </div>
      {view === "table" ? <DayTable result={result} cash={cash} /> : curve.bars.length === 0 ? <p className="muted">그릴 값이 없어요.</p> : (
        <>
          <ul className="curve-legend">
            <li><i className="line" /> 내 전략</li>
            {curve.index && (
              <li><button type="button" aria-pressed={showIndex} title={showIndex ? "코스피를 빼면 내 곡선이 크게 보여요" : "같은 기간의 코스피와 견줘요"} onClick={() => withIndex.set(!showIndex)}><i className="line index" /> 코스피</button></li>
            )}
            {result.trades.length > 0 && <><li><i className="buy" /> 매수</li><li><i className="sell" /> 매도</li></>}
          </ul>
          <div className="equity-chart">
            <ChartView data={data} label="자산 곡선" engine={setEngine} onDotClick={click}>
              {(scene) => (
                <>
                  <CurveTip scene={scene} curve={curve} />
                  {spot && <DotMenu spot={spot} onClose={() => setSpot(null)} onPick={(dot) => onPick(tradeOfDot(dot.id))} />}
                  <LatestButton scene={scene} engine={engine} />
                </>
              )}
            </ChartView>
          </div>
        </>
      )}
    </section>
  );
}

function CurveTip({ scene, curve }: { scene: ChartScene; curve: Curve }) {
  const hover = useStore(scene.hover);
  if (!hover || hover.x === null || hover.y === null || hover.index >= curve.bars.length) return null;
  const { index, x, dots } = hover;
  const value = curve.bars.close[index];
  return (
    <div className="curve-tip" style={x > 260 ? { left: x - 14, transform: "translateX(-100%)" } : { left: x + 14 }}>
      <span className="muted">{momentLabel(curve.bars.t[index])}</span>
      <span>내 전략 <b className={toneOf(value)}>{percent(value)}</b></span>
      <span>평가 금액 <b>{won(curve.values[index])}</b></span>
      {curve.index && !Number.isNaN(curve.index[index]) && <span>코스피 <b className={toneOf(curve.index[index])}>{percent(curve.index[index])}</b></span>}
      <span>낙폭 <b>{percent(curve.drawdown[index])}</b></span>
      {dots.length > 0 && <hr />}
      {dots.slice(0, 5).map((dot) => <span key={dot.id} className="tip-trade"><i className={dot.side} /> {dot.title}</span>)}
      {dots.length > 5 && <span className="muted">외 {dots.length - 5}건</span>}
      {dots.length > 0 && <span className="faint">누르면 {dots.length > 1 ? "골라 볼 수 있어요" : "이 거래를 골라요"}</span>}
    </div>
  );
}

function DayTable({ result, cash }: { result: BacktestResult; cash: number }) {
  const rows = useMemo(() => dailyRows(result, cash).reverse(), [result, cash]);
  const withIndex = rows.some((row) => row.index_pct !== null);
  return (
    <div className="table-scroll day-table">
      <table className="table">
        <thead><tr><th>날짜</th><th className="num">평가 금액</th><th className="num">그날 손익</th><th className="num">누적 수익률</th>{withIndex && <th className="num">코스피</th>}<th className="num">거래</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.day}>
              <td>{dayLabel(row.day)}</td>
              <td className="num">{won(row.value)}</td>
              <td className={`num ${toneOf(row.change)}`}>{signedWon(row.change)}<small className={toneOf(row.change)}>{percent(row.change_pct)}</small></td>
              <td className={`num ${toneOf(row.return_pct)}`}>{percent(row.return_pct)}</td>
              {withIndex && <td className={`num ${toneOf(row.index_pct)}`}>{percent(row.index_pct)}</td>}
              <td className="num">{row.buys + row.sells === 0 ? <span className="faint">없음</span> : <><span className="up">{row.buys}</span> · <span className="down">{row.sells}</span></>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
