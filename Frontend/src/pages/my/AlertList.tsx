import { Empty, Loaded } from "@/components/ui";
import { dayLabel, dayOf } from "@/lib/clock";
import { usePaged } from "@/lib/paged";
import { useStore } from "@/lib/store";
import type { Alert } from "@/lib/types";
import { unreadAlerts } from "@/lib/user-socket";
import { AlertRow, markRead } from "@/shell/Alerts";

/** 알림을 날짜별로 보여 준다(FE-MY-04). */
export function AlertList() {
  const { items, more, busy, loadMore, query } = usePaged<Alert>("/api/alerts", { limit: 40 }, ({ alerts }: { alerts: Alert[] }) => alerts, (alert) => alert.id);
  const unread = useStore(unreadAlerts);
  const days = new Map<string, Alert[]>();
  for (const alert of items) days.set(dayOf(alert.t), [...(days.get(dayOf(alert.t)) ?? []), alert]);
  return (
    <section className="card card-pad alerts-card">
      <div className="card-head">
        <h2>알림</h2>{unread > 0 && <span className="muted small-text">읽지 않은 것 {unread}개</span>}<span className="grow" />
        <button type="button" className="button small" disabled={unread === 0} onClick={() => void markRead({ all: true })}>모두 읽음</button>
      </div>
      <Loaded query={query} rows={6}>
        {() => (items.length === 0 ? <Empty title="알림이 없어요" icon="bell">체결, 전략, 백테스트, 막힌 주문을 여기에 모아요.</Empty> : (
          <>
            {[...days].map(([day, alerts]) => (
              <section key={day}>
                <h3>{dayLabel(day)}</h3>
                {alerts.map((alert) => <AlertRow key={alert.id} alert={alert} />)}
              </section>
            ))}
            {more && <button type="button" className="button small more" disabled={busy} onClick={loadMore}>옛 알림 더 보기</button>}
          </>
        ))}
      </Loaded>
    </section>
  );
}
