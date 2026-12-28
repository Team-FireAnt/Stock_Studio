import { expect, it } from 'vitest';
import type { Post } from '../../../api/types';
import { limitFor, more, next, type Feed } from './feed';

const post = (id: number, likes = 0): Post => ({
  id, likes, symbol: '000660', name: '개미', text: `글 ${id}`, t: id, comments: 0, liked: false, mine: false,
});
const read = (...posts: Post[]) => ({ posts, total: posts.length });
/** 읽은 것보다 글이 더 있다 */
const partOf = (total: number, posts: Post[]) => ({ posts, total });
/** from 부터 하나씩 작아지는 번호의 글 count 개 */
const down = (from: number, count: number) => Array.from({ length: count }, (_, i) => post(from - i));
const ids = (feed: Feed) => feed.posts.map((p) => p.id);
const range = (from: number, to: number) => Array.from({ length: from - to + 1 }, (_, i) => from - i);

it('처음에는 20개만 보여 주고, 더 보기는 읽어 둔 것으로 바로 늘린다', () => {
  expect(limitFor(undefined)).toBe(40);
  const first = next(undefined, 'new', read(...down(50, 40)));
  expect(ids(first)).toEqual(range(50, 31));
  const second = more(first);
  expect(ids(second)).toEqual(range(50, 11));
  expect(limitFor(second)).toBe(60);
});

it('새 글이 와도 보던 마지막 글이 밀려나지 않는다', () => {
  const feed = next(next(undefined, 'new', read(...down(50, 40))), 'new', read(...down(52, 40)));
  expect(ids(feed)).toEqual(range(52, 31));
  expect(ids(more(feed))).toEqual(range(52, 13));
});

it('지운 글은 사라지고 그 자리는 다음 글이 채운다', () => {
  const feed = next(undefined, 'new', read(...down(50, 40)));
  expect(ids(next(feed, 'new', read(...down(50, 40).filter((p) => p.id !== 45))))).toEqual(range(50, 30).filter((id) => id !== 45));
});

it('인기순에서 좋아요가 바뀌면 수만 고치고 차례는 둔다', () => {
  const feed = next(undefined, 'likes', read(post(1, 5), post(2, 3), post(3, 0)));
  const after = next(feed, 'likes', read(post(3, 6), post(1, 5), post(4, 4), post(2, 3)));
  expect(ids(after)).toEqual([1, 4, 2, 3]);
  expect(after.posts.map((p) => p.likes)).toEqual([5, 4, 3, 6]);
});

it('정렬을 바꾸면 읽은 차례로 새로 만든다', () => {
  const feed = more(next(undefined, 'new', read(...down(50, 40))));
  const likes = next(feed, 'likes', read(post(3, 9), post(50, 1), ...down(49, 30)));
  expect(ids(likes)).toEqual([3, 50, ...range(49, 32)]);
});

it('서버가 주는 200개보다 많이 읽으려고 하지 않는다', () => {
  let feed = next(undefined, 'new', read(...down(300, 200)));
  for (let i = 0; i < 12; i++) feed = more(feed);
  expect(feed.posts).toHaveLength(200);
  expect(limitFor(feed)).toBe(200);
});

it('새 글이 한꺼번에 많이 와서 읽은 것이 보던 글까지 닿지 않으면, 보던 것을 두고 끝까지 다시 읽는다', () => {
  const feed = next(undefined, 'new', read(...down(22, 22)));
  const short = next(feed, 'new', partOf(53, down(53, 40)));
  expect(ids(short)).toEqual(range(22, 3));
  expect(limitFor(short)).toBe(200);
  const after = next(short, 'new', read(...down(53, 53)));
  expect(ids(after)).toEqual(range(53, 3));
  expect(after.deleted).toEqual([]);
  expect(limitFor(after)).toBe(80);
});

it('인기순에서도 보던 글이 밀려나면 끝까지 다시 읽는다', () => {
  const feed = next(undefined, 'likes', read(post(1, 1), post(2)));
  const short = next(feed, 'likes', partOf(60, down(60, 40)));
  expect(ids(short)).toEqual([1, 2]);
  expect(limitFor(short)).toBe(200);
});

it('지운 글을 알려 준다. 200개 밖으로 밀려난 글은 지운 것이 아니다', () => {
  const feed = next(undefined, 'new', read(...down(300, 40)));
  expect(feed.deleted).toEqual([]);
  const after = next(feed, 'new', partOf(299, down(300, 41).filter((p) => p.id !== 290)));
  expect(after.deleted.map((p) => p.id)).toEqual([290]);
  expect(more(after).deleted).toEqual([]);
  const pushed = next(feed, 'new', partOf(600, down(600, 200)));
  expect(pushed.deleted).toEqual([]);
  expect(ids(pushed)).toEqual(range(600, 581));
});
