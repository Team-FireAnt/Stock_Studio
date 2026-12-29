import { ButtonLink, Panel } from '../../ui';
import { Board } from './community/Board';
import { NOTICE } from './community/CommunityTab';
import styles from './CommunityPanel.module.css';

/** 차트·주문 탭에 놓는 작은 커뮤니티 */
export const CommunityPanel = ({ symbol }: { symbol: string }) => (
  <Panel
    flush title="커뮤니티" className={styles.panel}
    actions={<ButtonLink kind="quiet" size="s" to={`/stock/${symbol}/community`}>모두 보기</ButtonLink>}
  >
    <Board key={symbol} symbol={symbol} compact />
    <p className={styles.notice}>{NOTICE}</p>
  </Panel>
);
