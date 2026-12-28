import { Link } from 'react-router';
import type { Reason as ReasonData } from '../../api/types';
import { Icon } from '../../ui';
import styles from './Reason.module.css';
import { whereTo } from './whereTo';

interface ReasonProps {
  reason: ReasonData;
  symbol: string;
}

/** 그날 이 종목과 업종에 함께 있던 일 하나. 뉴스와 공시는 원문으로, 원문이 없으면 이 종목의 뉴스·공시 목록으로 이어진다 */
export function Reason({ reason, symbol }: ReasonProps) {
  const to = whereTo(reason, symbol);
  return (
    <p className={styles.reason}>
      <span className={styles.label}>{reason.label}</span>
      {to === null ? reason.text
        : to.outside ? (
          <a href={to.href} target="_blank" rel="noreferrer">
            {reason.text} <Icon name="external" size={13} label="새 창에서 열기" />
          </a>
        ) : <Link to={to.href}>{reason.text}</Link>}
    </p>
  );
}
