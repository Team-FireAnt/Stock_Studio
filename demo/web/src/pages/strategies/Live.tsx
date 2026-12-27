import { useEffect, useRef, useState, type RefObject } from 'react';
import { Navigate, useNavigate } from 'react-router';
import { useApi } from '../../api/client';
import type { Run, RunRow, Strategy } from '../../api/types';
import { hm, kst, signedWon } from '../../format';
import { lightOf, PAPER_NOTE, whyOff } from '../../parts/lamps';
import { Bulb } from '../../parts/StrategyLamp';
import { useFocusMain } from '../../parts/useFocusMain';
import { nameDay } from '../../state/day';
import { useStatus } from '../../state/status';
import { useRunOf } from '../../state/strategies';
import { livePath, switchOn, switchOnAgain, useSwitching, whatItDoes } from '../../state/switching';
import { useTitle } from '../../state/title';
import { Button, ButtonLink, cx, Empty, ErrorBox, Panel, Select } from '../../ui';
import { runPath } from '../runs/path';
import { RunGate, type Loaded } from '../runs/RunGate';
import { RunHeader } from '../runs/RunHeader';
import { Screen, ScreenBones } from '../runs/Screen';
import { isOver } from '../runs/words';
import { LimitBar } from './LimitBar';
import styles from './Live.module.css';
import { pastOf } from './past';

export interface LiveProps {
  /** 전략의 번호. 전략을 지워도 켰던 기록은 남아 있다 */
  id: number;
  row: Strategy | undefined;
  /** 주소에 적힌 실행. 없으면 켜 둔 것이고, 꺼져 있으면 마지막으로 켰던 것이다 */
  run: number | undefined;
}

/** 실행 상황: 켜 둔 전략의 조건별 신호등과 판단, 주문. 끈 뒤에도 남아서 예전에 켰던 것도 골라 볼 수 있다 */
export function Live({ id, row, run: wanted }: LiveProps) {
  const on = useRunOf(id);
  const past = useApi<RunRow[]>(`/runs?strategy_id=${id}&mode=paper`);
  useOnChange(on && `${on.id} ${on.status}`, past.reload); // 켜거나 끄면 목록도 달라진다
  const focusMain = useFocusMain();

  // 끄면 켜 둔 것이 없어지는데, 목록을 다시 읽는 사이에 그 앞의 것으로 돌아가지 않게 가장 늦게 켠 것을 기억한다
  const [last, setLast] = useState(0);
  const newest = Math.max(last, on?.id ?? 0, past.data?.[0]?.id ?? 0);
  if (newest > last) setLast(newest);
  const shown = wanted ?? newest;
  const chosen = useRef(false);

  return (
    <div className={styles.live}>
      {shown > 0 ? (
        <RunGate key={shown} id={shown} back={{ to: livePath(id), label: '실행 상황으로 가기' }}>
          {(loaded) => {
            const { run } = loaded.view;
            if (run.mode !== 'paper' || run.strategy_id !== id) return <Navigate to={runPath(run)} replace />;
            return <Shown {...loaded} {...{ on, newest, chosen }} rows={past.data ?? []} row={row} onAgain={focusMain} />;
          }}
        </RunGate>
      ) : past.data ? (
        <Panel><Never row={row} onStarted={focusMain} /></Panel>
      ) : past.error ? (
        <Panel><ErrorBox error={past.error} onRetry={past.reload} /></Panel>
      ) : (
        <ScreenBones />
      )}
    </div>
  );
}

/** value 가 바뀔 때마다 부른다. 처음에는 부르지 않는다 */
function useOnChange(value: unknown, then: () => void) {
  const seen = useRef(value);
  useEffect(() => {
    if (seen.current === value) return;
    seen.current = value;
    then();
  }, [value, then]);
}

interface ShownProps extends Loaded {
  row: Strategy | undefined;
  /** 이 전략을 켜 둔 것. 지금 보는 것이 아닐 수 있다 */
  on: RunRow | undefined;
  newest: number;
  rows: readonly RunRow[];
  /** 목록에서 다른 것을 막 골랐는지. 화면을 새로 그리면 목록도 새것이라, 초점을 새 목록에 돌려준다 */
  chosen: RefObject<boolean>;
  /** 고친 코드로 다시 켠 뒤. 누른 버튼이 사라진다 */
  onAgain: () => void;
}
function Shown({ view, error, reload, row, on, newest, rows, chosen, onAgain }: ShownProps) {
  const { run } = view;
  const current = on?.id === run.id;
  useOnChange(current && on.status, reload); // 실시간 연결이 끊겨 있어도 등을 누른 결과는 보인다
  const busy = useSwitching(run.strategy_id);
  const over = isOver(run);
  const { look, word } = lightOf(over ? undefined : run);
  useTitle(row ? null : `${run.name} 실행 상황`); // 지운 전략은 머리에 이름이 없다
  return (
    <Screen
      view={view}
      head={(showCode) => (
        <RunHeader
          run={run} error={error} onRetry={reload}
          lead={
            <>
              {/* 지운 전략은 이름을 볼 곳이 여기뿐이다. 이름을 바꾸었으면 켤 때의 이름을 함께 적는다 */}
              {run.name !== row?.name && (
                <p className={cx(styles.name, 'ellipsis')}>{row && <small>켤 때 이름</small>} {run.name}</p>
              )}
              <When {...{ run, on, newest, rows, chosen }} />
            </>
          }
          state={<span className={styles.state}><Bulb look={look} />{word}</span>}
          note={run.status_note || (!over && whatItDoes(!run.symbols.some((s) => s.role === 'trade')))}
          actions={
            <>
              {on && !current && <ButtonLink to={livePath(run.strategy_id)} size="s">지금 상황 보기</ButtonLink>}
              <Button size="s" icon="code" onClick={showCode}>코드</Button>
            </>
          }
        >
          {/* 다른 탭에서 한도를 줄여 멈췄을 수 있어서, 상태가 바뀌면 한도도 다시 읽게 한다 */}
          {!over && <LimitBar key={run.status} account={run.account} />}
          {current && row?.run_outdated && (
            <div className={styles.outdated}>
              <p>고치기 전 코드로 돌고 있어요.</p>
              <Button
                size="s" busy={busy !== undefined} disabled={whyOff(row) !== null}
                onClick={() => void switchOnAgain(row).then((run) => run && onAgain())}
              >
                고친 코드로 다시 켜기
              </Button>
            </div>
          )}
        </RunHeader>
      )}
    />
  );
}

/** 언제 켠 것인지. 여러 번 켰으면 여기서 골라 본다 */
function When({ run, on, newest, rows, chosen }: Pick<ShownProps, 'on' | 'newest' | 'rows' | 'chosen'> & { run: Run }) {
  const navigate = useNavigate();
  const box = useRef<HTMLSelectElement>(null);
  useEffect(() => {
    if (chosen.current) box.current?.focus();
    chosen.current = false;
  }, [chosen]);
  const today = useStatus()?.now ?? run.clock;
  const past = pastOf(rows, run);
  const at = (t: number) => `${nameDay(kst(t).day, today).short} ${hm(t)}에 켬`;
  const now = on?.status === 'running' ? '켜져 있음' : '멈춰 있음';
  if (past.length === 1) return <p className={styles.when}>{at(run.started)}</p>;
  return (
    <Select
      ref={box} label="언제 켠 것을 볼지" hideLabel size="s" className={styles.pick} value={String(run.id)}
      onChange={(id) => {
        chosen.current = true;
        // 가장 늦게 켠 것은 번호 없는 주소로 본다. 다시 켜면 새로 켠 것을 따라간다
        navigate(livePath(run.strategy_id, Number(id) === newest ? undefined : Number(id)));
      }}
      options={past.map(({ id, started, pnl }) => ({
        value: String(id),
        label: [at(started), id === on?.id ? now : pnl !== undefined && signedWon(pnl)].filter(Boolean).join(' · '),
      }))}
    />
  );
}

/** 한 번도 켠 적이 없을 때. 전략이 없는 번호일 수도 있다 */
function Never({ row, onStarted }: { row: Strategy | undefined; onStarted: () => void }) {
  const phase = useStatus()?.phase;
  const busy = useSwitching(row?.id ?? 0);
  if (!row) {
    return (
      <Empty
        icon="document" title="없는 전략이에요" text="이미 지웠을 수 있어요."
        action={<ButtonLink to="/strategies">내 전략으로 가기</ButtonLink>}
      />
    );
  }
  const why = whyOff(row);
  const note = why ? `${why}. 전략을 먼저 채우거나 고치면 켤 수 있어요.` : row.chart_only ? whatItDoes(true) : PAPER_NOTE;
  return (
    <Empty
      icon="play" title="아직 켠 적이 없어요"
      text={
        <>
          전략을 켜면 조건이 하나씩 맞아 가는 모습과, 무엇을 왜 사고팔았는지를 여기에서 봐요.
          {phase && phase !== 'regular' && ' 지금은 장이 닫혀 있어서, 켜 두면 다음 정규장이 열릴 때부터 판단해요.'}
          <small className={styles.note}>{note}</small>
        </>
      }
      action={
        <>
          <Button
            kind="primary" busy={busy !== undefined} disabled={why !== null}
            onClick={() => void switchOn(row).then((run) => run && onStarted())}
          >
            모의투자로 켜기
          </Button>
          <ButtonLink to={`/backtests/replay?strategy=${row.id}`}>하루 재생</ButtonLink>
        </>
      }
    />
  );
}
