import { useNavigate } from 'react-router';
import type { Strategy } from '../api/types';
import { useRunOf } from '../state/strategies';
import { pressLamp, useSwitching } from '../state/switching';
import { cx } from '../ui';
import { lightOf, whyOff, type Light } from './lamps';
import styles from './StrategyLamp.module.css';

/** 등의 동그라미. 색만으로는 알 수 없는 사람이 있으므로 옆에 언제나 낱말을 함께 둔다 */
export const Bulb = ({ look }: Pick<Light, 'look'>) => <span aria-hidden className={cx(styles.bulb, styles[look])} />;

/**
 * 전략 하나의 등이자 스위치. 누르면 모의투자를 켜고, 다시 누르면 끈다. 비었거나 오류가 있으면 흐려진다.
 * 흐려도 누를 수는 있다. 방금 고친 코드면 저장하면서 켜지고, 켤 수 없으면 까닭을 알린다. 손가락으로는 말풍선을 볼 수 없다.
 */
export function StrategyLamp({ row, className }: { row: Strategy; className?: string }) {
  const navigate = useNavigate();
  const run = useRunOf(row.id);
  const busy = useSwitching(row.id);
  const { look, word } = lightOf(run, busy);
  const why = run ? null : whyOff(row);
  return (
    <button
      type="button" role="switch" aria-checked={run !== undefined} aria-busy={busy !== undefined}
      aria-label={[row.name, word, why].filter(Boolean).join(', ')}
      data-tip={busy ? undefined : why ? `켤 수 없어요. ${why}` : run ? '끄기' : '모의투자로 켜기'}
      aria-disabled={why !== null || undefined} // disabled 로 막으면 초점이 가지 않고 눌러도 듣지 못한다
      className={cx(styles.lamp, className)}
      onClick={(e) => {
        if (e.detail > 1) return; // 두 번 이어 누르면 켰다가 바로 끄게 되므로 첫 번째만 듣는다
        // 창이 뜨기 전에 이 등이 든 목록을 닫는다. 초점이 목록을 연 버튼에 가 있어야 창을 닫은 뒤에도 그리로 돌아온다
        const list = e.currentTarget.closest<HTMLElement>('[popover]');
        void pressLamp(row, navigate, () => list?.hidePopover());
      }}
    >
      <Bulb look={look} />
      {word}
    </button>
  );
}
