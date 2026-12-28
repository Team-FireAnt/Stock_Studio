import { useState } from 'react';
import type { StockDetail } from '../../api/types';
import { ButtonLink, Panel, Segmented } from '../../ui';
import styles from './NewsPanel.module.css';
import { Filings, News } from './NewsTab';

const SHOWS = [{ value: 'news', label: '뉴스' }, { value: 'filings', label: '공시' }] as const;
type Show = (typeof SHOWS)[number]['value'];

/** 차트·주문 탭에 놓는 작은 뉴스·공시. 자리가 좁아서 하나씩 골라 본다 */
export function NewsPanel({ stock }: { stock: StockDetail }) {
  const [show, setShow] = useState<Show>('news');
  return (
    <Panel
      flush title="뉴스·공시" className={styles.panel}
      actions={(
        <>
          <Segmented label="뉴스와 공시" size="s" options={SHOWS} value={show} onChange={setShow} />
          <ButtonLink kind="quiet" size="s" to={`/stock/${stock.symbol}/news`}>모두 보기</ButtonLink>
        </>
      )}
    >
      {show === 'news' ? <News stock={stock} /> : <Filings stock={stock} />}
    </Panel>
  );
}
