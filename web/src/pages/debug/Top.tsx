import type { CSSProperties } from 'react';
import { useLocation, useNavigate } from 'react-router';
import type { Backtest, DebugSession } from '../../api/types';
import { hm, longDay, md, mdhm, num } from '../../format';
import { Button, ButtonLink, IconButton, Segmented, Slider } from '../../ui';
import { FixStrategy } from '../backtests/FixStrategy';
import { nextOrder } from './frames';
import { Moments } from './Moments';
import s from './Top.module.css';
import type { Player, Speed } from './usePlayer';

const SPEEDS: { value: Speed; label: string }[] = [
  { value: '1', label: '1봉' }, { value: '2', label: '2봉' }, { value: '5', label: '5봉' },
];

export interface TopProps {
  session: DebugSession;
  /** 이름과 앞뒤 거래를 아는 데 쓴다. 아직 읽지 못했으면 undefined */
  backtest: Backtest | undefined;
  player: Player;
}

/** 어느 거래의 어느 시각에 멈춰 있는지와, 시각을 옮기는 모든 방법 */
export function Top({ session, backtest, player }: TopProps) {
  return (
    <section aria-label="거래와 멈춘 시각" className={s.top}>
      <Who {...{ session, backtest }} />
      <Control {...{ session, player }} />
      <Moments session={session} at={player.at} onGo={player.go} />
    </section>
  );
}

type Turn = 'back' | 'next';

/** 결과는 적지 않는다. 판 때까지 가면 알게 된다 */
function Who({ session: { trade, day, backtest_id: id }, backtest }: Omit<TopProps, 'player'>) {
  const navigate = useNavigate();
  // 앞 거래나 다음 거래를 눌러 왔으면 새 화면에서도 같은 버튼에 초점을 둔다. 멈춘 봉을 주소에 적을 때 state 가 지워져서 한 번뿐이다
  const turned = (useLocation().state as { turned?: Turn } | null)?.turned;
  const last = backtest?.result?.trades.at(-1)?.no ?? trade.no;
  const jump = (turn: Turn) => {
    const no = turn === 'back' ? trade.no - 1 : trade.no + 1;
    return {
      autoFocus: turned === turn, blocked: no < 1 || no > last,
      onClick: () => void navigate(`/backtests/${id}/debug/${no}`, { state: { turned: turn } }),
    };
  };
  return (
    <div className={s.who}>
      <ButtonLink to={`/backtests/${id}?trade=${trade.no}`} kind="quiet" size="s" icon="arrow-left">결과</ButtonLink>
      <div className={s.name}>
        <p className="ellipsis">{trade.no}번 거래, {trade.name} {num(trade.quantity)}주</p>
        <p className="ellipsis">{[backtest?.name, longDay(day)].filter(Boolean).join(' · ')}</p>
      </div>
      <div className={s.turn}>
        <IconButton size="s" icon="chevron-left" label="앞 거래" {...jump('back')} />
        <IconButton size="s" icon="chevron-right" label="다음 거래" {...jump('next')} />
      </div>
      <FixStrategy backtest={backtest} />
    </div>
  );
}

/** 봉을 앞뒤로 넘기고, 천천히 재생하고, 백테스트 기간의 다른 시각으로 옮기는 줄 */
function Control({ session: { frames, moments, period_orders: orders }, player }: Pick<TopProps, 'session' | 'player'>) {
  const { at, last, playing, go } = player;
  const next = nextOrder(frames, orders, at);
  const manyDays = md(frames[0]!.t) !== md(frames[last]!.t);
  /** 갈 데가 없으면 막아 둔다 */
  const to = (frame: number | null) => ({ blocked: frame === null, onClick: () => frame !== null && go(frame) });
  return (
    <div className={s.control}>
      <p className={s.clock}>
        <time>{manyDays && <small>{md(frames[at]!.t)}</small>}{hm(frames[at]!.t)}</time>
        <span><b>{at + 1}</b>번째 봉<small>{frames.length}개 가운데</small></span>
      </p>
      <div className={s.buttons}>
        <IconButton icon="step-back" label="이전 봉 (←)" {...to(at > 0 ? at - 1 : null)} />
        <IconButton
          icon={playing ? 'pause' : 'play'} label={playing ? '멈추기 (스페이스)' : '재생하기 (스페이스)'} className={s.play}
          blocked={at === last} onClick={player.toggle}
        />
        <IconButton icon="step-forward" label="다음 봉 (→)" {...to(at < last ? at + 1 : null)} />
      </div>
      <Button size="s" className={s.next} {...to(next)}>다음 주문까지</Button>
      <div className={s.day}>
        <Slider
          label="기간의 시각" hideLabel min={0} max={last} value={at} onChange={go}
          format={(n) => `${manyDays ? mdhm(frames[n]!.t) : hm(frames[n]!.t)}, ${n + 1}번째 봉`}
        />
        <div aria-hidden className={s.marks}>
          {moments.map((m) => <i key={m.kind} style={{ '--at': last ? m.frame / last : 0 } as CSSProperties} />)}
        </div>
      </div>
      <div className={s.speed}>
        <span aria-hidden>1초에</span>
        <Segmented label="1초에 넘기는 봉" size="s" value={player.speed} onChange={player.setSpeed} options={SPEEDS} />
      </div>
    </div>
  );
}
