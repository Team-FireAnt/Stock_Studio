import { memo, useMemo, useState } from "react";
import { useFeed } from "@/chart/useRun";
import { classes, Problem, Segmented, Skeleton } from "@/components/ui";
import { shortDay, dayOf, timeLabel } from "@/lib/clock";
import { feedOf } from "@/lib/feed";
import { number, percent, short, toneOf } from "@/lib/format";
import { useStock } from "@/lib/stocks";
import type { TickRow } from "@/lib/types";
import { useTape } from "./useTape";

type View = "ticks" | "minute" | "day";
const STEP = 100;

/** 체결 목록과 1분마다·일별 시세(FE-STOCK-05). */
export function TapePanel({ code }: { code: string }) {
  const [view, setView] = useState<View>("ticks");
  return (
    <div className="tape-panel">
      <div className="panel-tools"><Segmented wide label="무엇을 볼지" value={view} onChange={setView} options={[{ value: "ticks", label: "체결" }, { value: "minute", label: "1분마다" }, { value: "day", label: "일별" }]} /></div>
      {view === "ticks" ? <Ticks code={code} /> : <Bars key={view} code={code} interval={view === "minute" ? "1m" : "1d"} />}
    </div>
  );
}

const nearEnd = (element: HTMLElement) => element.scrollHeight - element.scrollTop - element.clientHeight < 240;

function Ticks({ code }: { code: string }) {
  const { tape, version } = useTape(code);
  const base = useStock(code)?.prev_close ?? null;
  const [count, setCount] = useState(STEP);
  const rows = useMemo(() => tape.rows.slice(-count).reverse(), [tape, version, count]); // eslint-disable-line react-hooks/exhaustive-deps
  const more = () => {
    if (count < tape.rows.length) setCount((now) => now + STEP);
    else if (tape.more) void tape.loadOlder(300).then(() => setCount((now) => now + STEP)).catch(() => {});
  };
  if (!tape.ready) return <div className="card-pad"><Skeleton rows={6} height={16} /></div>;
  if (rows.length === 0) return <div className="empty"><strong>오늘은 아직 체결이 없어요</strong></div>;
  return (
    <div className="tape-scroll" onScroll={(event) => nearEnd(event.currentTarget) && more()}>
      <table className="tape-table">
        <thead><tr><th>시각</th><th>가격</th><th>등락률</th><th>수량</th></tr></thead>
        <tbody>{rows.map((row) => <Tick key={row[4]} row={row} base={base} />)}</tbody>
      </table>
    </div>
  );
}

const Tick = memo(function Tick({ row, base }: { row: TickRow; base: number | null }) {
  const [, t, price, volume, , side] = row;
  const change = base ? ((price - base) / base) * 100 : null;
  return (
    <tr>
      <td className="muted">{timeLabel(t, true)}</td>
      <td className={toneOf(change)}>{number(price)}</td>
      <td className={toneOf(change)}>{percent(change)}</td>
      <td className={side === "buy" ? "up" : side === "sell" ? "down" : "muted"}>{number(volume)} <small>{side === "buy" ? "매수" : side === "sell" ? "매도" : "모름"}</small></td>
    </tr>
  );
});

function Bars({ code, interval }: { code: string; interval: "1m" | "1d" }) {
  const feed = useMemo(() => feedOf(code, interval), [code, interval]);
  const version = useFeed(feed);
  const base = useStock(code)?.prev_close ?? null;
  const [count, setCount] = useState(STEP);
  const { bars } = feed;
  const daily = interval === "1d";
  const rows = useMemo(() => {
    const last = bars.length - 1;
    return Array.from({ length: Math.min(count, bars.length) }, (_, order) => {
      const at = last - order;
      const before = daily ? (at > 0 ? bars.close[at - 1] : null) : base;
      return { t: bars.t[at], close: bars.close[at], volume: bars.volume[at], change: before ? ((bars.close[at] - before) / before) * 100 : null };
    });
  }, [bars, version, count, daily, base]); // eslint-disable-line react-hooks/exhaustive-deps
  if (bars.length === 0) return feed.status === "error" ? <Problem error={feed.error} onRetry={() => void feed.reload()} /> : feed.status === "loading" ? <div className="card-pad"><Skeleton rows={6} height={16} /></div> : <div className="empty"><strong>저장된 시세가 없어요</strong></div>;
  // 앞날의 1분봉은 견줄 값이 다르므로 등락률을 적지 않는다.
  const today = dayOf(rows[0].t);
  return (
    <div
      className="tape-scroll"
      onScroll={(event) => {
        if (!nearEnd(event.currentTarget)) return;
        if (count < bars.length) setCount((now) => now + STEP);
        else void feed.loadOlder();
      }}
    >
      <table className="tape-table">
        <thead><tr><th>{daily ? "날짜" : "시각"}</th><th>가격</th><th>등락률</th><th>거래량</th></tr></thead>
        <tbody>
          {rows.map((row) => {
            const change = daily || dayOf(row.t) === today ? row.change : null;
            return (
              <tr key={row.t}>
                <td className="muted">{daily ? shortDay(dayOf(row.t)) : dayOf(row.t) === today ? timeLabel(row.t - 60) : `${shortDay(dayOf(row.t))} ${timeLabel(row.t - 60)}`}</td>
                <td className={toneOf(change)}>{number(row.close)}</td>
                <td className={toneOf(change)}>{percent(change)}</td>
                <td className={classes("bold")}>{daily ? short(row.volume) : number(row.volume)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
