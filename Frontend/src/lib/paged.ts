import { useEffect, useRef, useState } from "react";
import { api, reasonOf, withParams, type Params } from "./api";
import { peekQueryData, useQuery, type QueryOptions } from "./query";
import { showToast } from "./toast";

interface Read<Item> { items: Item[]; more: boolean; known: boolean }

/**
 * 새 것부터 나눠 받는 목록. 이어 받은 뒤에는 보이는 만큼을 모두 다시 읽는다. 첫 쪽만 다시 읽으면 새 것에 밀려난 줄이 빠지고,
 * 옛 주문의 상태가 낡는다.
 *
 * `listOf`는 답에서 목록을 꺼내고, 받는 곳이 없으면 null이다(`known`이 거짓이 된다). `idOf`는 서버의 `before`에 넣는 값이다.
 */
export function usePaged<Item>(
  path: string | null, params: Params & { limit: number }, listOf: (answer: never) => Item[] | null, idOf: (item: Item) => number, options: QueryOptions = { fresh: 3_000 },
) {
  const size = params.limit;
  const key = path && `${withParams(path, params)}#list`;
  const [asked, setAsked] = useState<{ key: string | null; count: number }>({ key, count: size });
  // 다른 화면에 갔다가 돌아오면 보던 만큼 이어서 보여 준다.
  const count = asked.key === key ? asked.count : Math.max(size, (key && peekQueryData<Read<Item>>(key)?.items.length) || 0);
  const query = useQuery<Read<Item>>(key, async () => {
    const items: Item[] = [];
    for (;;) {
      const last = items.at(-1);
      const answer = await api.get<{ more: boolean }>(path!, last === undefined ? params : { ...params, before: idOf(last) });
      const page = listOf(answer as never);
      if (page === null) return { items, more: false, known: items.length > 0 };
      items.push(...page);
      if (!answer.more || page.length === 0) return { items, more: false, known: true };
      if (items.length >= count) return { items, more: true, known: true };
    }
  }, options);

  const { data, error, loading, reload } = query;
  const waiting = useRef(false); // 사람이 눌러서 기다리는 중인지
  useEffect(() => {
    if (asked.key === key && waiting.current) void reload();
  }, [asked, key, reload]);
  useEffect(() => {
    if (error && waiting.current) showToast(reasonOf(error), "bad");
    waiting.current = false;
  }, [data, error]);

  const items = data?.items ?? [];
  const busy = loading && items.length < count && data !== undefined;
  const loadMore = () => {
    if (busy) return;
    waiting.current = true;
    setAsked({ key, count: items.length + size });
  };
  return { items, more: data?.more ?? false, known: data?.known ?? true, busy, loadMore, query };
}
