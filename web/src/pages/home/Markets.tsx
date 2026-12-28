import type { IndexCard, Indices } from '../../api/types';
import { num, short } from '../../format';
import { useIndices } from '../../state/indices';
import { Change, ErrorBox, Help, Panel, Skeleton } from '../../ui';
import { DayLine } from './DayLine';
import { rangeOf } from './intraday';
import styles from './Markets.module.css';

/** 코스피와 코스닥의 하루. 모으는 종목으로 계산한 값이라, 공식 지수로 읽히지 않게 이름 옆에 언제나 적어 둔다 */
export function Markets() {
  const { data, error } = useIndices();
  return (
    <Panel flush title="시장 흐름" sub={data && <Help text={data.note}>수집 종목 기준</Help>} className={styles.markets}>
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
            <p className={styles.value}><span>거래대금</span><b>{short(item.value)}원</b></p>
          </div>
          <DayLine item={item} day={day} range={range} />
          <Breadth item={item} />
        </article>
      ))}
    </div>
  );
}

/** 오른 종목과 내린 종목이 얼마나 되는지 */
function Breadth({ item: { up, flat, down } }: { item: IndexCard }) {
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
