import type { Post, Posts } from '../../../api/types';

export type Sort = 'new' | 'likes';

/** 한 번에 더 보여 주는 글의 수 */
export const PAGE = 20;
/** 서버가 한 번에 주는 글의 최대 수 */
export const MOST = 200;

/** 화면에 있는 글 목록 */
export interface Feed {
  sort: Sort;
  posts: Post[];
  /** 적어도 이만큼은 보여 준다. 더 보기를 누르거나 새 글이 오면 늘어난다 */
  want: number;
  /** 마지막으로 읽은 것. 다음에 더 보여 줄 글까지 들어 있다 */
  read: Posts;
  /** 이번에 읽어 보니 지워져서 목록에서 뺀 글 */
  deleted: Post[];
  /** 읽은 것이 보던 글까지 닿지 않았다. 다음에는 끝까지 읽는다 */
  short: boolean;
}

/** 다음에 읽을 글의 수. 한 쪽을 더 읽어 두면 더 보기가 바로 열리고, 새 글이 와도 보던 마지막 글이 밀려나지 않는다 */
export const limitFor = (feed: Feed | undefined) =>
  feed?.short ? MOST : Math.min(MOST, (Math.ceil((feed?.want ?? PAGE) / PAGE) + 1) * PAGE);

/** 새로 읽은 것을 목록에 합친다. 정렬을 바꿨으면 처음부터 다시 만든다 */
export function next(feed: Feed | undefined, sort: Sort, read: Posts): Feed {
  if (feed?.sort !== sort) return { sort, posts: read.posts.slice(0, PAGE), want: PAGE, read, deleted: [], short: false };
  const { deleted, pushed } = missing(feed, read);
  // 연결이 끊긴 사이에 새 글이 많이 왔다. 이대로 합치면 댓글을 쓰던 글까지 사라지므로 더 읽을 때까지 보던 것을 둔다
  if (pushed.length > 0 && read.posts.length < MOST) return { ...feed, deleted: [], short: true };
  const posts = merge(feed.posts, read.posts, feed.want);
  return { sort, posts, want: Math.max(feed.want, posts.length), read, deleted, short: false };
}

export const more = (feed: Feed): Feed => next({ ...feed, want: feed.posts.length + PAGE }, feed.sort, feed.read);

/** 보던 글 가운데 읽은 것에 없는 글. 지운 것이 분명한 글과, 읽은 것보다 아래로 밀려났을 수 있는 글로 나눈다 */
function missing({ sort, posts }: Feed, read: Posts): { deleted: Post[]; pushed: Post[] } {
  const found = new Set(read.posts.map((p) => p.id));
  const gone = posts.filter((p) => !found.has(p.id));
  if (read.posts.length >= read.total) return { deleted: gone, pushed: [] };
  // 최신순은 번호의 차례라서, 읽은 것의 마지막 글보다 위에 있어야 할 글이 없으면 지운 것이다
  const last = sort === 'new' ? Math.min(...found) : Infinity;
  return { deleted: gone.filter((p) => p.id > last), pushed: gone.filter((p) => p.id < last) };
}

/**
 * 보던 글은 보던 차례 그대로 두고 내용만 고친다. 좋아요가 바뀔 때마다 인기순을 다시 세우면 읽던 글이 튀기 때문이다.
 * 처음 보는 글은 읽은 차례에서 바로 앞에 있던 글 뒤에 넣는다.
 */
function merge(shown: readonly Post[], read: readonly Post[], want: number): Post[] {
  const known = new Set(shown.map((p) => p.id));
  const end = Math.max(want, read.findLastIndex((p) => known.has(p.id)) + 1);
  const fresh = new Map(read.slice(0, end).map((p) => [p.id, p]));
  const posts = shown.flatMap((p) => fresh.get(p.id) ?? []);
  let before: number | undefined;
  for (const post of fresh.values()) {
    if (!known.has(post.id)) posts.splice(posts.findIndex((p) => p.id === before) + 1, 0, post);
    before = post.id;
  }
  return posts;
}
