import { useState } from 'react';
import type { StockDetail } from '../../api/types';
import { num, short } from '../../format';
import { MinuteList } from '../../parts/MinuteList';
import { Unopened } from '../../parts/Missing';
import { TickList } from '../../parts/TickList';
import { useHas } from '../../state/status';
import { Change, Loaded, Panel, Segmented, SkeletonRows, Table, Td, Th } from '../../ui';
import { liveDaily } from './flow';
import styles from './TradesPanel.module.css';
import { useFlow } from './useFlow';
import { useTicks } from './useTicks';

type Show = 'now' | 'daily';

/** 방금 있었던 체결과 날마다의 종가. 체결이 없는 시세면 1분마다의 가격을 보여 준다 */
export function TradesPanel({ stock }: { stock: StockDetail }) {
  const [show, setShow] = useState<Show>('now');
  const known = useHas('trades');
  return (
    <Panel flush aria-label="체결" className={styles.panel}>
      <div className={styles.head}>
        <Segmented
          label="체결과 일별 시세" size="s" wide value={show} onChange={setShow}
          options={[{ value: 'now', label: known ? '실시간 체결' : '1분마다' }, { value: 'daily', label: '일별' }]}
        />
      </div>
      <div className={styles.body}>
        {show === 'daily' ? <Daily stock={stock} />
          : known ? <Now symbol={stock.symbol} />
          : <MinuteList symbol={stock.symbol} label="1분마다의 시세" />}
      </div>
    </Panel>
  );
}

function Now({ symbol }: { symbol: string }) {
  const ticks = useTicks(symbol);
  return (
    <Loaded from={ticks} skeleton={<Bones cols={4} />}>
      {(list) => <TickList ticks={list} label="실시간 체결" />}
    </Loaded>
  );
}

function Daily({ stock }: { stock: StockDetail }) {
  const flow = useFlow(stock.symbol);
  return (
    <Loaded from={flow} skeleton={<Bones cols={4} />}>
      {({ daily }) => (daily.length === 0 ? <Unopened /> : (
        <div className={styles.scroll} tabIndex={0} role="group" aria-label="일별 시세">
          <Table label="일별 시세" dense className={styles.daily}>
            <thead>
              <tr><Th>날짜</Th><Th num>종가</Th><Th num>등락률</Th><Th num>거래량</Th></tr>
            </thead>
            <tbody>
              {liveDaily(daily, stock).map((d) => (
                <tr key={d.day}>
                  <Td>{d.day.slice(5)}</Td>
                  <Td num>{num(d.close)}</Td>
                  <Td num><Change pct={d.change_pct} /></Td>
                  <Td num>{short(d.volume)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      ))}
    </Loaded>
  );
}

const Bones = ({ cols }: { cols: number }) => (
  <Table label="체결을 불러오고 있어요" dense>
    <tbody><SkeletonRows rows={5} cols={cols} /></tbody>
  </Table>
);
