import { useRef, useState } from 'react';
import { api } from '../../../api/client';
import type { Post } from '../../../api/types';
import { num } from '../../../format';
import { toastError } from '../../../state/toast';
import { Button, cx } from '../../../ui';
import styles from './PostItem.module.css';

/** 좋아요. 답을 기다리지 않고 먼저 바꾸고, 실패하면 되돌린다. 기다리는 동안 또 누르면 마지막에 누른 것을 이어서 보낸다 */
export function LikeButton({ post, reload }: { post: Post; reload: () => Promise<void> }) {
  const [wanted, setWanted] = useState<boolean | null>(null);
  const last = useRef({ on: false, sending: false });
  const on = wanted ?? post.liked;

  async function press() {
    const queue = last.current;
    queue.on = !on;
    setWanted(queue.on);
    if (queue.sending) return;
    queue.sending = true;
    try {
      let sent: boolean;
      do {
        sent = queue.on;
        await api.put(`/community/posts/${post.id}/like`, { on: sent });
        await reload(); // 새로 읽은 수가 화면에 나온 다음에 내 표시를 거둔다. 그래야 숫자가 깜박이지 않는다
      } while (queue.on !== sent);
    } catch (e) {
      toastError(e);
      void reload();
    }
    queue.sending = false;
    setWanted(null);
  }

  return (
    <Button kind="quiet" size="s" aria-pressed={on} className={cx(styles.act, on && styles.liked)} onClick={press}>
      <Thumb filled={on} />
      좋아요 {num(post.likes + Number(on) - Number(post.liked))}
    </Button>
  );
}

const Thumb = ({ filled }: { filled: boolean }) => (
  <svg
    aria-hidden width={16} height={16} viewBox="0 0 20 20" strokeWidth={1.6} strokeLinejoin="round"
    stroke="currentColor" fill={filled ? 'currentColor' : 'none'}
  >
    <path d="M6.5 9l3-5.6c1.3 0 2.2 1 2 2.3L11 8.3h4a1.7 1.7 0 0 1 1.7 2l-.9 4.5a1.8 1.8 0 0 1-1.8 1.4H6.5ZM3.5 9h3v7.2h-3Z" />
  </svg>
);
