import { Link } from 'react-router';
import type { Alert } from '../../api/types';
import { hm, kst, longDay } from '../../format';
import { readAlerts, reloadAlerts, useAlerts } from '../../state/alerts';
import { useStatus } from '../../state/status';
import { Button, Empty, Icon, Loaded, Panel, Skeleton, type IconName } from '../../ui';
import { byDay } from './alertDays';
import styles from './AlertsTab.module.css';
import { Slack } from './Slack';

/** 받은 알림을 날마다 묶어 보여 준다 */
export function AlertsTab() {
  const alerts = useAlerts();
  const unread = alerts.data?.filter((a) => !a.read).length ?? 0;
  return (
    <div className={styles.columns}>
      <Panel
        title="받은 알림" sub={unread > 0 && `안 읽은 것 ${unread}개`} flush
        actions={unread > 0 && <Button size="s" onClick={readAlerts}>모두 읽음으로 바꾸기</Button>}
      >
        <Loaded from={{ ...alerts, reload: reloadAlerts }} skeleton={<Bones />}>
          {(list) =>
            list.length === 0 ? (
              <Empty
                icon="bell" title="아직 받은 알림이 없어요" className={styles.empty}
                text="주문이 체결되거나, 한도에 닿거나, 전략에 적은 알림 조건이 맞으면 여기에 쌓여요."
              />
            ) : (
              <Days alerts={list} />
            )
          }
        </Loaded>
      </Panel>
      <Slack />
    </div>
  );
}

/** 서버가 주는 가장 많은 알림. 더 옛것은 볼 수 없다 */
const MOST = 100;

function Days({ alerts }: { alerts: readonly Alert[] }) {
  const now = useStatus()?.now;
  const today = now === undefined ? null : kst(now).day;
  return (
    <div className={styles.days}>
      {byDay(alerts).map(({ day, alerts: list }) => (
        <section key={day} aria-label={longDay(day)}>
          <h3>{day === today ? `오늘 ${longDay(day)}` : longDay(day)}</h3>
          <ul>{list.map((a) => <Row key={a.id} alert={a} />)}</ul>
        </section>
      ))}
      {alerts.length >= MOST && <p className={styles.end}>최근 {MOST}개까지 보여요.</p>}
    </div>
  );
}

const LEVEL: Record<Alert['level'], { icon: IconName; name: string }> = {
  info: { icon: 'info', name: '소식' },
  good: { icon: 'check', name: '좋은 소식' },
  warn: { icon: 'warning', name: '주의' },
  bad: { icon: 'warning', name: '나쁜 소식' },
};

function Row({ alert: { t, level, title, text, link, read } }: { alert: Alert }) {
  const { icon, name } = LEVEL[level];
  const body = (
    <>
      <Icon name={icon} label={name} className={styles[level]} />
      <span className={styles.text}>
        <strong>
          {title}
          {!read && <i role="img" aria-label="안 읽음" className={styles.dot} />}
        </strong>
        {text}
      </span>
      <time>{hm(t)}</time>
      {link && <Icon name="chevron-right" size={18} className={styles.go} />}
    </>
  );
  return <li>{link ? <Link to={link} className={styles.row}>{body}</Link> : <div className={styles.row}>{body}</div>}</li>;
}

const Bones = () => (
  <div className={styles.bones}>
    {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={44} />)}
  </div>
);
