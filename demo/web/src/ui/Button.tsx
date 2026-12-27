import type { ComponentProps, ReactNode } from 'react';
import { Link, type LinkProps } from 'react-router';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import styles from './Button.module.css';

interface Blockable {
  /** 눌러도 아무 일이 없다. disabled 와 달리 초점을 잃지 않아서, 거듭 누르다가 끝에 닿는 버튼은 이것으로 막는다 */
  blocked?: boolean;
}

interface Look {
  /** primary 화면에서 가장 중요한 일 하나, normal 보통, quiet 바탕 없음, danger 지우기처럼 되돌릴 수 없는 일 */
  kind?: 'primary' | 'normal' | 'quiet' | 'danger';
  /** 높이. s 32px, m 40px, l 48px */
  size?: 's' | 'm' | 'l';
  icon?: IconName;
  /** 놓인 자리의 폭을 꽉 채운다 */
  wide?: boolean;
  className?: string;
  children: ReactNode;
}

const classOf = ({ kind = 'normal', size = 'm', wide, className }: Omit<Look, 'children'>) =>
  cx(styles.button, styles[kind], styles[size], wide && styles.wide, className);

export interface ButtonProps extends Look, Blockable, Omit<ComponentProps<'button'>, keyof Look> {
  /** 응답을 기다리는 동안. blocked 처럼 막히고 도는 표시가 나온다 */
  busy?: boolean;
}

export function Button({ kind, size, icon, wide, className, children, busy, blocked, onClick, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      aria-disabled={busy || blocked || undefined}
      onClick={busy || blocked ? (e) => e.preventDefault() : onClick}
      className={classOf({ kind, size, wide, className })}
    >
      {busy && <span className={styles.spinner} role="img" aria-label="기다리는 중" />}
      {icon && !busy && <Icon name={icon} size={18} />}
      {children}
    </button>
  );
}

export interface ButtonLinkProps extends Look, Omit<LinkProps, keyof Look> {}

/** 버튼처럼 보이는 링크. 다른 화면으로 갈 때는 Button 대신 이것을 쓴다 */
export function ButtonLink({ kind, size, icon, wide, className, children, ...rest }: ButtonLinkProps) {
  return (
    <Link {...rest} className={classOf({ kind, size, wide, className })}>
      {icon && <Icon name={icon} size={18} />}
      {children}
    </Link>
  );
}

type Rest = Omit<ComponentProps<'button'>, 'children' | 'aria-label' | 'aria-pressed'>;

export interface IconButtonProps extends Blockable, Rest {
  icon: IconName;
  /** 누르면 일어나는 일. 화면 낭독기가 읽고, 마우스를 올리면 뜬다 */
  label: string;
  /** 떠오르는 말이 label 보다 짧아야 할 때. 줄마다 있는 버튼은 label 에 무엇의 것인지까지 적는다 */
  tip?: string;
  /** 한 변. s 32px, m 40px */
  size?: 's' | 'm';
  /** 켜고 끄는 버튼이면 지금 켜져 있는지 */
  pressed?: boolean;
}

export function IconButton(
  { icon, label, tip = label, size = 'm', pressed, blocked, className, onClick, ...rest }: IconButtonProps,
) {
  return (
    <button
      type="button" {...rest} aria-label={label} aria-pressed={pressed} data-tip={tip}
      aria-disabled={blocked || undefined} onClick={blocked ? (e) => e.preventDefault() : onClick}
      className={cx(styles.icon, styles[size], className)}
    >
      <Icon name={icon} size={size === 's' ? 18 : 20} />
    </button>
  );
}
