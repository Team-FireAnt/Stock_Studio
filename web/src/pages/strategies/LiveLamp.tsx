import { useState } from 'react';
import { useNavigate } from 'react-router';
import type { Strategy } from '../../api/types';
import { whyOff } from '../../parts/lamps';
import { Bulb } from '../../parts/StrategyLamp';
import styles from '../../parts/StrategyLamp.module.css';
import { isOn, live, liveOf } from '../../state/liveStrategies';
import { useStore } from '../../state/store';
import { livePath } from '../../state/switching';
import { toast, toastError } from '../../state/toast';
import { cx } from '../../ui';
import { lightOfLive } from '../runs/liveView';

/**
 * 전략 하나의 등이자 스위치. 켜져 있으면 누를 때 끈다. 꺼져 있으면 종목과 돈을 적어야 켤 수 있어서 실행 상황으로 간다.
 * 비었거나 오류가 있으면 흐려진다. 흐려도 누를 수는 있고, 켤 수 없는 까닭은 간 곳에 적혀 있다.
 */
export function LiveLamp({ row, className }: { row: Strategy; className?: string }) {
  const navigate = useNavigate();
  const entry = liveOf(useStore(live.board).entries, row.id);
  const on = isOn(entry);
  const [busy, setBusy] = useState(false);
  const { look, word } = entry && !entry.gone ? lightOfLive(entry, busy ? '끄는 중' : undefined) : { look: 'off' as const, word: '꺼짐' };
  const why = on ? null : whyOff(row);

  async function turnOff(id: string) {
    setBusy(true);
    try {
      await live.stop(id);
      toast({ title: row.name, text: '껐어요. 기다리던 주문은 취소됐어요.', action: { label: '실행 상황', onClick: () => navigate(livePath(row.id)) } });
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button" role="switch" aria-checked={on} aria-busy={busy}
      aria-label={[row.name, word, why].filter(Boolean).join(', ')}
      data-tip={busy ? undefined : why ? `켤 수 없어요. ${why}` : on ? '끄기' : '모의투자로 켜기'}
      aria-disabled={why !== null || undefined} // disabled 로 막으면 초점이 가지 않고 눌러도 듣지 못한다
      className={cx(styles.lamp, className)}
      onClick={(e) => {
        if (e.detail > 1 || busy) return; // 두 번 이어 누르면 끄고 바로 켜는 화면으로 가게 되므로 첫 번째만 듣는다
        if (on && entry) return void turnOff(entry.id);
        e.currentTarget.closest<HTMLElement>('[popover]')?.hidePopover(); // 이 등이 든 목록을 닫고 간다
        navigate(livePath(row.id));
      }}
    >
      <Bulb look={look} />
      {word}
    </button>
  );
}
