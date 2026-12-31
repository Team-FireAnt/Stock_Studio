import { useEffect, useMemo, useRef } from "react";
import { classes, InfoTip, Problem, Skeleton } from "@/components/ui";
import { timeLabel } from "@/lib/clock";
import { number, plainPercent, short, tickSize } from "@/lib/format";
import { useLiveStock } from "@/lib/stocks";
import { TimeLines } from "@/chart/TimeLines";
import { groupPrices } from "./tally";
import { useTally } from "./useTape";

const MOST_ROWS = 60;

/** 가격대별 거래량(FE-STOCK-06). 빨강은 산 체결, 파랑은 판 체결이다. */
export function PriceVolumePanel({ code }: { code: string }) {
  const { tally, error, reload } = useTally(code);
  const price = useLiveStock(code)?.price ?? null;
  const rows = tally ? groupPrices(tally.prices.values(), tickSize, MOST_ROWS) : [];
  const most = Math.max(1, ...rows.map((row) => row.buy + row.sell + row.unknown));
  const now = price === null ? null : rows.find((row) => row.price <= price)?.price ?? null;
  const box = useRef<HTMLDivElement>(null);
  const ready = rows.length > 0;
  useEffect(() => {
    // 처음 열 때 현재가가 가운데 오게 한다.
    const element = box.current?.querySelector<HTMLElement>(".current");
    if (ready && element && box.current) box.current.scrollTop = element.offsetTop - box.current.clientHeight / 2;
  }, [ready, code]);
  return (
    <div className="stat-panel">
      <div className="panel-head"><h2>가격대별 거래량</h2><InfoTip>오늘 어느 가격에서 많이 거래됐는지예요. 빨강은 나와 있는 매도 호가를 사 간 체결, 파랑은 나와 있는 매수 호가에 판 체결이에요.</InfoTip></div>
      {!tally ? (error ? <Problem error={error} onRetry={reload} /> : <Skeleton rows={6} />) : !ready ? <div className="empty"><strong>오늘은 아직 체결이 없어요</strong></div> : (
        <div ref={box} className="price-volume">
          {rows.map((row) => (
            <div key={row.price} className={classes("price-volume-row", row.price === now && "current")} title={`산 체결 ${number(row.buy)}주, 판 체결 ${number(row.sell)}주`}>
              <span>{number(row.price)}</span>
              <span className="price-volume-bar">
                <i className="up" style={{ width: `${(row.buy / most) * 100}%` }} /><i className="down" style={{ width: `${(row.sell / most) * 100}%` }} /><i style={{ width: `${(row.unknown / most) * 100}%` }} />
              </span>
              <span className="muted">{short(row.buy + row.sell + row.unknown)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** 체결강도(FE-STOCK-06). 산 체결의 수량을 판 체결의 수량으로 나눈 값이다. */
export function StrengthPanel({ code }: { code: string }) {
  const { tally, error, reload } = useTally(code);
  const line = tally?.strengthLine() ?? [];
  const strength = tally?.strength ?? null;
  const count = line.length;
  const last = line.at(-1)?.[1];
  const series = useMemo(() => [{ name: "체결강도", color: "purple", points: line }], [count, last]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="stat-panel">
      <div className="panel-head"><h2>체결강도</h2><InfoTip>오늘 산 체결의 수량을 판 체결의 수량으로 나눈 값이에요. 100%보다 크면 산 체결이 더 많았다는 뜻이에요. 앞으로 오른다는 뜻은 아니에요.</InfoTip></div>
      {!tally ? (error ? <Problem error={error} onRetry={reload} /> : <Skeleton rows={4} />) : (
        <>
          <div className="strength-now">
            <strong className={strength === null ? "" : strength > 100 ? "up" : strength < 100 ? "down" : ""}>{plainPercent(strength, 2)}</strong>
            <span className="muted">산 체결 <b className="up">{short(tally.buy)}</b> · 판 체결 <b className="down">{short(tally.sell)}</b></span>
          </div>
          {count > 1 ? <TimeLines series={series} label="오늘의 체결강도" base={100} format={(value) => plainPercent(value, 0)} timeText={(t) => timeLabel(t)} /> : <div className="empty"><strong>아직 그릴 만큼 체결이 없어요</strong></div>}
        </>
      )}
    </div>
  );
}
