import { useId, useState } from 'react';
import type { Comment, Epoch, Post } from '../../../api/types';
import { num } from '../../../format';
import { Button } from '../../../ui';
import { Comments } from './Comments';
import { LikeButton } from './LikeButton';
import { LongText } from './LongText';
import { NameMark } from './NameMark';
import styles from './PostItem.module.css';
import { ago, exactly } from './words';

export interface PostItemProps {
  post: Post;
  now: Epoch;
  reload: () => Promise<void>;
  onRemove: () => void;
}

/** 글 하나. 댓글은 눌러야 열린다 */
export function PostItem({ post, now, reload, onRemove }: PostItemProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <li className={styles.item}>
      <NameMark name={post.name} />
      <div className={styles.body}>
        <Byline by={post} now={now} />
        <LongText text={post.text} />
        <div className={styles.acts}>
          <LikeButton post={post} reload={reload} />
          <Button
            kind="quiet" size="s" icon="chat" className={styles.act}
            aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}
          >
            댓글 {num(post.comments)}
          </Button>
          {post.mine && <Button kind="quiet" size="s" className={styles.act} onClick={onRemove}>삭제</Button>}
        </div>
        {open && <Comments id={id} post={post} now={now} onChanged={reload} />}
      </div>
    </li>
  );
}

/** 누가 언제 썼는지 */
export const Byline = ({ by, now }: { by: Post | Comment; now: Epoch }) => (
  <p className={styles.by}>
    <bdi className={styles.name}>{by.name}</bdi>
    <time dateTime={new Date(by.t * 1000).toISOString()} data-tip={exactly(by.t)}>{ago(by.t, now)}</time>
  </p>
);
