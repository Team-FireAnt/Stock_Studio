import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { useChannel } from '../api/live';
import type { Alert } from '../api/types';
import { hm, kst, mdhm } from '../format';
import { readAlerts, reloadAlerts, useAlerts } from '../state/alerts';
import { useStatus } from '../state/status';
import { toast } from '../state/toast';
import { Empty, Icon, IconButton, Loaded, Popover, Skeleton, type IconName } from '../ui';
import styles from './Alerts.module.css';

const ICON: Record<Alert['level'], IconName> = { info: 'info', good: 'check', warn: 'warning', bad: 'warning' };

/** 상단의 종. 안 읽은 알림의 수를 보여 주고, 새 알림이 오면 화면 아래에도 잠깐 띄운다 */
export function Alerts() {
  const navigate = useNavigate();
  const unread = useAlerts().data?.filter((a) => !a.read).length ?? 0;

  useChannel('alerts', ({ title, text, level, link }) =>
    toast({ title, text, level, action: link ? { label: '보기', onClick: () => void navigate(link) } : undefined }),
  );

  return (
    <div className={styles.bell}>
      <Popover
        label="알림" align="end" className={styles.panel}
        trigger={(props) => <IconButton {...props} icon="bell" label={unread ? `알림, 안 읽은 것 ${unread}개` : '알림'} />}
      >
        {(close) => <AlertList close={close} />}
      </Popover>
      {unread > 0 && (
        <span aria-hidden className={styles.count}>
          {unread > 99 ? '99+' : unread}
        </span>
      )}
    </div>
  );
}

function AlertList({ close }: { close: () => void }) {
  const alerts = useAlerts();
  // 열자마자 모두 읽은 것이 되지만, 어느 것이 새로 온 것인지는 닫을 때까지 점으로 남겨 둔다
  const [seen] = useState(() => new Set(alerts.data?.filter((a) => a.read).map((a) => a.id)));
  useEffect(() => {
    readAlerts();
    return readAlerts;
  }, []);

  return (
    <>
      <h2 className={styles.title}>알림</h2>
      <Loaded from={{ ...alerts, reload: reloadAlerts }} skeleton={<Bones />}>
        {(list) =>
          list.length === 0 ? (
            <Empty icon="bell" title="아직 알림이 없어요" text="전략이 사고팔거나, 전략에 적은 알림 조건이 맞으면 여기에 쌓여요." />
          ) : (
            <ul>
              {list.map((a) => (
                <Item key={a.id} alert={a} fresh={!seen.has(a.id)} close={close} />
              ))}
            </ul>
          )
        }
      </Loaded>
    </>
  );
}

interface ItemProps {
  alert: Alert;
  /** 이 목록을 열기 전에는 읽지 않은 것 */
  fresh: boolean;
  close: () => void;
}

function Item({ alert: { t, level, title, text, link }, fresh, close }: ItemProps) {
  const today = useStatus();
  const body = (
    <>
      <Icon name={ICON[level]} className={styles[level]} />
      <span className={styles.text}>
        <strong>{title}</strong>
        <span>{text}</span>
        <time>{today && kst(t).day === kst(today.now).day ? hm(t) : mdhm(t)}</time>
      </span>
      {fresh && <span role="img" aria-label="새 알림" className={styles.dot} />}
    </>
  );
  return (
    <li>
      {link ? (
        <Link to={link} className={styles.item} onClick={close}>
          {body}
        </Link>
      ) : (
        <div className={styles.item}>{body}</div>
      )}
    </li>
  );
}

const Bones = () => (
  <div className={styles.bones}>
    {[0, 1, 2].map((i) => (
      <Skeleton key={i} height={52} />
    ))}
  </div>
);
