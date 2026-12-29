import type { IndexCard, Indices } from '../../api/types';
import { num, short } from '../../format';
import { useIndices } from '../../state/indices';
import { Change, ErrorBox, Help, Panel, Skeleton } from '../../ui';
import { DayLine } from './DayLine';
import { rangeOf } from './intraday';
import styles from './Markets.module.css';

/** 코스피와 코스닥. 서버가 준 것만 보여 준다. 하루의 선, 거래대금, 오르고 내린 종목 수는 받았을 때만 그린다 */
export function Markets() {
  const { data, error } = useIndices();
  return (
    <Panel flush title="시장 흐름" sub={data?.note && <Help text={data.note}>수집 종목 기준</Help>} className={styles.markets}>
      {data ? <Both data={data} /> : error ? <ErrorBox error={error} onRetry={() => location.reload()} /> : <Bones />}
    </Panel>
  );
}

function Both({ data: { items, day } }: { data: Indices }) {
  const range = rangeOf(items.map((i) => i.line)); // 눈금이 같아야 두 선의 높낮이를 견줄 수 있다
  return (
    <div className={styles.both}>
      {items.map((item) => (
        <article key={item.market} aria-label={item.name} className={styles.market}>
          <div className={styles.head}>
            <h3>{item.name}</h3>
            <Change pct={item.change_pct} className={styles.change} />
            {item.value !== null
              ? <p className={styles.value}><span>거래대금</span><b>{short(item.value)}원</b></p>
              : item.level !== null && <p className={styles.value}><span>지수</span><b>{level(item.level)}</b></p>}
          </div>
          {item.line.length > 0 && <DayLine item={item} day={day} range={range} />}
          <Breadth item={item} />
        </article>
      ))}
    </div>
  );
}

/** 오른 종목과 내린 종목이 얼마나 되는지 */
function Breadth({ item: { up, flat, down } }: { item: IndexCard }) {
  if (up === null || flat === null || down === null) return null;
  return (
    <div className={styles.breadth}>
      <div aria-hidden className={styles.bar}>
        <i className={styles.up} style={{ flexGrow: up }} />
        <i style={{ flexGrow: flat }} />
        <i className={styles.down} style={{ flexGrow: down }} />
      </div>
      <p>
        <span className="up">오른 <i>종목 </i><b>{num(up)}</b></span>
        <span>그대로 <b>{num(flat)}</b></span>
        <span className="down">내린 <i>종목 </i><b>{num(down)}</b></span>
      </p>
    </div>
  );
}

/** 지수의 값. 소수 둘째 자리까지 */
const level = (v: number) => v.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const Bones = () => (
  <div className={styles.both}>
    {[0, 1].map((i) => (
      <div key={i} className={styles.market}>
        <div className={styles.head}>
          <Skeleton width={48} height={20} />
          <Skeleton width={104} height={32} className={styles.change} />
          <Skeleton width={96} height={18} className={styles.value} />
        </div>
        <Skeleton height="100%" className={styles.boneLine} />
        <Skeleton height={32} className={styles.breadth} />
      </div>
    ))}
  </div>
);
