import { useEffect } from "react";
import { Link } from "@/components/link";
import { Icon } from "@/components/Icon";
import { classes, PopoverButton, Problem, Skeleton } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { agoLabel } from "@/lib/clock";
import { invalidate, setQueryData, useQuery } from "@/lib/query";
import { useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { Alert } from "@/lib/types";
import { useUser } from "@/lib/user";
import { KEYS, unreadAlerts } from "@/lib/user-socket";

export interface AlertsAnswer { alerts: Alert[]; unread: number; more: boolean }

export function useAlerts() {
  const user = useUser();
  const query = useQuery<AlertsAnswer>(user ? KEYS.alerts : null, () => api.get<AlertsAnswer>(KEYS.alerts, { limit: 50 }), { fresh: 5_000 });
  useEffect(() => {
    if (query.data) unreadAlerts.set(query.data.unread);
    else if (user === null) unreadAlerts.set(0);
  }, [query.data, user]);
  return query;
}

export async function markRead(which: { ids: number[] } | { all: true }): Promise<void> {
  try {
    const { unread } = await api.post<{ unread: number }>(`${KEYS.alerts}/read`, which);
    unreadAlerts.set(unread);
    setQueryData<AlertsAnswer>(KEYS.alerts, (now) => now && {
      ...now, unread, alerts: now.alerts.map((alert) => ("all" in which || which.ids.includes(alert.id) ? { ...alert, read: true } : alert)),
    });
    invalidate((key) => key.startsWith(`${KEYS.alerts}?`));
  } catch (error) {
    showToast(reasonOf(error), "bad");
  }
}

export function AlertRow({ alert, onOpen }: { alert: Alert; onOpen?: () => void }) {
  const inside = (
    <>
      <span className={classes("alert-dot", !alert.read && "new")} />
      <span className="grow">
        <strong>{alert.title}</strong>
        {alert.body && <span className="soft">{alert.body}</span>}
        <small className="muted">{agoLabel(alert.t)}</small>
      </span>
    </>
  );
  const open = () => {
    if (!alert.read) void markRead({ ids: [alert.id] });
    onOpen?.();
  };
  return alert.link
    ? <Link className="alert-row" to={alert.link} onClick={open}>{inside}</Link>
    : <button type="button" className="alert-row" onClick={open}>{inside}</button>;
}

export function AlertBell() {
  const unread = useStore(unreadAlerts);
  useAlerts();
  return (
    <PopoverButton
      label={unread ? `알림. 읽지 않은 것 ${unread}개` : "알림"} align="right" width={380} buttonClass="icon-button large bell" className="alerts-panel"
      button={<><Icon name="bell" />{unread > 0 && <span className="unread">{unread > 99 ? "99+" : unread}</span>}</>}
    >
      {(close) => <AlertPanel close={close} />}
    </PopoverButton>
  );
}

function AlertPanel({ close }: { close: () => void }) {
  const user = useUser();
  const query = useAlerts();
  const unread = useStore(unreadAlerts);
  return (
    <>
      <div className="menu-head">
        <h2>알림</h2>
        {unread > 0 && <button type="button" className="text-button" onClick={() => void markRead({ all: true })}>모두 읽음</button>}
      </div>
      {!user && <div className="empty"><strong>로그인하면 알림을 받아요</strong><span>체결, 전략, 백테스트가 끝난 것을 알려 드려요.</span></div>}
      {user && query.data?.alerts.length === 0 && <div className="empty"><strong>알림이 없어요</strong><span>체결되거나 백테스트가 끝나면 여기에 모여요.</span></div>}
      {user && !query.data && (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <div className="card-pad"><Skeleton rows={4} height={36} /></div>)}
      <div className="alert-list">{query.data?.alerts.slice(0, 12).map((alert) => <AlertRow key={alert.id} alert={alert} onOpen={close} />)}</div>
      {user && (query.data?.alerts.length ?? 0) > 0 && <Link className="menu-foot" to="/my/alerts" onClick={close}>모두 보기</Link>}
    </>
  );
}
