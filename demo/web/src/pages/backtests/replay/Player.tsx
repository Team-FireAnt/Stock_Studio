import { useState } from 'react';
import { Navigate } from 'react-router';
import { api } from '../../../api/client';
import type { Run } from '../../../api/types';
import { kstEpoch, longDay, signedWon } from '../../../format';
import { useFocusMain } from '../../../parts/useFocusMain';
import { useTitle } from '../../../state/title';
import { toastError } from '../../../state/toast';
import { Button, ButtonLink, Chip, cx, dirClass } from '../../../ui';
import { runPath } from '../../runs/path';
import { profitsOf } from '../../runs/profits';
import { RunGate, type Loaded } from '../../runs/RunGate';
import { RunHeader } from '../../runs/RunHeader';
import { Screen } from '../../runs/Screen';
import { isOver } from '../../runs/words';
import { momentOf } from './moment';
import styles from './Player.module.css';
import { STATUS, TONE } from './status';
import { Transport, type Action } from './Transport';
import { useStart } from './useStart';

/** 재생 하나. 보면서 멈추고, 빠르기를 바꾸고, 하루의 다른 시각으로 옮긴다 */
export const Player = ({ id }: { id: number }) => (
  <RunGate id={id} back={{ to: '/backtests/replay', label: '하루 재생으로 가기' }}>
    {(loaded) => {
      const { run } = loaded.view;
      return run.mode === 'replay' ? <Playing {...loaded} /> : <Navigate to={runPath(run)} replace />;
    }}
  </RunGate>
);

function Playing({ view, error, reload }: Loaded) {
  const { run } = view;
  useTitle(`${run.name} 재생`);
  const [busy, setBusy] = useState<Action | null>(null);
  const again = useStart(toastError);
  const focusMain = useFocusMain();

  /** 서버가 받아들였으면 true */
  async function control(action: Action, value?: number) {
    setBusy(action);
    try {
      await api.post<Run>(`/runs/${run.id}/control`, { action, value });
      return true;
    } catch (e) {
      toastError(e);
      return false;
    } finally {
      setBusy(null);
      reload(); // 실시간 연결이 끊겨 있어도 누른 결과는 보인다
    }
  }

  async function end() {
    if (await control('stop')) focusMain(); // 끝내기 버튼이 사라진다
  }

  /** 같은 코드와 같은 조건으로 새로 시작한다. 그 사이에 전략을 고쳤으면 고친 코드로 돈다 */
  const restart = (start: string) => again.start({
    strategy_id: run.strategy_id, symbol: run.symbols.at(-1)?.symbol,
    day: run.day, start, speed: run.speed, cash: run.account.initial,
  });

  return (
    <Screen
      view={view}
      head={(showCode) => (
        <RunHeader
          run={run} error={error} onRetry={reload}
          lead={
            <div className={styles.lead}>
              <ButtonLink to="/backtests/replay" kind="quiet" size="s" icon="arrow-left" className={styles.back}>목록</ButtonLink>
              <div className={styles.name}>
                <p className="ellipsis">{run.name}</p>
                <p className={cx(styles.small, 'ellipsis')}>하루 재생 · {longDay(run.day)}</p>
              </div>
            </div>
          }
          state={<Chip tone={TONE[run.status]}>{STATUS[run.status]}</Chip>}
          note={<Now run={run} />}
          actions={
            <>
              <Button size="s" icon="code" onClick={showCode}>코드</Button>
              {run.status === 'stopped' && run.start !== null && (
                <Button size="s" kind="primary" icon="play" busy={again.busy} onClick={() => restart(run.start!)}>다시 재생</Button>
              )}
              {!isOver(run) && <Button size="s" icon="stop" busy={busy === 'stop'} onClick={end}>끝내기</Button>}
            </>
          }
        >
          {run.start !== null && run.status !== 'stopped' && (
            <Transport view={view} from={kstEpoch(run.day, run.start)} busy={busy} onControl={control} />
          )}
        </RunHeader>
      )}
    />
  );
}

/** 방금 사고팔았으면 그 일을, 아니면 서버가 덧붙인 말을 적는다 */
function Now({ run }: { run: Run }) {
  const moment = run.status_note ? null : momentOf(run);
  const pnl = moment && profitsOf(run.events, run.orders).get(moment.event.seq);
  return (
    <>
      {moment ? (
        <span key={moment.event.seq} className={styles.moment} data-kind={moment.event.kind}>
          {moment.event.text}
          {pnl != null && <b className={dirClass(pnl)}> {signedWon(pnl)}</b>}
          {moment.more > 0 && <small> 외 {moment.more}건</small>}
        </span>
      ) : (
        run.status_note
      )}
      {run.status === 'finished' && ' 과거 기록이에요. 앞으로도 이렇게 된다는 뜻은 아니에요.'}
    </>
  );
}
