import type { ReactNode } from 'react';
import type { Snapshot, Trade } from '../../api/types';
import { hm, NONE } from '../../format';
import { MinuteList } from '../../parts/MinuteList';
import { OrderBook } from '../../parts/OrderBook';
import { TickList } from '../../parts/TickList';
import { useHas } from '../../state/status';
import { cx, ErrorBox, Panel, Skeleton } from '../../ui';
import s from './Book.module.css';
import type { Paused } from './usePaused';

/** 그때의 호가 */
export const Book = ({ from }: { from: Paused<Snapshot> }) => (
  <Then title="그때의 호가" from={from}>
    {(data) => (data ? <OrderBook book={data.book} quote={data.quote} rows={5} /> : <Waiting />)}
  </Then>
);

interface TicksProps {
  trade: Pick<Trade, 'symbol' | 'name'>;
  from: Paused<Snapshot>;
}

/** 직전 체결과 그때까지의 거래. 체결이 없는 시세면 1분마다의 가격을 보여 준다 */
export const Ticks = (props: TicksProps) => (useHas('trades') ? <EachTrade {...props} /> : <EachMinute {...props} />);

const EachTrade = ({ trade, from }: TicksProps) => (
  <Then title="직전 체결" from={from}>
    {(data) => (
      <>
        <dl className={s.flow}>
          <div><dt>거래량</dt><dd>{shown(data?.volume_ratio, (v) => `평소의 ${v.toFixed(1)}배`)}</dd></div>
          <div><dt>체결강도</dt><dd>{shown(data?.quote.strength, (v) => `${v.toFixed(0)}%`)}</dd></div>
        </dl>
        <div className={s.list}>
          {data ? <TickList ticks={data.trades} label={`${trade.name} 직전 체결`} /> : <Waiting />}
        </div>
      </>
    )}
  </Then>
);

const EachMinute = ({ trade, from }: TicksProps) => (
  <Then title="직전 시세" from={from}>
    {(data) => (
      <div className={s.list}>
        {data ? <MinuteList symbol={trade.symbol} label={`${trade.name} 직전 1분마다의 시세`} at={data.at} /> : <Waiting />}
      </div>
    )}
  </Then>
);

interface ThenProps {
  title: string;
  from: Paused<Snapshot>;
  children: (data: Snapshot | undefined) => ReactNode;
}

/** 멈춘 봉의 것을 담는 상자. 재생하는 동안에도 봉을 따라가고, 답이 늦으면 앞의 것을 흐리게 둔다 */
function Then({ title, from: { data, fresh, error, reload }, children }: ThenProps) {
  if (error) return <Panel title={title} className={s.panel}><ErrorBox error={error} onRetry={reload} /></Panel>;
  return (
    <Panel title={title} sub={data && hm(data.at)} flush className={s.panel}>
      <div className={cx(s.view, !fresh && s.stale)} aria-busy={!fresh}>{children(data)}</div>
    </Panel>
  );
}

/** 아직 읽지 못했으면 비워 두고, 서버도 모르는 값이면 줄표를 적는다 */
const shown = (value: number | null | undefined, write: (v: number) => string) =>
  value === undefined ? null : value === null ? NONE : write(value);

const Waiting = () => <div className={s.waiting}><Skeleton height="100%" /></div>;
