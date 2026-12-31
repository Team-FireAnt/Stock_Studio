import { api, reasonOf } from "./api";
import { peekQueryData, setQueryData, useQuery } from "./query";
import { showToast } from "./toast";
import { useUser } from "./user";
import { KEYS } from "./user-socket";

interface Watchlist { codes: string[] }

export const WATCHLIST_LIMIT = 200;

export function useWatchlist() {
  const user = useUser();
  const query = useQuery<Watchlist>(user ? KEYS.watchlist : null, () => api.get<Watchlist>(KEYS.watchlist), { fresh: 30_000, persist: true });
  return { codes: query.data?.codes ?? NONE, query };
}
const NONE: string[] = [];

/** 화면을 먼저 바꾸고 서버에 저장한다. 저장하지 못하면 되돌린다. */
export async function saveWatchlist(codes: string[]): Promise<void> {
  const before = peekQueryData<Watchlist>(KEYS.watchlist);
  setQueryData<Watchlist>(KEYS.watchlist, { codes });
  try {
    await api.put(KEYS.watchlist, { codes });
  } catch (error) {
    if (before) setQueryData<Watchlist>(KEYS.watchlist, before);
    showToast(reasonOf(error), "bad");
  }
}

export function toggleWatch(code: string): Promise<void> {
  const now = peekQueryData<Watchlist>(KEYS.watchlist)?.codes ?? [];
  if (!now.includes(code) && now.length >= WATCHLIST_LIMIT) {
    showToast(`관심 종목은 ${WATCHLIST_LIMIT}개까지 담을 수 있어요.`, "warn");
    return Promise.resolve();
  }
  return saveWatchlist(now.includes(code) ? now.filter((item) => item !== code) : [code, ...now]);
}
