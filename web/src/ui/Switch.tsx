import { useId, type ComponentProps, type ReactNode } from 'react';
import { cx } from './cx';
import styles from './Switch.module.css';

export interface SwitchProps extends Omit<ComponentProps<'input'>, 'type' | 'role' | 'checked' | 'onChange' | 'size'> {
  /** 켜면 어떻게 되는지. "장이 끝나면 모두 팔기" */
  label: string;
  /** 이름을 화면에서 감춘다. 옆에 있는 글자로 뜻이 분명할 때만 */
  hideLabel?: boolean;
  hint?: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
}

/** 누르면 바로 적용되는 켜고 끄기. 이름은 왼쪽, 스위치는 오른쪽 끝에 놓인다 */
export function Switch({ label, hideLabel, hint, checked, onChange, className, ...input }: SwitchProps) {
  const id = useId();
  return (
    <label className={cx(styles.switch, className)}>
      <span className={hideLabel ? 'sr-only' : styles.text}>
        {label}
        {hint && (
          <span id={id} className={styles.hint}>
            {hint}
          </span>
        )}
      </span>
      <input
        {...input} type="checkbox" role="switch" className={styles.track}
        aria-label={label} aria-describedby={hint ? id : undefined}
        checked={checked} onChange={(e) => onChange(e.target.checked)}
      />
    </label>
  );
}
