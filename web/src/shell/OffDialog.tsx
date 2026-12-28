import type { Position, RunRow } from '../api/types';
import { signedWon } from '../format';
import { useAccount } from '../state/account';
import { nameOf, useRunOf } from '../state/strategies';
import { closeOffQuestion, control, useOffQuestion } from '../state/switching';
import { Button, Dialog, dirClass } from '../ui';
import styles from './OffDialog.module.css';

type Action = Parameters<typeof control>[1];
const NAME: Record<Action, string> = { pause: '새로 사지 않기', resume: '다시 켜기', stop: '완전히 끄기' };

/** 고를 수 있는 일. 손실 한도에 닿아 멈춘 전략은 다음 거래일까지 다시 켤 수 없다 */
const CHOICES: Partial<Record<RunRow['status'], readonly Action[]>> = { running: ['pause', 'stop'], paused: ['stop', 'resume'], halted: ['stop'] };

/** 켜 둔 등을 눌렀는데 그 전략이 산 종목을 갖고 있거나 이미 멈춰 있을 때, 어떻게 할지 묻는 창. 어느 화면에서나 뜬다 */
export function OffDialog() {
  const asked = useOffQuestion();
  const now = useRunOf(asked?.strategy_id ?? -1);
  const run = now?.id === asked?.id ? now : undefined; // 묻는 사이에 다른 곳에서 껐으면 더 물을 것이 없다
  const choices = (run && CHOICES[run.status]) ?? [];
  return (
    <Dialog
      open={run !== undefined} onClose={closeOffQuestion} size="s"
      title={run?.status === 'running' ? '전략을 끌까요?' : '멈춰 있는 전략이에요'}
      footer={
        <>
          <Button onClick={closeOffQuestion}>취소</Button>
          {choices.map((action) => (
            <Button
              key={action} kind={action === 'stop' ? 'danger' : action === 'resume' ? 'primary' : 'normal'}
              onClick={() => {
                closeOffQuestion();
                if (run) void control(run, action);
              }}
            >
              {NAME[action]}
            </Button>
          ))}
        </>
      }
    >
      {run && <Body run={run} choices={choices} />}
    </Dialog>
  );
}

function Body({ run, choices }: { run: RunRow; choices: readonly Action[] }) {
  // 묻는 동안에도 익절·손절로 팔 수 있어서 산 종목은 계좌에서 바로 읽는다
  const held = useAccount().data?.positions.filter((p) => p.run_id === run.id) ?? [];
  const does: Record<Action, string> = {
    pause: '더 사지 않지만, 산 종목의 익절·손절은 계속 지켜요.',
    resume: '조건이 맞으면 다시 사요.',
    stop: held.length ? '산 종목은 계좌에 남고, 익절·손절을 더 지키지 않아요.' : '조건이 맞아도 더 사고팔지 않아요.',
  };
  return (
    <>
      <p className={styles.name}>{nameOf(run)}</p>
      {run.status_note && <p>{run.status_note}</p>}
      {held.length > 0 && <Held positions={held} />}
      <dl className={styles.choices}>
        {choices.map((action) => (
          <div key={action}>
            <dt>{NAME[action]}</dt>
            <dd>{does[action]}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

const Held = ({ positions }: { positions: readonly Position[] }) => (
  <section className={styles.held}>
    <h3>이 전략이 사서 갖고 있는 종목</h3>
    <ul>
      {positions.map((p) => (
        <li key={p.symbol}>
          <span>{p.name} {p.quantity}주</span>
          <span className={dirClass(p.pnl)}>{signedWon(p.pnl)}</span>
        </li>
      ))}
    </ul>
  </section>
);
