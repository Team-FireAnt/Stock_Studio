import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import type { Backtest, DebugSession } from '../../api/types';
import { hm, kst } from '../../format';
import { Desk, useDesk } from '../../ui';
import { useDrawings } from '../backtests/useDrawings';
import { Book, Ticks } from './Book';
import { Charts, type Later } from './Charts';
import { Conditions } from './Conditions';
import { DEBUG } from './desk';
import { Details, type Tab } from './Details';
import { ordersAt } from './frames';
import { bookThen, graphThen } from './then';
import { Top } from './Top';
import { useFollowed } from './useFollowed';
import { usePaused } from './usePaused';
import { usePlayer } from './usePlayer';

/** 주소를 고치기 전에 기다리는 시간. 빨리 넘기는 동안 주소 표시줄이 깜빡이지 않게 한다 */
const WRITE_MS = 300;

export interface DebuggerProps {
  session: DebugSession;
  backtest: Backtest | undefined;
  later: Later;
  onLater: (later: Later) => void;
}

/** 거래 하나에서 시작해 백테스트 기간을 봉마다 따라가는 화면. 보이는 모든 값은 멈춘 봉이 닫힌 때까지 알 수 있었던 것이다 */
export function Debugger({ session, backtest, later, onLater }: DebuggerProps) {
  const { frames, trade, source } = session;
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get('frame')); // 주소의 장 번호는 화면처럼 1부터 센다
  const player = usePlayer(frames.length, asked >= 1 ? asked - 1 : session.start);
  const { at, playing, go } = player;
  const frame = frames[at]!;

  const [number, time] = [String(at + 1), hm(frame.t)];
  const written = params.get('frame') === number && params.get('time') === time;
  useEffect(() => {
    if (written || playing) return;
    const write = () => setParams({ frame: number, time }, { replace: true, preventScrollReset: true });
    const timer = setTimeout(write, WRITE_MS);
    return () => clearTimeout(timer);
  }, [written, playing, number, time, setParams]);

  const book = useFollowed(frame.at, useCallback((t, signal) => bookThen(trade.symbol, t, signal), [trade.symbol]), playing);
  const graph = usePaused(frame.at, useCallback((t, signal) => graphThen(trade.symbol, t, signal), [trade.symbol]), playing);
  const drawn = useDrawings(source, trade.symbol, backtest?.request.leader ?? null, kst(frame.t).day);

  const [tab, setTab] = useState<Tab>('orders');
  // 조건이나 주문의 이유를 누르면 그 줄을, 아니면 이 장에서 낸 주문의 줄을 가리킨다
  const [pointed, setPointed] = useState<{ at: number; line: number } | null>(null);
  const line = pointed?.at === at ? pointed.line : ordersAt(session.orders, frame).at(-1)?.line ?? null;
  function showLine(to: number) {
    setPointed({ at, line: to });
    setTab('code');
  }

  return (
    <>
      <Top {...{ session, backtest, player }} />
      <Desk
        desk={useDesk(DEBUG)}
        panels={{
          charts: <Charts {...{ session, frame, drawn, later, onLater }} onGo={go} />,
          lights: <Conditions {...{ session, frame }} onLine={showLine} />,
          book: <Book symbol={trade.symbol} from={book} />,
          ticks: <Ticks trade={trade} at={frame.t} />,
          more: <Details {...{ session, at, tab, line, graph }} asked={pointed} onTab={setTab} onLine={showLine} />,
        }}
      />
    </>
  );
}
