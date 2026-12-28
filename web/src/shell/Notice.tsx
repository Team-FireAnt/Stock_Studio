import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { heardUntil, useLink, useNow, useStatus } from '../state/status';
import { Icon } from '../ui';
import { noticeText } from './noticeText';
import styles from './Notice.module.css';

const PATIENCE_MS = 1_500; // 잠깐 끊겼다가 바로 이어지는 일까지 알리지는 않는다

/** 화면의 숫자가 멈췄을 때 상단 메뉴 아래에 나오는 한 줄. 다시 이어지면 저절로 사라진다 */
export function Notice() {
  const link = useLink();
  const lost = link === 'lost';
  const [waited, setWaited] = useState(false);
  const now = useNow();
  const received = useStatus()?.feed.last_recv;

  useEffect(() => {
    if (!lost) return setWaited(false);
    const timer = setTimeout(() => setWaited(true), PATIENCE_MS);
    return () => clearTimeout(timer);
  }, [lost]);

  const text = lost && !waited ? null : noticeText({ link, heard: heardUntil(), received, now });
  return (
    <div role="status">
      {text && (
        <div data-notice className={styles.notice}>
          <Icon name="warning" size={18} />
          <p>{text}</p>
          {!lost && <Link to="/data">데이터 상태</Link>}
        </div>
      )}
    </div>
  );
}
