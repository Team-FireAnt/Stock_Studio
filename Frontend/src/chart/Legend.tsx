import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "@/components/Icon";
import { classes } from "@/components/ui";
import { number, percent, toneOf, withUnit } from "@/lib/format";
import { barLabel } from "@/lib/intervals";
import { useStore } from "@/lib/store";
import type { ConditionValue } from "@/lib/types";
import type { ChartScene } from "./ChartView";
import { resolveColor } from "./colors";
import { VOLUME_PANE, type ChartData, type LineSeries } from "./model";

export interface LegendSignal { name: string; conditions: ConditionValue[]; problem: string | null }

/** 마우스가 가리키는 봉의 값(FE-CHART-20). 가리키지 않으면 마지막 봉의 값이다. */
export function Legend({ scene, data, name, signals = [], notes = [], narrow, onRemoveOverlay }: {
  scene: ChartScene; data: ChartData; name: string | null; signals?: LegendSignal[]; narrow?: boolean; onRemoveOverlay?: (code: string) => void;
  /** 켜 둔 지표를 그리지 않은 까닭. */
  notes?: string[];
}) {
  const hover = useStore(scene.hover);
  useStore(scene.painted);
  const layout = useStore(scene.layout);
  const [open, setOpen] = useState(false);
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const { bars } = data;
  const last = data.cursor ? bars.lowerBound(data.cursor.t + 1) - 1 : bars.length - 1; // 디버거는 멈춘 봉까지만 안다(FE-DBG-06)
  const hidden = data.cursor?.after === "hide" && hover !== null && hover.index > last;
  const pointing = hover !== null && hover.index < bars.length && !hidden;
  const index = pointing ? hover.index : last;
  useReservedTop(scene, box, pointing);
  if (index < 0) return null;
  const format = data.format ?? ((value: number) => number(value, value % 1 === 0 ? 0 : 2));
  // 가리킨 봉은 앞 봉에, 멈춘 봉은 전일 종가에 견준다.
  const base = !pointing && data.cursor ? bars.prevClose[index] : index > 0 ? bars.close[index - 1] : bars.open[index];
  const change = base ? ((bars.close[index] - base) / base) * 100 : null;
  const priceLines = data.lines.filter((line) => line.pane === "");
  const folded = narrow && priceLines.length + data.overlays.length > 1 && !open;

  // 이름이 차트 밖에 있으면 값만 늘 보인다. 좁은 칸에서는 가리킬 때만 지표 옆에 보인다.
  const headed = name !== null || !narrow;
  const full = data.interval !== "tick" && (pointing || (data.kind === "candle" && name === null && !narrow));
  const values = (
    <>
      {full && <><Value label="시" text={format(bars.open[index])} /><Value label="고" text={format(bars.high[index])} /><Value label="저" text={format(bars.low[index])} /></>}
      <Value label={data.interval === "tick" ? "체결" : "종"} text={format(bars.close[index])} />
      {(pointing || full || data.cursor) && change !== null && data.interval !== "tick" && <span className={toneOf(change)}>{percent(change)}</span>}
      {pointing && !data.showVolume && bars.volume[index] > 0 && <Value label="거래량" text={number(bars.volume[index])} />}
    </>
  );

  return (
    <>
      <div ref={setBox} className="legend" style={{ maxWidth: Math.max(80, layout.plotWidth - 12) }}>
        {headed && <div className="legend-line">{name !== null && <><strong>{name}</strong><span className="muted">{barLabel(data.interval)}</span></>}{values}</div>}
        {(priceLines.length > 0 || data.overlays.length > 0 || data.compare || notes.length > 0 || (!headed && pointing)) && (
          <div className="legend-line">
            {folded ? (
              <button type="button" className="legend-fold" onClick={() => setOpen(true)}>
                지표 {priceLines.length + data.overlays.length}개 <Icon name="down" size={14} />
              </button>
            ) : (
              <>
                {priceLines.map((line) => <LineValue key={line.id} line={line} index={index} />)}
                {data.overlays.map((overlay) => (
                  <span key={overlay.code} className="legend-item">
                    <i style={{ background: overlay.kind === "line" ? resolveColor(overlay.color) : "var(--muted)" }} />
                    {overlay.name}
                    <b>{overlayValue(data, overlay.bars, index)}</b>
                    {onRemoveOverlay && <button type="button" aria-label={`${overlay.name} 빼기`} onClick={() => onRemoveOverlay(overlay.code)}><Icon name="close" size={12} /></button>}
                  </span>
                ))}
                {data.compare && <CompareValue data={data} index={index} />}
                {notes.map((note) => <span key={note} className="legend-item">{note}</span>)}
                {narrow && open && <button type="button" className="legend-fold" aria-label="지표 접기" onClick={() => setOpen(false)}><Icon name="up" size={14} /></button>}
              </>
            )}
            {!headed && pointing && values}
          </div>
        )}
        {signals.map((signal) => <Signal key={signal.name} signal={signal} />)}
      </div>
      {layout.panes.slice(1).map((pane) => (
        <div key={pane.id} className="legend pane-legend" style={{ top: pane.top + 5 }}>
          <div className="legend-line">
            {pane.id === VOLUME_PANE && <span className="legend-item">거래량 <b>{number(bars.volume[index])}</b></span>}
            {data.lines.filter((line) => line.pane === pane.id).map((line) => <LineValue key={line.id} line={line} index={index} />)}
          </div>
        </div>
      ))}
    </>
  );
}

/** 가리키지 않을 때의 높이만큼 봉의 위를 비우게 한다. 가리킬 때마다 봉이 움직이면 읽기 어렵다. */
function useReservedTop(scene: ChartScene, box: HTMLDivElement | null, pointing: boolean): void {
  const still = useRef(true);
  still.current = !pointing;
  useEffect(() => {
    if (!box) return;
    const observer = new ResizeObserver(() => still.current && scene.legendHeight.set(box.offsetHeight));
    observer.observe(box);
    return () => {
      observer.disconnect();
      scene.legendHeight.set(0);
    };
  }, [scene, box]);
}

function Value({ label, text }: { label: string; text: string }) {
  return <span className="legend-item">{label} <b>{text}</b></span>;
}

function LineValue({ line, index }: { line: LineSeries; index: number }) {
  const value = line.values[index - line.offset];
  const text = value === undefined || Number.isNaN(value) ? "" : line.unit === "원" ? number(value, Math.abs(value) < 100 ? 1 : 0) : line.unit === "주" ? number(value) : withUnit(value, line.unit);
  return (
    <span className="legend-item">
      <i style={{ background: resolveColor(line.color) }} />
      {line.name}
      {text && <b>{text}</b>}
    </span>
  );
}

function overlayValue(data: ChartData, bars: ChartData["bars"], index: number): string {
  const at = bars.lowerBound(data.bars.t[index] + 1) - 1;
  return at >= 0 ? number(bars.close[at]) : "";
}

function CompareValue({ data, index }: { data: ChartData; index: number }) {
  const compare = data.compare!;
  const text = useMemo(() => {
    const at = compare.bars.lowerBound(data.bars.t[index] + 1) - 1;
    if (at < 0) return "";
    return `${compare.bars.close[at].toLocaleString("ko-KR", { maximumFractionDigits: 2 })}`;
  }, [compare, data.bars, index]);
  return (
    <span className="legend-item">
      <i style={{ background: resolveColor(compare.color) }} />
      {compare.name}
      <b>{text}</b>
    </span>
  );
}

const LAMPS = 6;

/** 켜 둔 차트 전략의 조건이 지금 맞았는지(FE-RUN-08). 조건마다 등이 하나다. 하나만 맞은 것을 다 맞은 것처럼 보이지 않는다. */
function Signal({ signal }: { signal: LegendSignal }) {
  const { name, conditions, problem } = signal;
  const title = problem ?? conditions.map((condition) => `${condition.passed ? "맞음" : condition.passed === false ? "아님" : "값 없음"}  ${condition.text}`).join("\n");
  return (
    <div className="legend-line" title={title}>
      <span className="legend-item">
        {problem || conditions.length === 0 ? <span className={classes("lamp", problem && "off")} />
          : conditions.slice(0, LAMPS).map((condition, index) => <span key={index} className={classes("lamp", condition.passed === true && "on")} />)}
        {name}
        {problem ? <b className="up">계산하지 못했어요</b> : conditions.length > 0 && <b>{signalText(conditions)}</b>}
      </span>
    </div>
  );
}

export function signalText(conditions: ConditionValue[]): string {
  const passed = conditions.filter((condition) => condition.passed === true).length;
  if (conditions.every((condition) => condition.passed === null)) return "값 없음";
  if (conditions.length === 1) return passed ? "조건이 맞았어요" : "조건이 맞지 않아요";
  if (passed === 0) return "맞은 조건이 없어요";
  return passed === conditions.length ? `조건 ${passed}개가 모두 맞았어요` : `조건 ${conditions.length}개 가운데 ${passed}개만 맞았어요`;
}
