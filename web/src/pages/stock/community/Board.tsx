import { useEffect, useRef, useState } from 'react';
import type { Epoch, Post, StockRef } from '../../../api/types';
import { num } from '../../../format';
import { serverNow } from '../../../state/clock';
import { toast } from '../../../state/toast';
import { Button, cx, Empty, Loaded, Segmented, Skeleton } from '../../../ui';
import styles from './Board.module.css';
import { commentsOf } from './Comments';
import { Composer } from './Composer';
import { draftOf, dropDraft } from './drafts';
import { MOST, PAGE, type Sort } from './feed';
import { PostItem } from './PostItem';
import { RemoveDialog } from './RemoveDialog';
import { Steady } from './Steady';
import { useFeed } from './useFeed';

const LONGEST = 1_000;
const SORTS: { value: Sort; label: string }[] = [{ value: 'new', label: '최신순' }, { value: 'likes', label: '인기순' }];

/** 시세처럼 급하지 않은 "5분 전"을 고치는 간격(ms) */
const EVERY = 20_000;

/** 글을 쓰는 칸과 글 목록. compact 는 차트 아래의 작은 창이고, 이름과 정렬은 커뮤니티 탭에서 고른다 */
export function Board({ symbol, compact }: { symbol: StockRef['symbol']; compact?: boolean }) {
  const [sort, setSort] = useState<Sort>('new');
  const feed = useFeed(symbol, sort);
  const now = useSlowNow();
  const list = useRef<HTMLDivElement>(null);
  const [removing, setRemoving] = useState<string | null>(null);

  useEffect(() => {
    if (!feed.data || !loseDrafts(feed.data.deleted)) return;
    toast('댓글을 쓰던 글이 지워졌어요.');
    if (document.activeElement === document.body) list.current?.focus({ preventScroll: true }); // 쓰던 칸이 사라져 갈 곳을 잃었다
  }, [feed.data]);

  // 처음 온 브라우저는 목록을 읽을 때 번호를 받는다. 그 전에 쓰면 뒤늦게 온 번호가 앞의 것을 덮어 내 글을 지울 수 없게 된다
  const numbered = async () => void (!feed.data && (await feed.reload()));

  async function sent() {
    setSort('new'); // 인기순에서는 방금 쓴 글이 맨 아래로 간다
    await feed.reload();
  }

  return (
    <div className={cx(styles.board, compact && styles.compact)}>
      <Composer
        path={`/community/${symbol}`} what="의견" longest={LONGEST}
        placeholder={compact ? '의견 남기기' : '이 종목에 대한 의견 남기기'} named={!compact} ready={numbered} onSent={sent}
      />
      {!compact && (
        <div className={styles.bar}>
          <span>{feed.data && `글 ${num(feed.data.read.total)}개`}</span>
          <Segmented label="글의 차례" size="s" options={SORTS} value={sort} onChange={setSort} />
        </div>
      )}
      <div ref={list} role="group" aria-label="글 목록" tabIndex={-1} className={styles.list}>
        <Loaded from={feed} skeleton={<Bones />}>
          {({ posts, sort: shown, read }) => (
            posts.length === 0
              ? <Empty title="아직 글이 없어요" text="이 종목에 대한 첫 의견을 남겨 보세요." className={styles.empty} />
              : (
                <Steady key={shown}>
                  <ul>
                    {posts.map((post) => (
                      <PostItem
                        key={post.id} post={post} now={now} reload={feed.reload}
                        onRemove={() => setRemoving(`/community/posts/${post.id}`)}
                      />
                    ))}
                  </ul>
                  <More left={read.total - posts.length} full={posts.length >= MOST} onMore={feed.more} />
                </Steady>
              )
          )}
        </Loaded>
      </div>
      <RemoveDialog
        what="글" path={removing} onClose={() => setRemoving(null)}
        onRemoved={feed.reload} focusAfter={() => list.current?.focus({ preventScroll: true })}
      />
    </div>
  );
}

/** 지워진 글에 쓰던 댓글을 버린다. 버린 것이 있으면 true 이다. 내가 지운 글은 알고 지운 것이라 세지 않는다 */
function loseDrafts(deleted: Post[]): boolean {
  const lost = deleted.filter((post) => !post.mine && draftOf(commentsOf(post.id)).text.trim() !== '');
  lost.forEach((post) => dropDraft(commentsOf(post.id)));
  return lost.length > 0;
}

function More({ left, full, onMore }: { left: number; full: boolean; onMore: () => void }) {
  if (left <= 0) return null;
  if (full) return <p className={styles.end}>글은 {num(MOST)}개까지만 보여 줘요.</p>;
  return <Button wide className={styles.more} onClick={onMore}>글 {num(Math.min(left, PAGE))}개 더 보기</Button>;
}

function useSlowNow(): Epoch {
  const [now, setNow] = useState(serverNow);
  useEffect(() => {
    const timer = setInterval(() => setNow(serverNow()), EVERY);
    return () => clearInterval(timer);
  }, []);
  return now;
}

const Bones = () => (
  <div className={styles.bones}>
    {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} height={72} />)}
  </div>
);
