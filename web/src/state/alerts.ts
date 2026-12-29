import { api } from '../api/client';
import { listen } from '../api/live';
import type { Alert } from '../api/types';
import { shared } from './shared';
import { toastError } from './toast';

/** 서버가 다시 켜지면 번호가 처음부터 다시 시작할 수 있어서 시각도 함께 본다 */
const has = (list: readonly Alert[], one: Alert) => list.some((a) => a.id === one.id && a.t === one.t);

const alerts = shared<Alert[]>(
  '/alerts',
  // 막 읽은 목록에 이미 들어 있는 알림이 채널로도 올 수 있다
  (set) =>
    listen('alerts', (next) =>
      set((list = []) => (has(list, next) ? list : [next, ...list]))),
  // 읽는 사이에 채널로 온 알림은 그 목록에 없을 수 있다. 그 전부터 갖고 있던 것은 서버의 목록을 따른다
  (list, held = [], before = []) => [...held.filter((a) => !has(before, a) && !has(list, a)), ...list],
);

/** 최근 알림. 새 것이 앞에 온다 */
export const useAlerts = alerts.use;
export const reloadAlerts = alerts.reload;

/** 모두 읽은 것으로 바꾼다 */
export function readAlerts() {
  if (!alerts.get()?.some((a) => !a.read)) return;
  alerts.set((list) => list?.map((a) => (a.read ? a : { ...a, read: true })));
  api.post('/alerts/read').catch((e: unknown) => {
    toastError(e);
    void alerts.reload();
  });
}
