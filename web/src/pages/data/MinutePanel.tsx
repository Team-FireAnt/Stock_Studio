import { useMemo, useState } from 'react';
import type { Pipeline } from '../../api/types';
import { hm, num } from '../../format';
import { useNow } from '../../state/status';
import { Empty, Panel, Segmented, Table, Td, Th } from '../../ui';
import { MinuteChart } from './MinuteChart';
import styles from './MinutePanel.module.css';
import { gapsIn, settled } from './quality';

/** 1분마다의 기록. 같은 값을 그래프로도 표로도 본다 */
export function MinutePanel({ data: { day, minutes: all } }: { data: Pipeline }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const minute = Math.floor(useNow() / 60) * 60; // 빈 시간은 1분마다 다시 보면 된다
  const minutes = useMemo(() => settled(all, minute), [all, minute]);
  const gaps = useMemo(() => gapsIn(minutes, day, minute), [minutes, day, minute]);
  return (
    <Panel
      title="1분마다"
      actions={
        <Segmented
          label="보는 방법" size="s" value={view} onChange={setView}
          options={[{ value: 'chart', label: '그래프' }, { value: 'table', label: '표' }]}
        />
      }
    >
      <div className={styles.body}>
        {minutes.length === 0 ? <Empty title="아직 그릴 기록이 없어요" text="체결이 들어오고 1분이 지나면 여기에 그려요." />
          : view === 'chart' ? <MinuteChart day={day} minutes={minutes} gaps={gaps} />
          : <MinuteTable minutes={minutes} />}
      </div>
    </Panel>
  );
}

function MinuteTable({ minutes }: Pick<Pipeline, 'minutes'>) {
  return (
    <div className={styles.table} tabIndex={0} role="region" aria-label="1분마다의 기록">
      <Table dense label="1분마다의 기록">
        <thead>
          <tr>
            <Th>시각</Th>
            <Th num>받은 체결</Th>
            <Th num>가장 바쁜 1초</Th>
            <Th num>도착까지 중간값</Th>
            <Th num>느린 1%</Th>
          </tr>
        </thead>
        <tbody>
          {minutes.map((m) => (
            <tr key={m.t}>
              <Td>{hm(m.t)}</Td>
              <Td num>{num(m.trades)}건</Td>
              <Td num>{num(m.peak_per_s)}건</Td>
              <Td num>{m.delay_p50.toFixed(2)}초</Td>
              <Td num>{m.delay_p99.toFixed(2)}초</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </div>
  );
}
