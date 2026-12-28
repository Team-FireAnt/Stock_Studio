import type { ReactNode } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import styles from './Help.module.css';

type HelpProps = { text: string; className?: string } & (
  /** ⓘ 만 그린다. label 은 화면 낭독기가 읽는 이름. "최대 낙폭 설명" */
  | { label: string; children?: undefined; plain?: undefined }
  /** 낱말과 ⓘ 를 함께 누른다. plain 은 ⓘ 대신 점선 밑줄이라 표 머리처럼 폭이 빠듯한 자리에 쓴다 */
  | { children: ReactNode; label?: undefined; plain?: boolean }
);

/** 낱말의 뜻. 마우스를 올리거나 초점을 두면 뜨고, 누르면 다시 누를 때까지 남는다. 뜨고 닫히는 일은 TooltipHost 가 한다 */
export function Help({ text, label, children, plain, className }: HelpProps) {
  return (
    <button
      type="button" data-tip={text} data-help aria-label={label}
      className={cx(styles.help, label !== undefined && styles.alone, plain && styles.plain, className)}
    >
      {children}
      {!plain && <Icon name="info" size={14} />}
    </button>
  );
}
