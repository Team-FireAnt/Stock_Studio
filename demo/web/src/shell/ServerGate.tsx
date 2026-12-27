import { useEffect, type ReactNode } from 'react';
import { useLiveState } from '../api/live';
import { reloadStatus, useStatus } from '../state/status';
import { Logo } from './Logo';
import styles from './ServerGate.module.css';

/**
 * 처음부터 서버에 닿지 못했으면 빈 틀 대신 기다리는 화면을 보여 준다.
 * 이어지는 순간 안쪽을 새로 그리므로, 그동안 실패한 요청이 하나도 남지 않는다.
 */
export function ServerGate({ children }: { children: ReactNode }) {
  const live = useLiveState();
  const status = useStatus();
  return live === 'lost' && !status ? <Waiting /> : children;
}

function Waiting() {
  // 이 화면이 사라지는 때가 곧 서버와 이어진 때다
  useEffect(() => () => void reloadStatus(), []);
  return (
    <main className={styles.waiting}>
      <Logo size={44} />
      <h1>서버를 기다리고 있어요</h1>
      <p>
        <code>demo</code> 폴더의 서버가 켜져 있는지 확인해 주세요. 서버가 켜지면 화면이 저절로 이어져요.
      </p>
    </main>
  );
}
