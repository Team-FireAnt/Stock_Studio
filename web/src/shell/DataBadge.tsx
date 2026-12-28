import { Link } from 'react-router';
import { useStatus } from '../state/status';
import { Skeleton } from '../ui';
import styles from './DataBadge.module.css';

/** 지금 보는 숫자가 어디서 왔는지. 파일의 지난 시세를 지금 시세로 착각하지 않게 어느 화면에서나 상단에 보인다 */
export function DataBadge() {
  const status = useStatus();
  if (!status) return <Skeleton width={180} height={28} />;
  const parts = status.label.split(' · ');
  return (
    <Link to="/data" aria-label={status.label} className={styles.badge}>
      {/* 여러 날이면 물결표 뒤에서도 줄을 바꿀 수 있게 폭이 없는 빈칸을 넣는다 */}
      {parts.map((part, i) => <span key={part}>{i < parts.length - 1 ? `${part} · ` : part.replace('~', '~\u200b')}</span>)}
    </Link>
  );
}
