import type { Flow, StockDetail } from '../../api/types';
import { num, share } from '../../format';
import { Missing } from '../../parts/Missing';
import { useHas } from '../../state/status';
import { Empty, Loaded, Panel, Skeleton } from '../../ui';
import { useSize } from './analysis/useSize';
import { bands, closeOf, portion } from './flow';
import styles from './PricesPanel.module.css';
import { useFlow } from './useFlow';

/** 표 한 줄의 높이(px). PricesPanel.module.css 와 같다 */
const ROW = 24;
/** 높이가 정해지지 않은 곳에서의 줄 수 */
const ROWS = 20;

/** 차트·주문 탭에 놓는 가격대별 거래량. 들어가는 만큼만 줄을 두어 스크롤하지 않고 다 본다 */
export function PricesPanel({ stock }: { stock: StockDetail }) {
  const flow = useFlow(stock.symbol);
  const [box, size] = useSize<HTMLDivElement>();
  const rows = size?.height ? Math.max(3, Math.floor(size.height / ROW)) : ROWS;
  const known = useHas('trades');
  return (
    <Panel flush title="가격대별 거래량" sub="정규장" className={styles.panel}>
      <div ref={box} className={styles.body}>
        {known ? (
          <Loaded from={flow} skeleton={<Skeleton height={rows * ROW} />}>
            {(f) => <PriceBands flow={f} stock={stock} rows={rows} />}
          </Loaded>
        ) : <Missing what="체결" />}
      </div>
    </Panel>
  );
}

/** 어느 가격에서 많이 거래됐는지. 마지막 가격이 있는 줄을 진하게 그린다 */
export function PriceBands({ flow, stock, rows = ROWS }: { flow: Flow; stock: StockDetail; rows?: number }) {
  const list = bands(flow.by_price, rows);
  const close = closeOf(flow, stock);
  const most = Math.max(1, ...list.map((r) => r.buy + r.sell));
  const total = list.reduce((n, r) => n + r.buy + r.sell, 0);
  if (list.length === 0) return <Empty title="정규장 체결이 없어요" />;
  return (
    <table aria-label="가격대별 거래량" className={styles.bands}>
      <tbody>
        {list.map((r) => {
          const volume = r.buy + r.sell;
          const here = close !== null && r.low <= close && close <= r.high;
          return (
            <tr key={r.high} data-here={here || undefined} data-tip={`산 체결 ${num(r.buy)}주, 판 체결 ${num(r.sell)}주`}>
              <th scope="row">{num(r.low)}{r.low < r.high && <>~<span>{num(r.high)}</span></>}</th>
              <td className={styles.track}><i style={{ width: `${(volume / most) * 100}%` }} /></td>
              <td>{share(portion(volume, total))}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
