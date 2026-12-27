import { useMemo } from 'react';
import { useApi } from '../../api/client';
import type { Backtest, BacktestResult, BacktestRow } from '../../api/types';
import { mdhm, pct } from '../../format';
import { cx, dirClass, Empty, Loaded, Panel, Select, Skeleton, Table, Td, Th } from '../../ui';
import { CodeDiff } from './CodeDiff';
import { changedSettings, gapOf, MEASURES } from './compare';
import s from './ComparePanel.module.css';
import { axisOf, hasIndex, pointsOf } from './curve';
import { EquityChart, Legend } from './EquityChart';

export interface ComparePanelProps {
  backtest: Backtest;
  result: BacktestResult;
  /** 견줄 수 있는 백테스트들 */
  rivals: readonly BacktestRow[];
  picked: number | null;
  onPick: (id: number) => void;
}

/** 같은 전략의 다른 백테스트와 나란히 놓고 무엇이 달라졌는지 본다 */
export function ComparePanel({ backtest, result, rivals, picked, onPick }: ComparePanelProps) {
  const rival = rivals.find((r) => r.id === picked) ?? rivals[0];
  const other = useApi<Backtest>(rival ? `/backtests/${rival.id}` : null);
  return (
    <Panel
      title="지난 백테스트와 비교"
      actions={rival && (
        <Select
          label="견줄 백테스트" hideLabel size="s" value={String(rival.id)} onChange={(id) => onPick(Number(id))}
          options={rivals.map((r) => ({
            value: String(r.id), label: `${mdhm(r.created)}에 돌림 (${pct(r.summary?.return_pct)})`,
          }))}
        />
      )}
    >
      {!rival ? (
        <Empty title="아직 견줄 백테스트가 없어요" text="같은 전략을 고치거나 설정을 바꿔 한 번 더 돌리면 여기서 나란히 볼 수 있어요." />
      ) : (
        <Loaded from={other} skeleton={<Skeleton height={420} />}>
          {(before) => before.result && (
            <Both now={{ backtest, result }} before={{ backtest: before, result: before.result }} />
          )}
        </Loaded>
      )}
    </Panel>
  );
}

interface Side {
  backtest: Backtest;
  result: BacktestResult;
}

function Both({ now, before }: { now: Side; before: Side }) {
  const { axis, points, other } = useMemo(() => {
    const shared = axisOf(now.result.equity, before.result.equity);
    return {
      axis: shared, points: pointsOf(now.result, now.backtest.request.cash, shared),
      other: { name: '견준 백테스트', points: pointsOf(before.result, before.backtest.request.cash, shared) },
    };
  }, [now, before]);
  const [a, b] = [now.result.summary, before.result.summary];
  return (
    <div className={s.both}>
      <Table dense label="두 백테스트의 숫자" className={s.numbers}>
        <thead>
          <tr>
            <Th aria-label="항목" />
            <Th num>견준 백테스트</Th>
            <Th num>이번</Th>
            <Th num>차이</Th>
          </tr>
        </thead>
        <tbody>
          {MEASURES.map((m) => (
            <tr key={m.label}>
              <Td>{m.label}</Td>
              <Td num className={m.signed ? dirClass(m.value(b)) : undefined}>{m.show(m.value(b))}</Td>
              <Td num className={cx(s.now, m.signed && dirClass(m.value(a)))}>{m.show(m.value(a))}</Td>
              <Td num className={s.gap}>{gapOf(m, a, b)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <div>
        <Legend name="이번" other={other.name} market={hasIndex(points)} />
        <EquityChart name="이번" axis={axis} points={points} other={other} />
      </div>
      <Changes now={now} before={before} />
    </div>
  );
}

/** 두 백테스트에서 다르게 준 것. 결과의 차이가 이것 때문이라고 말하지는 않는다 */
function Changes({ now, before }: { now: Side; before: Side }) {
  const nameOf = (symbol: string) =>
    [...now.result.symbols, ...before.result.symbols].find((x) => x.symbol === symbol)?.name ?? symbol;
  const settings = changedSettings(now.backtest.request, before.backtest.request, nameOf);
  const code = now.backtest.source !== before.backtest.source;
  const changed = (label: string) => settings.some((c) => c.label === label);
  return (
    <div className={s.changes}>
      <h3>다르게 돌린 것</h3>
      {settings.length === 0 && !code && (
        <p>{now.result.digest === before.result.digest
          ? '설정과 코드가 같고, 사고판 기록도 똑같아요.'
          : '설정과 코드는 같아요. 그사이에 시세가 더 쌓였거나 거래 헌법, 관계 표가 바뀌면 기록이 달라질 수 있어요.'}</p>
      )}
      {settings.length > 0 && (
        <dl>
          {settings.map((c) => (
            <div key={c.label}>
              <dt>{c.label}</dt>
              <dd>{c.before} <span aria-hidden>→</span><span className="sr-only">에서</span> <b>{c.now}</b></dd>
            </div>
          ))}
        </dl>
      )}
      {changed('기간') && <p>기간이 다르면 겪은 시장도 달라서, 숫자의 차이만으로 어느 쪽이 나은지 알 수 없어요.</p>}
      {code && <CodeDiff before={before.backtest.source} now={now.backtest.source} />}
      {!code && settings.length > 0 && <p>코드는 같아요.</p>}
    </div>
  );
}
