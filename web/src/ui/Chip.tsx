import type { ComponentProps, ReactNode } from 'react';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import styles from './Chip.module.css';

export interface ChipProps {
  /** on 켜짐·통과, warn 조심, bad 오류, up·down 오름·내림에만. 비우면 회색 */
  tone?: 'on' | 'warn' | 'bad' | 'up' | 'down';
  icon?: IconName;
  className?: string;
  children: ReactNode;
}

/** 상태나 갈래를 알리는 작은 글자. 누를 수 없다 */
export function Chip({ tone, icon, className, children }: ChipProps) {
  return (
    <span className={cx(styles.chip, tone && styles[tone], className)}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  );
}

export interface ChipButtonProps extends Omit<ComponentProps<'button'>, 'aria-pressed'> {
  /** 켜고 끄는 조건이면 지금 켜져 있는지 */
  selected?: boolean;
  icon?: IconName;
  /** 주면 오른쪽에 빼기 버튼이 붙는다 */
  onRemove?: () => void;
  /** 빼기 버튼의 이름. 비우면 "빼기" */
  removeLabel?: string;
}

/** 거르는 조건처럼 누르는 알약 모양 버튼 */
export function ChipButton({
  selected, icon, onRemove, removeLabel = '빼기', className, children, ...rest
}: ChipButtonProps) {
  return (
    <span className={cx(styles.press, selected && styles.selected, onRemove && styles.removable, className)}>
      <button type="button" {...rest} aria-pressed={selected}>
        {icon && <Icon name={icon} size={16} />}
        {children}
      </button>
      {onRemove && (
        <button type="button" aria-label={removeLabel} onClick={onRemove}>
          <Icon name="close" size={14} />
        </button>
      )}
    </span>
  );
}
