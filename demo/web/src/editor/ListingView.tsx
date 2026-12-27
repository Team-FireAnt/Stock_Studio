import type { CompileOut } from '../api/types';
import { Empty, Skeleton } from '../ui';
import styles from './ListingView.module.css';

/** 컴퓨터가 실제로 실행하는 명령들. 궁금한 사람만 연다 */
export function ListingView({ result }: { result: CompileOut | null }) {
  if (!result) return <Skeleton height={160} />;
  if (!result.listing) return <Empty icon="code" title="아직 만들지 못했어요" text="오류를 모두 고치면 실행할 명령이 여기에 나와요." />;
  return (
    <pre className={styles.listing} tabIndex={0} role="region" aria-label="실행할 명령 목록">
      {result.listing}
    </pre>
  );
}
