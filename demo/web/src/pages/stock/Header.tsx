import type { ReactNode } from 'react';
import type { StockDetail } from '../../api/types';
import { hm, num, share, short } from '../../format';
import { useDayName } from '../../state/day';
import { useHas } from '../../state/status';
import { ButtonLink, Change, Help, LinkTabs, MARKET, Price, Stat, StockMark, WatchButton } from '../../ui';
import styles from './Header.module.css';
import { RangeBar } from './RangeBar';
import { Themes } from './Themes';

export interface HeaderProps {
  stock: StockDetail;
  tabs: { path: string; label: string }[];
  /** 지금 탭에서 할 수 있는 일. 탭 줄의 오른쪽 끝에 놓인다 */
  action?: ReactNode;
}

/** 어느 탭에서나 위에 있는 줄. 차트가 높이를 쓰도록 두 줄에 모두 담는다 */
export function Header({ stock, tabs, action }: HeaderProps) {
  const base = `/stock/${stock.symbol}`;
  const { short: day } = useDayName();
  return (
    <header className={styles.header}>
      <div className={styles.top}>
        <div className={styles.who}>
          <StockMark stock={stock} size={40} />
          <div className={styles.names}>
            <strong className={styles.name}>{stock.name}</strong>
            <span className={styles.code}>{`${stock.symbol} · ${MARKET[stock.market]}`}</span>
          </div>
          <WatchButton stock={stock} />
        </div>
        {stock.price !== null && <Now stock={stock} />}
        {stock.has_data && <Facts stock={stock} />}
        {stock.has_data && (
          <ButtonLink
            to={`/strategies?new=${stock.symbol}`} size="s" icon="plus" className={styles.make}
            aria-label="이 종목으로 전략 만들기"
          >
            <span><span className={styles.long}>이 종목으로 </span>전략 만들기</span>
          </ButtonLink>
        )}
      </div>
      <div className={styles.bottom}>
        <LinkTabs
          label="종목 화면" className={styles.tabs}
          tabs={tabs.map(({ path, label }) => ({ to: path ? `${base}/${path}` : base, label, end: !path }))}
        />
        <Themes themes={stock.themes} symbol={stock.symbol} className={styles.themes} />
        {stock.has_data && (
          <div className={styles.ranges}>
            <RangeBar label={day} low={stock.low} high={stock.high} at={stock.price} />
            {stock.period && stock.period.days > 1 && (
              <RangeBar
                label={`${stock.period.days}거래일`} low={stock.period.low} high={stock.period.high} at={stock.price}
              />
            )}
          </div>
        )}
        {action && <div className={styles.action}>{action}</div>}
      </div>
    </header>
  );
}

const Now = ({ stock: { price, prev_close, change, change_pct, has_data } }: { stock: StockDetail }) => (
  <div className={styles.now}>
    <p className={styles.price}>
      <Price value={price} by={has_data ? change_pct : undefined} unit flash />
    </p>
    <p className={styles.change}>
      {has_data && change_pct !== null ? <Change pct={change_pct} amount={change} /> : prev_close ? '전일 종가' : '전일 종가 없음'}
    </p>
  </div>
);

/** 가격 옆의 숫자들. 정규장 밖의 가격은 있을 때만 나온다 */
function Facts({ stock: { off_hours: off, value, value_rank, volume, volume_ratio, strength } }: { stock: StockDetail }) {
  const { short: day } = useDayName();
  const known = useHas('trades');
  const other = off && <Other label={hm(off.t) < '09:00' ? '장 시작 전' : '장 마감 뒤'} {...off} />;
  // 거래대금과 거래량은 정규장의 것이다. 열리기 전에 0이라고 적으면 장 시작 전에 거래된 것도 없었던 것처럼 읽힌다
  if (off && volume === 0) return <div className={styles.facts}>{other}</div>;
  return (
    <div className={styles.facts}>
      {other}
      <Stat label="거래대금" size="s">
        {`${short(value)}원`}
        {value_rank !== null && <small>{value_rank}위</small>}
      </Stat>
      <Stat label="거래량" size="s">
        {volume_ratio === null ? `${short(volume)}주` : (
          <Help text={`${day} ${num(volume)}주. 최근 5거래일 같은 시각까지의 평균과 견줬어요`} plain>
            {`평소의 ${volume_ratio.toFixed(1)}배`}
          </Help>
        )}
      </Stat>
      {known && (
        <Stat label="체결강도" size="s" help="산 체결 수량을 판 체결 수량으로 나눈 값이에요. 100%보다 크면 산 쪽이 더 많았어요.">
          {share(strength)}
        </Stat>
      )}
    </div>
  );
}

type OtherPrice = NonNullable<StockDetail['off_hours']>;

const Other = ({ label, price, change_pct, t }: OtherPrice & { label: string }) => (
  <Stat label={`${label} ${hm(t)}`} size="s">
    <span className={styles.other}>
      <Price value={price} by={change_pct} />
      <small><Change pct={change_pct} /></small>
    </span>
  </Stat>
);
