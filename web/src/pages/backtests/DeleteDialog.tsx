import { useState } from 'react';
import { api, ApiError, forget } from '../../api/client';
import type { Backtest } from '../../api/types';
import { mdhm } from '../../format';
import { toast } from '../../state/toast';
import { Button, Dialog } from '../../ui';
import s from './Backtests.module.css';

export interface DeleteDialogProps {
  backtest: Backtest;
  open: boolean;
  onClose: () => void;
  onDeleted: () => void;
}

/** 백테스트 하나를 지우기 전에 묻는다 */
export function DeleteDialog({ backtest: { id, name, created }, open, onClose, onDeleted }: DeleteDialogProps) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState('');
  async function remove() {
    setBusy(true);
    setFailed('');
    try {
      await api.del(`/backtests/${id}`);
      forget(`/backtests/${id}`);
      toast('결과를 지웠어요');
      onDeleted();
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
  }
  return (
    <Dialog
      open={open} onClose={onClose} size="s" title="이 결과를 지울까요?"
      footer={
        <>
          <Button onClick={onClose}>그대로 두기</Button>
          <Button kind="danger" busy={busy} onClick={remove}>지우기</Button>
        </>
      }
    >
      <p>{mdhm(created)}에 돌린 &lsquo;{name}&rsquo;의 결과와 거래 기록, 그때의 코드가 사라지고 되돌릴 수 없어요.</p>
      {failed && <p role="alert" className={s.failed}>{failed}</p>}
    </Dialog>
  );
}
