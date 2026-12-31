import { useMemo, useState } from "react";
import { Link } from "react-router";
import { IntervalPicker } from "@/chart/ChartToolbar";
import { MarketChart } from "@/chart/MarketChart";
import { DEFAULT_CHART } from "@/chart/settings";
import { Problem, Skeleton } from "@/components/ui";
import { dayStart, marketState, timeLabel } from "@/lib/clock";
import { number, short, shortWon } from "@/lib/format";
import { useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import type { ChartInterval } from "@/lib/types";
import { useStockDetail } from "@/stock/detail";
import { OrderbookTable, useOrderbook } from "@/stock/Orderbook";
import { EVENT_LABEL, EventNotes, eventNotes, joinEvents, useEventsSince } from "@/stock/together";

const MINI = { ...DEFAULT_CHART, indicators: DEFAULT_CHART.indicators.filter((item) => item.kind === "volume") };

/** 순위 표의 줄을 펼친 곳(FE-HOME-06). 작은 차트, 호가 5단, 요약. */
export function RowDetail({ code }: { code: string }) {
  const [interval, setInterval] = useState<ChartInterval>("5m");
  const live = useLiveStock(code);
  const detail = useStockDetail(code).data;
  const { book, error } = useOrderbook(code);
  const marks = useMemo(() => ({ prevClose: live?.prev_close, current: live?.price, high: detail?.high, low: detail?.low, upper: detail?.upper_limit, lower: detail?.lower_limit }), [live?.prev_close, live?.price, detail]);
  return (
    <div className="row-detail">
      <div className="detail-card detail-chart">
        <div className="detail-tools"><IntervalPicker value={interval} onChange={setInterval} /></div>
        <MarketChart code={code} interval={interval} settings={MINI} compact />
      </div>
      <div className="detail-card detail-book">
        <h3>호가</h3>
        {error && !book ? <Problem error={error} /> : <OrderbookTable book={book} levels={5} marks={marks} showChange={false} />}
      </div>
      <div className="detail-card detail-summary">
        <dl className="kv two">
          <dt>시가</dt><dd>{number(detail?.open)}</dd><dt>거래량</dt><dd>{live?.volume == null ? "–" : `${short(live.volume)}주`}</dd>
          <dt>고가</dt><dd>{number(detail?.high)}</dd><dt>거래대금</dt><dd>{shortWon(live?.value)}</dd>
          <dt>저가</dt><dd>{number(detail?.low)}</dd><dt>시가총액</dt><dd>{shortWon(detail?.market_cap)}</dd>
          <dt>전일 종가</dt><dd>{number(live?.prev_close)}</dd><dt>전일 거래량</dt><dd>{detail?.prev_volume == null ? "–" : `${short(detail.prev_volume)}주`}</dd>
        </dl>
        <Together code={code} />
        <div className="detail-actions">
          <Link to={`/stock/${code}`} className="button large">차트 보기</Link>
          <Link to={`/strategies/new?code=${code}`} className="button primary large grow">이 종목으로 전략 만들기</Link>
        </div>
      </div>
    </div>
  );
}

const SHOWN = 4;

function Together({ code }: { code: string }) {
  const day = useStore(marketState)?.day;
  const from = day ? dayStart(day) : null;
  const parts = useEventsSince(code, from, SHOWN).data;
  const items = parts ? joinEvents(parts) : [];
  const hidden = items.length > SHOWN || parts?.some((part) => part.more);
  return (
    <div className="together">
      <h3>함께 있던 일</h3>
      {!parts || from === null ? <Skeleton rows={2} height={18} /> : (
        <>
          {items.length > 0 && (
            <ul>
              {items.slice(0, SHOWN).map((item) => (
                <li key={item.kind + item.t + item.title}>
                  <span className="badge">{EVENT_LABEL[item.kind]}</span>
                  {item.link ? <a className="grow ellipsis" href={item.link} target="_blank" rel="noreferrer" title={item.title}>{item.title}</a> : <span className="grow ellipsis">{item.title}</span>}
                  <time className="muted">{timeLabel(item.t)}</time>
                </li>
              ))}
            </ul>
          )}
          <EventNotes notes={eventNotes(parts, items.length, "이날", from)} />
          {hidden && <Link className="link small-text" to={`/stock/${code}/news`}>모두 보기</Link>}
        </>
      )}
    </div>
  );
}
