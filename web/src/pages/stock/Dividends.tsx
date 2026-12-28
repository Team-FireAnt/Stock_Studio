import type { Profile } from '../../api/types';
import { NONE } from '../../format';
import { Panel, Table, Td, Th } from '../../ui';
import { dividendsFirst, pivot, whenOf, type Span } from './finance';

/** 배당. 회사가 보고서에 적은 값을 그대로 보여 준다. 해마다의 보고서가 있으면 그것만 쓴다 */
export function Dividends({ rows }: { rows: Profile['dividends'] }) {
  const span: Span = rows.some((r) => whenOf(r.period)?.span === 'year') ? 'year' : 'quarter';
  const items = dividendsFirst(rows).map((r) => ({ period: r.period, name: r.item, group: '', value: r.value }));
  const table = pivot(items, span);
  return (
    <Panel title="배당" flush>
      <Table label="배당" dense>
        <thead>
          <tr><Th>항목</Th>{table.columns.map((c) => <Th key={c} num>{c}</Th>)}</tr>
        </thead>
        <tbody>
          {table.rows.map((row) => (
            <tr key={row.name}>
              <Td>{row.name}</Td>
              {row.cells.map((v, i) => <Td key={i} num>{v ?? NONE}</Td>)}
            </tr>
          ))}
        </tbody>
      </Table>
    </Panel>
  );
}
