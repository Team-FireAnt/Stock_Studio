import { api } from '../api/client';
import { listen } from '../api/live';
import type { Account } from '../api/types';
import { shared } from './shared';

const account = shared<Account>('/account', (set) => listen('account', set));

/** 모의 계좌. 체결되거나 보유 종목의 가격이 바뀌면 저절로 바뀐다 */
export const useAccount = account.use;
export const reloadAccount = account.reload;
/** 주문이나 초기화의 응답으로 받은 계좌를 바로 보여 줄 때 쓴다 */
export const setAccount = account.set;

/** 지금 계좌를 한 번 읽는다. 아무 화면도 계좌를 보고 있지 않으면 채널이 끊겨 있어서 갖고 있던 값이 옛것일 수 있다 */
export async function readAccount(): Promise<Account> {
  const now = await api.get<Account>('/account');
  setAccount(now);
  return now;
}
