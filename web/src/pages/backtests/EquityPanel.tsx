import { useMemo, useState } from 'react';
import type { Trade } from '../../api/types';
import { longDay, kst, num, pct, signedWon, won } from '../../format';
import { dirClass, Panel, Segmented, Skeleton, Table, Td, Th } from '../../ui';
import { byDay, hasIndex, type Axis, type Fall, type Point } from './curve';
import { EquityChart, Legend } from './EquityChart';
import s from './EquityPanel.module.css';

export interface EquityPanelProps {
  /** 아래 종목 차트의 봉 길이(분). 가장 크게 확대했을 때 보이는 시간을 맞춘다 */
  barMinutes?: number;
  axis: Axis;
  points: readonly Point[];
  trades: readonly Trade[];
  cash: number;
  mdd: Fall;
  selected: number | null;
  onSelect: (trade: Trade) => void;
}

/** 평가 금액이 어떻게 움직였는지. 같은 값을 그래프로도 표로도 본다 */
export function EquityPanel({ axis, points, trades, cash, mdd, selected, onSelect, barMinutes }: EquityPanelProps) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const rows = useMemo(() => byDay(points, trades, cash, axis).reverse(), [points, trades, cash, axis]);
  const market = hasIndex(points);
  return (
    <Panel
      title="자산 곡선" sub={`시작한 때와 견준 수익률${market ? ' · 코스피는 수집 종목 기준' : ''}`}
      actions={
        <Segmented
          label="보는 방법" size="s" value={view} onChange={setView}
          options={[{ value: 'chart', label: '그래프' }, { value: 'table', label: '날짜별 표' }]}
        />
      }
    >
      <div className={s.body}>
        {view === 'chart' ? (
          <>
            <Legend name="내 전략" market={market} trades />
            <EquityChart name="내 전략" {...{ axis, points, trades, mdd, selected, onSelect, barMinutes }} />
          </>
        ) : (
          <div className={s.table}>
            <Table dense label="날짜별 총 평가 금액">
              <thead>
                <tr>
                  <Th>날짜</Th>
                  <Th num>그날 손익</Th>
                  <Th num>총 평가 금액</Th>
                  <Th num>누적 수익률</Th>
                  {market && <Th num>코스피 누적</Th>}
                  <Th num>산 횟수</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.open}>
                    <Td>{longDay(kst(r.open).day)}</Td>
                    <Td num className={dirClass(r.gain)}>{signedWon(r.gain)}</Td>
                    <Td num>{won(r.value)}</Td>
                    <Td num className={dirClass(r.pct)}>{pct(r.pct)}</Td>
                    {market && <Td num className={dirClass(r.index)}>{pct(r.index)}</Td>}
                    <Td num>{num(r.bought)}번</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </div>
    </Panel>
  );
}

/** 도는 동안의 자리 */
export const EquitySkeleton = () => (
  <Panel title="자산 곡선" sub="시작한 때와 견준 수익률">
    <div className={s.body}>
      <Skeleton height="100%" />
    </div>
  </Panel>
);
