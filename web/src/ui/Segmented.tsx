import { useId, type ReactNode } from 'react';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import styles from './Segmented.module.css';
import { useSelectedShown } from './useSelectedShown';

export interface SegmentedProps<T extends string> {
  /** 무엇을 고르는지. 화면 낭독기가 읽는다 */
  label: string;
  value: T;
  onChange: (value: T) => void;
  options: readonly { value: T; label: ReactNode; icon?: IconName; disabled?: boolean }[];
  /** 높이. s 32px, m 40px */
  size?: 's' | 'm';
  /** 놓인 자리의 폭을 똑같이 나눠 채운다 */
  wide?: boolean;
  className?: string;
}

/** 둘에서 여섯 개쯤 가운데 하나를 바로 고른다. 좌우 화살표로도 바뀐다 */
export function Segmented<T extends string>({
  label, value, onChange, options, size = 'm', wide, className,
}: SegmentedProps<T>) {
  const name = useId();
  const group = useSelectedShown<HTMLDivElement>(value);
  return (
    <div
      ref={group} role="radiogroup" aria-label={label}
      className={cx(styles.group, styles[size], wide && styles.wide, className)}
    >
      {options.map((o) => (
        <label key={o.value} className={styles.option}>
          <input
            type="radio" className="sr-only" name={name} value={o.value}
            checked={o.value === value} disabled={o.disabled} onChange={() => onChange(o.value)}
          />
          {o.icon && <Icon name={o.icon} size={18} />}
          {o.label}
        </label>
      ))}
    </div>
  );
}
