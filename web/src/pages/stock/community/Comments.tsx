import { useRef, useState } from 'react';
import type { Comment, Epoch, Post } from '../../../api/types';
import { Button, Loaded, Skeleton } from '../../../ui';
import styles from './Comments.module.css';
import { Composer } from './Composer';
import { LongText } from './LongText';
import { NameMark } from './NameMark';
import { Byline } from './PostItem';
import { RemoveDialog } from './RemoveDialog';
import { Steady } from './Steady';
import { useFresh } from './useFresh';

const LONGEST = 300;

/** 글에 달린 댓글의 주소. 쓰다 만 댓글도 이 주소에 남는다 */
export const commentsOf = (postId: number) => `/community/posts/${postId}/comments`;

export interface CommentsProps {
  id: string;
  post: Post;
  now: Epoch;
  /** 댓글의 수가 바뀌었다 */
  onChanged: () => Promise<void>;
}

/** 글 하나에 달린 댓글과 새 댓글을 쓰는 칸 */
export function Comments({ id, post, now, onChanged }: CommentsProps) {
  const path = commentsOf(post.id);
  const box = useRef<HTMLDivElement>(null);
  const [comments, setComments] = useState<Comment[]>();
  const [removing, setRemoving] = useState<string | null>(null);
  const { error, reload } = useFresh<Comment[]>(post.symbol, path, setComments);
  const changed = async () => void (await Promise.all([reload(), onChanged()]));

  return (
    <div ref={box} id={id} role="group" aria-label={`${post.name}의 글에 달린 댓글`} tabIndex={-1} className={styles.comments}>
      <Steady>
        <Loaded from={{ data: comments, error, reload }} skeleton={<Bones count={post.comments} />}>
          {(list) => (
            <ul>
              {list.map((c) => (
                <li key={c.id} className={styles.item}>
                  <NameMark name={c.name} small />
                  <div className={styles.body}>
                    <Byline by={c} now={now} />
                    <LongText text={c.text} />
                  </div>
                  {c.mine && (
                    <Button kind="quiet" size="s" onClick={() => setRemoving(`/community/comments/${c.id}`)}>삭제</Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Loaded>
      </Steady>
      <Composer path={path} what="댓글" placeholder="댓글 남기기" longest={LONGEST} onSent={changed} />
      <RemoveDialog
        what="댓글" path={removing} onClose={() => setRemoving(null)}
        onRemoved={changed} focusAfter={() => box.current?.focus({ preventScroll: true })}
      />
    </div>
  );
}

const Bones = ({ count }: { count: number }) => (
  <div className={styles.bones}>
    {Array.from({ length: Math.min(count, 5) }, (_, i) => <Skeleton key={i} height={44} />)}
  </div>
);
