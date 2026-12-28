import { useState } from 'react';
import { useNavigate } from 'react-router';
import { useApi } from '../../api/client';
import type { Backtest, Strategy } from '../../api/types';
import { md } from '../../format';
import { create } from '../../state/strategies';
import { toastError } from '../../state/toast';
import { Button, ButtonLink, Dialog } from '../../ui';

/**
 * 전략을 고치러 가는 버튼. 결과를 낸 뒤에 전략이 바뀌었거나 지워졌으면 지금 전략을 열어도 그 코드가 없으므로,
 * 돌린 코드를 새 전략으로 꺼낼지 묻는다.
 */
export function FixStrategy({ backtest }: { backtest: Backtest | undefined }) {
  const id = backtest?.strategy_id ?? null;
  const strategy = useApi<Strategy>(id === null ? null : `/strategies/${id}`);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const gone = id === null || strategy.error?.status === 404;
  const same = strategy.data !== undefined && strategy.data.source === backtest?.source;
  const known = backtest !== undefined && (gone || strategy.data !== undefined);
  // 견줘 보지 못했으면 묻지 않고 전략을 연다
  if (same || (strategy.error && !gone)) {
    return <ButtonLink to={`/strategies/${id}`} size="s">전략 고치러 가기</ButtonLink>;
  }

  async function restore({ name, created, source }: Backtest) {
    setBusy(true);
    try {
      const made = await create(`${name} (${md(created)} 백테스트)`, source);
      navigate(`/strategies/${made.id}`);
    } catch (e) {
      toastError(e);
      setBusy(false);
    }
  }

  return (
    <>
      <Button size="s" disabled={!known} onClick={() => setOpen(true)}>전략 고치러 가기</Button>
      <Dialog
        open={open} onClose={() => setOpen(false)} size="s"
        title={gone ? '이 결과를 낸 전략은 지워졌어요' : '돌린 뒤에 전략이 바뀌었어요'}
        footer={
          <>
            {!gone && <ButtonLink to={`/strategies/${id}`}>지금 전략 열기</ButtonLink>}
            <Button kind="primary" busy={busy} onClick={() => backtest && restore(backtest)}>
              그때 코드로 새 전략 만들기
            </Button>
          </>
        }
      >
        <p>
          {gone ? '돌린 코드는 결과와 함께 남아 있어요.' : '지금 전략의 코드는 이 결과를 낸 코드와 달라요.'}{' '}
          그때의 코드를 고치려면 새 전략으로 꺼내 주세요.
        </p>
      </Dialog>
    </>
  );
}
