import type { Pipeline } from '../../api/types';
import { num } from '../../format';
import { Panel, Table, Td, Th } from '../../ui';
import { bytes } from './quality';
import styles from './TablePanel.module.css';

/** 수집기의 표에 담긴 것 */
const MEANS: Record<string, string> = {
  ticks_trade: '체결', ticks_orderbook: '호가', news_articles: '뉴스', news_mentions: '뉴스에 나온 종목',
  dart_disclosures: '공시', dart_corps: '공시를 내는 회사',
};

/** 저장소의 표마다 쌓인 양. 고른 날이 아니라 지금까지 모은 전부다 */
export function TablePanel({ tables }: Pick<Pipeline, 'tables'>) {
  return (
    <Panel title="저장된 양" sub="지금까지 모은 전부" flush>
      <Table dense label="저장된 양" className={styles.table}>
        <thead>
          <tr>
            <Th>내용</Th>
            <Th num>행</Th>
            <Th num>크기</Th>
          </tr>
        </thead>
        <tbody>
          {tables.map((t) => (
            <tr key={t.table}>
              <Td>{MEANS[t.table]}<code>{t.table}</code></Td>
              <Td num>{num(t.rows)}</Td>
              <Td num>{t.bytes === null ? '–' : bytes(t.bytes)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Panel>
  );
}
