import type { Alert } from '../../api/types';
import { kst } from '../../format';

export interface AlertDay {
  /** "2026-12-24" */
  day: string;
  alerts: Alert[];
}

/** 알림을 날마다 묶는다. 받은 순서(최신부터)를 지킨다 */
export function byDay(alerts: readonly Alert[]): AlertDay[] {
  const days: AlertDay[] = [];
  for (const alert of alerts) {
    const { day } = kst(alert.t);
    if (days.at(-1)?.day !== day) days.push({ day, alerts: [] });
    days.at(-1)!.alerts.push(alert);
  }
  return days;
}
