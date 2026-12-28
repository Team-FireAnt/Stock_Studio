import { useState } from 'react';
import { flushSync } from 'react-dom';
import { api, ApiError } from '../../../api/client';
import { Button, Dialog } from '../../../ui';
import styles from './Composer.module.css';

export interface RemoveDialogProps {
  what: '글' | '댓글';
  /** 지울 것의 주소. null 이면 닫혀 있다 */
  path: string | null;
  onClose: () => void;
  /** 지운 것이 화면에서 사라질 때까지 기다린다 */
  onRemoved: () => Promise<void>;
  /** 지우기 단추가 글과 함께 사라지므로, 다 지우면 초점을 받을 곳 */
  focusAfter: () => void;
}

/** 내가 쓴 것을 지우기 전에 묻는다 */
export function RemoveDialog({ what, path, onClose, onRemoved, focusAfter }: RemoveDialogProps) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState('');

  const close = () => {
    setFailed('');
    onClose();
  };
  async function remove() {
    setBusy(true);
    setFailed('');
    try {
      await api.del(path!).catch((e: unknown) => {
        if (!(e instanceof ApiError && e.status === 404)) throw e; // 다른 탭에서 벌써 지웠으면 바라던 대로 된 것이다
      });
      await onRemoved();
      flushSync(close);
      focusAfter();
    } catch (e) {
      setFailed(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }
  return (
    <Dialog
      open={path !== null} onClose={close} size="s" title={`이 ${what}을 지울까요?`}
      footer={
        <>
          <Button onClick={close}>그대로 두기</Button>
          <Button kind="danger" busy={busy} onClick={remove}>지우기</Button>
        </>
      }
    >
      <p>{what === '글' ? '달린 댓글과 좋아요도 함께 사라지고 ' : ''}되돌릴 수 없어요.</p>
      {failed && <p role="alert" className={styles.failed}>{failed}</p>}
    </Dialog>
  );
}
