import { useState } from 'react';
import type { Profile } from '../../api/types';
import { NONE, won } from '../../format';
import { Change, Panel, Segmented, Table, Td, Th } from '../../ui';
import { Columns } from './Columns';
import { ACCOUNTS, comparedTo, inEok, pivot, pointsOf, whenOf, wonText, type Point, type Span } from './finance';
import styles from './Financials.module.css';

const SPANS: { value: Span; label: string }[] = [{ value: 'year', label: '연간' }, { value: 'quarter', label: '분기' }];
/** 막대와 표에 보여 줄 기간의 수. 최근 것부터다 */
const PERIODS = 6;

/** 재무. 매출과 이익은 막대로, 모든 항목은 표로 보여 준다 */
export function Financials({ rows }: { rows: Profile['financials'] }) {
  const has = (span: Span) => rows.some((r) => whenOf(r.period)?.span === span);
  const [span, setSpan] = useState<Span>(has('year') ? 'year' : 'quarter');
  // 손익계산서가 재무상태표보다 먼저 온다
  const items = [...rows]
    .sort((a, b) => Number(b.statement.includes('손익')) - Number(a.statement.includes('손익')))
    .map((r) => ({ period: r.period, name: r.account, group: r.statement, value: r.amount }));
  const table = pivot(items, span, PERIODS);

  return (
    <Panel
      title="재무"
      actions={has('year') && has('quarter') && (
        <Segmented label="기간" size="s" options={SPANS} value={span} onChange={setSpan} />
      )}
    >
      <div className={styles.charts}>
        {ACCOUNTS.map(({ id, label }) => <Trend key={id} label={label} points={pointsOf(rows, id, span)} />)}
      </div>
      <p className={styles.unit}>단위: 억원</p>
      <Table label="재무제표의 주요 항목, 단위 억원" dense className={styles.table}>
        <thead>
          <tr><Th>항목</Th>{table.columns.map((c) => <Th key={c} num>{c}</Th>)}</tr>
        </thead>
        {[...new Set(table.rows.map((r) => r.group))].map((group) => (
          <tbody key={group}>
            <tr className={styles.group}><th scope="rowgroup" colSpan={table.columns.length + 1}>{group}</th></tr>
            {table.rows.filter((r) => r.group === group).map((row) => (
              <tr key={row.name}>
                <Td>{row.name}</Td>
                {row.cells.map((v, i) => (
                  <Td key={i} num data-tip={v === null ? undefined : won(v)}>{v === null ? NONE : inEok(v)}</Td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </Table>
      <p className={styles.note}>
        {span === 'quarter'
          ? '손익은 석 달 동안의 값, 자산과 부채는 분기 마지막 날의 값이에요. 4분기는 한 해 합계로만 공시돼서 없어요.'
          : '손익은 한 해 동안의 값, 자산과 부채는 결산일의 값이에요.'}
      </p>
    </Panel>
  );
}

/** 항목 하나의 최근 값과 그동안의 막대. 보고서에 그 항목이 없으면 자리도 없다 */
function Trend({ label, points }: { label: string; points: Point[] }) {
  const last = points.at(-1);
  if (!last) return null;
  const change = comparedTo(last.before, last.amount);
  return (
    <section aria-label={label}>
      <h3 className={styles.name}>{label} <small>{last.label}</small></h3>
      <p className={styles.amount}>{wonText(last.amount)}</p>
      <p className={styles.change}>
        {change && ('pct' in change ? <>1년 전보다 <Change pct={change.pct} digits={1} /></> : change.text)}
      </p>
      <Columns label={label} points={points.slice(-PERIODS)} />
    </section>
  );
}
