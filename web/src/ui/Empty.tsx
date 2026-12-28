import { useState, type ReactNode } from 'react';
import { ApiError, isUnlinked, type ApiState } from '../api/client';
import { Button } from './Button';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import styles from './Empty.module.css';

export interface EmptyProps {
  icon?: IconName;
  title: string;
  /** 다음에 무엇을 하면 되는지 한 문장 */
  text?: ReactNode;
  /** 그 일을 하는 버튼 */
  action?: ReactNode;
  className?: string;
}

/** 보여 줄 것이 없을 때 */
export function Empty({ icon, title, text, action, className }: EmptyProps) {
  return (
    <div className={cx(styles.empty, className)}>
      {icon && <Icon name={icon} size={28} className={styles.icon} />}
      <p className={styles.title}>{title}</p>
      {text && <p className={styles.text}>{text}</p>}
      {action && <div className={styles.action}>{action}</div>}
    </div>
  );
}

export interface ErrorBoxProps {
  error: ApiError | string;
  /** 주면 다시 시도 버튼이 나온다. 보통 useApi 의 reload 이고, 돌려준 Promise 가 끝날 때까지 기다리는 표시가 나온다 */
  onRetry?: () => unknown;
  className?: string;
}

/** 읽지 못했을 때. 서버가 준 문장을 그대로 보여 주고 다시 시도하게 한다 */
export function ErrorBox({ error, onRetry, className }: ErrorBoxProps) {
  const [busy, setBusy] = useState(false);
  const unlinked = isUnlinked(error); // 받을 곳이 없는 값이다. 다시 해도 같으므로 버튼을 두지 않는다
  function retry() {
    setBusy(true);
    void Promise.resolve(onRetry?.()).finally(() => setBusy(false));
  }
  return (
    <div role="alert" className={cx(styles.empty, className)}>
      {!unlinked && <Icon name="warning" size={28} className={styles.bad} />}
      <p className={styles.title}>{typeof error === 'string' ? error : error.message}</p>
      {onRetry && !unlinked && (
        <Button size="s" icon="refresh" className={styles.action} busy={busy} onClick={retry}>
          다시 시도
        </Button>
      )}
    </div>
  );
}

export interface LoadedProps<T> {
  /** useApi 나 useAccount 처럼 읽기 훅이 돌려준 것 */
  from: Pick<ApiState<T>, 'data' | 'error'> & { reload?: () => unknown };
  /** 처음 읽는 동안. 다 읽은 화면과 같은 크기로 만든다 */
  skeleton: ReactNode;
  children: (data: T) => ReactNode;
}

/** 읽는 중, 실패, 성공을 나눠 그린다. 한 번 읽은 뒤에 다시 읽다가 실패하면 있던 값을 계속 보여 준다 */
export function Loaded<T>({ from, skeleton, children }: LoadedProps<T>) {
  if (from.data !== undefined) return children(from.data);
  if (from.error) return <ErrorBox error={from.error} onRetry={from.reload} />;
  return skeleton;
}
