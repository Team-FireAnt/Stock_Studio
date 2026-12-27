import { useApi } from '../../api/client';
import { useChannel } from '../../api/live';
import type { Book, RankRow, StockDetail, Timeframe } from '../../api/types';
import { Chart, newStudy, useCandles } from '../../chart';
import { num, short } from '../../format';
import { FramePicker } from '../../parts/FramePicker';
import { OrderBook, useBookTime } from '../../parts/OrderBook';
import { FIRST_FRAME } from '../../parts/timeframe';
import { useHas } from '../../state/status';
import { createStore, useStore } from '../../state/store';
import { ButtonLink, Loaded, Skeleton } from '../../ui';
import { useQuote } from './quotes';
import { Reason } from './Reason';
import styles from './RowDetail.module.css';

/** 다른 종목을 펼쳐도 고른 단위가 그대로다 */
const frame = createStore<Timeframe>(FIRST_FRAME);
const VOLUME = [newStudy('volume')];

/** 펼친 줄의 내용. 이 종목을 더 볼지, 전략을 만들지 정할 만큼만 보여 준다 */
export function RowDetail({ row }: { row: RankRow }) {
  return (
    <div className={styles.detail}>
      <CandlePart row={row} />
      <BookPart row={row} />
      <div className={styles.side}>
        <Numbers row={row} />
        <Together symbol={row.symbol} />
        <div className={styles.next}>
          <ButtonLink to={`/stock/${row.symbol}`}>차트 보기</ButtonLink>
          <ButtonLink to={`/strategies?new=${row.symbol}`} kind="primary">이 종목으로 전략 만들기</ButtonLink>
        </div>
      </div>
    </div>
  );
}

function CandlePart({ row: { symbol, name } }: { row: RankRow }) {
  const tf = useStore(frame);
  const candles = useCandles(symbol, tf);
  return (
    <div className={styles.chart}>
      <FramePicker label="차트 단위" value={tf} onChange={frame.set} className={styles.frames} />
      <div>
        <Chart
          compact symbol={symbol} name={name} tf={tf} studies={VOLUME}
          bars={candles.bars} prevClose={candles.prevClose} live={candles.live} onNeedOlder={candles.loadOlder}
          loading={candles.loading} error={candles.error} onRetry={candles.reload}
        />
      </div>
    </div>
  );
}

function BookPart({ row }: { row: RankRow }) {
  const quote = useQuote(row);
  const book = useApi<Book | null>(`/stocks/${row.symbol}/orderbook`);
  const time = useBookTime(book.data);
  useChannel(`book:${row.symbol}`, book.set);
  return (
    <div className={styles.book}>
      <h3>호가 <small>{time}</small></h3>
      <div>
        <Loaded from={book} skeleton={<Skeleton height="100%" />}>
          {(data) => <OrderBook book={data} quote={quote} rows={5} />}
        </Loaded>
      </div>
    </div>
  );
}

function Numbers({ row }: { row: RankRow }) {
  const q = useQuote(row);
  const known = useHas('trades');
  const facts = [
    ['시가', num(q.open)], ['거래량', `${short(q.volume)}주`],
    ['고가', num(q.high)], ['거래대금', `${short(q.value)}원`],
    ['저가', num(q.low)], ['시가총액', `${short(q.market_cap)}원`],
    ['전일 종가', num(q.prev_close)], ...(known ? [['체결강도', q.strength === null ? '–' : `${q.strength.toFixed(0)}%`]] : []),
  ];
  return (
    <dl className={styles.numbers}>
      {facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

/** 그날 함께 있던 일 모두 */
function Together({ symbol }: { symbol: string }) {
  const stock = useApi<StockDetail>(`/stocks/${symbol}`);
  const known = useHas('filings');
  return (
    <section className={styles.together}>
      <h3>함께 있던 일</h3>
      <Loaded from={stock} skeleton={<><Skeleton height={16} /><Skeleton width="70%" height={16} /></>}>
        {({ reasons }) => (
          reasons.length === 0
            ? <p className={styles.none}>{known ? '이날의 공시, 테마, 뉴스에서 찾은 일이 없어요.' : '지금 읽는 파일에는 공시와 뉴스가 없어요.'}</p>
            : (
              <>
                <ul>{reasons.map((r) => <li key={r.source + r.text}><Reason reason={r} symbol={symbol} /></li>)}</ul>
                <p className={styles.none}>주가와 관계가 있는지는 알 수 없어요.</p>
              </>
            )
        )}
      </Loaded>
    </section>
  );
}
