import type { ReactNode } from 'react';
import { useApi } from '../../api/client';
import type { Profile, StockDetail } from '../../api/types';
import { num, short, shortDay, won } from '../../format';
import { useDayName } from '../../state/day';
import { useStatus } from '../../state/status';
import { Empty, Loaded, Panel, Price, Skeleton } from '../../ui';
import { Dividends } from './Dividends';
import { Financials } from './Financials';
import styles from './InfoTab.module.css';
import { RangeBar } from './RangeBar';

/** 종목 정보 탭. 왼쪽 좁은 칸에는 짧은 사실, 오른쪽 넓은 칸에는 차트와 표 */
export function InfoTab({ stock }: { stock: StockDetail }) {
  const profile = useApi<Profile>(`/stocks/${stock.symbol}/profile`);
  const company = profile.data?.company ?? [];
  return (
    <div className={styles.info}>
      <div className={styles.column}>
        <Prices stock={stock} />
        {company.length > 0 && (
          <Panel title="기업 개요">
            <Facts
              rows={company.map(({ label, value, link }) => [
                label,
                link ? <a href={link} target="_blank" rel="noreferrer" className={styles.link}>{value}</a> : value,
              ])}
            />
          </Panel>
        )}
      </div>
      <div className={styles.column}>
        <Loaded from={profile} skeleton={<Bones />}>
          {({ of, financials, dividends, note }) => (
            <>
              {of && company.length + financials.length + dividends.length > 0 && (
                <p className={styles.note}>우선주라서 같은 회사인 {of.name}의 자료를 보여 드려요.</p>
              )}
              {financials.length > 0 && <Financials rows={financials} />}
              {dividends.length > 0 && <Dividends rows={dividends} />}
              {financials.length + dividends.length === 0 ? (
                <Panel title="재무와 배당" className={styles.none}>
                  <Empty icon="document" title="보여 줄 자료가 없어요" text={note} />
                </Panel>
              ) : (
                note && <p className={styles.note}>{note}</p>
              )}
            </>
          )}
        </Loaded>
      </div>
    </div>
  );
}

/** 시세를 모으지 않는 종목이면 아는 값만 나온다 */
function Prices({ stock: s }: { stock: StockDetail }) {
  const { short: day } = useDayName();
  const shown = useStatus()?.day;
  const price = (v: number | null) =>
    v !== null && <Price value={v} by={s.prev_close === null ? null : v - s.prev_close} unit />;
  const plain = (v: number | null) => v !== null && won(v);
  const rows: [string, ReactNode][] = [
    ['시가', price(s.open)], ['고가', price(s.high)], ['저가', price(s.low)],
    ['전일 종가', plain(s.prev_close)], ['상한가', plain(s.upper_limit)], ['하한가', plain(s.lower_limit)],
    ['거래량', s.volume > 0 && `${num(s.volume)}주`], ['거래대금', s.value > 0 && `${short(s.value)}원`],
    ['시가총액', s.market_cap > 0 && `${short(s.market_cap)}원`], ['상장 주식 수', s.shares > 0 && `${num(s.shares)}주`],
  ];
  return (
    <Panel title={s.has_data ? `${day} 시세` : '기본 정보'}>
      {s.has_data && s.period && (
        <div className={styles.ranges}>
          <RangeBar label={day} low={s.low} high={s.high} at={s.price} />
          {s.period.days > 1 && (
            <RangeBar label={`${s.period.days}거래일`} low={s.period.low} high={s.period.high} at={s.price} />
          )}
        </div>
      )}
      <Facts rows={rows.filter(([, value]) => value)} />
      {s.shares > 0 && s.shares_day !== shown && (
        <p className={styles.source}>
          {`${s.has_data ? '상장 주식 수는' : '시가총액과 상장 주식 수는'} ${shortDay(s.shares_day)} 종목 목록의 값이에요.`}
        </p>
      )}
    </Panel>
  );
}

const Facts = ({ rows }: { rows: [string, ReactNode][] }) => (
  <dl className={styles.facts}>
    {rows.map(([label, value]) => (
      <div key={label}>
        <dt>{label}</dt>
        <dd>{value}</dd>
      </div>
    ))}
  </dl>
);

const Bones = () => (
  <Panel title="재무와 배당">
    <Skeleton height={400} />
  </Panel>
);
