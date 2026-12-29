import type { Epoch, Trade } from '../../api/types';
import { hm } from '../../format';
import { MinuteList } from '../../parts/MinuteList';
import { OrderBook } from '../../parts/OrderBook';
import { cx, ErrorBox, Panel, Skeleton } from '../../ui';
import s from './Book.module.css';
import type { BookThen } from './then';
import type { Paused } from './usePaused';

/** 서버는 그때의 호가만 준다. 그때의 가격, 고가와 저가, 전일 종가, 상한가와 하한가는 지어내지 않고 비워 둔다 */
const quoteOf = (symbol: string) => ({ symbol, price: null, high: null, low: null, prev_close: null, upper_limit: null, lower_limit: null });

/** 그때의 호가. 재생하는 동안에도 봉을 따라가고, 답이 늦으면 앞의 것을 흐리게 둔다 */
export function Book({ symbol, from: { data, fresh, error, reload } }: { symbol: string; from: Paused<BookThen> }) {
  if (error) return <Panel title="그때의 호가" className={s.panel}><ErrorBox error={error} onRetry={reload} /></Panel>;
  return (
    <Panel title="그때의 호가" sub={data && hm(data.at)} flush className={s.panel}>
      <div className={cx(s.view, !fresh && s.stale)} aria-busy={!fresh}>
        {data ? <OrderBook book={data.book} quote={quoteOf(symbol)} rows={5} /> : <div className={s.waiting}><Skeleton height="100%" /></div>}
      </div>
    </Panel>
  );
}

interface TicksProps {
  trade: Pick<Trade, 'symbol' | 'name'>;
  /** 멈춘 봉이 닫힌 시각 */
  at: Epoch;
}

/** 그때까지 끝난 1분마다의 가격. 서버가 그때의 체결을 주지 않아서 체결 목록이 놓이던 자리에 둔다 */
export const Ticks = ({ trade, at }: TicksProps) => (
  <Panel title="직전 시세" sub={hm(at)} flush className={s.panel}>
    <div className={s.view}>
      <div className={s.list}>
        <MinuteList symbol={trade.symbol} label={`${trade.name} 직전 1분마다의 시세`} at={at} />
      </div>
    </div>
  </Panel>
);
