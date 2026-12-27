import { Panel } from '../../../ui';
import { Board } from './Board';

export const NOTICE = '여기 의견은 투자 조언이 아니에요. 이 서버를 여는 사람은 모두 글을 볼 수 있어요.';

/** 커뮤니티 탭 */
export const CommunityTab = ({ symbol }: { symbol: string }) => (
  <Panel title="커뮤니티" sub={NOTICE}>
    <Board key={symbol} symbol={symbol} />
  </Panel>
);
