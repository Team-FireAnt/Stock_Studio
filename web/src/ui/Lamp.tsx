import { cx } from './cx';
import { Icon } from './Icon';
import styles from './Lamp.module.css';

/**
 * 조건의 신호등. 켜짐은 채운 동그라미와 체크, 꺼짐은 빈 동그라미, 아직 값이 없으면(null) 점선 동그라미다.
 * 화면 낭독기는 읽지 않으므로 옆에 "켜짐" 같은 낱말을 함께 둔다.
 */
export function Lamp({ state, small }: { state: boolean | null; small?: boolean }) {
  return (
    <span
      aria-hidden
      className={cx(styles.lamp, state && styles.on, state === null && styles.none, small && styles.small)}
    >
      {state && <Icon name="check" size={small ? 12 : 14} />}
    </span>
  );
}
