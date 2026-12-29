import { useState } from 'react';
import { query } from '../../../api/client';
import type { Posts } from '../../../api/types';
import { limitFor, more, next, type Feed, type Sort } from './feed';
import { useFresh } from './useFresh';

/** 종목 하나의 글 목록. 다른 사람의 글도 저절로 들어온다 */
export function useFeed(symbol: string, sort: Sort) {
  const [feed, setFeed] = useState<Feed>();
  const path = `/community/${symbol}${query({ sort, limit: limitFor(feed) })}`;
  const { error, reload } = useFresh<Posts>(symbol, path, (read) => setFeed((prev) => next(prev, sort, read)));
  return {
    // 정렬을 바꾸면 새로 읽을 때까지 보던 것을 두고, 읽지 못하면 오류를 보여 준다
    data: feed?.sort === sort || !error ? feed : undefined,
    error,
    reload,
    more: () => setFeed((prev) => prev && more(prev)),
  };
}
