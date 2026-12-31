import { useUnopened } from '../../../state/status';
import { Change } from '../../../ui';

/** 관계의 종목과 테마 옆에 적는 등락률. 정규장이 처음 열리기 전에는 어느 종목에도 아직 없으므로 "시세 없음"이라고 하지 않는다 */
export function Moved({ change }: { change: number | null }) {
  const unopened = useUnopened();
  if (change !== null) return <Change pct={change} />;
  return unopened ? null : <small>시세 없음</small>;
}
